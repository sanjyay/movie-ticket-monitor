import sys
from dataclasses import replace

import pytest
import requests
from conftest import Response

from models import NotificationEvent
from notifier import Alarm, dispatch, publish
from state_store import StateStore


def test_publish_hides_secret_and_never_redirects(settings, monkeypatch, caplog):
    settings = replace(settings, token="fixture-test-secret")
    called = []

    def post(self, url, **kwargs):
        called.append(kwargs)
        return Response(302, {"Location": "https://redirect.invalid/"})

    monkeypatch.setattr(requests.Session, "post", post)
    result = publish(settings, NotificationEvent(1, "Test", "Message", 0), 100)
    assert result.status == 302 and result.result == "failed"
    assert called[0]["headers"]["Authorization"] == "Bearer fixture-test-secret"
    assert called[0]["allow_redirects"] is False
    assert settings.token not in caplog.text


def test_429_defers_topic_and_exhaustion_is_persisted(settings, monkeypatch):
    store = StateStore.open(settings.database)
    with store.connect() as db:
        store.enqueue(db, 10, "Test", "First", 1000)
        store.enqueue(db, 10, "Test", "Second", 1000)
    monkeypatch.setattr(
        requests.Session, "post", lambda *_, **kw: Response(429, {"Retry-After": "60"})
    )
    assert dispatch(store, replace(settings, notification_retries=1), 11)
    assert not dispatch(StateStore.open(settings.database), settings, 70)
    assert store.snapshot()["notifications"] == {"exhausted": 1, "pending": 1}
    assert store.snapshot()["notification_degraded"]


def test_missing_audio_utilities_do_not_fail(settings, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _: None)
    alarm = Alarm()
    alarm.start(
        replace(settings, local_alarm=True, alarm_sound=settings.profile / "fake.wav"),
        "Test",
        "Test",
    )
    alarm.acknowledge()
    assert not alarm.thread.is_alive()


@pytest.mark.skipif(sys.platform != "linux", reason="Linux audio utility and /proc")
def test_cancellation_reaps_owned_audio_process(settings, monkeypatch, tmp_path):
    from time import monotonic, sleep

    player = tmp_path / "pw-play"
    from pathlib import Path

    player.write_text('#!/bin/sh\nprintf "%s" "$$" > "$1"\nexec sleep 60\n')
    player.chmod(0o700)
    sound = tmp_path / "player.pid.wav"
    monkeypatch.setattr(
        "shutil.which", lambda name: str(player) if name == "pw-play" else None
    )
    alarm = Alarm()
    alarm.start(replace(settings, local_alarm=True, alarm_sound=sound), "Test", "Test")
    try:
        deadline = monotonic() + 3
        while monotonic() < deadline and (not sound.exists() or not sound.read_text()):
            sleep(0.05)
        pid = int(sound.read_text())
    finally:
        alarm.acknowledge()
    assert not alarm.thread.is_alive()
    assert not (Path(f"/proc/{pid}")).exists()


@pytest.mark.parametrize(
    "status, body, outcome, retry_at",
    [
        (200, {"ok": True}, "delivered", 100),
        (200, {"ok": False}, "failed", 100),
        (429, {"parameters": {"retry_after": 45}}, "pending", 145),
        (403, {}, "failed", 100),
    ],
)
def test_telegram_delivery(settings, monkeypatch, status, body, outcome, retry_at):
    secret = "123456789:fake-token"
    monkeypatch.setenv("NOTIFICATION_CHANNEL", "telegram")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", secret)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "987654321")
    from config import load_settings

    settings = load_settings(settings.database.parent / ".env")

    class TelegramResponse(Response):
        def json(self):
            return body

    def post(self, url, **kwargs):
        assert url == f"https://api.telegram.org/bot{secret}/sendMessage"
        assert kwargs["allow_redirects"] is False
        assert kwargs["json"]["chat_id"] == 987654321
        assert kwargs["json"]["text"] == "Test\n\nMessage"
        return TelegramResponse(status)

    monkeypatch.setattr(requests.Session, "post", post)
    result = publish(settings, NotificationEvent(1, "Test", "Message", 0), 100)
    assert (result.status, result.result, result.retry_at) == (
        status,
        outcome,
        retry_at,
    )
