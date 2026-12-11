"""Upgrade a real pre-account SQLite schema without touching application data."""

import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("revision", "retention_applied", "spam_applied"),
    [
        ("007", False, False),
        ("008", True, False),
        ("008", False, True),
        ("008_spam", False, True),
        ("009", False, True),
    ],
)
def test_merged_head_preserves_both_retention_and_spam_histories(
    tmp_path, revision, retention_applied, spam_applied
):
    from backend.db import Base, make_engine

    path = tmp_path / "merge-source.db"
    test_engine = make_engine("sqlite:///" + path.as_posix())
    Base.metadata.create_all(test_engine)
    test_engine.dispose()
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
            INSERT INTO users(id,email,name,password_hash,role)
                VALUES ('u','saved@example.test','Saved author','old-hash','author');
            INSERT INTO comments(id,author_id,text,status,content_version,idempotency_key,created)
                VALUES ('c','u','Saved deleted text','DELETED',1,'saved-key',1);
        """)
        db.execute("INSERT INTO alembic_version VALUES (?)", (revision,))
        if retention_applied:
            db.execute("UPDATE comments SET deleted_at=123")
        else:
            db.execute("ALTER TABLE comments DROP COLUMN deleted_at")
        if spam_applied:
            db.executescript("""
                INSERT INTO spam_alerts(id,user_id,active_user_id,status,reason,rejected_count,created,updated)
                    VALUES ('a','u','u','OPEN','Saved alert',0,1,1);
                INSERT INTO spam_evidence(comment_id,alert_id,signals) VALUES ('c','a','["duplicate"]');
            """)
        else:
            for table in ("account_appeals", "account_actions", "spam_evidence", "spam_alerts"):
                db.execute("DROP TABLE " + table)
        db.commit()
    before = time.time()
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "config/alembic.ini", "upgrade", "head"],
        env={**os.environ, "DATABASE_URL": "sqlite:///" + path.as_posix()},
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchall() == [("013",)]
        assert db.execute("SELECT password_hash FROM users").fetchone() == ("old-hash",)
        text, status, deleted_at = db.execute(
            "SELECT text,status,deleted_at FROM comments"
        ).fetchone()
        assert (text, status) == ("Saved deleted text", "DELETED")
        assert deleted_at == 123 if retention_applied else before <= deleted_at <= time.time()
        assert db.execute("SELECT count(*) FROM spam_evidence").fetchone()[0] == int(spam_applied)
        assert {"spam_alerts", "spam_evidence", "account_actions", "account_appeals"}.issubset(
            {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        )
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_spam_signal_upgrade_resumes_only_legacy_spam_holds(tmp_path):
    path = tmp_path / "spam-v008.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
            INSERT INTO alembic_version VALUES ('008_spam');
            CREATE TABLE comments (id TEXT PRIMARY KEY, status TEXT NOT NULL,
                analysis_next_attempt FLOAT NOT NULL);
            INSERT INTO comments VALUES ('spam', 'SPAM_HELD', 42);
            INSERT INTO comments VALUES ('public', 'PUBLISHED', 0);
            INSERT INTO comments VALUES ('deleted', 'DELETED', 7);
            INSERT INTO comments VALUES ('held', 'HELD', 3);
        """)
        db.commit()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            "config/alembic.ini",
            "upgrade",
            "009_spam",
        ],
        env={**os.environ, "DATABASE_URL": "sqlite:///" + path.as_posix()},
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("009_spam",)
        assert db.execute("SELECT * FROM comments ORDER BY id").fetchall() == [
            ("deleted", "DELETED", 7),
            ("held", "HELD", 3),
            ("public", "PUBLISHED", 0),
            ("spam", "PENDING_ANALYSIS", 0),
        ]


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
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("013",)
        assert db.execute("SELECT count(*) FROM policies").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM users").fetchone() == (0,)
        assert {
            "comment_saves",
            "comment_reposts",
            "spam_alerts",
            "spam_evidence",
            "account_actions",
            "account_appeals",
        }.issubset(
            {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        )


def test_legacy_schema_upgrade_preserves_accounts_and_active_sessions(tmp_path):
    path = tmp_path / "legacy.db"
    # Build the old tables directly: revision 001 imports live model metadata.
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE users (id VARCHAR(36) PRIMARY KEY, email VARCHAR(180) UNIQUE NOT NULL,
                name VARCHAR(80) NOT NULL, password_hash TEXT NOT NULL, role VARCHAR(20) NOT NULL);
            CREATE TABLE sessions (token_hash VARCHAR(64) PRIMARY KEY, user_id VARCHAR(36) NOT NULL REFERENCES users(id), expires FLOAT NOT NULL);
            CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
            CREATE TABLE comments (id VARCHAR(36) PRIMARY KEY, author_id VARCHAR(36) NOT NULL REFERENCES users(id),
                text TEXT NOT NULL, status VARCHAR(32) NOT NULL, content_version INTEGER NOT NULL,
                idempotency_key VARCHAR(100) NOT NULL, created FLOAT NOT NULL);
            INSERT INTO alembic_version VALUES ('003');
            INSERT INTO users VALUES ('u', 'legacy@example.test', 'Legacy', 'old-hash', 'author');
            INSERT INTO sessions VALUES ('old-session-hash', 'u', 2000000000);
            INSERT INTO comments(id,author_id,text,status,content_version,idempotency_key,created)
                VALUES ('old-deleted', 'u', 'Old text', 'DELETED', 1, 'key', 1);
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
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("013",)
        assert db.execute("SELECT password_hash, email_verified FROM users").fetchone() == (
            "old-hash",
            1,
        )
        session = db.execute(
            "SELECT token_hash, user_id, expires, id, created, device FROM sessions"
        ).fetchone()
        assert session[:3] == ("old-session-hash", "u", 2000000000)
        assert len(session[3]) == 36 and session[4] > 0 and session[5] == ""
        deleted_at = db.execute("SELECT deleted_at FROM comments").fetchone()[0]
        assert deleted_at is not None and abs(deleted_at - time.time()) < 10
        assert (
            db.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('account_tokens','account_emails')"
            ).fetchone()[0]
            == 2
        )


def test_reply_upgrade_preserves_existing_posts_and_references(tmp_path):
    path = tmp_path / "social-v005.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE users (id VARCHAR(36) PRIMARY KEY);
            CREATE TABLE comments (id VARCHAR(36) PRIMARY KEY, author_id VARCHAR(36) REFERENCES users(id), text TEXT NOT NULL, status VARCHAR(32) NOT NULL);
            CREATE TABLE comment_likes (id VARCHAR(36) PRIMARY KEY, comment_id VARCHAR(36) REFERENCES comments(id));
            CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
            INSERT INTO alembic_version VALUES ('005');
            INSERT INTO users VALUES ('u');
            INSERT INTO comments VALUES ('post', 'u', 'An existing post.', 'PUBLISHED');
            INSERT INTO comment_likes VALUES ('like', 'post');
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
        assert db.execute("SELECT text, parent_id FROM comments").fetchone() == (
            "An existing post.",
            None,
        )
        assert db.execute("SELECT * FROM comment_likes").fetchone() == ("like", "post")
        assert db.execute(
            "SELECT analysis_attempts, analysis_next_attempt FROM comments"
        ).fetchone() == (0, 0)
        assert db.execute("SELECT deleted_at FROM comments").fetchone() == (None,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert any(
            row[2] == "comments" and row[3] == "parent_id"
            for row in db.execute("PRAGMA foreign_key_list(comments)")
        )
