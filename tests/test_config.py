import pytest

from config import load_settings
from exceptions import ConfigError


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("TARGET_URL", "http://username:never-print-me@remote.invalid/"),
        ("TARGET_URL", ""),
        ("BOOKMYSHOW_URL", "https://example.invalid/"),
        ("TIMEZONE", "Bad/Zone"),
        ("SHOW_DATE_FILTERS", "2026-02-30"),
        ("POLL_INTERVAL_MAX", "1"),
        ("HORIZONTAL_WEIGHT", ".2"),
        ("HEADLESS", "sometimes"),
        ("ENABLE_CHECKOUT_ASSISTANCE", "true"),
        ("MAX_TICKET_PRICE", "NaN"),
        ("MAX_TICKET_PRICE", "-2"),
        ("NTFY_TOPIC_URL", "http://example.invalid/test"),
    ],
)
def test_invalid_config(settings, tmp_path, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(ConfigError) as error:
        load_settings(tmp_path / ".env")
    assert "never-print-me" not in str(error.value)


def test_environment_overrides_file_and_midnight(settings, tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("TIME_WINDOW_START=22:00\nTIME_WINDOW_END=02:30\nSEAT_COUNT=3\n")
    monkeypatch.setenv("SEAT_COUNT", "4")
    loaded = load_settings(env)
    assert loaded.preferences.start.hour == 22
    assert loaded.preferences.end.hour == 2
    assert loaded.preferences.count == 4
