"""Read-only database operations checks for health, backup age, and optional ops snapshot."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from http.cookiejar import CookieJar
from pathlib import Path

from alembic.script import ScriptDirectory


def source_revision() -> str:
    """Read the source migration head without connecting to an application database."""
    revision = ScriptDirectory(
        str(Path(__file__).resolve().parents[1] / "migrations")
    ).get_current_head()
    if revision is None:
        raise ValueError("No migration head found in this source checkout")
    return revision


def get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        value = json.load(response)
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object from {url}")
    return value


def get_authenticated_ops(base_url: str, email: str, password: str) -> dict:
    parsed = urllib.parse.urlsplit(base_url)
    if parsed.username or parsed.password:
        raise ValueError("Do not embed credentials in the API URL")
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Admin monitoring credentials require HTTPS")

    class SameOriginRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, request, response, code, message, headers, new_url):
            target = urllib.parse.urlsplit(new_url)
            if (target.scheme, target.netloc) != (parsed.scheme, parsed.netloc):
                raise urllib.error.HTTPError(
                    new_url, code, "Cross-origin redirect blocked", headers, response
                )
            return super().redirect_request(request, response, code, message, headers, new_url)

    cookies = CookieJar()
    client = urllib.request.build_opener(
        SameOriginRedirect(), urllib.request.HTTPCookieProcessor(cookies)
    )
    login = urllib.request.Request(
        base_url.rstrip("/") + "/api/auth/login",
        data=json.dumps({"email": email, "password": password}).encode(),
        headers={"Accept": "application/json", "Content-Type": "application/json"},
        method="POST",
    )
    with client.open(login, timeout=10) as response:
        if response.status != 200:
            raise ValueError("Admin login failed")
    with client.open(base_url.rstrip("/") + "/api/ops", timeout=10) as response:
        result = json.load(response)
    if not isinstance(result, dict):
        raise ValueError("Operations endpoint returned an invalid response")
    return result


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--api-url", required=True, help="Base API URL, for example https://safe.example"
    )
    parser.add_argument(
        "--backup-dir",
        type=Path,
        required=True,
        help="Directory containing encrypted backup manifests",
    )
    parser.add_argument("--max-backup-age-hours", type=float, default=30)
    parser.add_argument(
        "--backup-remote", help="Configured rclone directory for remote artifact checks"
    )
    parser.add_argument("--require-remote", action="store_true")
    parser.add_argument(
        "--ops-snapshot",
        type=Path,
        help="Optional sanitized JSON exported from authenticated /api/ops",
    )
    parser.add_argument("--max-oldest-job-seconds", type=int, default=900)
    parser.add_argument(
        "--expected-revision",
        default=None,
        help="Expected schema revision; defaults to source head",
    )
    parser.add_argument("--max-db-size-gb", type=float)
    parser.add_argument("--max-active-connections", type=int)
    parser.add_argument("--admin-email-env", default="DB_MONITOR_ADMIN_EMAIL")
    parser.add_argument("--admin-password-env", default="DB_MONITOR_ADMIN_PASSWORD")
    parser.add_argument("--require-ops", action="store_true")
    parser.add_argument("--alert-webhook-env", default="DB_ALERT_WEBHOOK")
    args = parser.parse_args()
    if args.expected_revision is None:
        args.expected_revision = source_revision()
    if args.max_backup_age_hours <= 0 or args.max_oldest_job_seconds < 0:
        parser.error("Monitoring age and job thresholds must be positive")
    if args.max_db_size_gb is not None and args.max_db_size_gb <= 0:
        parser.error("--max-db-size-gb must be positive")
    if args.max_active_connections is not None and args.max_active_connections < 1:
        parser.error("--max-active-connections must be positive")
    started = time.monotonic()
    checks: dict[str, object] = {}
    failures: list[str] = []
    try:
        health = get_json(args.api_url.rstrip("/") + "/api/health")
        checks["api_health"] = health.get("status")
        if health.get("status") != "ok":
            failures.append("API health is not ok")
    except (OSError, ValueError, urllib.error.URLError) as exc:
        checks["api_health"] = "unreachable"
        failures.append(f"API health check failed: {type(exc).__name__}")

    manifests = sorted(
        args.backup_dir.glob("safespace-*.age.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    latest = None
    if manifests:
        try:
            latest = json.loads(manifests[0].read_text(encoding="utf-8"))
            backup_time = datetime.fromisoformat(latest["created_at_utc"].replace("Z", "+00:00"))
            age_hours = (datetime.now(UTC) - backup_time.astimezone(UTC)).total_seconds() / 3600
            artifact = args.backup_dir / latest["artifact"]
            checks["backup_age_hours"] = round(age_hours, 2)
            checks["backup_manifest"] = "present"
            if (
                artifact.name != latest["artifact"]
                or not artifact.is_file()
                or artifact.stat().st_size != latest.get("bytes")
            ):
                failures.append("Latest encrypted backup is missing or has a size mismatch")
            elif file_sha256(artifact) != latest.get("sha256"):
                failures.append("Latest encrypted backup hash does not match its manifest")
            if age_hours > args.max_backup_age_hours:
                failures.append("Latest verified backup is too old")
            if args.backup_remote:
                if not shutil.which("rclone"):
                    failures.append("rclone is required to check the remote backup")
                else:
                    result = subprocess.run(
                        ["rclone", "lsjson", "--recursive", "--files-only", args.backup_remote],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if result.returncode:
                        failures.append("Remote backup listing failed")
                    else:
                        entries = json.loads(result.stdout)
                        remote_entries = {entry.get("Name"): entry for entry in entries}
                        remote_artifact = remote_entries.get(latest["artifact"])
                        remote_manifest = remote_entries.get(f"{latest['artifact']}.json")
                        if latest.get("remote") != args.backup_remote:
                            failures.append("Latest backup manifest points to a different remote")
                        if not remote_artifact or not remote_manifest:
                            failures.append("Latest backup or manifest is missing from the remote")
                        elif int(remote_artifact.get("Size", -1)) != int(latest.get("bytes", -2)):
                            failures.append(
                                "Remote encrypted backup size does not match local artifact"
                            )
            elif args.require_remote:
                failures.append("A remote backup directory is required")
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            failures.append("Latest backup manifest is invalid")
            checks["backup_manifest"] = "invalid"
    else:
        failures.append("No encrypted backup manifest found")
        checks["backup_manifest"] = "missing"

    admin_email = os.getenv(args.admin_email_env, "").strip()
    admin_password = os.getenv(args.admin_password_env, "")
    ops = None
    if bool(admin_email) != bool(admin_password):
        failures.append("Both monitoring admin environment variables must be configured")
    elif admin_email and admin_password:
        try:
            ops = get_authenticated_ops(args.api_url, admin_email, admin_password)
        except (OSError, ValueError, urllib.error.URLError, json.JSONDecodeError) as exc:
            failures.append(f"Authenticated operations check failed: {type(exc).__name__}")
            ops = None
    elif args.ops_snapshot:
        try:
            ops = json.loads(args.ops_snapshot.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            failures.append("Operations snapshot is invalid")
            ops = None
    else:
        ops = None
        if args.require_ops:
            failures.append("Admin credentials or an operations snapshot are required")

    if ops:
        checks["pending_analysis"] = ops.get("pending_analysis")
        checks["expired_worker_leases"] = ops.get("expired_worker_leases")
        checks["oldest_active_job_seconds"] = ops.get("oldest_active_job_seconds")
        if int(ops.get("expired_worker_leases", 0)) > 0:
            failures.append("Expired worker leases detected")
        oldest = ops.get("oldest_active_job_seconds")
        if oldest is not None and float(oldest) > args.max_oldest_job_seconds:
            failures.append("Oldest active job exceeds configured threshold")
        database = ops.get("database") or {}
        checks["database_revision"] = database.get("revision")
        checks["database_size_bytes"] = database.get("size_bytes")
        checks["sqlite_wal_bytes"] = database.get("wal_bytes")
        checks["active_connections"] = database.get("active_connections")
        checks["deadlocks"] = database.get("deadlocks")
        checks["wal_bytes_generated"] = database.get("wal_bytes_generated")
        checks["wal_buffers_full"] = database.get("wal_buffers_full")
        if database.get("revision") != args.expected_revision:
            failures.append("Database revision does not match the configured release revision")
        max_size = args.max_db_size_gb
        if max_size is not None and database.get("size_bytes") is not None:
            if int(database["size_bytes"]) > max_size * 1024**3:
                failures.append("Database size exceeds configured threshold")
        max_connections = args.max_active_connections
        if max_connections is not None and database.get("active_connections") is not None:
            if int(database["active_connections"]) > max_connections:
                failures.append("Active database connections exceed configured threshold")

    report = {
        "status": "fail" if failures else "ok",
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "duration_seconds": round(time.monotonic() - started, 3),
        "checks": checks,
        "failures": failures,
    }
    print(json.dumps(report, indent=2))
    if failures:
        webhook = os.getenv(args.alert_webhook_env, "").strip()
        if webhook:
            payload = urllib.request.Request(
                webhook,
                data=json.dumps(
                    {"text": "Safe-Space DB operations check failed", "report": report}
                ).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(payload, timeout=10) as response:
                    if response.status >= 300:
                        raise RuntimeError(f"Alert endpoint returned HTTP {response.status}")
            except (OSError, urllib.error.URLError, RuntimeError):
                return 2
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
