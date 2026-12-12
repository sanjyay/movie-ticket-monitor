import os
import socket
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic, sleep

import pytest

from control import Server, request
from deployment.maintenance import backup, restore
from health import evaluate, exit_code
from models import HealthStatus, MonitorState
from retry import retry_deadline
from state_store import StateStore


def test_retry_after():
    now = datetime(2026, 11, 26, tzinfo=UTC).timestamp()
    assert retry_deadline("120", now) == now + 120
    assert retry_deadline("Thu, 26 Nov 2026 00:01:00 GMT", now) == now + 60
    assert retry_deadline("Thu, 26 Nov 2026 00:01:00 GMT", now + 61) == now + 61
    assert retry_deadline("invalid", now) == now


def test_health_distinguishes_paused_rate_limited_and_stale(settings):
    store = StateStore.open(settings.database)
    store.startup(100)
    assert evaluate(store.snapshot(), settings, 101) == HealthStatus.STARTING
    store.failure("reference", 103, 400, "rate_limited", False, 5)
    assert evaluate(store.snapshot(), settings, 104) == HealthStatus.RATE_LIMITED
    store.pause(True)
    assert exit_code(evaluate(store.snapshot(), settings, 104)) == 0
    assert exit_code(evaluate(store.snapshot(), settings, 500)) == 2


@pytest.mark.skipif(sys.platform != "linux", reason="Linux service tooling")
def test_unix_socket_permissions_and_validation(settings):
    with Server(settings.socket, lambda command, provider: {"ok": command == "status"}):
        assert settings.socket.stat().st_mode & 0o777 == 0o600
        assert request(settings.socket, "status") == {"ok": True}
        assert (
            request(settings.socket, "status", "reference")["error"]
            == "invalid command"
        )
        assert request(settings.socket, "nope")["error"] == "invalid command"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.connect(str(settings.socket))
            client.sendall(b"x" * 512)
            assert b"invalid command" in client.recv(1024)
    assert not settings.socket.exists()


@pytest.mark.skipif(sys.platform != "linux", reason="Linux service tooling")
def test_service_process_remains_responsive_while_paused(browser_settings):
    settings = browser_settings
    store = StateStore.open(settings.database)
    store.pause(True)  # Ensures there are no notifications or browser requests.
    env = os.environ | {
        "HEARTBEAT_INTERVAL": "1",
        "TARGET_URL": settings.targets[0].url,
    }
    with subprocess.Popen(
        [sys.executable, "main.py"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        try:
            deadline = monotonic() + 8
            while monotonic() < deadline:
                if settings.socket.exists():
                    snapshot = request(settings.socket, "status")
                    if snapshot["state"] == "paused":
                        break
                if process.poll() is not None:
                    pytest.fail(process.communicate())
                sleep(0.05)
            else:
                pytest.fail("service did not enter paused state")
            initial = snapshot["heartbeat"]
            deadline = monotonic() + 3
            while monotonic() < deadline:
                if request(settings.socket, "status")["heartbeat"] > initial:
                    break
                sleep(0.05)
            else:
                pytest.fail("heartbeat did not advance")
            assert request(settings.socket, "stop")["ok"]
            assert process.wait(timeout=8) == 0
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    assert not settings.socket.exists()
    assert store.snapshot()["state"] == MonitorState.STOPPED


@pytest.mark.skipif(sys.platform != "linux", reason="Linux service tooling")
def test_backup_restore_and_safety_latch(settings, tmp_path: Path):
    import sqlite3

    store = StateStore.open(settings.database)
    store.defer("reference", 100)
    snapshot = tmp_path / "backup.db"
    backup(settings.database, snapshot)
    with pytest.raises(FileExistsError):
        backup(settings.database, snapshot)
    store.defer("reference", 200)
    now = datetime.now(UTC)
    assert store.begin_checkout(
        "reference", "a", now.timestamp(), (now + timedelta(hours=1)).timestamp()
    )
    with pytest.raises(sqlite3.OperationalError, match="unresolved"):
        restore(snapshot, settings.database, settings.profile)
    store.resolve_checkout(now.timestamp())
    restore(snapshot, settings.database, settings.profile)
    assert store.provider("reference").due == 100
    assert store.paused()


def test_cli_dry_run_ranks_seats_and_respects_persisted_delay(browser_settings):
    import json

    settings = browser_settings
    env = os.environ | {"TARGET_URL": settings.targets[0].url}

    def cli(option):
        return subprocess.run(
            [sys.executable, "main.py", option],
            env=env,
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )

    assert cli("--check-config").returncode == 0
    dry_run = cli("--dry-run")
    assert dry_run.returncode == 0, dry_run.stdout + dry_run.stderr
    data = json.loads(dry_run.stdout)["reference"]
    assert data["outcome"] == "ok"
    assert ["H1", "H2"] in data["seats"]
    once = cli("--once")
    assert once.returncode == 1
    assert json.loads(once.stdout)["reference"]["outcome"] == "deferred"
    store = StateStore.open(settings.database)
    assert store.snapshot()["notifications"] == {}
    assert store.checkout_state() is None


def test_runtime_lock_is_exclusive_across_processes(tmp_path):
    from browser_manager import exclusive_lock

    path = tmp_path / "runtime.lock"
    probe = """
import sys
from pathlib import Path
from browser_manager import exclusive_lock
from exceptions import ProfileBusy

try:
    with exclusive_lock(Path(sys.argv[1])):
        pass
except ProfileBusy:
    raise SystemExit(10)
"""
    command = [sys.executable, "-c", probe, str(path)]
    with exclusive_lock(path):
        assert subprocess.run(command, timeout=10, check=False).returncode == 10
    assert subprocess.run(command, timeout=10, check=False).returncode == 0


def test_check_and_notify_deduplicates_across_runs(
    browser_settings, monkeypatch, capsys
):
    import json

    import requests
    from conftest import Response

    from main import main

    settings = browser_settings
    monkeypatch.setenv("TARGET_URL", settings.targets[0].url)
    monkeypatch.setattr(sys, "argv", ["main.py", "--check-and-notify"])
    sent = []

    def post(self, url, **kwargs):
        sent.append(kwargs["data"])
        return Response(200)

    monkeypatch.setattr(requests.Session, "post", post)
    original_umask = os.umask(0o077)
    try:
        assert main() == 0
        assert json.loads(capsys.readouterr().out)["notifications"] == {"delivered": 1}
        store = StateStore.open(settings.database)
        with store.connect() as db:
            db.execute("UPDATE providers SET due=0")
        assert main() == 0
        assert json.loads(capsys.readouterr().out)["notification_attempts"] == 0
    finally:
        os.umask(original_umask)
    assert len(sent) == 1
    assert b"Example Feature" in sent[0]
