"""Run a PostgreSQL/MiniLM demo behind a temporary HTTPS Cloudflare Quick Tunnel."""

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values, set_key

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env.demo"
FILES = ["production.yml", "ml.yml", "demo.yml"]
CORE = ["postgres", "db-roles", "redis", "ml", "init", "api", "worker", "dispatcher", "web"]


def compose(*args, capture=False, environment=None):
    command = ["docker", "compose", "--project-name", "safespace-demo", "--env-file", str(ENV)]
    env_values = dotenv_values(ENV) if ENV.exists() else {}
    files = ["production.yml", "demo.yml"]
    if env_values.get("ML_MODE", "distilbert") != "baseline":
        files.insert(1, "ml.yml")
    if env_values.get("DEPLOYMENT_MODE") == "vercel":
        files.append("vercel.yml")
    for file in files:
        command.extend(["-f", str(ROOT / "deploy/compose" / file)])
    result = subprocess.run(
        [*command, *args], cwd=ROOT, env=environment, capture_output=capture, text=True
    )
    if result.returncode:
        # Captured commands may contain credentials/configuration: do not echo their output.
        raise RuntimeError("Docker Compose command failed; inspect the demo service logs.")
    return result


def prepare():
    if ENV.exists():
        return
    source = dotenv_values(ROOT / ".env")
    ml_mode = source.get("ML_MODE") or "distilbert"
    if ml_mode not in ("distilbert", "baseline"):
        raise RuntimeError(f"Unsupported ML_MODE={ml_mode}; expected distilbert or baseline.")
    default_primary = "artifacts/current" if ml_mode == "baseline" else "artifacts/minilm-v1/minilm-v1"
    primary = Path(source.get("MODEL_DIR") or default_primary)
    baseline = Path(source.get("ML_FALLBACK_MODEL_DIR") or "artifacts/current")
    for bundle in (primary, baseline):
        if not (bundle / "manifest.json").is_file():
            raise RuntimeError(f"Missing model bundle: {bundle}")
    for bundle, mode in ((primary, ml_mode), (baseline, "baseline")):
        manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get("mode") != mode:
            raise RuntimeError(f"Expected {mode} bundle at {bundle}; check MODEL_DIR in .env")
    if not source.get("GEMINI_API_KEY") or not source.get("GEMINI_MODEL"):
        raise RuntimeError("Configure GEMINI_API_KEY and GEMINI_MODEL in the local .env first.")
    values = {
        "PUBLIC_DOMAIN": "demo-not-ready.example.invalid",
        "ACME_EMAIL": "demo@example.invalid",
        "ML_MODE": ml_mode,
        "MODEL_BUNDLE_DIR": primary.resolve().as_posix(),
        "ML_FALLBACK_ENABLED": "true",
        "FALLBACK_MODEL_BUNDLE_DIR": baseline.resolve().as_posix(),
        "REGISTRATION_ENABLED": "false",
        "DEMO_LOCAL_PORT": "18080",
        "GEMINI_API_KEY": source["GEMINI_API_KEY"],
        "GEMINI_MODEL": source["GEMINI_MODEL"],
        "DEMO_ADMIN_EMAIL": "admin@thraeds.local",
        "DEMO_ADMIN_PASSWORD": secrets.token_urlsafe(24),
    }
    for name in (
        "POSTGRES_PASSWORD",
        "OWNER_DB_PASSWORD",
        "API_DB_PASSWORD",
        "WORKER_DB_PASSWORD",
        "ML_SERVICE_TOKEN",
    ):
        values[name] = secrets.token_hex(32)
    with ENV.open("x", encoding="utf-8") as stream:
        stream.write("# Local demo secrets. Never commit or share this file.\n")
    for name, value in values.items():
        set_key(ENV, name, value)
    ENV.chmod(0o600)


def credentials():
    values = dotenv_values(ENV)
    code = """
import os
from sqlalchemy import select
from backend.auth import password_hash
from backend.db import Session
from backend.models import User
with Session() as db:
    user = db.scalar(select(User).where(User.email == os.environ['DEMO_ADMIN_EMAIL']))
    if user is None:
        db.add(User(email=os.environ['DEMO_ADMIN_EMAIL'], name='Admin', role='admin',
                    password_hash=password_hash(os.environ['DEMO_ADMIN_PASSWORD'])))
        db.commit()
    elif user.role != 'admin':
        raise RuntimeError('Account already exists with another role; nothing changed')
"""
    environment = {
        **os.environ,
        **{key: values[key] for key in ("DEMO_ADMIN_EMAIL", "DEMO_ADMIN_PASSWORD")},
    }
    compose(
        "exec",
        "-T",
        "-e",
        "DEMO_ADMIN_EMAIL",
        "-e",
        "DEMO_ADMIN_PASSWORD",
        "api",
        "python",
        "-c",
        code,
        capture=True,
        environment=environment,
    )
    path = ROOT / "logs/demo/admin.txt"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as stream:
            stream.write(
                f"Email: {values['DEMO_ADMIN_EMAIL']}\nPassword: {values['DEMO_ADMIN_PASSWORD']}\n"
            )
        path.chmod(0o600)
    return path


def wait_public(url):
    until = time.monotonic() + 120
    with httpx.Client(timeout=10) as client:
        while time.monotonic() < until:
            try:
                response = client.get(url + "/api/health")
                response.raise_for_status()
                health = response.json()
                ml_ready = health.get("ml_mode") == "baseline" or health.get(
                    "ml_fallback", {}
                ).get("ready")
                if health.get("registration_enabled") and ml_ready:
                    return
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(2)
    raise RuntimeError("Public HTTPS health did not become ready; the local DB is preserved.")


def frontend_origin(value):
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Frontend origin must be an HTTPS origin without credentials or a path.")
    return "https://" + parsed.netloc


def configure_frontend(value):
    origin = frontend_origin(value)
    set_key(ENV, "FRONTEND_ORIGIN", origin)
    set_key(ENV, "PUBLIC_DOMAIN", origin.removeprefix("https://"))
    compose("up", "-d", "--no-deps", "--wait", "--wait-timeout", "120", "api")
    compose("restart", "web")
    return origin


def start(backend_only=False):
    prepare()
    set_key(ENV, "DEPLOYMENT_MODE", "vercel" if backend_only else "demo")
    if backend_only and not dotenv_values(ENV).get("FRONTEND_ORIGIN"):
        set_key(ENV, "PUBLIC_DOMAIN", "vercel-not-ready.example.invalid")
    compose("config", "--quiet", capture=True)
    print("Building demo images...", flush=True)
    compose("build")
    print("Starting a separate PostgreSQL database and application...", flush=True)
    compose("up", "-d", "--wait", "--wait-timeout", "180", *CORE)
    path = credentials()
    # Recreate explicitly: a new Quick Tunnel URL needs a matching allowed Origin.
    compose("--profile", "share", "up", "-d", "--force-recreate", "--no-deps", "tunnel")
    until = time.monotonic() + 90
    url = None
    while time.monotonic() < until:
        logs = compose("logs", "--no-color", "--tail", "100", "tunnel", capture=True)
        matches = re.findall(r"https://[a-z0-9-]+\.trycloudflare\.com", logs.stdout + logs.stderr)
        if matches:
            url = matches[-1]
            break
        time.sleep(1)
    if not url:
        raise RuntimeError("Quick Tunnel did not return a URL; no data has been deleted.")
    if not backend_only:
        set_key(ENV, "PUBLIC_DOMAIN", url.removeprefix("https://"))
    set_key(ENV, "REGISTRATION_ENABLED", "true")
    compose("up", "-d", "--no-deps", "--wait", "--wait-timeout", "120", "api")
    compose("restart", "web")  # Refresh Nginx's resolved API address after recreation.
    print("Waiting for public HTTPS...", flush=True)
    wait_public(url)
    filename = "backend-url.txt" if backend_only else "url.txt"
    (ROOT / "logs/demo" / filename).write_text(url + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "backend_url" if backend_only else "url": url,
                "admin_credentials_file": str(path),
                "database": "PostgreSQL (separate safespace-demo volume)",
            }
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stop", action="store_true", help="Stop only the demo; preserve DB volumes."
    )
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--backend-only", action="store_true", help="Serve only /api for Vercel.")
    parser.add_argument("--frontend-origin", help="Update the allowed HTTPS frontend origin.")
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.frontend_origin:
        if not ENV.exists():
            raise RuntimeError("Start the backend first.")
        print("Frontend origin: " + configure_frontend(args.frontend_origin))
    elif args.stop or args.status:
        if not ENV.exists():
            raise RuntimeError("No demo has been configured yet.")
        compose(*(["ps"] if args.status else ["--profile", "share", "down"]))
        if args.status:
            values = dotenv_values(ENV)
            print("URL: https://" + values["PUBLIC_DOMAIN"])
    else:
        start(backend_only=args.backend_only)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError) as exc:
        print(f"Demo setup failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
