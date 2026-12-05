"""Run the configured SafeSpace backup, optional retention, then operations check.

All runtime configuration comes from the scheduler's environment file. The runner
does not print secrets, database URLs, or environment values.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Missing required scheduler setting: {name}")
    return value


def run(command: list[str]) -> None:
    result = subprocess.run(command, check=False)
    if result.returncode:
        raise RuntimeError(f"Maintenance command failed: {Path(command[0]).name}")


def compose_command() -> list[str]:
    if not shutil.which("docker"):
        raise ValueError("Docker is required for PostgreSQL backup or retention")
    command = ["docker", "compose", "--env-file", required("SAFE_SPACE_COMPOSE_ENV_FILE")]
    command += ["--project-name", required("SAFE_SPACE_COMPOSE_PROJECT")]
    command += ["--file", required("SAFE_SPACE_COMPOSE_FILE")]
    return command


def postgres_backup_command(backup_dir: str, remote: str) -> list[str]:
    """Build the backup command without exposing Compose environment values."""
    # Validate Docker availability before scheduling a command which requires it.
    compose_command()
    return [
        sys.executable,
        str(ROOT / "scripts" / "backup_postgres.py"),
        "--compose-file",
        required("SAFE_SPACE_COMPOSE_FILE"),
        "--env-file",
        required("SAFE_SPACE_COMPOSE_ENV_FILE"),
        "--project",
        required("SAFE_SPACE_COMPOSE_PROJECT"),
        "--output-dir",
        backup_dir,
        "--remote",
        remote,
    ]


def main() -> int:
    try:
        kind = required("SAFE_SPACE_BACKUP_KIND").lower()
        backup_dir = required("SAFE_SPACE_BACKUP_DIR")
        remote = required("SAFE_SPACE_BACKUP_REMOTE")
        if kind == "postgres":
            command = postgres_backup_command(backup_dir, remote)
        elif kind == "sqlite":
            command = [
                sys.executable,
                str(ROOT / "scripts" / "backup_sqlite.py"),
                "--source",
                required("SAFE_SPACE_SQLITE_SOURCE"),
                "--output-dir",
                backup_dir,
                "--remote",
                remote,
            ]
        else:
            raise ValueError("SAFE_SPACE_BACKUP_KIND must be postgres or sqlite")
        run(command)

        if os.getenv("SAFE_SPACE_RETENTION_ENABLED", "false").lower() == "true":
            run(
                compose_command()
                + ["run", "--rm", "--no-deps", "init", "python", "-m", "backend.retention"]
            )

        check = [
            sys.executable,
            str(ROOT / "scripts" / "db_ops_check.py"),
            "--api-url",
            required("SAFE_SPACE_API_URL"),
            "--backup-dir",
            backup_dir,
            "--backup-remote",
            remote,
            "--require-remote",
            "--require-ops",
        ]
        if value := os.getenv("SAFE_SPACE_EXPECTED_REVISION", "").strip():
            check += ["--expected-revision", value]
        if value := os.getenv("SAFE_SPACE_MAX_DB_SIZE_GB"):
            check += ["--max-db-size-gb", value]
        if value := os.getenv("SAFE_SPACE_MAX_ACTIVE_CONNECTIONS"):
            check += ["--max-active-connections", value]
        run(check)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"maintenance failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
