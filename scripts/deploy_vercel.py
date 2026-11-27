"""Publish the frontend and reconcile its HTTPS origin with the local PostgreSQL backend."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import demo  # noqa: E402

FRONTEND = ROOT / "frontend"


def vercel(*args, environment=None):
    npx = shutil.which("npx.cmd" if os.name == "nt" else "npx")
    if not npx:
        raise RuntimeError("Install Node.js/npm before deploying.")
    command = (["cmd.exe", "/c"] if os.name == "nt" else []) + [
        npx,
        "--yes",
        "vercel@66.6.0",
        *args,
    ]
    result = subprocess.run(command, cwd=FRONTEND, env=environment, capture_output=True, text=True)
    if result.returncode:
        try:
            payload = json.loads(result.stdout)
            blocked = payload.get("deployment", {}).get("blocked", {}).get("blockCode")
        except (ValueError, AttributeError):
            blocked = None
        if blocked == "TEAM_ACCESS_REQUIRED":
            raise RuntimeError(
                "Vercel rejected the commit author (TEAM_ACCESS_REQUIRED). "
                "Commit your changes with your verified Git identity and ensure it has project "
                "access. See https://vercel.com/docs/deployments/troubleshoot-project-collaboration"
            )
        # CLI output can contain account credentials; keep it out of deployment logs.
        raise RuntimeError("Vercel command failed. Check `npx vercel whoami` and the project link.")
    return result.stdout


def validate_upload(inputs):
    for entry in inputs["files"]:
        parts = PurePosixPath(entry["path"].replace("\\", "/")).parts
        if any(
            part.startswith(".env")
            or part
            in {"..", ".git", ".vercel", "artifacts", "backups", "data", "logs", "node_modules"}
            for part in parts
        ):
            raise RuntimeError("Private or generated data appeared in the Vercel upload.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restart-backend", action="store_true")
    args = parser.parse_args()
    os.chdir(ROOT)
    if not (FRONTEND / ".vercel/project.json").is_file():
        raise RuntimeError("Run `npx vercel login` and link the frontend project first.")
    vercel("whoami")
    if args.restart_backend:
        demo.start(backend_only=True)
    backend = demo.frontend_origin((ROOT / "logs/demo/backend-url.txt").read_text().strip())
    demo.wait_public(backend)
    environment = {**os.environ, "BACKEND_ORIGIN": backend}
    vercel(
        "env",
        "add",
        "BACKEND_ORIGIN",
        "--environment",
        "production",
        "--value",
        backend,
        "--no-sensitive",
        "--yes",
        "--force",
        environment=environment,
    )
    # Confirm the upload excludes credentials and only contains frontend sources.
    inputs = json.loads(vercel("deploy", "--dry", "--json", environment=environment))
    validate_upload(inputs)
    print("Publishing the Vercel frontend...", flush=True)
    result = json.loads(
        vercel(
            "deploy",
            "--prod",
            "--yes",
            "--build-env",
            "BACKEND_ORIGIN=" + backend,
            "--json",
            environment=environment,
        )
    )
    if result.get("status") != "ok" or result["deployment"]["readyState"] != "READY":
        raise RuntimeError("Vercel deployment is not ready; inspect the project dashboard.")
    origin = demo.configure_frontend(result["deployment"]["productionUrl"])
    demo.wait_public(origin)
    path = ROOT / "logs/vercel"
    path.mkdir(parents=True, exist_ok=True)
    (path / "url.txt").write_text(origin + "\n", encoding="utf-8")
    print(json.dumps({"url": origin, "backend_origin": backend, "status": "ready"}))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(f"Vercel deployment failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
