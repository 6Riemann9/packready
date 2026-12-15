"""User-initiated, loopback-only dashboard. The browser never supplies a filesystem path."""

from __future__ import annotations

import json
import secrets
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Empty, Queue

from .bundle import create_bundle
from .manifest import verify
from .report import render
from .scanner import SAMPLE_ROOT, Cancelled, sample, scan

IDLE_TIMEOUT = 30 * 60
DIALOGS = {
    "choose": "Choose a project",
    "compare": "Choose a copy to compare",
    "bundle": "Save travel ZIP",
}
ACTIONS = {"rescan", "sample", "hash", *DIALOGS}


def pick_location(action: str) -> Path | None:
    try:
        import tkinter as tk
        from tkinter.filedialog import askdirectory, asksaveasfilename
    except ImportError as exc:
        raise ValueError(
            "Install Tk or start PackReady with a folder path from the command line."
        ) from exc
    try:
        window = tk.Tk()
        window.withdraw()
        try:
            window.attributes("-topmost", True)
            if action == "bundle":
                path = asksaveasfilename(
                    parent=window,
                    title=DIALOGS[action],
                    defaultextension=".zip",
                    filetypes=[("ZIP archive", "*.zip")],
                    initialfile="Travel copy.zip",
                )
            else:
                path = askdirectory(parent=window, title=DIALOGS[action], mustexist=True)
        finally:
            window.destroy()
    except tk.TclError as exc:
        raise ValueError(
            "Folder picker unavailable. Run packready ui with a local folder path."
        ) from exc
    return Path(path) if path else None


class Session:
    def __init__(self):
        self.root: Path | None = None
        self.report: dict | None = None
        self.revision = 0
        self.busy = False
        self.phase = ""
        self.counts = (0, 0)
        self.error = ""
        self.cancel = threading.Event()
        self.exit = threading.Event()
        self.lock = threading.Lock()
        self.choices = Queue()
        self.last_seen = time.monotonic()
        self.worker: threading.Thread | None = None

    def state(self):
        with self.lock:
            return {
                "revision": self.revision,
                "busy": self.busy,
                "phase": self.phase,
                "files": self.counts[0],
                "inspected": self.counts[1],
                "error": self.error,
            }

    def begin(self, action: str, path: Path | None = None):
        with self.lock:
            if self.busy:
                raise ValueError("A scan is already in progress.")
            if action in {"compare", "hash", "rescan", "bundle"} and not self.root:
                raise ValueError("Choose a project first.")
            self.busy = True
            self.error = ""
            self.phase = DIALOGS.get(action, "Listing files")
            self.counts = (0, 0)
            self.cancel.clear()
        if action in DIALOGS:
            self.choices.put(action)
        else:
            self._start(action, path)

    def choose(self, action: str, picker=pick_location):
        """Native dialogs must run on the process main thread, including on macOS."""
        try:
            selection = picker(action)
        except ValueError as exc:
            self._finish(error=str(exc))
            return
        if selection is None or self.cancel.is_set() or self.exit.is_set():
            self._finish()
            return
        self._start(action, selection)

    def _start(self, action, path):
        self.worker = threading.Thread(target=self._work, args=(action, path), daemon=True)
        self.worker.start()

    def _progress(self, phase, files, inspected):
        with self.lock:
            self.phase, self.counts = phase, (files, inspected)

    def _work(self, action, path):
        try:
            root = self.root
            if action == "sample":
                root = SAMPLE_ROOT
            elif action in {"choose", "initial"}:
                root = path
            if root is None:
                raise ValueError("Choose a project first.")
            if action == "bundle":
                report = create_bundle(
                    root,
                    path,
                    previous=self.report,
                    progress=self._progress,
                    cancel=self.cancel,
                )
                self._finish(root=root, report=report)
                return
            if action == "compare" and path is not None and root.samefile(path):
                raise ValueError("Choose a different folder containing the copy.")
            hashed = action in {"hash", "compare"}

            def on_scan(phase, files, inspected):
                self._progress("Hashing original" if hashed else phase, files, inspected)

            options = {"hashes": hashed, "progress": on_scan, "cancel": self.cancel}
            report = sample(**options) if root == SAMPLE_ROOT else scan(root, **options)
            if action == "compare":

                def on_compare(_phase, files, inspected):
                    self._progress("Checking copy", files, inspected)

                comparison = verify(path, report, progress=on_compare, cancel=self.cancel)
                comparison["destination"] = path.name
                report["comparison"] = comparison
            if self.cancel.is_set():
                raise Cancelled
            self._finish(root=root, report=report)
        except Cancelled:
            self._finish()
        except ValueError as exc:
            self._finish(error=str(exc))
        except OSError:
            self._finish(
                error="Could not read that folder. Check permissions or retry with a local copy."
            )
        except Exception:
            self._finish(error="The scan stopped unexpectedly. Try a smaller folder or run the CLI.")

    def _finish(self, *, root=None, report=None, error=""):
        with self.lock:
            if report is not None and ("bundle" in report or not self.cancel.is_set()):
                self.root, self.report = root, report
                self.revision += 1
            self.busy = False
            self.error = error
            self.phase = ""


class Dashboard(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, session: Session):
        self.session = session
        self.key = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", 0), Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.url = "http://" + self.host

    def get_request(self):
        client, address = super().get_request()
        client.settimeout(5)
        return client, address


class Handler(BaseHTTPRequestHandler):
    server: Dashboard

    def log_message(self, *args):
        pass

    def _send(self, code, data=b"", content_type="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionError, TimeoutError):
            pass

    def _json(self, payload, code=200):
        self._send(code, json.dumps(payload, separators=(",", ":")).encode("utf-8"))

    def _trusted_host(self):
        return self.headers.get_all("Host") == [self.server.host]

    def do_GET(self):
        if not self._trusted_host():
            self._send(403)
        elif self.path == "/":
            self._send(200, render(live=True), "text/html; charset=utf-8")
        elif self.path == "/favicon.ico":
            self._send(204)
        else:
            self._send(404)

    def do_POST(self):
        if not self._trusted_host() or self.headers.get_all("Origin") != [self.server.url]:
            self._send(403)
            return
        auth = self.headers.get_all("Authorization", [])
        if len(auth) != 1 or not secrets.compare_digest(
            auth[0].encode(), b"Bearer " + self.server.key.encode()
        ):
            self._send(401)
            return
        if self.headers.get("Transfer-Encoding") or self.headers.get_all("Content-Length", ["0"]) != [
            "0"
        ]:
            self._send(400)
            return
        session = self.server.session
        session.last_seen = time.monotonic()
        if self.path == "/api/state":
            self._json(session.state())
        elif self.path == "/api/report":
            self._json(session.report)
        elif self.path == "/api/html" and session.report:
            self._send(200, render(session.report), "text/html; charset=utf-8")
        elif self.path == "/api/cancel":
            session.cancel.set()
            self._json(session.state())
        elif self.path == "/api/quit":
            self._json({"stopped": True})
            session.exit.set()
        elif self.path.startswith("/api/") and self.path[5:] in ACTIONS:
            try:
                session.begin(self.path[5:])
            except ValueError as exc:
                self._json({"error": str(exc)}, 409)
            else:
                self._json(session.state())
        else:
            self._send(404)


def serve(folder: Path | None = None, *, use_sample=False, launch=True):
    session = Session()
    with Dashboard(session) as server:
        url = f"{server.url}/#{server.key}"
        print(f"PackReady is running on this computer.\n{url}\nPress Ctrl+C to stop.", flush=True)
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True
        )
        thread.start()
        try:
            if use_sample:
                session.begin("sample")
            elif folder is not None:
                session.begin("initial", folder.absolute())
            if launch and not webbrowser.open(url):
                print("Open the URL above in your browser.", file=sys.stderr)
            while not session.exit.is_set():
                if not session.busy and time.monotonic() - session.last_seen > IDLE_TIMEOUT:
                    break
                try:
                    action = session.choices.get(timeout=0.2)
                except Empty:
                    continue
                session.choose(action)
        finally:
            session.cancel.set()
            server.shutdown()
            thread.join(timeout=2)
            if session.worker:
                session.worker.join(timeout=2)
