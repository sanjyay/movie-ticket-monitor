import errno
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import TracebackType
from typing import Self

from playwright.sync_api import (
    BrowserContext,
    Error,
    Page,
    Playwright,
    Route,
    WebSocketRoute,
    sync_playwright,
)

from config import Settings, origin
from exceptions import FailureKind, ProfileBusy, SiteError
from state_store import private_dir

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl


@contextmanager
def exclusive_lock(path: Path) -> Iterator[None]:
    if path.is_symlink():
        raise PermissionError("lock file cannot be a symlink")
    descriptor = os.open(
        path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600
    )
    try:
        try:
            if sys.platform == "win32":
                msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                raise
            raise ProfileBusy(
                "another process owns the browser or service lock"
            ) from None
        yield
    finally:
        os.close(descriptor)


class BrowserManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.playwright: Playwright | None = None
        self.context: BrowserContext | None = None
        self.tabs: dict[str, Page] = {}
        self.lock = exclusive_lock(settings.profile / ".monitor.lock")

    def __enter__(self) -> Self:
        private_dir(self.settings.profile)
        self.lock.__enter__()
        return self

    def start(self) -> None:
        if self.context is not None:
            return
        settings = self.settings
        try:
            self.playwright = sync_playwright().start()
            width, height = settings.viewport
            browser_env: dict[str, str | float | bool] = {
                key: os.environ[key]
                for key in (
                    "HOME",
                    "PATH",
                    "LANG",
                    "XAUTHORITY",
                    "PLAYWRIGHT_BROWSERS_PATH",
                    "TMPDIR",
                    "SYSTEMROOT",
                    "WINDIR",
                    "USERPROFILE",
                    "LOCALAPPDATA",
                    "APPDATA",
                    "TEMP",
                    "TMP",
                    "PROGRAMFILES",
                    "PROGRAMFILES(X86)",
                    "PROGRAMDATA",
                )
                if key in os.environ
            }
            if os.name != "nt":
                browser_env["DISPLAY"] = settings.display
            self.context = self.playwright.chromium.launch_persistent_context(
                str(settings.profile),
                headless=settings.headless,
                chromium_sandbox=True,
                viewport={"width": width, "height": height},
                locale=settings.locale,
                timezone_id=settings.preferences.timezone.key,
                timeout=settings.timeout * 1000,
                env=browser_env,
                service_workers="block",
            )
            self.context.set_default_timeout(settings.timeout * 1000)
            self.context.set_default_navigation_timeout(settings.timeout * 1000)
            if all(
                origin(target.url)[1] in {"127.0.0.1", "::1"}
                for target in settings.targets
            ):
                origins = {origin(target.url) for target in settings.targets}

                def allowed(url: str) -> bool:
                    try:
                        return origin(url) in origins
                    except ValueError:
                        return False

                # Route callbacks only see the first URL in a redirect chain.
                def route_request(route: Route) -> None:
                    if not allowed(route.request.url):
                        route.abort()
                        return
                    try:
                        response = route.fetch(
                            max_redirects=0, timeout=settings.timeout * 1000
                        )
                    except Error:
                        route.abort()
                        return
                    try:
                        if 300 <= response.status < 400:
                            route.abort()
                        else:
                            route.fulfill(response=response)
                    finally:
                        response.dispose()

                def reject_websocket(websocket: WebSocketRoute) -> None:
                    websocket.close()

                self.context.route("**/*", route_request)
                self.context.route_web_socket("**/*", reject_websocket)
        except Error:
            self.reset()
            raise SiteError(FailureKind.BROWSER) from None

    def page(self, provider: str) -> Page:
        self.start()
        assert self.context is not None
        page = self.tabs.get(provider)
        if page is None or page.is_closed():
            try:
                page = (
                    next(
                        (
                            tab
                            for tab in self.context.pages
                            if tab.url == "about:blank"
                            and tab not in self.tabs.values()
                        ),
                        None,
                    )
                    or self.context.new_page()
                )
                self.tabs[provider] = page
            except Error:
                self.reset()
                raise SiteError(FailureKind.BROWSER) from None
        return page

    def reset(self) -> None:
        try:
            if self.context:
                self.context.close()
        except Error:
            pass  # Chromium may already have disconnected.
        finally:
            try:
                if self.playwright:
                    self.playwright.stop()
            finally:
                self.context = None
                self.playwright = None
                self.tabs.clear()

    def __exit__(
        self,
        typ: type[BaseException] | None,
        value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        try:
            self.reset()
        finally:
            self.lock.__exit__(typ, value, traceback)
