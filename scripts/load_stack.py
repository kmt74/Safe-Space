"""Create a private load-test clone of running demo images, never its data volumes."""

import argparse
import hashlib
import json
import secrets
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def command(args, timeout=180):
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        # Do not echo generated Compose environments or provider credentials.
        raise RuntimeError(f"Command failed ({result.returncode}): {args[:3]}")
    return result.stdout


def inspect(service):
    return json.loads(command(["docker", "inspect", f"safespace-demo-{service}-1"]))[0]


def compose(directory, *args):
    metadata = json.loads((directory / "metadata.json").read_text())
    if not metadata["project"].startswith("safespace-load-"):
        raise RuntimeError("Refusing to operate on a non-load Compose project")
    return command(
        [
            "docker",
            "compose",
            "-p",
            metadata["project"],
            "-f",
            str(directory / "compose.json"),
            *args,
        ],
        timeout=240,
    )


def prepare(directory, users, comments):
    if directory.exists():
        raise RuntimeError("Use a new report directory; load fixtures are never overwritten")
    directory.mkdir(parents=True)
    snapshots = {name: inspect(name) for name in ("api", "ml", "worker", "dispatcher", "web")}
    project = "safespace-load-" + time.strftime("%Y%m%d-%H%M%S")
    db_passwords = {name: secrets.token_hex(20) for name in ("root", "owner", "api", "worker")}
    bootstrap = directory / "bootstrap.sql"
    bootstrap.write_text(
        (ROOT / "deploy/postgres/bootstrap.sql")
        .read_text(encoding="utf-8")
        .replace("DATABASE safespace ", "DATABASE safespace_load ")
        .replace("\\connect safespace", "\\connect safespace_load"),
        encoding="utf-8",
    )
    services = {
        "postgres": {
            "image": "postgres:16-alpine",
            "environment": {
                "POSTGRES_DB": "safespace_load",
                "POSTGRES_USER": "safespace",
                "POSTGRES_PASSWORD": db_passwords["root"],
            },
            "volumes": ["load_postgres:/var/lib/postgresql/data"],
            "healthcheck": {
                "test": ["CMD-SHELL", "pg_isready -U safespace -d safespace_load"],
                "interval": "3s",
                "retries": 30,
            },
        },
        "redis": {
            "image": "redis:7-alpine",
            "command": ["redis-server", "--appendonly", "yes"],
            "volumes": ["load_redis:/data"],
        },
        "db-roles": {
            "image": "postgres:16-alpine",
            "environment": {
                "PGHOST": "postgres",
                "PGUSER": "safespace",
                "PGDATABASE": "safespace_load",
                "PGPASSWORD": db_passwords["root"],
                "OWNER_DB_PASSWORD": db_passwords["owner"],
                "API_DB_PASSWORD": db_passwords["api"],
                "WORKER_DB_PASSWORD": db_passwords["worker"],
            },
            "volumes": [f"{bootstrap.as_posix()}:/bootstrap.sql:ro"],
            "entrypoint": ["sh", "-c", "psql -v ON_ERROR_STOP=1 -f /bootstrap.sql"],
            "depends_on": {"postgres": {"condition": "service_healthy"}},
        },
    }
    for name in ("api", "ml", "worker", "dispatcher"):
        snap = snapshots[name]
        env = dict(entry.split("=", 1) for entry in snap["Config"]["Env"] if "=" in entry)
        if name != "ml":
            role = "worker" if name == "worker" else "api"
            env["DATABASE_URL"] = (
                f"postgresql+psycopg://ss_{role}:{db_passwords[role]}@postgres:5432/safespace_load"
            )
            env["WORKER_DATABASE_URL"] = env["DATABASE_URL"] if name == "worker" else ""
            env["REDIS_URL"] = "redis://redis:6379/0"
            # Keep the real provider but bound the separate sample budget.
            env["LLM_CALLS_PER_DAY"] = "6"
            env["JOB_MAX_ATTEMPTS"] = "1"
            env["ALLOWED_ORIGINS"] = "https://load.example.test"
        mounts = [
            f"{m['Source']}:{m['Destination']}:ro"
            for m in snap["Mounts"]
            if m["Destination"] in ("/models", "/fallback-models")
        ]
        services[name] = {
            "image": snap["Image"],
            "environment": env,
            "command": snap["Config"]["Cmd"],
            "volumes": mounts,
            "logging": {"driver": "json-file", "options": {"max-size": "5m", "max-file": "2"}},
        }
    init_env = dict(services["api"]["environment"])
    init_env["DATABASE_URL"] = (
        f"postgresql+psycopg://ss_owner:{db_passwords['owner']}@postgres:5432/safespace_load"
    )
    services["init"] = {
        "image": snapshots["api"]["Image"],
        "environment": init_env,
        "volumes": services["api"]["volumes"]
        + [f"{(ROOT / 'scripts/seed_load.py').as_posix()}:/app/seed_load.py:ro"],
        "command": ["python", "scripts/init_db.py"],
    }
    proxy = directory / "nginx.conf"
    proxy.write_text(
        "server { listen 80; root /usr/share/nginx/html; index index.html; "
        "location /api/ { proxy_pass http://api:8000; proxy_set_header Host $host; "
        "proxy_set_header X-Forwarded-For $http_x_load_client_ip; "
        "proxy_set_header X-Forwarded-Proto https; proxy_read_timeout 65s; } "
        "location / { try_files $uri $uri/ /index.html; } }",
        encoding="utf-8",
    )
    services["web"] = {
        "image": snapshots["web"]["Image"],
        "ports": ["127.0.0.1:19030:80"],
        "volumes": [f"{proxy.as_posix()}:/etc/nginx/conf.d/default.conf:ro"],
    }
    (directory / "compose.json").write_text(
        json.dumps(
            {
                "services": services,
                "volumes": {"load_postgres": {}, "load_redis": {}},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    metadata = {
        "project": project,
        "base": "http://127.0.0.1:19030",
        "commit": command(["git", "rev-parse", "HEAD"]).strip(),
        "images": {name: snap["Image"] for name, snap in snapshots.items()},
        "limits": {
            key: value
            for key, value in services["api"]["environment"].items()
            if key.startswith(
                ("SUBMISSION_", "PENDING_", "ML_MAX_", "ML_CALLS_", "LLM_MAX_", "LLM_CALLS_")
            )
        },
        "docker": command(["docker", "info", "--format", "{{.NCPU}} CPUs; {{.MemTotal}} bytes"]),
        "users": users,
        "comments": comments,
        "scope": "isolated same-host loopback; synthetic per-VU IP at private proxy; preseeded sessions; no Vercel/tunnel latency",
    }
    (directory / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    start(directory)
    refresh_web(directory)
    print(json.dumps(metadata, indent=2))


def start(directory):
    metadata = json.loads((directory / "metadata.json").read_text())
    for args in (
        ("up", "-d", "--wait", "postgres", "redis", "ml"),
        ("run", "--rm", "db-roles"),
        ("run", "--rm", "--no-deps", "init"),
    ):
        compose(directory, *args)
    fixtures = compose(
        directory,
        "run",
        "--rm",
        "--no-deps",
        "init",
        "python",
        "/app/seed_load.py",
        "--users",
        str(metadata["users"]),
        "--comments",
        str(metadata["comments"]),
    )
    # Synthetic session credentials and provider environment stay in ignored local artifacts.
    (directory / "fixtures.json").write_text(fixtures, encoding="utf-8")
    compose(directory, "up", "-d", "api", "worker", "dispatcher", "web")


def refresh_web(directory):
    command(
        [
            "node",
            str(ROOT / "frontend/node_modules/typescript/bin/tsc"),
            "-b",
            str(ROOT / "frontend"),
        ]
    )
    command(
        [
            "node",
            str(ROOT / "frontend/node_modules/vite/bin/vite.js"),
            "build",
            str(ROOT / "frontend"),
        ]
    )
    config_path = directory / "compose.json"
    config = json.loads(config_path.read_text())
    web = config["services"]["web"]
    web["volumes"] = [v for v in web["volumes"] if ":/usr/share/nginx/html:" not in v]
    web["volumes"].append(f"{(ROOT / 'frontend/dist').as_posix()}:/usr/share/nginx/html:ro")
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    metadata_path = directory / "metadata.json"
    metadata = json.loads(metadata_path.read_text())
    metadata["frontend_index_sha256"] = hashlib.sha256(
        (ROOT / "frontend/dist/index.html").read_bytes()
    ).hexdigest()
    metadata["frontend_source_commit"] = command(["git", "rev-parse", "HEAD"]).strip()
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    compose(directory, "up", "-d", "--force-recreate", "web")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "start", "refresh-web", "stop"])
    parser.add_argument("--directory", required=True)
    parser.add_argument("--users", type=int, default=400)
    parser.add_argument("--comments", type=int, default=1500)
    args = parser.parse_args()
    directory = Path(args.directory).resolve()
    if not directory.is_relative_to(ROOT / "logs/evaluation"):
        parser.error("Load artifacts must live inside this repository's ignored logs/evaluation")
    if args.action == "prepare":
        prepare(directory, args.users, args.comments)
    elif args.action == "start":
        start(directory)
    elif args.action == "refresh-web":
        refresh_web(directory)
    else:
        print(compose(directory, "stop"))
