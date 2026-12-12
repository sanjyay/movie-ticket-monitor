from pathlib import Path

import pytest

from config import load_settings


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    values = {
        "TARGET_URL": "http://127.0.0.1:12345/showtimes.html",
        "TARGET_ADAPTER": "reference",
        "HEADLESS": "true",
        "NTFY_TOPIC_URL": "https://example.invalid/test",
        "BROWSER_PROFILE_PATH": str(tmp_path / "profile"),
        "STATE_DB_PATH": str(tmp_path / "state.db"),
        "CONTROL_SOCKET_PATH": str(tmp_path / "control.sock"),
        "LOG_DIRECTORY": str(tmp_path / "logs"),
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    return load_settings(tmp_path / ".env")


from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit


@pytest.fixture
def site():
    fixtures = Path(__file__).parent / "fixtures"
    replacements = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            if path in replacements:
                status, headers, body = replacements[path]
            else:
                file = fixtures / path.removeprefix("/")
                status, headers, body = (
                    (200, {}, file.read_bytes())
                    if file.parent == fixtures and file.is_file()
                    else (404, {}, b"")
                )
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            return

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", replacements
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def browser_settings(settings, site, monkeypatch):
    import os
    from dataclasses import replace

    from config import Target

    default = Path(__file__).resolve().parents[1] / ".venv" / "browsers"
    if "PLAYWRIGHT_BROWSERS_PATH" not in os.environ and default.is_dir():
        monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(default))
    return replace(
        settings, targets=(Target("reference", site[0] + "/showtimes.html"),), timeout=5
    )


class Response:
    def __init__(self, status, headers=None):
        self.status_code = status
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False
