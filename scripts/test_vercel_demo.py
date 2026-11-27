"""Opt-in public demo smoke: real model/LLM, synthetic account and own-content cleanup.

Uses the existing .env.demo credentials without printing them. Requires npm ci
and an installed Playwright browser. Creates one test account; its posts are
soft-deleted in the test's finally block, preserving moderation audit history.
"""

import argparse
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.demo import frontend_origin  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="https://thraeds.vercel.app")
    parser.add_argument("--spec", choices=("demo-live", "moderation-live"), default="demo-live")
    args = parser.parse_args()
    origin = frontend_origin(args.base_url)
    values = dotenv_values(ROOT / ".env.demo")
    for name in ("DEMO_ADMIN_EMAIL", "DEMO_ADMIN_PASSWORD"):
        if not values.get(name):
            raise RuntimeError(f"Missing {name} in .env.demo")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise RuntimeError("Node/npm is required")
    env = {
        **os.environ,
        "TEST_BASE_URL": origin,
        "DEMO_LIVE_E2E": "1",
        "PLAYWRIGHT_START_SERVER": "0",
        "DEMO_LIVE_ADMIN_EMAIL": values["DEMO_ADMIN_EMAIL"],
        "DEMO_LIVE_ADMIN_PASSWORD": values["DEMO_ADMIN_PASSWORD"],
        "DEMO_LIVE_AUTHOR_PASSWORD": secrets.token_urlsafe(24),
    }
    command = (["cmd.exe", "/c"] if os.name == "nt" else []) + [
        npm,
        "exec",
        "playwright",
        "--",
        "test",
        f"e2e/{args.spec}.spec.ts",
        "--retries=0",
    ]
    return subprocess.run(command, cwd=ROOT / "frontend", env=env).returncode


if __name__ == "__main__":
    raise SystemExit(main())
