"""Release/restore probes use isolated data, never fixed local output directories."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.sqlite_backup import copy_database


def test_backup_restore_preserves_snapshot_and_rejects_overwrite_and_corruption(tmp_path):
    source = tmp_path / "source.db"
    subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "config/alembic.ini", "upgrade", "head"],
        env={**os.environ, "DATABASE_URL": "sqlite:///" + source.as_posix()},
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    backup = tmp_path / "snapshot.db"
    restored = tmp_path / "restored.db"
    before = copy_database(source, backup)
    with sqlite3.connect(source) as db:
        db.execute(
            "INSERT INTO users (id,email,name,password_hash,role) "
            "VALUES ('author','backup@example.test','Author','test-hash','author')"
        )
        db.execute(
            "INSERT INTO comments "
            "(id,author_id,text,status,content_version,idempotency_key,created) "
            "VALUES ('late','author','Written after snapshot','PUBLISHED',1,'late-write',1)"
        )
    with sqlite3.connect(source) as db:
        assert db.execute("SELECT count(*) FROM comments").fetchone()[0] == 1
    after = copy_database(backup, restored)
    assert after["counts"] == before["counts"]
    original = restored.read_bytes()
    with pytest.raises(ValueError, match="existing databases are never overwritten"):
        copy_database(backup, restored)
    assert restored.read_bytes() == original
    corrupted = tmp_path / "corrupt.db"
    corrupted.write_bytes(b"invalid database header" + backup.read_bytes()[22:])
    rejected = tmp_path / "rejected.db"
    with pytest.raises(sqlite3.DatabaseError):
        copy_database(corrupted, rejected)


def test_release_prepare_keeps_source_immutable_and_rejects_overwrite(tmp_path):
    source = Path("artifacts/current")
    original = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in source.iterdir()
        if path.is_file()
    }
    destination = tmp_path / "release"
    command = [
        sys.executable,
        "scripts/model_release.py",
        "prepare",
        str(source),
        "--output",
        str(destination),
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=True)
    release = json.loads(result.stdout)
    assert release["status"] == "VERIFIED"
    second = subprocess.run(command, capture_output=True, text=True, timeout=30)
    assert second.returncode != 0
    assert "new destination" in second.stderr
    assert original == {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in source.iterdir()
        if path.is_file()
    }
