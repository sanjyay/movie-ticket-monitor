"""Run a read-only demo against an in-process loopback fixture server."""

import os
import subprocess
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]


def demo() -> int:
    # Only inherit variables needed for the OS and browser installation.
    env = {
        key: value
        for key, value in os.environ.items()
        if key
        in {
            "PATH",
            "HOME",
            "LANG",
            "TMPDIR",
            "TEMP",
            "TMP",
            "SYSTEMROOT",
            "WINDIR",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "PROGRAMFILES",
            "PROGRAMFILES(X86)",
            "PROGRAMDATA",
            "PLAYWRIGHT_BROWSERS_PATH",
        }
    }
    handler = partial(SimpleHTTPRequestHandler, directory=ROOT / "tests" / "fixtures")
    with (
        TemporaryDirectory(prefix="movie-demo-") as temp,
        ThreadingHTTPServer(("127.0.0.1", 0), handler) as server,
    ):
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            env.update(
                TARGET_URL=f"http://127.0.0.1:{server.server_port}/showtimes.html",
                HEADLESS="true",
                BROWSER_PROFILE_PATH=str(Path(temp) / "profile"),
                STATE_DB_PATH=str(Path(temp) / "data" / "state.db"),
                LOG_DIRECTORY=str(Path(temp) / "logs"),
                CONTROL_SOCKET_PATH=str(Path(temp) / "control.sock"),
            )
            return subprocess.run(
                [sys.executable, "main.py", "--env-file", ".env.example", "--dry-run"],
                cwd=ROOT,
                env=env,
                check=False,
            ).returncode
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    raise SystemExit(demo())
