"""Run PostgreSQL privilege tests in a disposable, loopback-only database."""

import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORT = 15440


def docker(*args, check=True):
    return subprocess.run(
        ["docker", *args], cwd=ROOT, capture_output=True, text=True, timeout=60, check=check
    )


def main():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", PORT))
    name = "safespace-role-test-" + uuid.uuid4().hex[:12]
    created = False
    try:
        docker(
            "create",
            "--name",
            name,
            "--label",
            "safespace.test=pg-roles",
            "--publish",
            f"127.0.0.1:{PORT}:5432",
            "--tmpfs",
            "/var/lib/postgresql/data:rw",
            "--env",
            "POSTGRES_DB=safespace",
            "--env",
            "POSTGRES_USER=safespace",
            "--env",
            "POSTGRES_PASSWORD=role-test-bootstrap-only",
            "--env",
            "OWNER_DB_PASSWORD=role-test-owner-only",
            "--env",
            "API_DB_PASSWORD=role-test-api-only",
            "--env",
            "WORKER_DB_PASSWORD=role-test-worker-only",
            "postgres:16-alpine",
        )
        created = True
        docker("start", name)
        deadline = time.monotonic() + 60
        while True:
            result = docker(
                "exec",
                name,
                "pg_isready",
                "-h",
                "127.0.0.1",
                "-U",
                "safespace",
                "-d",
                "safespace",
                check=False,
            )
            if result.returncode == 0:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("Isolated PostgreSQL did not become ready")
            time.sleep(1)
        docker("cp", "deploy/postgres/bootstrap.sql", name + ":/tmp/bootstrap.sql")
        docker(
            "exec",
            name,
            "psql",
            "-U",
            "safespace",
            "-d",
            "safespace",
            "-v",
            "ON_ERROR_STOP=1",
            "-f",
            "/tmp/bootstrap.sql",
        )
        base = f"@127.0.0.1:{PORT}/safespace"
        owner = "postgresql+psycopg://ss_owner:role-test-owner-only" + base
        environment = {
            **os.environ,
            "DATABASE_URL": owner,
            "WORKER_DATABASE_URL": "",
            "APP_ENV": "development",
            "DEMO_SEED": "false",
            "ML_MODE": "demo",
            "LLM_PROVIDER": "demo",
            "JOB_MODE": "local",
            "MAIL_BACKEND": "disabled",
            "EMAIL_VERIFICATION_REQUIRED": "false",
            "GEMINI_API_KEY": "",
            "ANTHROPIC_API_KEY": "",
            "SS_PG_OWNER_URL": owner,
            "SS_PG_API_URL": "postgresql+psycopg://ss_api:role-test-api-only" + base,
            "SS_PG_WORKER_URL": "postgresql+psycopg://ss_worker:role-test-worker-only" + base,
        }
        subprocess.run(
            [sys.executable, "scripts/init_db.py"],
            cwd=ROOT,
            env=environment,
            timeout=60,
            check=True,
        )
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "--confcutdir=tests/integration",
                "tests/integration/test_db_roles.py",
                "-q",
            ],
            cwd=ROOT,
            env=environment,
            timeout=120,
        )
        return result.returncode
    finally:
        if created:
            docker("rm", "--force", name)
            print("Removed the isolated PostgreSQL role-test container.")


if __name__ == "__main__":
    raise SystemExit(main())
