"""Consistent SQLite online backup; restore only to a new database path."""

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path


def check(connection):
    if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise ValueError("Database integrity check failed")
    if connection.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Database contains invalid foreign keys")
    tables = {
        row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    if not {
        "comments",
        "review_cases",
        "decisions",
        "appeals",
        "audit",
        "alembic_version",
    }.issubset(tables):
        raise ValueError("Not a migrated SafeSpace database")


def copy_database(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_file() or source == destination or destination.exists():
        raise ValueError(
            "Source must exist and destination must be a new file; existing databases are never overwritten"
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb"):
        pass
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as original:
        check(original)
        with sqlite3.connect(destination) as target:
            original.backup(target)
            check(target)
            revision = target.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            counts = {
                name: target.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
                for name in ("comments", "review_cases", "decisions", "appeals", "audit")
            }
    return {
        "path": str(destination),
        "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
        "revision": revision,
        "counts": counts,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(copy_database(args.source, args.output)))


if __name__ == "__main__":
    main()
