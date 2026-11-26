import sqlite3

import pytest

from models import MonitorState
from state_store import Observation, StateStore


def test_migration_transaction_and_restart(settings):
    store = StateStore.open(settings.database)
    with pytest.raises(RuntimeError), store.connect() as db:
        db.execute("UPDATE service SET paused=1")
        raise RuntimeError
    assert not store.paused()
    store.startup(100)
    store.pause(True, "reference")
    store.defer("reference", 150)
    assert store.begin_checkout("reference", "one", 100, 500)
    with store.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    store = StateStore.open(settings.database)
    store.startup(110)
    store.recover_checkout(110)
    assert store.snapshot()["previous_unclean"]
    assert store.provider("reference").blocked == "manual_pause"
    assert store.provider("reference").due == 150
    assert store.checkout_state()["state"] == "review"
    assert not store.begin_checkout("other", "two", 110, 500)
    store.resolve_checkout(120)
    assert store.paused()
    assert not store.begin_checkout("reference", "one", 122, 500)


def test_cooldown_expiration_and_incomplete_listing(settings):
    store = StateStore.open(settings.database)
    sample = Observation("x", 2000, True, "test")

    def observe(now, items, complete=True):
        return store.success(
            "reference", now, now + 1, items, complete, 40, 0.1, True, 5
        )

    assert observe(1000, [sample]) == 1
    assert observe(1001, [], False) == 0
    assert store.next_event(1001)
    assert observe(1002, []) == 0
    assert not store.next_event(1002)
    assert observe(1010, [sample]) == 0
    assert observe(1050, [sample]) == 0
    observe(1060, [])
    assert observe(1080, [sample]) == 1
    assert not store.next_event(2001)
    store.maintain(1000000, 1, 0)
    assert store.snapshot()["notifications"] == {}


def test_corruption_and_busy_writer(settings):
    store = StateStore.open(settings.database)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            store.transition(MonitorState.MONITORING, 1)
    settings.database.write_bytes(b"invalid database")
    with pytest.raises(sqlite3.DatabaseError):
        StateStore.open(settings.database)
