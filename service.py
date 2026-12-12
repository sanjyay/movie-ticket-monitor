import logging
import signal
import sqlite3
import sys
from contextlib import nullcontext
from dataclasses import fields
from pathlib import Path
from threading import Event, Thread
from time import monotonic, time
from typing import cast

from adapters.target_site import create_adapter
from browser_manager import BrowserManager, exclusive_lock
from config import Settings, load_settings
from control import Server
from exceptions import ConfigError
from health import evaluate
from logging_config import configure
from models import MonitorState
from monitor import Monitor
from notifier import Alarm, dispatch
from state_store import StateStore

LOG = logging.getLogger(__name__)


def run(settings: Settings, env_file: Path, store: StateStore) -> None:
    adapters = {target.provider: create_adapter(target) for target in settings.targets}
    stop = Event()
    wake = Event()
    alarm = Alarm()

    def on_signal(signum: int, frame: object) -> None:
        stop.set()
        wake.set()

    previous_signals = {
        sig: signal.signal(sig, on_signal) for sig in (signal.SIGINT, signal.SIGTERM)
    }

    # Browser identity and safety-critical configuration remain fixed until restart.
    reloadable = {
        "preferences",
        "poll_min",
        "poll_max",
        "backoff_initial",
        "backoff_max",
        "error_threshold",
        "cooldown",
        "recovery_alerts",
        "health_report_hours",
        "retention",
    }
    needs_reload = Event()
    review = Event()
    abort = Event()

    def command(action: str, provider: str | None) -> dict[str, object]:
        if provider and provider not in adapters:
            return {"ok": False, "error": "provider is not configured"}
        try:
            if action == "status":
                return {"ok": True, **store.snapshot()}
            if action in {"pause", "resume"}:
                if action == "resume" and store.checkout_state():
                    return {
                        "ok": False,
                        "error": "review unresolved checkout before resuming",
                    }
                store.pause(action == "pause", provider)
            elif action == "acknowledge":
                alarm.acknowledge()
            elif action == "stop":
                stop.set()
            elif action == "reload-config":
                needs_reload.set()
            elif action in {"review-checkout", "abort-checkout"}:
                checkout = store.checkout_state()
                if not checkout:
                    return {"ok": False, "error": "no unresolved checkout"}
                if checkout["state"] == "selecting":
                    return {
                        "ok": False,
                        "error": "wait for checkout selection to settle before reviewing",
                    }
                (abort if action == "abort-checkout" else review).set()
            wake.set()
            return {
                "ok": True,
                "queued": action
                in {"reload-config", "review-checkout", "abort-checkout"},
            }
        except sqlite3.Error:
            return {"ok": False, "error": "state unavailable"}

    def heartbeat() -> None:
        while not stop.wait(settings.heartbeat):
            try:
                store.heartbeat(time())
            except sqlite3.Error:
                LOG.error("heartbeat write failed")
                stop.set()
                wake.set()

    def deliver() -> None:
        while not stop.is_set():
            try:
                if not dispatch(store, settings, time(), alarm):
                    stop.wait(0.5)
            except sqlite3.Error:
                LOG.error("notification state unavailable")
                stop.wait(2)

    try:
        with (
            exclusive_lock(settings.database.with_suffix(".service.lock")),
            BrowserManager(settings) as browser,
        ):
            control = (
                Server(settings.socket, command)
                if sys.platform.startswith("linux")
                else nullcontext()
            )
            with control:
                configure(settings)
                store.startup(time())
                store.recover_checkout(time())
                monitor = Monitor(
                    settings, store, browser, adapters, stopping=stop.is_set
                )
                workers = [
                    Thread(target=worker, daemon=True)
                    for worker in (heartbeat, deliver)
                ]
                for worker in workers:
                    worker.start()
                next_maintenance = 0.0
                try:
                    while not stop.is_set():
                        wake.clear()
                        if needs_reload.is_set():
                            needs_reload.clear()
                            try:
                                candidate = load_settings(env_file)
                                if any(
                                    getattr(settings, field.name)
                                    != getattr(candidate, field.name)
                                    for field in fields(Settings)
                                    if field.name not in reloadable
                                ):
                                    raise ConfigError(
                                        "apply non-reloadable settings by restarting"
                                    )
                                monitor.settings = candidate
                                LOG.info("configuration reload accepted")
                            except (ConfigError, OSError):
                                LOG.warning("configuration reload rejected")
                        if review.is_set() or abort.is_set():
                            store.resolve_checkout(time(), abort=abort.is_set())
                            review.clear()
                            abort.clear()
                        store.check_expiry(time())
                        for target in settings.targets:
                            if stop.is_set():
                                break
                            monitor.poll(target)
                        snapshot = store.snapshot()
                        status = evaluate(snapshot, monitor.settings, time())
                        state = {
                            "at_checkout": MonitorState.AWAITING_USER,
                            "awaiting_intervention": MonitorState.PAUSED,
                            "paused": MonitorState.PAUSED,
                            "rate_limited": MonitorState.RATE_LIMITED,
                            "monitoring": MonitorState.MONITORING,
                        }.get(status, MonitorState.RECOVERING)
                        store.transition(state, time())
                        if monotonic() >= next_maintenance:
                            store.maintain(
                                time(),
                                monitor.settings.retention,
                                monitor.settings.health_report_hours,
                            )
                            next_maintenance = monotonic() + 60
                        wait = min(
                            (
                                store.provider(name).due - time()
                                for name in adapters
                                if not store.provider(name).blocked
                            ),
                            default=1,
                        )
                        if store.paused() or store.checkout_state():
                            wait = 1
                        wake.wait(max(0.1, min(1, wait)))
                finally:
                    stop.set()
                    store.transition(MonitorState.SHUTTING_DOWN, time())
                    for worker in workers:
                        worker.join(2)
                    alarm.acknowledge()
                    if store.checkout_state():
                        LOG.warning("closing browser with an unresolved checkout")
            # Record clean shutdown only after socket and owned browser are closed.
            browser.reset()
            store.transition(MonitorState.STOPPED, time())
    finally:
        for sig, handler in previous_signals.items():
            signal.signal(sig, handler)


def metrics(store: StateStore) -> dict[str, object]:
    snapshot = store.snapshot()
    outcomes = cast(dict[str, int], snapshot["notifications"])
    delivered = outcomes.get("delivered", 0)
    terminal = delivered + outcomes.get("failed", 0) + outcomes.get("exhausted", 0)
    return {
        "state": snapshot["state"],
        "providers": snapshot["providers"],
        "uptime_seconds": max(0, time() - cast(float, snapshot["started"]))
        if snapshot["started"] and snapshot["state"] != MonitorState.STOPPED
        else 0,
        "notifications": outcomes,
        "delivery_success_ratio": delivered / terminal if terminal else None,
        "browser_restarts": snapshot["browser_restarts"],
    }
