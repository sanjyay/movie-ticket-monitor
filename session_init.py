import argparse
import os
import signal
from dataclasses import replace
from pathlib import Path
from threading import Event

from playwright.sync_api import Error

from adapters.target_site import create_adapter
from browser_manager import BrowserManager
from config import load_settings
from exceptions import ConfigError, ProfileBusy, SiteError


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Open the owned browser for manual session setup"
    )
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    args = parser.parse_args()
    stopped = Event()

    def stop(signum: int, frame: object) -> None:
        stopped.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, stop)
    try:
        if os.name != "nt" and os.geteuid() == 0:
            raise ConfigError("run session initialization as an unprivileged user")
        os.umask(0o077)
        settings = replace(load_settings(args.env_file), headless=False)
        with BrowserManager(settings) as browser:
            for target in settings.targets:
                create_adapter(target)
                browser.page(target.provider).goto(
                    target.url, wait_until="domcontentloaded"
                )
            print(
                "Complete session setup in the browser. Close the browser or press Ctrl+C to save and exit."
            )
            while not stopped.is_set() and any(
                not page.is_closed() for page in browser.tabs.values()
            ):
                # Pump synchronous Playwright events on its owner thread.
                page = next(
                    page for page in browser.tabs.values() if not page.is_closed()
                )
                try:
                    page.wait_for_event("close", timeout=250)
                except Error:
                    pass
        return 0
    except (ConfigError, ProfileBusy, SiteError) as exc:
        print(exc)
    except (Error, OSError):
        print("session browser or display unavailable")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
