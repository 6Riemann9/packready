"""Smoke-test an installed launcher from a clean folder without opening a browser."""

import argparse
import http.client
import json
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit


def check(command: list[str]):
    with tempfile.TemporaryDirectory() as folder:
        project = Path(folder) / "Test with spaces"
        project.mkdir()
        (project / "day.md").write_text("![Photo](picture.png)", encoding="utf-8")
        with subprocess.Popen(
            [*command, str(project), "--no-browser"],
            cwd=folder,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as app:
            try:
                assert "PackReady" in app.stdout.readline(), "Launcher failed to start."
                address = urlsplit(app.stdout.readline().strip())
                assert address.hostname == "127.0.0.1" and address.fragment
                origin = f"http://{address.netloc}"

                def request(method, path):
                    connection = http.client.HTTPConnection(address.hostname, address.port, timeout=5)
                    try:
                        connection.request(
                            method,
                            path,
                            headers={
                                "Authorization": "Bearer " + address.fragment,
                                "Origin": origin,
                            },
                        )
                        response = connection.getresponse()
                        assert response.status == 200, f"HTTP {response.status} at {path}"
                        return response.read()
                    finally:
                        connection.close()

                html = request("GET", "/")
                assert b"Ready to go" in html and address.fragment.encode() not in html
                deadline = time.monotonic() + 15
                while json.loads(request("POST", "/api/state"))["busy"]:
                    if time.monotonic() > deadline:
                        raise TimeoutError("The fixture scan did not complete.")
                    time.sleep(0.05)
                report = json.loads(request("POST", "/api/report"))
                assert report["project"] == project.name
                assert report["findings"][0]["target"] == "picture.png"
                assert b"picture.png" in request("POST", "/api/html")
                request("POST", "/api/quit")
                assert app.wait(timeout=15) == 0
            finally:
                if app.poll() is None:
                    app.terminate()
                    app.wait(timeout=15)
    print(
        "PASS: launcher, folder with spaces, dashboard shell, real missing dependency, export and quit"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("launcher", type=Path)
    args = parser.parse_args()
    entry = args.launcher.absolute()
    check([str(entry)] if entry.suffix.casefold() == ".cmd" else [str(entry), "ui"])
