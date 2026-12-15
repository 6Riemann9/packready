"""Use the real loopback service and temporary projects for session tests."""

import http.client
import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from packready.report import render
from packready.scanner import sample
from packready.ui import Dashboard, Session


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.session = Session()
        self.server = Dashboard(self.session)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.015})
        self.thread.start()
        self.addCleanup(self.shutdown)

    def shutdown(self):
        self.session.cancel.set()
        self.server.shutdown()
        self.thread.join(timeout=3)
        self.server.server_close()

    def request(self, route, method="POST", headers=None, body=b""):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        defaults = {"Authorization": "Bearer " + self.server.key, "Origin": self.server.url}
        try:
            connection.request(method, route, headers={**defaults, **(headers or {})}, body=body)
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def wait_scan(self):
        self.session.worker.join(timeout=5)
        self.assertFalse(self.session.worker.is_alive())
        return self.session.state()

    def test_loopback_shell_and_report_data_boundaries(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertEqual(self.request("/api/sample")[0], 200)
        self.assertEqual(self.wait_scan()["revision"], 1)
        code, headers, html = self.request("/", method="GET")
        self.assertEqual(code, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertNotIn(self.server.key.encode(), html)
        self.assertNotIn(b"Alpine field guide", html)
        self.assertNotIn(b"@@CSS@@", html)
        for headers, status in [
            ({"Authorization": ""}, 401),
            ({"Host": "example.invalid"}, 403),
            ({"Origin": "https://example.invalid"}, 403),
        ]:
            with self.subTest(headers=headers):
                self.assertEqual(self.request("/api/report", headers=headers)[0], status)
        self.assertEqual(self.request("/api/choose", body=b"not a path")[0], 400)
        self.assertEqual(self.request("/api/read-any-file")[0], 404)
        self.assertEqual(self.request("/api/report", method="GET")[0], 404)
        data = json.loads(self.request("/api/report")[2])
        self.assertTrue(data["sample"])
        html = self.request("/api/html")[2]
        self.assertIn(b"Alpine field guide", html)
        self.assertIn(b"connect-src 'none'", html)
        self.assertNotIn(self.server.key.encode(), html)

    def test_escaped_report_content(self):
        report = sample()
        report["project"] = "</script><h1>hello</h1>&\u2028"
        html = render(report)
        self.assertNotIn(b"</script><h1>hello", html)
        self.assertIn(b"\\u003c/script\\u003e", html)
        self.assertIn(b"font/woff2;base64,", html)
        self.assertIn(b"image/webp;base64,", html)
        self.assertNotIn(b"@@DATA@@", html)

    def test_real_project_rescan_compare_cancel_and_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "guide"
            source.mkdir()
            (source / "document.md").write_text("![cover](picture.png)", encoding="utf-8")
            self.assertEqual(self.request("/api/rescan")[0], 409)
            self.assertEqual(self.request("/api/choose")[0], 200)
            self.assertEqual(self.request("/api/choose")[0], 409)
            self.session.choose(self.session.choices.get_nowait(), lambda _: source)
            self.assertEqual(self.wait_scan()["revision"], 1)
            self.assertEqual(self.session.report["status"], "blocked")
            (source / "picture.png").write_bytes(b"restored")
            self.request("/api/rescan")
            self.assertEqual(self.wait_scan()["revision"], 2)
            self.assertEqual(self.session.report["status"], "clear")
            copy = Path(tmp) / "copy"
            shutil.copytree(source, copy)
            self.request("/api/compare")
            self.session.choose(self.session.choices.get_nowait(), lambda _: copy)
            self.assertEqual(self.wait_scan()["revision"], 3)
            self.assertTrue(self.session.report["comparison"]["match"])
            self.assertEqual(self.session.root, source)
            self.request("/api/choose")
            self.session.choose(self.session.choices.get_nowait(), lambda _: None)
            self.assertEqual(self.session.revision, 3)
            self.assertEqual(self.session.root, source)
            self.request("/api/quit")
            self.assertTrue(self.session.exit.is_set())

    def test_cancel_during_scan_preserves_previous_report(self):
        self.session.begin("sample")
        self.wait_scan()
        previous = self.session.report
        entered, resume = threading.Event(), threading.Event()

        def wait_for_cancellation(**options):
            entered.set()
            resume.wait(timeout=4)
            return sample(**options)

        with patch("packready.ui.sample", side_effect=wait_for_cancellation):
            self.request("/api/rescan")
            self.assertTrue(entered.wait(timeout=2))
            self.request("/api/cancel")
            resume.set()
            self.assertEqual(self.wait_scan()["revision"], 1)
        self.assertIs(self.session.report, previous)
        self.assertFalse(self.session.busy)

    def test_failed_picker_allows_retry(self):
        self.request("/api/choose")
        with patch("packready.ui.pick_location", side_effect=ValueError("No display")) as unavailable:
            self.session.choose(self.session.choices.get_nowait(), unavailable)
        self.assertIn("No display", self.session.error)
        self.assertFalse(self.session.busy)
        self.request("/api/sample")
        self.assertEqual(self.wait_scan()["error"], "")
