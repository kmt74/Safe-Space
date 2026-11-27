"""Run browser account tests with a fresh DB, no Docker/keys.

Requires frontend npm ci and an installed Playwright browser. All processes and
temporary DBs belong to this runner; existing local application services stay intact.
"""

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestDirectory(tempfile.TemporaryDirectory):
    def cleanup(self):
        # Windows may keep a killed child's SQLite handle briefly after taskkill.
        target = Path(self.name).resolve()
        assert target.parent == Path(tempfile.gettempdir()).resolve() and target.name.startswith(
            "safespace-account-e2e-"
        )
        for attempt in range(21):
            try:
                return super().cleanup()
            except PermissionError:
                if attempt == 20:
                    raise
                time.sleep(0.25)


def wait_ready(url, processes):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if any(p.poll() is not None for p in processes):
            raise RuntimeError(
                "An account test service exited; inspect logs/evaluation/accounts-e2e/"
            )
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return
        except OSError:
            pass
        time.sleep(0.2)
    raise RuntimeError("Account test service did not start: " + url)


def stop(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
    else:
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grep", help="Run only browser tests matching this Playwright pattern")
    args = parser.parse_args()
    for port in (18100, 15173):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))  # Fail rather than touch another listener.
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    node = shutil.which("node")
    if not npm or not node:
        raise RuntimeError("Node/npm is required")
    logs = ROOT / "logs/evaluation/accounts-e2e"
    logs.mkdir(parents=True, exist_ok=True)
    processes = []
    with TestDirectory(prefix="safespace-account-e2e-") as directory:
        env = {
            **os.environ,
            "PYTHONPATH": str(ROOT),
            "PYTHONUTF8": "1",
            "DATABASE_URL": "sqlite:///" + (Path(directory) / "accounts.db").as_posix(),
            "WORKER_DATABASE_URL": "",
            "ML_MODE": "demo",
            "ML_FALLBACK_ENABLED": "false",
            "LLM_PROVIDER": "demo",
            "JOB_MODE": "local",
            "DEMO_SEED": "false",
            "APP_ENV": "development",
            "COOKIE_SECURE": "false",
            "RATE_LIMIT_BACKEND": "memory",
            "REGISTRATION_ENABLED": "true",
            "GEMINI_API_KEY": "",
            "ANTHROPIC_API_KEY": "",
            "ALLOWED_ORIGINS": "http://127.0.0.1:15173",
            "ACCOUNT_TEST_API_PORT": "18100",
            "SAFESPACE_API_PROXY_TARGET": "http://127.0.0.1:18100",
            "TEST_BASE_URL": "http://127.0.0.1:15173",
            "ACCOUNTS_REAL_E2E": "1",
        }

        def npm_command(*args):
            return (["cmd.exe", "/c"] if os.name == "nt" else []) + [npm, *args]

        with (
            (logs / "api.log").open("w", encoding="utf-8") as api_log,
            (logs / "vite.log").open("w", encoding="utf-8") as vite_log,
            (logs / "dispatcher.log").open("w", encoding="utf-8") as dispatcher_log,
        ):
            try:
                processes.append(
                    subprocess.Popen(
                        [sys.executable, "tests/accounts_e2e_server.py"],
                        cwd=ROOT,
                        env=env,
                        stdout=api_log,
                        stderr=api_log,
                    )
                )
                processes.append(
                    subprocess.Popen(
                        npm_command("run", "dev", "--", "--port", "15173", "--strictPort"),
                        cwd=ROOT / "frontend",
                        env=env,
                        stdout=vite_log,
                        stderr=vite_log,
                    )
                )
                wait_ready("http://127.0.0.1:18100/api/health", processes)
                wait_ready(env["TEST_BASE_URL"], processes)
                processes.append(
                    subprocess.Popen(
                        [sys.executable, "-m", "backend.dispatcher"],
                        cwd=ROOT,
                        env=env,
                        stdout=dispatcher_log,
                        stderr=dispatcher_log,
                    )
                )
                result = subprocess.run(
                    [
                        node,
                        str(ROOT / "frontend/node_modules/@playwright/test/cli.js"),
                        "test",
                        "e2e/accounts-real.spec.ts",
                        *(["--grep", args.grep] if args.grep else []),
                    ],
                    cwd=ROOT / "frontend",
                    env=env,
                )
                return result.returncode
            finally:
                for process in reversed(processes):
                    stop(process)


if __name__ == "__main__":
    raise SystemExit(main())
