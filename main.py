import argparse
import json
import os
import sqlite3
from dataclasses import asdict
from pathlib import Path
from time import time

from adapters.target_site import create_adapter
from browser_manager import BrowserManager, exclusive_lock
from config import load_settings
from district_links import district_movie_link
from exceptions import ConfigError, ProfileBusy, SiteError
from health import evaluate, exit_code
from models import NotificationEvent
from monitor import Monitor
from notifier import Alarm, dispatch, publish
from service import metrics, run
from state_store import StateStore


def main() -> int:
    parser = argparse.ArgumentParser(description="Movie ticket monitor")
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    actions = parser.add_mutually_exclusive_group()
    for action in (
        "check-config",
        "test-alert",
        "dry-run",
        "once",
        "check-and-notify",
        "status",
        "health",
        "metrics",
    ):
        actions.add_argument(f"--{action}", action="store_true")
    parser.add_argument(
        "--district-link", help="Public District movie page for a one-time test alert"
    )
    args = parser.parse_args()
    link = None
    if args.district_link:
        if not args.test_alert:
            parser.error("--district-link requires --test-alert")
        try:
            link = district_movie_link(args.district_link)
        except ValueError:
            parser.error("--district-link must be a public HTTPS District movie page")
    try:
        settings = load_settings(args.env_file)
        adapters = {
            target.provider: create_adapter(target) for target in settings.targets
        }
        if args.check_config:
            print("Configuration valid")
            return 0
        if os.name != "nt" and os.geteuid() == 0:
            raise ConfigError("run the monitor as an unprivileged user")
        os.umask(0o077)
        if args.test_alert:
            event = NotificationEvent(
                0,
                "District link test" if link else "Movie monitor test alert",
                (
                    "Tap to open the District movie page. This is a test; no seats are held."
                    if link
                    else "This is a test. No tickets were checked."
                ),
                0,
                link,
            )
            alarm = Alarm()
            alarm.start(settings, event.title, event.message)
            try:
                result = publish(settings, event, time())
                print(
                    json.dumps(
                        {
                            "http_status": result.status,
                            "accepted": result.result == "delivered",
                        }
                    )
                )
                return 0 if result.result == "delivered" else 1
            finally:
                if alarm.thread:
                    alarm.thread.join(5)
                alarm.acknowledge()
        if (
            args.status or args.health or args.metrics
        ) and not settings.database.is_file():
            print(json.dumps({"state": "uninitialized"}))
            return 2
        if args.check_and_notify and settings.checkout:
            raise ConfigError("--check-and-notify requires read-only settings")
        store = StateStore.open(settings.database)
        if args.status:
            print(json.dumps(store.snapshot(), indent=2))
        elif args.metrics:
            print(json.dumps(metrics(store), indent=2))
        elif args.health:
            status = evaluate(store.snapshot(), settings, time())
            print(json.dumps({"health": status}))
            return exit_code(status)
        elif args.once or args.dry_run or args.check_and_notify:
            with (
                exclusive_lock(settings.database.with_suffix(".service.lock")),
                BrowserManager(settings) as browser,
            ):
                monitor = Monitor(settings, store, browser, adapters)
                results = {
                    target.provider: asdict(
                        monitor.poll(
                            target,
                            diagnostic=not args.check_and_notify,
                            seats=args.dry_run,
                        )
                    )
                    for target in settings.targets
                }
                if args.check_and_notify:
                    store.maintain(time(), settings.retention, report_hours=0)
                    attempted = 0
                    while attempted < 10 and dispatch(store, settings, time()):
                        attempted += 1
                    outcomes = {
                        name: result["outcome"] for name, result in results.items()
                    }
                    print(
                        json.dumps(
                            {
                                "checks": outcomes,
                                "notification_attempts": attempted,
                                "notifications": store.snapshot()["notifications"],
                            }
                        )
                    )
                    return int(
                        any(
                            value not in {"ok", "deferred"}
                            for value in outcomes.values()
                        )
                    )
            print(json.dumps(results, indent=2))
            return (
                0
                if all(result["outcome"] == "ok" for result in results.values())
                else 1
            )
        else:
            run(settings, args.env_file, store)
        return 0
    except (ConfigError, ProfileBusy, SiteError) as exc:
        print(str(exc))
    except (OSError, sqlite3.Error):
        print(
            "runtime file, browser display, or state database unavailable; check ownership and logs"
        )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
