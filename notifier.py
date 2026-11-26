import logging
import shutil
import subprocess
from dataclasses import dataclass
from threading import Event, Lock, Thread
from time import monotonic

import requests

from config import Settings
from district_links import district_movie_link
from models import NotificationEvent
from retry import retry_deadline
from state_store import StateStore

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Delivery:
    status: int | None
    retry_at: float
    result: str


def publish(settings: Settings, event: NotificationEvent, now: float) -> Delivery:
    headers = {
        "Title": event.title,
        "Priority": "urgent",
        "Tags": "ticket",
        "Content-Type": "text/plain; charset=utf-8",
    }
    if settings.token:
        headers["Authorization"] = f"Bearer {settings.token}"
    if settings.remote_url:
        headers["Click"] = settings.remote_url
    if event.click_url:
        try:
            headers["Click"] = district_movie_link(event.click_url)
        except ValueError:
            LOG.warning("Ignoring an invalid notification movie link.")
    try:
        with requests.Session() as session:
            session.trust_env = False  # Do not pick up proxies or netrc credentials.
            with session.post(
                settings.topic,
                data=event.message.encode(),
                headers=headers,
                allow_redirects=False,
                timeout=(settings.notification_timeout, settings.notification_timeout),
                stream=True,
            ) as response:
                status = response.status_code
                if 200 <= status < 300:
                    return Delivery(status, now, "delivered")
                if status in {408, 425, 429} or 500 <= status < 600:
                    return Delivery(
                        status,
                        retry_deadline(response.headers.get("Retry-After"), now),
                        "pending",
                    )
                return Delivery(status, now, "failed")
    except requests.RequestException:
        return Delivery(None, now, "pending")


class Alarm:
    def __init__(self) -> None:
        self.lock = Lock()
        self.cancel = Event()
        self.thread: Thread | None = None

    def start(self, settings: Settings, title: str, message: str) -> None:
        if not settings.local_alarm:
            return
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            self.cancel.clear()
            self.thread = Thread(
                target=self.play, args=(settings, title, message), daemon=True
            )
            self.thread.start()

    def play(self, settings: Settings, title: str, message: str) -> None:
        def run(command: list[str], timeout: float) -> None:
            with subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            ) as process:
                deadline = monotonic() + timeout
                while process.poll() is None:
                    if self.cancel.wait(0.1) or monotonic() >= deadline:
                        process.kill()
                        break

        try:
            notify = shutil.which("notify-send")
            if notify and not self.cancel.is_set():
                run([notify, "--", title, message], 2)
            if settings.alarm_sound and not self.cancel.is_set():
                suffix = settings.alarm_sound.suffix.lower()
                players = [
                    ("pw-play", [], {".wav", ".flac", ".ogg"}),
                    ("paplay", [], {".wav", ".flac", ".ogg"}),
                    ("aplay", [], {".wav"}),
                    ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "error"], None),
                ]
                for name, args, formats in players:
                    executable = shutil.which(name)
                    if executable and (formats is None or suffix in formats):
                        run([executable, *args, str(settings.alarm_sound)], 30)
                        break
        except OSError:
            LOG.warning("local alarm utility failed")

    def acknowledge(self) -> None:
        with self.lock:
            self.cancel.set()
            if self.thread:
                self.thread.join(2)


def dispatch(
    store: StateStore, settings: Settings, now: float, alarm: Alarm | None = None
) -> bool:
    if now < store.notification_deadline():
        return False
    event = store.next_event(now)
    if event is None:
        return False
    if alarm and event.attempts == 0:
        alarm.start(settings, event.title, event.message)
    delivered = publish(settings, event, now)
    due = max(delivered.retry_at, now + min(300, 5 * 2**event.attempts))
    result = delivered.result
    if result == "pending" and event.attempts + 1 >= settings.notification_retries:
        result = "exhausted"
    store.delivery(
        event.id,
        due,
        result,
        delivered.status,
        topic_due=due if delivered.status == 429 else delivered.retry_at,
    )
    LOG.info(
        "notification id=%s outcome=%s HTTP=%s", event.id, result, delivered.status
    )
    return True
