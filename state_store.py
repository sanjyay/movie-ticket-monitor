import os
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from models import MonitorState, NotificationEvent

SCHEMA_VERSION = 4

SCHEMA = """
CREATE TABLE IF NOT EXISTS providers(
    name TEXT PRIMARY KEY, due REAL NOT NULL DEFAULT 0, blocked TEXT,
    failures INTEGER NOT NULL DEFAULT 0, last_success REAL, reason TEXT,
    success_count INTEGER NOT NULL DEFAULT 0, failure_count INTEGER NOT NULL DEFAULT 0,
    latency REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS service(
    id INTEGER PRIMARY KEY CHECK(id=1), heartbeat REAL NOT NULL DEFAULT 0,
    started REAL NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'stopped',
    paused INTEGER NOT NULL DEFAULT 0, previous_unclean INTEGER NOT NULL DEFAULT 0,
    browser_restarts INTEGER NOT NULL DEFAULT 0, health_report REAL NOT NULL DEFAULT 0,
    notification_due REAL NOT NULL DEFAULT 0
);
INSERT OR IGNORE INTO service(id) VALUES (1);
CREATE TABLE IF NOT EXISTS observations(
    provider TEXT NOT NULL, show_id TEXT NOT NULL, starts REAL NOT NULL,
    available INTEGER NOT NULL, eligible INTEGER NOT NULL, last_alert REAL,
    PRIMARY KEY(provider, show_id)
);
CREATE TABLE IF NOT EXISTS events(
    id INTEGER PRIMARY KEY, provider TEXT, show_id TEXT, title TEXT NOT NULL, message TEXT NOT NULL,
    created REAL NOT NULL, due REAL NOT NULL, expires REAL NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0, result TEXT NOT NULL DEFAULT 'pending',
    http_status INTEGER
);
CREATE INDEX IF NOT EXISTS events_schedule ON events(result, due, id);
CREATE INDEX IF NOT EXISTS events_show ON events(provider, show_id, result);
CREATE TABLE IF NOT EXISTS checkout(
    id INTEGER PRIMARY KEY CHECK(id=1), provider TEXT NOT NULL, show_id TEXT NOT NULL,
    state TEXT NOT NULL, created REAL NOT NULL, expires REAL
);
CREATE TABLE IF NOT EXISTS checkout_identity(
    provider TEXT NOT NULL, show_id TEXT NOT NULL, starts REAL NOT NULL,
    PRIMARY KEY(provider,show_id)
);
CREATE TABLE IF NOT EXISTS history(
    id INTEGER PRIMARY KEY, created REAL NOT NULL, provider TEXT,
    outcome TEXT NOT NULL, detail INTEGER
);
CREATE INDEX IF NOT EXISTS history_created ON history(created);
"""

MIGRATE_V2 = """
ALTER TABLE observations ADD COLUMN seen REAL NOT NULL DEFAULT 0;
CREATE TRIGGER IF NOT EXISTS bound_pending_events AFTER INSERT ON events
WHEN (SELECT count(*) FROM events WHERE result='pending') > 5000
BEGIN
    UPDATE events SET result='dropped' WHERE id=(
        SELECT id FROM events WHERE result='pending'
        ORDER BY (title != 'Movie Tickets Available'), id LIMIT 1
    );
END;

"""


MIGRATE_V4 = """
UPDATE observations SET eligible=0,last_alert=NULL WHERE provider='district'
AND EXISTS (
    SELECT 1 FROM events WHERE events.provider='district'
    AND events.show_id=observations.show_id AND events.title='Movie Tickets Available'
    AND events.result='pending'
);
UPDATE events SET result='expired' WHERE provider='district'
AND title='Movie Tickets Available' AND result='pending';
"""


def migrate(db: sqlite3.Connection) -> None:
    # Serialize version inspection with the migration, including concurrent CLI readers.
    db.execute("BEGIN IMMEDIATE")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if not 0 <= version <= SCHEMA_VERSION:
        raise sqlite3.DatabaseError("unsupported state schema version")
    statements = []
    if version == 0:
        statements.append(SCHEMA)
    if version < 2:
        statements.append(MIGRATE_V2)
    if version < 3:
        statements.append("ALTER TABLE events ADD COLUMN click_url TEXT;")
    if version < 4:
        statements.append(MIGRATE_V4)
    for migration in statements:
        statement = ""
        for line in migration.splitlines():
            statement += line + "\n"
            if sqlite3.complete_statement(statement):
                db.execute(statement)
                statement = ""
    if statements:
        db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")


@dataclass(frozen=True)
class ProviderState:
    due: float = 0
    blocked: str | None = None
    failures: int = 0
    attempts: int = 0


@dataclass(frozen=True)
class Observation:
    id: str
    starts: float
    available: bool
    alert: str | None
    click_url: str | None = None


def private_dir(path: Path) -> None:
    path.mkdir(mode=0o700, exist_ok=True, parents=True)
    stat = path.stat()
    if path.is_symlink() or (
        os.name != "nt" and (stat.st_uid != os.getuid() or stat.st_mode & 0o077)
    ):
        raise PermissionError(
            "runtime directory must be owned by the service user and mode 0700"
        )


class StateStore:
    def __init__(self, path: Path):
        self.path = path

    def initialize(self) -> None:
        private_dir(self.path.parent)
        if self.path.is_symlink():
            raise PermissionError("state file cannot be a symlink")
        fd = os.open(
            self.path, os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | os.O_RDWR, 0o600
        )
        os.close(fd)
        if os.name != "nt" and self.path.stat().st_mode & 0o077:
            raise PermissionError("state file must be private")
        with self.connect() as db:
            if db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                db.execute("PRAGMA journal_mode=WAL")
            if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                migrate(db)
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("state database failed integrity check")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=2)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def provider(self, name: str) -> ProviderState:
        with self.connect() as db:
            row = db.execute(
                "SELECT due,blocked,failures,success_count+failure_count FROM providers WHERE name=?",
                (name,),
            ).fetchone()
        return ProviderState(*row) if row else ProviderState()

    def startup(self, now: float) -> None:
        with self.connect() as db:
            db.execute(
                """UPDATE service SET previous_unclean=(state != 'stopped'), started=?,
                heartbeat=?, state='initializing' WHERE id=1""",
                (now, now),
            )

    def heartbeat(self, now: float) -> None:
        with self.connect() as db:
            db.execute("UPDATE service SET heartbeat=? WHERE id=1", (now,))

    def transition(self, state: MonitorState, now: float) -> None:
        with self.connect() as db:
            changed = db.execute(
                "UPDATE service SET state=? WHERE id=1 AND state!=?", (state, state)
            ).rowcount
            if changed:
                db.execute(
                    "INSERT INTO history(created,outcome) VALUES(?,?)", (now, state)
                )

    def pause(self, paused: bool, provider: str | None = None) -> None:
        with self.connect() as db:
            if provider:
                if paused:
                    db.execute(
                        """INSERT INTO providers(name,blocked) VALUES(?, 'manual_pause')
                        ON CONFLICT(name) DO UPDATE SET blocked=coalesce(blocked,'manual_pause')""",
                        (provider,),
                    )
                else:
                    db.execute(
                        "UPDATE providers SET blocked=NULL WHERE name=?", (provider,)
                    )
            else:
                db.execute("UPDATE service SET paused=? WHERE id=1", (paused,))
                if not paused:
                    db.execute("UPDATE providers SET blocked=NULL")

    def paused(self) -> bool:
        with self.connect() as db:
            return bool(
                db.execute("SELECT paused FROM service WHERE id=1").fetchone()[0]
            )

    @staticmethod
    def enqueue(
        db: sqlite3.Connection,
        now: float,
        title: str,
        message: str,
        expires: float,
        provider: str | None = None,
        show_id: str | None = None,
        click_url: str | None = None,
    ) -> None:
        db.execute(
            """INSERT INTO events(provider,show_id,title,message,created,due,expires,click_url)
            VALUES(?,?,?,?,?,?,?,?)""",
            (provider, show_id, title, message, now, now, expires, click_url),
        )

    def success(
        self,
        name: str,
        now: float,
        due: float,
        observations: Sequence[Observation],
        complete: bool,
        cooldown: int,
        latency: float,
        recovery: bool,
        threshold: int,
    ) -> int:
        alerts = 0
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute(
                "SELECT failures,reason FROM providers WHERE name=?", (name,)
            ).fetchone()
            prior = {
                row["show_id"]: row
                for row in db.execute(
                    "SELECT * FROM observations WHERE provider=?", (name,)
                )
            }
            if complete:
                for missing in prior.keys() - {item.id for item in observations}:
                    db.execute(
                        "UPDATE observations SET available=0, eligible=0 WHERE provider=? AND show_id=?",
                        (name, missing),
                    )
                    self.expire_show(db, name, missing)
            for item in observations:
                old = prior.get(item.id)
                last_alert = old["last_alert"] if old else None
                eligible = bool(item.alert and item.starts > now)
                if (
                    eligible
                    and item.alert
                    and (
                        (not old or not old["eligible"] or last_alert is None)
                        and (last_alert is None or last_alert + cooldown <= now)
                    )
                ):
                    self.enqueue(
                        db,
                        now,
                        "Movie Tickets Available",
                        item.alert,
                        min(item.starts, now + 86400),
                        name,
                        item.id,
                        item.click_url,
                    )
                    last_alert = now
                    alerts += 1
                if not eligible:
                    self.expire_show(db, name, item.id)
                db.execute(
                    """INSERT INTO observations VALUES(?,?,?,?,?,?,?)
                    ON CONFLICT(provider,show_id) DO UPDATE SET starts=excluded.starts,
                    available=excluded.available,eligible=excluded.eligible,last_alert=excluded.last_alert,seen=excluded.seen""",
                    (
                        name,
                        item.id,
                        item.starts,
                        item.available,
                        eligible,
                        last_alert,
                        now,
                    ),
                )
            db.execute(
                """INSERT INTO providers(name,due,last_success,success_count,latency) VALUES(?,?,?,1,?)
                ON CONFLICT(name) DO UPDATE SET due=excluded.due, last_success=excluded.last_success,
                failures=0, reason=NULL, success_count=success_count+1, latency=excluded.latency""",
                (name, due, now, latency),
            )
            if (
                recovery
                and previous
                and (
                    previous[0] >= threshold
                    or previous[1]
                    in {
                        "session_required",
                        "verification_required",
                        "access_restricted",
                    }
                )
            ):
                self.enqueue(db, now, "Monitoring recovered", name, now + 86400)
            db.execute(
                "INSERT INTO history(created,provider,outcome,detail) VALUES(?,?,?,?)",
                (now, name, "poll_ok", len(observations)),
            )
        return alerts

    @staticmethod
    def expire_show(db: sqlite3.Connection, name: str, show_id: str) -> None:
        db.execute(
            "UPDATE events SET result='expired' WHERE provider=? AND show_id=? AND result='pending'",
            (name, show_id),
        )

    def failure(
        self,
        name: str,
        now: float,
        due: float,
        reason: str,
        blocked: bool,
        threshold: int,
        *,
        notify: bool = True,
    ) -> None:
        with self.connect() as db:
            db.execute(
                """INSERT INTO providers(name,due,blocked,reason,failures,failure_count)
                VALUES(?,?,?,?,1,1) ON CONFLICT(name) DO UPDATE SET due=excluded.due,
                blocked=coalesce(excluded.blocked,providers.blocked), reason=excluded.reason,
                failures=failures+1,failure_count=failure_count+1""",
                (name, due, reason if blocked else None, reason),
            )
            count = db.execute(
                "SELECT failures FROM providers WHERE name=?", (name,)
            ).fetchone()[0]
            db.execute(
                "INSERT INTO history(created,provider,outcome) VALUES(?,?,?)",
                (now, name, reason),
            )
            title = "Manual intervention required" if blocked else "Monitoring degraded"
            message = f"{name}: {reason}"
            if notify and (blocked or count == threshold):
                previous = db.execute(
                    "SELECT max(created) FROM events WHERE title=? AND message=?",
                    (title, message),
                ).fetchone()[0]
                if previous is None or now >= previous + 300:
                    self.enqueue(db, now, title, message, now + 86400)

    def next_event(self, now: float) -> NotificationEvent | None:
        with self.connect() as db:
            db.execute(
                "UPDATE events SET result='expired' WHERE result='pending' AND expires<=?",
                (now,),
            )
            row = db.execute(
                """SELECT id,title,message,attempts,click_url FROM events WHERE result='pending'
                AND due<=? ORDER BY (title='Movie Tickets Available'),due,id LIMIT 1""",
                (now,),
            ).fetchone()
            return NotificationEvent(*row) if row else None

    def notification_deadline(self) -> float:
        with self.connect() as db:
            return float(
                db.execute("SELECT notification_due FROM service").fetchone()[0]
            )

    def delivery(
        self,
        identifier: int,
        due: float,
        result: str,
        status: int | None,
        *,
        topic_due: float = 0,
    ) -> None:
        with self.connect() as db:
            db.execute(
                """UPDATE events SET attempts=attempts+1,due=?,result=?,http_status=?
                WHERE id=? AND result='pending'""",
                (due, result, status, identifier),
            )
            db.execute(
                "UPDATE service SET notification_due=max(notification_due,?)",
                (topic_due,),
            )

    def browser_restart(self) -> None:
        with self.connect() as db:
            db.execute("UPDATE service SET browser_restarts=browser_restarts+1")

    def defer(self, name: str, due: float) -> None:
        with self.connect() as db:
            db.execute(
                """INSERT INTO providers(name,due) VALUES(?,?)
                ON CONFLICT(name) DO UPDATE SET due=max(due,excluded.due)""",
                (name, due),
            )

    def begin_checkout(
        self, provider: str, show: str, now: float, starts: float
    ) -> bool:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                db.execute("SELECT 1 FROM checkout").fetchone()
                or db.execute(
                    "SELECT 1 FROM checkout_identity WHERE provider=? AND show_id=?",
                    (provider, show),
                ).fetchone()
            ):
                return False
            db.execute(
                "INSERT INTO checkout VALUES(1,?,?,'selecting',?,NULL)",
                (provider, show, now),
            )
            db.execute(
                "INSERT INTO checkout_identity VALUES(?,?,?)", (provider, show, starts)
            )
            return True

    def check_expiry(self, now: float) -> None:
        with self.connect() as db:
            changed = db.execute(
                "UPDATE checkout SET state='expired_review' WHERE state='held' AND expires<=?",
                (now,),
            )
            if changed.rowcount:
                self.enqueue(
                    db,
                    now,
                    "Reported reservation expiry passed",
                    "Verify the current state in the original browser before resuming.",
                    now + 3600,
                )

    def checkout_state(self) -> dict[str, object] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT provider,show_id,state,created,expires FROM checkout"
            ).fetchone()
            return dict(row) if row else None

    def record_checkout(
        self,
        state: str,
        now: float,
        title: str,
        message: str,
        expires: float | None = None,
    ) -> None:
        with self.connect() as db:
            changed = db.execute(
                "UPDATE checkout SET state=?,expires=? WHERE id=1", (state, expires)
            )
            if changed.rowcount:
                self.enqueue(
                    db,
                    now,
                    title,
                    message,
                    expires if expires is not None else now + 86400,
                )

    def recover_checkout(self, now: float) -> None:
        with self.connect() as db:
            changed = db.execute(
                "UPDATE checkout SET state='review' WHERE id=1 AND state!='review'"
            ).rowcount
            if changed:
                db.execute(
                    "UPDATE events SET result='expired' WHERE result='pending' "
                    "AND title IN ('Checkout ready','Tickets Held - Complete Payment')"
                )
                self.enqueue(
                    db,
                    now,
                    "Checkout needs manual review",
                    "The service restarted. Check the original provider session.",
                    now + 86400,
                )

    def resolve_checkout(self, now: float, *, abort: bool = False) -> None:
        with self.connect() as db:
            changed = db.execute("DELETE FROM checkout").rowcount
            if changed:
                db.execute("UPDATE service SET paused=1 WHERE id=1")
                db.execute(
                    "UPDATE events SET result='expired' WHERE result='pending' AND title IN "
                    "('Checkout ready','Tickets Held - Complete Payment','Checkout needs manual review')"
                )
                db.execute(
                    "INSERT INTO history(created,outcome) VALUES(?,?)",
                    (now, "checkout_aborted" if abort else "checkout_reviewed"),
                )

    def snapshot(self) -> dict[str, object]:
        with self.connect() as db:
            result = dict(db.execute("SELECT * FROM service WHERE id=1").fetchone())
            result.pop("id")
            result["providers"] = [
                dict(row) for row in db.execute("SELECT * FROM providers ORDER BY name")
            ]
            result["notifications"] = dict(
                db.execute("SELECT result,count(*) FROM events GROUP BY result")
            )
            checkout = db.execute(
                "SELECT provider,state,expires FROM checkout"
            ).fetchone()
            result["checkout"] = dict(checkout) if checkout else None
            result["notification_degraded"] = bool(
                db.execute(
                    "SELECT EXISTS(SELECT 1 FROM events WHERE result IN ('failed','exhausted','dropped') "
                    "AND due > coalesce((SELECT max(due) FROM events WHERE result='delivered'),0))"
                ).fetchone()[0]
            )
            return result

    def maintain(self, now: float, retention_days: int, report_hours: int) -> None:
        cutoff = now - retention_days * 86400
        with self.connect() as db:
            db.execute(
                "UPDATE events SET result='expired' WHERE result='pending' AND expires<=?",
                (now,),
            )
            db.execute("DELETE FROM history WHERE created<?", (cutoff,))
            db.execute(
                "DELETE FROM observations WHERE starts<? OR (available=0 AND seen<?)",
                (cutoff, cutoff),
            )
            db.execute("DELETE FROM checkout_identity WHERE starts<?", (cutoff,))
            db.execute(
                "DELETE FROM events WHERE result!='pending' AND created<?", (cutoff,)
            )
            if report_hours:
                changed = db.execute(
                    "UPDATE service SET health_report=? WHERE health_report <= ? AND started <= ? "
                    "AND EXISTS(SELECT 1 FROM providers WHERE last_success>=service.started)",
                    (now, now - report_hours * 3600, now - report_hours * 3600),
                ).rowcount
                if changed:
                    self.enqueue(
                        db,
                        now,
                        "Movie monitor health report",
                        "Monitoring recorded a successful check since startup. See service status.",
                        now + 3600,
                    )

    @classmethod
    def open(cls, path: Path) -> Self:
        store = cls(path)
        store.initialize()
        return store
