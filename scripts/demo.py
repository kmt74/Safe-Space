"""Run a PostgreSQL demo with the AI configuration selected in env."""

import argparse
import io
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
from dotenv import dotenv_values
from dotenv import set_key as dotenv_set_key
from dotenv.parser import parse_stream

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.brief_config import validate_provider_settings
from backend.config import Settings
from backend.ml_modes import normalize_ml_mode

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env.demo"
FILES = ["production.yml", "ml.yml", "demo.yml"]
CORE = ["postgres", "db-roles", "redis", "ml", "init", "api", "worker", "dispatcher", "web"]
LLM_CREDENTIALS = ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY")


def llm_credentials():
    """Load private credentials at launch time; never copy them into .env.demo."""
    private = dotenv_values(ROOT / ".env")
    return {name: os.environ.get(name, private.get(name) or "") for name in LLM_CREDENTIALS}


def remove_llm_credentials(path):
    """Remove legacy copied API keys while preserving unrelated settings and comments."""
    with Path(path).open("r+", encoding="utf-8", newline="") as stream:
        original = stream.read()
        bindings = list(parse_stream(io.StringIO(original)))
        if any(binding.error for binding in bindings):
            raise ValueError("Invalid demo env syntax; API keys were not removed.")
        updated = "".join(
            binding.original.string for binding in bindings if binding.key not in LLM_CREDENTIALS
        )
        if updated != original:
            stream.seek(0)
            stream.write(updated)
            stream.truncate()


def set_key(path, key, value):
    try:
        return dotenv_set_key(path, key, value)
    except PermissionError as exc:
        if getattr(exc, "winerror", None) not in (5, 32):
            raise
        # Windows editors may allow writes while holding a handle that prevents rename.
        # Keep the original file/ACL and let its write permission govern this fallback.
        quoted = value.replace("'", "\\'")
        line = f"{key}='{quoted}'\n"
        with Path(path).open("r+", encoding="utf-8", newline="") as stream:
            original = stream.read()
            bindings = list(parse_stream(io.StringIO(original)))
            updated = "".join(
                line if binding.key == key else binding.original.string for binding in bindings
            )
            if not any(binding.key == key for binding in bindings):
                updated += ("" if not updated or updated.endswith("\n") else "\n") + line
            stream.seek(0)
            stream.write(updated)
            stream.truncate()
        return True, key, value


def compose(*args, capture=False, environment=None):
    command = ["docker", "compose", "--project-name", "safespace-demo", "--env-file", str(ENV)]
    files = FILES.copy()
    if ENV.exists() and dotenv_values(ENV).get("DEPLOYMENT_MODE") == "vercel":
        files.append("vercel.yml")
    for file in files:
        command.extend(["-f", str(ROOT / "deploy/compose" / file)])
    result = subprocess.run(
        [*command, *args],
        cwd=ROOT,
        env={**os.environ, **llm_credentials(), **(environment or {})},
        capture_output=capture,
        text=True,
    )
    if result.returncode:
        # Captured commands may contain credentials/configuration: do not echo their output.
        raise RuntimeError("Docker Compose command failed; inspect the demo service logs.")
    return result


def ai_environment(env_file=None):
    """Read native settings once; translate only host paths for Docker mounts."""
    env_file = env_file or ROOT / ".env"
    runtime = Settings(
        _env_file=env_file,
        **{name.lower(): value for name, value in llm_credentials().items()},
    )
    validate_provider_settings(runtime)
    if runtime.llm_provider == "demo":
        raise ValueError("Public demo requires a real LLM_PROVIDER and its model/API key.")
    source = {**dotenv_values(env_file), **os.environ}
    values = {}
    for name, value in runtime.model_dump().items():
        if name.upper() in LLM_CREDENTIALS:
            continue
        if name.startswith(("ml_", "llm_", "gemini_", "anthropic_", "openrouter_")) or name in (
            "job_max_attempts",
            "job_lease_seconds",
            "max_comment_chars",
            "prediction_cache_seconds",
            "brief_timing_enabled",
        ):
            values[name.upper()] = str(value).lower() if isinstance(value, bool) else str(value)
    bundles = [("MODEL_BUNDLE_DIR", runtime.model_dir, runtime.ml_mode)]
    if runtime.ml_fallback_enabled:
        if runtime.ml_mode != "transformer":
            raise ValueError("ML_FALLBACK_ENABLED requires ML_MODE=transformer.")
        bundles.append(("FALLBACK_MODEL_BUNDLE_DIR", runtime.ml_fallback_model_dir, "baseline"))
    for key, native_path, mode in bundles:
        bundle = Path(source.get(key) or native_path)
        if not bundle.is_absolute():
            bundle = ROOT / bundle
        if mode == "demo":
            raise ValueError("Public demo requires ML_MODE=baseline or transformer.")
        if not (bundle / "manifest.json").is_file():
            raise RuntimeError(f"Missing model bundle: {bundle}")
        manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
        if normalize_ml_mode(manifest.get("mode")) != mode:
            raise RuntimeError(f"Expected {mode} bundle at {bundle}; check {key}/MODEL_DIR.")
        values[key] = bundle.resolve().as_posix()
    # Container paths and networking are supplied by Compose, not native settings.
    for key in ("MODEL_DIR", "ML_FALLBACK_MODEL_DIR", "ML_URL", "ML_SERVICE_TOKEN"):
        values.pop(key, None)
    if not runtime.ml_fallback_enabled:
        fallback = Path(source.get("FALLBACK_MODEL_BUNDLE_DIR") or runtime.ml_fallback_model_dir)
        if not fallback.is_absolute():
            fallback = ROOT / fallback
        values["FALLBACK_MODEL_BUNDLE_DIR"] = fallback.resolve().as_posix()
    return values


def prepare(sync_ai=False):
    if ENV.exists() and not sync_ai:
        ai_environment(ENV)  # Check the deployed selection without overwriting it.
        remove_llm_credentials(ENV)
        return
    ai_values = ai_environment()
    if ENV.exists():
        remove_llm_credentials(ENV)
        for name, value in ai_values.items():
            set_key(ENV, name, value)
        return
    values = {
        "PUBLIC_DOMAIN": "demo-not-ready.example.invalid",
        "ACME_EMAIL": "demo@example.invalid",
        **ai_values,
        "REGISTRATION_ENABLED": "false",
        "DEMO_LOCAL_PORT": "18080",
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
                fallback = health.get("ml_fallback", {})
                if health.get("registration_enabled") and (
                    not fallback.get("enabled") or fallback.get("ready")
                ):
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
    parser.add_argument(
        "--sync-ai-env",
        action="store_true",
        help="Copy AI settings, excluding API keys, to .env.demo without changing DB/admin secrets or starting services.",
    )
    parser.add_argument("--backend-only", action="store_true", help="Serve only /api for Vercel.")
    parser.add_argument("--frontend-origin", help="Update the allowed HTTPS frontend origin.")
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.sync_ai_env:
        prepare(sync_ai=True)
        print("AI configuration synced to .env.demo; restart the backend to apply it.")
    elif args.frontend_origin:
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
