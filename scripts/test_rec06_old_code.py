"""Probe old code against a temporary copy of a revision-003 SQLite test DB."""

import argparse
import getpass
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import closing
from pathlib import Path

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--worktree", type=Path, required=True, help="Checkout of the old code to test"
    )
    parser.add_argument(
        "--database",
        type=Path,
        required=True,
        help="Revision-003 SQLite test snapshot (copied before use)",
    )
    parser.add_argument("--ml-url", required=True, help="Separate demo ML service URL")
    parser.add_argument("--email", default="author@safespace.local")
    parser.add_argument("--port", type=int, default=18020)
    args = parser.parse_args()
    worktree = args.worktree.resolve()
    source = args.database.resolve()
    if not (worktree / "backend" / "api.py").is_file() or not source.is_file():
        parser.error("Supply an existing old checkout and test database")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    password = os.getenv("SMOKE_USER_PASSWORD") or getpass.getpass("Test author password: ")

    with tempfile.TemporaryDirectory(prefix="safespace-rec06-") as directory:
        copied = Path(directory) / "rollback.db"
        with (
            closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(copied)) as dst,
        ):
            src.backup(dst)
            if dst.execute("SELECT version_num FROM alembic_version").fetchone() != ("003",):
                parser.error("Test snapshot must be at revision 003")
        environment = os.environ.copy()
        environment.update(
            PYTHONPATH=str(worktree),
            DATABASE_URL="sqlite:///" + copied.as_posix(),
            WORKER_DATABASE_URL="",
            APP_ENV="development",
            DEMO_SEED="false",
            ML_MODE="demo",
            ML_URL=args.ml_url,
            LLM_PROVIDER="demo",
            JOB_MODE="local",
            COOKIE_SECURE="false",
            RATE_LIMIT_BACKEND="memory",
            GEMINI_API_KEY="",
            ANTHROPIC_API_KEY="",
        )
        with (Path(directory) / "api.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "backend.api:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(args.port),
                    "--log-level",
                    "warning",
                ],
                cwd=worktree,
                env=environment,
                stdout=log,
                stderr=log,
            )
            try:
                with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", timeout=10) as client:
                    deadline = time.monotonic() + 30
                    while True:
                        if process.poll() is not None:
                            raise RuntimeError("Old API exited before becoming ready")
                        try:
                            response = client.get("/api/health")
                            if response.status_code == 200:
                                break
                        except httpx.TransportError:
                            pass
                        if time.monotonic() >= deadline:
                            raise RuntimeError("Old API did not become ready within 30 seconds")
                        time.sleep(0.2)
                    response = client.post(
                        "/api/auth/login", json={"email": args.email, "password": password}
                    )
                    assert response.status_code == 200, f"Login failed: HTTP {response.status_code}"
                    response = client.post(
                        "/api/comments",
                        json={
                            "text": "Smoke test of rollback code on schema 003.",
                            "language": "en",
                        },
                        headers={"Idempotency-Key": "rec06-" + uuid.uuid4().hex},
                    )
                    assert response.status_code == 201, (
                        f"Submission failed: HTTP {response.status_code}"
                    )
                    print(
                        "REC-06 PASS: old API login/submission on copied schema 003 (SQLite/demo only)."
                    )
            finally:
                if os.name == "nt":
                    # The Windows venv launcher can spawn a second Python process.
                    # Stop the entire owned process tree before closing its log.
                    subprocess.run(
                        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=False,
                    )
                else:
                    process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)


if __name__ == "__main__":
    main()
