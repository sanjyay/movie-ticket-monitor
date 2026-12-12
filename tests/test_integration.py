from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
import requests
from conftest import Response

from adapters.reference_adapter import ReferenceAdapter
from browser_manager import BrowserManager
from exceptions import FailureKind, ProfileBusy, SiteError
from monitor import Monitor
from notifier import dispatch
from state_store import StateStore


@pytest.mark.parametrize(
    ("endpoint", "expected"),
    [
        ("empty.html", "empty"),
        ("sold_out.html", "sold_out"),
        ("login_prompt.html", FailureKind.AUTH),
        ("captcha.html", FailureKind.VERIFICATION),
        ("changed_markup.html", FailureKind.MARKUP),
    ],
)
def test_browser_classifies(browser_settings, site, endpoint, expected):
    url = site[0] + "/" + endpoint
    with BrowserManager(browser_settings) as browser:
        page = browser.page("reference")
        adapter = ReferenceAdapter(url)
        if isinstance(expected, FailureKind):
            with pytest.raises(SiteError) as error:
                adapter.listing(page, url)
            assert error.value.kind == expected
        else:
            listing = adapter.listing(page, url)
            assert listing.complete
            assert (
                not listing.shows
                if expected == "empty"
                else listing.shows[0].availability == expected
            )


def test_reference_poll_restart_dedupe_and_retry(browser_settings, monkeypatch):
    settings = replace(browser_settings, poll_min=1, poll_max=1)
    store = StateStore.open(settings.database)
    target = settings.targets[0]
    adapter = ReferenceAdapter(target.url)
    now = datetime(2026, 11, 26, tzinfo=UTC)
    sent = []

    def post(self, url, **kwargs):
        sent.append((url, kwargs))
        return Response(503 if len(sent) == 1 else 200)

    monkeypatch.setattr(requests.Session, "post", post)
    with BrowserManager(settings) as browser:
        monitor = Monitor(
            settings, store, browser, {"reference": adapter}, clock=lambda: now
        )
        assert monitor.poll(target).outcome == "ok"
        assert dispatch(store, settings, now.timestamp())
        assert not dispatch(store, settings, now.timestamp())
        with pytest.raises(ProfileBusy), BrowserManager(settings):
            pytest.fail("second browser acquired profile")
        browser.page("reference").evaluate(
            "localStorage.setItem('fixtureSession','saved')"
        )
    now += timedelta(seconds=6)
    store = StateStore.open(settings.database)
    with BrowserManager(settings) as browser:
        monitor = Monitor(
            settings, store, browser, {"reference": adapter}, clock=lambda: now
        )
        assert monitor.poll(target).outcome == "ok"
        assert (
            browser.page("reference").evaluate("localStorage.getItem('fixtureSession')")
            == "saved"
        )
        assert dispatch(store, settings, now.timestamp())
        assert not dispatch(store, settings, now.timestamp())
    assert len(sent) == 2
    assert b"Example Feature" in sent[1][1]["data"]
    assert store.snapshot()["notifications"] == {"delivered": 1}


def test_provider_guards_and_dry_run(browser_settings, site):
    settings = browser_settings
    target = settings.targets[0]
    store = StateStore.open(settings.database)
    now = datetime(2026, 11, 26, tzinfo=UTC)
    url, replacement = site
    replacement["/limit"] = (429, {"Retry-After": "120"}, b"limited")
    replacement["/blocked"] = (403, {}, b"restricted")
    replacement["/server"] = (503, {}, b"failed")
    other = replace(target, provider="other")
    adapters = {name: ReferenceAdapter(url) for name in ("reference", "other")}
    settings = replace(settings, targets=(target, other), poll_min=1, poll_max=1)
    with BrowserManager(settings) as browser:
        monitor = Monitor(settings, store, browser, adapters, clock=lambda: now)
        assert (
            monitor.poll(replace(target, url=url + "/limit")).outcome == "rate_limited"
        )
        assert (
            StateStore.open(settings.database).provider("reference").due
            == now.timestamp() + 120
        )
        assert monitor.poll(target, diagnostic=True).outcome == "deferred"
        # The synthetic second provider uses the same loopback browser origin.
        result = monitor.poll(other, diagnostic=True, seats=True)
        assert result.outcome == "ok"
        assert ("H1", "H2") in result.seats
        assert not store.checkout_state()
        assert store.snapshot()["notifications"] == {}
        now += timedelta(seconds=121)
        assert (
            monitor.poll(replace(target, url=url + "/blocked")).outcome
            == "access_restricted"
        )
        assert monitor.poll(target).outcome == "paused"
        assert monitor.poll(other, diagnostic=True).outcome == "ok"
        store.pause(False, "reference")
        now += timedelta(seconds=61)
        assert (
            monitor.poll(replace(target, url=url + "/server")).outcome
            == "network_failure"
        )


@pytest.mark.parametrize(
    ("variant", "expected"),
    [
        ("", "ready"),
        ("held", "held"),
        ("stale", "review"),
        ("price", "review"),
        ("count", "review"),
        ("ambiguous", "review"),
    ],
)
def test_real_browser_simulated_checkout(
    browser_settings, site, monkeypatch, variant, expected
):
    import os

    from checkout import assist

    display = os.getenv("DISPLAY")
    if os.name != "nt" and not display:
        pytest.skip("run under xvfb-run for headed checkout tests")
    settings = replace(
        browser_settings,
        headless=False,
        checkout=True,
        display=display or browser_settings.display,
        remote_url="https://private.example.invalid/",
        timeout=2,
    )
    store = StateStore.open(settings.database)
    url = site[0] + "/showtimes.html"
    adapter = ReferenceAdapter(url)
    now = datetime(2026, 11, 26, tzinfo=UTC)
    sent = []

    def post(self, url, **kwargs):
        sent.append(kwargs)
        return Response(200)

    monkeypatch.setattr(requests.Session, "post", post)
    with BrowserManager(settings) as browser:
        page = browser.page("reference")
        show = adapter.listing(page, url).shows[0]
        if variant:
            show = replace(show, navigation=show.navigation + "?" + variant)
        assist(
            settings,
            store,
            "reference",
            adapter,
            page,
            show,
            lambda: now,
            lambda: False,
        )
        assert store.checkout_state()["state"] == expected
        assert dispatch(store, settings, now.timestamp())
        assert len(sent) == 1
        assert (sent[0]["headers"]["Title"] == "Tickets Held - Complete Payment") == (
            expected == "held"
        )
        assert (b"Confirmed expiry:" in sent[0]["data"]) == (expected == "held")
        assert not store.begin_checkout(
            "other", "different", now.timestamp(), show.starts.timestamp()
        )
        if expected == "held":
            store.check_expiry(store.checkout_state()["expires"] + 1)
            assert store.checkout_state()["state"] == "expired_review"
    store.recover_checkout(now.timestamp())
    assert store.checkout_state()["state"] == "review"


def test_fixture_redirect_does_not_leave_origin(browser_settings, site):
    url, replacements = site
    replacements["/redirect"] = (
        302,
        {"Location": url.replace("127.0.0.1", "localhost") + "/showtimes.html"},
        b"",
    )
    with BrowserManager(browser_settings) as browser:
        adapter = ReferenceAdapter(url)
        with pytest.raises(SiteError):
            adapter.listing(browser.page("reference"), url + "/redirect")


def test_reopens_browser_after_disconnect(browser_settings):
    settings = replace(browser_settings, poll_min=1, poll_max=1, backoff_initial=1)
    store = StateStore.open(settings.database)
    target = settings.targets[0]
    now = datetime(2026, 11, 26, tzinfo=UTC)
    with BrowserManager(settings) as browser:
        monitor = Monitor(
            settings,
            store,
            browser,
            {"reference": ReferenceAdapter(target.url)},
            clock=lambda: now,
        )
        assert monitor.poll(target).outcome == "ok"
        browser.context.close()
        now += timedelta(seconds=2)
        assert monitor.poll(target).outcome == "browser_failure"
        now += timedelta(seconds=2)
        assert monitor.poll(target).outcome == "ok"
        assert store.snapshot()["browser_restarts"] == 1
