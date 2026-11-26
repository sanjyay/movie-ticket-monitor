"""Consistent SQLite backup and atomic offline restore under the service owner."""

import argparse
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from time import monotonic

from browser_manager import exclusive_lock
from exceptions import ProfileBusy
from state_store import SCHEMA_VERSION, migrate, private_dir


def copy_database(source: Path, target: Path) -> None:
    with (
        closing(
            sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=2)
        ) as reader,
        closing(sqlite3.connect(target, timeout=2)) as writer,
    ):
        if (
            not 1
            <= reader.execute("PRAGMA user_version").fetchone()[0]
            <= SCHEMA_VERSION
        ):
            raise sqlite3.DatabaseError("unsupported schema")
        deadline = monotonic() + 30

        def check_deadline(status: int, remaining: int, total: int) -> None:
            if monotonic() >= deadline:
                raise sqlite3.OperationalError("backup deadline exceeded")

        reader.backup(writer, pages=256, progress=check_deadline, sleep=0.1)
        if writer.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("invalid database")
        writer.execute("PRAGMA journal_mode=DELETE")
    with target.open("rb") as file:
        os.fsync(file.fileno())


def stage(source: Path, destination: Path) -> Path:
    private_dir(destination.parent)
    with tempfile.NamedTemporaryFile(
        dir=destination.parent, prefix=".sqlite-", delete=False
    ) as temp:
        temporary = Path(temp.name)
    try:
        copy_database(source, temporary)
    except (OSError, sqlite3.Error):
        temporary.unlink(missing_ok=True)
        raise
    return temporary


def backup(source: Path, destination: Path) -> None:
    temporary = stage(source, destination)
    try:
        os.link(temporary, destination)  # Refuse to overwrite an existing backup.
    finally:
        temporary.unlink()


def restore(source: Path, destination: Path, profile: Path) -> None:
    private_dir(destination.parent)
    private_dir(profile)
    with (
        exclusive_lock(destination.with_suffix(".service.lock")),
        exclusive_lock(profile / ".monitor.lock"),
    ):
        temporary = stage(source, destination)
        try:
            # Checkpoint the old database before replacing it; never reuse stale sidecars.
            if destination.exists():
                with closing(sqlite3.connect(destination, timeout=2)) as old:
                    if old.execute("SELECT 1 FROM checkout LIMIT 1").fetchone():
                        raise sqlite3.OperationalError(
                            "review unresolved checkout before restoring"
                        )
                    if old.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                        raise sqlite3.OperationalError("state still in use")
            for suffix in ("-wal", "-shm"):
                if Path(str(destination) + suffix).exists():
                    raise sqlite3.OperationalError(
                        "state sidecars still present; stop all readers"
                    )
            with closing(sqlite3.connect(temporary)) as new, new:
                migrate(new)
                new.execute("UPDATE service SET paused=1,state='stopped',heartbeat=0")
                new.execute("UPDATE events SET result='expired' WHERE result='pending'")
            with temporary.open("rb") as file:
                os.fsync(file.fileno())
            os.replace(temporary, destination)
            descriptor = os.open(destination.parent, os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        finally:
            temporary.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--profile", type=Path)
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("run maintenance as the service user")
    if args.action == "restore" and args.profile is None:
        parser.error("restore requires a stopped service and --profile")
    os.umask(0o077)
    try:
        if args.action == "backup":
            backup(args.source.absolute(), args.destination.absolute())
        else:
            restore(
                args.source.absolute(),
                args.destination.absolute(),
                args.profile.absolute(),
            )
    except (OSError, sqlite3.Error, ProfileBusy):
        print(
            "Database maintenance failed. Check ownership, locks, state schema and backup integrity."
        )
        return 1
    print("Database maintenance succeeded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
