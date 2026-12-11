import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing


def test_upgrade_backfills_only_audited_current_fallback_publications(tmp_path):
    path = tmp_path / "before-reanalysis.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
            INSERT INTO alembic_version VALUES ('012');
            CREATE TABLE comments (id VARCHAR(36) PRIMARY KEY, status VARCHAR(32),
                content_version INTEGER);
            CREATE TABLE predictions (comment_id VARCHAR(36), mode VARCHAR(40),
                content_version INTEGER);
            CREATE TABLE audit (object_id VARCHAR(36), event VARCHAR(60), details JSON);
        """)
        for name, status, version, mode, fallback in [
            ("fallback", "PUBLISHED", 1, "baseline", True),
            ("primary", "PUBLISHED", 1, "transformer", False),
            ("baseline", "PUBLISHED", 1, "baseline", False),
            ("deleted", "DELETED", 1, "baseline", True),
            ("edited", "PUBLISHED", 2, "baseline", True),
        ]:
            db.execute("INSERT INTO comments VALUES (?,?,?)", (name, status, version))
            db.execute("INSERT INTO predictions VALUES (?,?,1)", (name, mode))
            db.execute(
                "INSERT INTO audit VALUES (?, 'COMMENT_ROUTED', ?)",
                (name, json.dumps({"fallback_used": fallback})),
            )
        db.commit()
    for _ in range(2):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "config/alembic.ini", "upgrade", "head"],
            env={**os.environ, "DATABASE_URL": "sqlite:///" + path.as_posix()},
            capture_output=True,
            text=True,
            timeout=45,
        )
        assert result.returncode == 0, result.stderr
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT comment_id,status,attempts FROM reanalysis_jobs").fetchall() == [
            ("fallback", "QUEUED", 0)
        ]
        assert db.execute("SELECT count(*) FROM comments").fetchone() == (5,)
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("013",)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
