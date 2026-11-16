"""One command starts ML, API, outbox worker and Vite on Windows/Linux."""

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--detach", action="store_true")
    p.add_argument("--stop", action="store_true")
    a = p.parse_args()
    os.chdir(ROOT)
    pidfile = ROOT / ".local-pids.json"
    if a.stop:
        if not pidfile.exists():
            return
        for entry in json.loads(pidfile.read_text()):
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/PID", str(entry["pid"]), "/T", "/F"], capture_output=True
                    )
                else:
                    os.kill(entry["pid"], signal.SIGTERM)
            except OSError:
                pass
        pidfile.unlink(missing_ok=True)
        print("Stopped SafeSpace local processes.")
        return
    for port in (8000, 8001, 5173):
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                raise SystemExit(f"Port {port} already in use. Stop the existing instance first.")
    if not (ROOT / ".env").exists():
        import secrets

        config = (
            (ROOT / "config/.env.example")
            .read_text()
            .replace("replace-with-random-local-service-token", secrets.token_urlsafe(32))
        )
        (ROOT / ".env").write_text(config)
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONUTF8": "1"}
    children = []
    child_names = []
    (ROOT / "logs").mkdir(exist_ok=True)

    def launch(name, cmd, cwd=ROOT):
        stream = open(ROOT / "logs" / f"{name}.log", "a", encoding="utf-8")
        options = (
            {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
            if os.name == "nt"
            else {"start_new_session": True}
        )
        process = subprocess.Popen(
            cmd, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT, **options
        )
        children.append(process)
        child_names.append(name)
        pidfile.write_text(
            json.dumps([{"pid": x.pid, "name": n} for x, n in zip(children, child_names)])
        )
        return process

    def wait_url(url, timeout=60):
        until = time.time() + timeout
        while time.time() < until:
            if any(c.poll() is not None for c in children):
                raise RuntimeError("A service exited. See logs/.")
            try:
                with urllib.request.urlopen(url, timeout=2) as r:
                    if r.status == 200:
                        return
            except Exception:
                time.sleep(0.5)
        raise RuntimeError(f"Service not ready: {url}. See logs/.")

    try:
        launch(
            "ml",
            [
                sys.executable,
                "-m",
                "uvicorn",
                "ml_service.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8001",
            ],
        )
        wait_url("http://127.0.0.1:8001/health")
        subprocess.run([sys.executable, "scripts/init_db.py"], env=env, check=True)
        launch(
            "api",
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.api:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
            ],
        )
        launch("dispatcher", [sys.executable, "-m", "backend.dispatcher"])
        launch("account-mailer", [sys.executable, "-m", "backend.account_mail"])
        import shutil

        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        cmd = ["cmd.exe", "/c", npm, "run", "dev"] if os.name == "nt" else [npm, "run", "dev"]
        launch("web", cmd, ROOT / "frontend")
        wait_url("http://127.0.0.1:8000/api/health")
        wait_url("http://127.0.0.1:5173")
        print("SafeSpace ready: http://localhost:5173 | API: http://localhost:8000/docs")
        if a.detach:
            return
        print("Ctrl+C stops all services.")
        while all(c.poll() is None for c in children):
            time.sleep(1)
    finally:
        if not a.detach or sys.exc_info()[0]:
            for c in children:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/PID", str(c.pid), "/T", "/F"], capture_output=True
                    )
                else:
                    c.terminate()
            pidfile.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
