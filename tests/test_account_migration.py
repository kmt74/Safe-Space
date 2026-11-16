"""Upgrade a real pre-account SQLite schema without touching application data."""

import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def test_init_db_direct_entrypoint_locates_backend_without_pythonpath(tmp_path):
    path = tmp_path / "initialized.db"
    environment = {
        **os.environ,
        "DATABASE_URL": "sqlite:///" + path.as_posix(),
        "WORKER_DATABASE_URL": "",
        "DEMO_SEED": "false",
        "APP_ENV": "development",
    }
    environment.pop("PYTHONPATH", None)
    result = subprocess.run(
        [sys.executable, "scripts/init_db.py"],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("004",)
        assert db.execute("SELECT count(*) FROM policies").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM users").fetchone() == (0,)


def test_legacy_schema_upgrade_preserves_accounts_and_active_sessions(tmp_path):
    path = tmp_path / "legacy.db"
    # Build the old tables directly: revision 001 imports live model metadata.
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE users (id VARCHAR(36) PRIMARY KEY, email VARCHAR(180) UNIQUE NOT NULL,
                name VARCHAR(80) NOT NULL, password_hash TEXT NOT NULL, role VARCHAR(20) NOT NULL);
            CREATE TABLE sessions (token_hash VARCHAR(64) PRIMARY KEY, user_id VARCHAR(36) NOT NULL REFERENCES users(id), expires FLOAT NOT NULL);
            CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
            INSERT INTO alembic_version VALUES ('003');
            INSERT INTO users VALUES ('u', 'legacy@example.test', 'Legacy', 'old-hash', 'author');
            INSERT INTO sessions VALUES ('old-session-hash', 'u', 2000000000);
        """)
        db.commit()
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "config/alembic.ini", "upgrade", "head"],
        env={**os.environ, "DATABASE_URL": "sqlite:///" + path.as_posix()},
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("004",)
        assert db.execute("SELECT password_hash, email_verified FROM users").fetchone() == (
            "old-hash",
            1,
        )
        session = db.execute(
            "SELECT token_hash, user_id, expires, id, created, device FROM sessions"
        ).fetchone()
        assert session[:3] == ("old-session-hash", "u", 2000000000)
        assert len(session[3]) == 36 and session[4] > 0 and session[5] == ""
        assert (
            db.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('account_tokens','account_emails')"
            ).fetchone()[0]
            == 2
        )
