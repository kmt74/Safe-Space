"""Unit tests for the scheduler command builder (no database or Docker required)."""

from __future__ import annotations

from pathlib import Path

import scripts.run_db_maintenance as maintenance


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
