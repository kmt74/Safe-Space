"""Read-only database operations checks for health, backup age, and optional ops snapshot."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path


def get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        value = json.load(response)
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object from {url}")
    return value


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
        "--ops-snapshot",
        type=Path,
        help="Optional sanitized JSON exported from authenticated /api/ops",
    )
    parser.add_argument("--max-oldest-job-seconds", type=int, default=900)
    parser.add_argument("--alert-webhook-env", default="DB_ALERT_WEBHOOK")
    args = parser.parse_args()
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
        args.backup_dir.glob("safespace-*.dump.age.json"),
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
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            failures.append("Latest backup manifest is invalid")
            checks["backup_manifest"] = "invalid"
    else:
        failures.append("No encrypted backup manifest found")
        checks["backup_manifest"] = "missing"

    if args.ops_snapshot:
        try:
            ops = json.loads(args.ops_snapshot.read_text(encoding="utf-8"))
            checks["pending_analysis"] = ops.get("pending_analysis")
            checks["expired_worker_leases"] = ops.get("expired_worker_leases")
            checks["oldest_active_job_seconds"] = ops.get("oldest_active_job_seconds")
            if int(ops.get("expired_worker_leases", 0)) > 0:
                failures.append("Expired worker leases detected")
            oldest = ops.get("oldest_active_job_seconds")
            if oldest is not None and float(oldest) > args.max_oldest_job_seconds:
                failures.append("Oldest active job exceeds configured threshold")
        except (OSError, ValueError, AttributeError, json.JSONDecodeError):
            failures.append("Authenticated operations snapshot is invalid")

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
