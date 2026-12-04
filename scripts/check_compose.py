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
    "demo": ("production.yml", "ml.yml", "demo.yml"),
    "vercel-backend": ("production.yml", "ml.yml", "demo.yml", "vercel.yml"),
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
                "ANTHROPIC_API_KEY",
                "OPENROUTER_API_KEY",
                "POSTGRES_PASSWORD",
                "OWNER_DB_PASSWORD",
                "API_DB_PASSWORD",
                "WORKER_DB_PASSWORD",
            )
        }
    )
    environment.update(
        LLM_PROVIDER="openrouter",
        LLM_MODEL="validation-primary",
        OPENROUTER_OUTPUT_MODE="tool",
        OPENROUTER_REASONING="disabled",
        GEMINI_MODEL="",
        GEMINI_THINKING_LEVEL="minimal",
        LLM_FALLBACK_PROVIDER="anthropic",
        LLM_FALLBACK_MODEL="validation-fallback",
        LLM_TIMEOUT_SECONDS="23",
        LLM_MAX_OUTPUT_TOKENS="2345",
        LLM_CALLS_PER_MINUTE="7",
        LLM_CALLS_PER_DAY="99",
        ML_MODE="baseline",
        ML_FALLBACK_ENABLED="true",
        MAX_COMMENT_CHARS="777",
        PUBLIC_DOMAIN="validation.example.test",
        ACME_EMAIL="ops@example.test",
    )
    for name, files in TOPOLOGIES.items():
        command = ["docker", "compose", "--env-file", os.devnull]
        if name in ("demo", "vercel-backend"):
            command.extend(["--profile", "*"])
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
        if name not in ("integration", "pg-races"):
            services = configuration["services"]
            for service in ("api", "worker", "dispatcher"):
                env = services[service]["environment"]
                for key in (
                    "LLM_PROVIDER",
                    "LLM_MODEL",
                    "OPENROUTER_OUTPUT_MODE",
                    "OPENROUTER_REASONING",
                    "GEMINI_MODEL",
                    "GEMINI_THINKING_LEVEL",
                    "LLM_FALLBACK_PROVIDER",
                    "LLM_FALLBACK_MODEL",
                    "LLM_TIMEOUT_SECONDS",
                    "LLM_MAX_OUTPUT_TOKENS",
                    "LLM_CALLS_PER_MINUTE",
                    "LLM_CALLS_PER_DAY",
                    "ML_MODE",
                    "ML_FALLBACK_ENABLED",
                    "MAX_COMMENT_CHARS",
                ):
                    if str(env.get(key, "")) != environment[key]:
                        raise ValueError(f"{name}/{service}: {key} does not honor env")
            worker = services["worker"]["environment"]
            for key in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY"):
                if worker.get(key) != environment[key]:
                    raise ValueError(f"{name}/worker: missing provider credentials")
            if services["ml"]["environment"]["MAX_COMMENT_CHARS"] != "777":
                raise ValueError(f"{name}/ml: MAX_COMMENT_CHARS differs from API")
            if name in ("production", "demo", "vercel-backend", "sqlite"):
                for service in ("api", "ml", "dispatcher", "init"):
                    env = services[service]["environment"]
                    if any(
                        env.get(key)
                        for key in (
                            "GEMINI_API_KEY",
                            "ANTHROPIC_API_KEY",
                            "OPENROUTER_API_KEY",
                        )
                    ):
                        raise ValueError(f"{name}/{service}: LLM keys belong only to worker")
        if name == "pg-races":
            for service, port in (("api", "18010"), ("ml-proxy", "19011"), ("llm-mock", "19012")):
                published = configuration["services"][service].get("ports", [])
                if len(published) != 1 or str(published[0]["published"]) != port:
                    raise ValueError(
                        f"pg-races/{service}: inherited integration ports must be replaced"
                    )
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
        if name in ("demo", "vercel-backend"):
            services = configuration["services"]
            for service, spec in services.items():
                for port in spec.get("ports", []):
                    if service != "edge" and (
                        service != "web" or port.get("host_ip") != "127.0.0.1"
                    ):
                        raise ValueError(f"demo/{service}: unexpected public origin port")
            if "custom-domain" not in services["edge"].get("profiles", []):
                raise ValueError("demo: Caddy must be disabled without a custom domain")
            if services["tunnel"].get("restart") != "no":
                raise ValueError("demo: a new tunnel URL must be reconciled by the launcher")
            if services["ml"]["build"]["target"] != "transformer":
                raise ValueError("demo: MiniLM requires the transformer runtime")
        print(f"{name}: valid configuration and build/mount paths")


if __name__ == "__main__":
    main()
