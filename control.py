import argparse
import json
import os
import socket
import socketserver
import struct
import sys
from collections.abc import Callable
from pathlib import Path
from threading import Thread
from types import TracebackType
from typing import Self, cast

from config import load_settings
from exceptions import ConfigError
from state_store import private_dir

COMMANDS = (
    "status",
    "pause",
    "resume",
    "acknowledge",
    "reload-config",
    "review-checkout",
    "abort-checkout",
    "stop",
)


class Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        connection = cast(socket.socket, self.request)
        credentials = connection.getsockopt(
            socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")
        )
        _, uid, _ = struct.unpack("3i", credentials)
        if uid != os.getuid():
            return
        connection.settimeout(2)
        server = cast(Server, self.server)
        try:
            raw = self.rfile.readline(256)
            if not raw.endswith(b"\n"):
                raise ValueError
            command, *arguments = raw.decode("ascii").split()
            if command not in COMMANDS or (
                arguments
                and (command not in {"pause", "resume"} or len(arguments) != 1)
            ):
                raise ValueError
            reply = server.callback(command, arguments[0] if arguments else None)
        except ValueError:
            reply = {"ok": False, "error": "invalid command"}
        except OSError:
            return
        try:
            self.wfile.write(json.dumps(reply).encode() + b"\n")
        except OSError:
            return  # Client disconnected before reading the response.


class Server(socketserver.TCPServer):
    address_family = getattr(socket, "AF_UNIX", socket.AF_INET)

    def __init__(
        self, path: Path, callback: Callable[[str, str | None], dict[str, object]]
    ):
        self.callback = callback
        self.path = path
        private_dir(path.parent)
        if path.is_socket() and not path.is_symlink():
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(1)
                try:
                    client.connect(str(path))
                except ConnectionRefusedError:
                    path.unlink()
                else:
                    raise OSError("control socket already active")
        # AF_UNIX takes a filesystem path instead of a TCP address tuple.
        super().__init__(str(path), Handler)  # type: ignore[arg-type]
        path.chmod(0o600)
        self.thread = Thread(
            target=self.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True
        )

    def __enter__(self) -> Self:
        self.thread.start()
        return self

    def __exit__(
        self,
        typ: type[BaseException] | None,
        value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.shutdown()
        self.server_close()
        self.path.unlink(missing_ok=True)


def request(path: Path, command: str, provider: str | None = None) -> dict[str, object]:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(3)
        client.connect(str(path))
        client.sendall((command + (f" {provider}" if provider else "") + "\n").encode())
        with client.makefile("rb") as stream:
            value = json.loads(stream.readline(65536))
    if not isinstance(value, dict):
        raise TypeError("invalid control response")
    return value


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument(
        "provider", nargs="?", choices=["reference", "bookmyshow", "district"]
    )
    args = parser.parse_args()
    if not sys.platform.startswith("linux"):
        print("Live controls require Linux. Use main.py --status or Ctrl+C.")
        return 2
    try:
        reply = request(
            load_settings(args.env_file).socket, args.command, args.provider
        )
        print(json.dumps(reply, indent=2))
        return 0 if reply.get("ok") else 1
    except ConfigError as exc:
        print(exc)
    except (OSError, ValueError, TypeError):
        print("control socket unavailable or invalid response")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
