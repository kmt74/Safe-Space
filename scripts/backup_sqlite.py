"""Create, encrypt, verify, and upload an SQLite online backup."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlite_backup import check, copy_database

NAME = re.compile(r"^safespace-sqlite-(\d{8}T\d{6}Z)-([a-f0-9]{8})\.db\.age$")


def run(command: list[str]) -> subprocess.CompletedProcess:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        detail = (result.stderr or "").strip()
        raise RuntimeError(
            f"Command failed ({result.returncode}): {Path(command[0]).name}: {detail[-1200:]}"
        )
    return result


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--remote", required=True, help="Dedicated rclone directory")
    parser.add_argument("--retention-days", type=int, default=30)
    args = parser.parse_args()

    recipient = os.getenv("AGE_RECIPIENT", "").strip()
    identity = os.getenv("AGE_IDENTITY_FILE", "").strip()
    if not recipient or not identity:
        parser.error(
            "Set AGE_RECIPIENT and AGE_IDENTITY_FILE in the scheduler's secret environment"
        )
    identity_path = Path(identity).expanduser().resolve()
    if not identity_path.is_file():
        parser.error("AGE_IDENTITY_FILE must point to a readable age identity file")
    if args.retention_days < 1 or ":" not in args.remote:
        parser.error("Use retention-days >= 1 and a configured rclone remote directory")
    for executable in ("age", "rclone"):
        if not shutil.which(executable):
            parser.error(f"Required executable not found: {executable}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    filename = f"safespace-sqlite-{stamp}-{os.urandom(4).hex()}.db.age"
    encrypted = args.output_dir / filename
    manifest_path = encrypted.with_suffix(encrypted.suffix + ".json")
    completed = False
    with tempfile.TemporaryDirectory(prefix="safespace-sqlite-backup-") as temp_dir:
        plain = Path(temp_dir) / "database.db"
        restored = Path(temp_dir) / "verified.db"
        try:
            copy_report = copy_database(args.source, plain)
            run(["age", "-e", "-r", recipient, "-o", str(encrypted), str(plain)])
            run(["age", "-d", "-i", str(identity_path), "-o", str(restored), str(encrypted)])
            if sha256(plain) != sha256(restored):
                raise RuntimeError("Decrypted backup does not match the SQLite online backup")
            with sqlite3.connect(restored.as_uri() + "?mode=ro", uri=True) as connection:
                check(connection)
                revision = connection.execute(
                    "SELECT version_num FROM alembic_version"
                ).fetchone()[0]

            remote_file = f"{args.remote.rstrip('/')}/{filename}"
            run(["rclone", "copyto", str(encrypted), remote_file])
            run(["rclone", "check", "--download", str(encrypted), remote_file])
            manifest = {
                "created_at_utc": datetime.now(UTC).isoformat(),
                "artifact": filename,
                "sha256": sha256(encrypted),
                "bytes": encrypted.stat().st_size,
                "format": "SQLite online backup encrypted with age",
                "revision": revision,
                "remote": args.remote,
                "counts": copy_report["counts"],
                "verification": [
                    "age decrypt/hash match",
                    "SQLite integrity and foreign keys",
                    "rclone remote content check",
                ],
            }
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            remote_manifest = f"{remote_file}.json"
            run(["rclone", "copyto", str(manifest_path), remote_manifest])
            run(["rclone", "check", "--download", str(manifest_path), remote_manifest])

            cutoff = datetime.now(UTC) - timedelta(days=args.retention_days)
            entries = json.loads(
                run(["rclone", "lsjson", "--recursive", "--files-only", args.remote]).stdout
            )
            remote_names = {entry.get("Name", "") for entry in entries}
            for entry in entries:
                match = NAME.fullmatch(entry.get("Name", ""))
                if not match:
                    continue
                created = datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(
                    tzinfo=UTC
                )
                if created < cutoff:
                    run(["rclone", "deletefile", f"{args.remote.rstrip('/')}/{entry['Name']}"])
                    sidecar = f"{entry['Name']}.json"
                    if sidecar in remote_names:
                        run(["rclone", "deletefile", f"{args.remote.rstrip('/')}/{sidecar}"])

            for old in args.output_dir.glob("safespace-sqlite-*.db.age"):
                match = NAME.fullmatch(old.name)
                created = (
                    datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
                    if match
                    else None
                )
                if created and created < cutoff:
                    old.unlink()
                    old.with_suffix(old.suffix + ".json").unlink(missing_ok=True)
            print(json.dumps(manifest, indent=2))
            completed = True
        finally:
            if not completed:
                encrypted.unlink(missing_ok=True)
                manifest_path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        print(f"backup failed: {exc}", file=sys.stderr)
        sys.exit(1)
