"""Validate every deployment topology without starting Docker or reading secrets."""

import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "deploy/compose"
TOPOLOGIES = {
    "sqlite": ("sqlite.yml",),
    "postgres": ("postgres.yml",),
    "production": ("production.yml",),
    "integration": ("test.yml",),
    "pg-races": ("test.yml", "pg-races.yml"),
    "transformer": ("postgres.yml", "ml.yml"),
    "mail": ("mail.yml",),
}


def main():
    environment = os.environ.copy()
    for key in list(environment):
        if key.startswith("COMPOSE_"):
            environment.pop(key)
    for file in COMPOSE.glob("*.yml"):
        for key in re.findall(r"\$\{([A-Z][A-Z0-9_]*)", file.read_text(encoding="utf-8")):
            environment.pop(key, None)
    environment.update(
        {
            key: "validation-only-not-a-real-secret-123456789"
            for key in (
                "ML_SERVICE_TOKEN",
                "GEMINI_API_KEY",
                "POSTGRES_PASSWORD",
                "OWNER_DB_PASSWORD",
                "API_DB_PASSWORD",
                "WORKER_DB_PASSWORD",
            )
        }
    )
    environment.update(
        GEMINI_MODEL="validation-model",
        PUBLIC_DOMAIN="validation.example.test",
        ACME_EMAIL="ops@example.test",
    )
    for name, files in TOPOLOGIES.items():
        command = ["docker", "compose", "--env-file", os.devnull]
        for file in files:
            command.extend(["-f", str(COMPOSE / file)])
        command.extend(["config", "--no-env-resolution", "--format", "json"])
        result = subprocess.run(
            command,
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        configuration = json.loads(result.stdout)
        for service, spec in configuration["services"].items():
            if "build" in spec:
                context = Path(spec["build"]["context"])
                if not (context / spec["build"].get("dockerfile", "Dockerfile")).is_file():
                    raise ValueError(f"{name}/{service}: Dockerfile is missing")
            for volume in spec.get("volumes", []):
                if volume["type"] == "bind" and not Path(volume["source"]).exists():
                    raise ValueError(f"{name}/{service}: bind mount source is missing")
            if name == "production" and service != "edge" and spec.get("ports"):
                raise ValueError(f"production/{service}: private service publishes a host port")
        if name == "production":
            for service in ("worker", "dispatcher", "ml"):
                env = configuration["services"][service].get("environment", {})
                if env.get("SMTP_PASSWORD") or env.get("ACCOUNT_TOKEN_SECRET"):
                    raise ValueError(f"production/{service}: unexpected account credentials")
        print(f"{name}: valid configuration and build/mount paths")


if __name__ == "__main__":
    main()
