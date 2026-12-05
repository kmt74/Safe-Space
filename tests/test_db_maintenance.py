"""Unit tests for the scheduler command builder (no database or Docker required)."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

import scripts.run_db_maintenance as maintenance
from scripts import db_ops_check


def test_postgres_backup_command_uses_backup_script_arguments(monkeypatch):
    values = {
        "SAFE_SPACE_COMPOSE_FILE": "/opt/safespace/deploy/compose/production.yml",
        "SAFE_SPACE_COMPOSE_ENV_FILE": "/etc/safespace/production.env",
        "SAFE_SPACE_COMPOSE_PROJECT": "safespace-production",
    }
    monkeypatch.setattr(maintenance, "compose_command", lambda: ["docker", "compose"])
    monkeypatch.setattr(
        maintenance.os, "getenv", lambda name, default="": values.get(name, default)
    )

    command = maintenance.postgres_backup_command("/var/lib/safespace/backup", "remote:db")

    assert Path(command[1]).name == "backup_postgres.py"
    assert command[2:] == [
        "--compose-file",
        values["SAFE_SPACE_COMPOSE_FILE"],
        "--env-file",
        values["SAFE_SPACE_COMPOSE_ENV_FILE"],
        "--project",
        values["SAFE_SPACE_COMPOSE_PROJECT"],
        "--output-dir",
        "/var/lib/safespace/backup",
        "--remote",
        "remote:db",
    ]


@pytest.mark.parametrize("override", ["", "previous-release"])
def test_maintenance_only_pins_schema_when_configured(monkeypatch, override):
    values = {
        "SAFE_SPACE_BACKUP_KIND": "sqlite",
        "SAFE_SPACE_BACKUP_DIR": "/backup",
        "SAFE_SPACE_BACKUP_REMOTE": "remote:db",
        "SAFE_SPACE_SQLITE_SOURCE": "/data/test.db",
        "SAFE_SPACE_API_URL": "https://app.example.test",
        "SAFE_SPACE_EXPECTED_REVISION": override,
    }
    monkeypatch.setattr(
        maintenance.os, "getenv", lambda name, default="": values.get(name, default)
    )
    commands = []
    monkeypatch.setattr(maintenance, "run", commands.append)
    assert maintenance.main() == 0
    check = commands[-1]
    if override:
        assert check[check.index("--expected-revision") + 1] == override
    else:
        assert "--expected-revision" not in check


@pytest.mark.parametrize("revision_ok", [True, False])
def test_ops_monitor_follows_source_head_and_rejects_stale_schema(
    tmp_path, monkeypatch, capsys, revision_ok
):
    artifact = tmp_path / "safespace-test.dump.age"
    artifact.write_bytes(b"encrypted fixture")
    artifact.with_suffix(".age.json").write_text(
        json.dumps(
            {
                "created_at_utc": datetime.now(UTC).isoformat(),
                "artifact": artifact.name,
                "bytes": artifact.stat().st_size,
                "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
            }
        )
    )
    snapshot = tmp_path / "ops.json"
    snapshot.write_text(
        json.dumps(
            {
                "pending_analysis": 0,
                "expired_worker_leases": 0,
                "database": {
                    "revision": db_ops_check.source_revision() if revision_ok else "stale"
                },
            }
        )
    )
    monkeypatch.setattr(db_ops_check, "get_json", lambda url: {"status": "ok"})
    for name in ("DB_MONITOR_ADMIN_EMAIL", "DB_MONITOR_ADMIN_PASSWORD", "DB_ALERT_WEBHOOK"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "db_ops_check.py",
            "--api-url",
            "http://127.0.0.1",
            "--backup-dir",
            str(tmp_path),
            "--ops-snapshot",
            str(snapshot),
            "--require-ops",
        ],
    )
    assert db_ops_check.main() == (0 if revision_ok else 1)
    report = json.loads(capsys.readouterr().out)
    assert bool(report["failures"]) is not revision_ok
