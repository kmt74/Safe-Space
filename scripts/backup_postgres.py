"""Create, encrypt, verify, and upload an isolated PostgreSQL custom-format backup.

Requires Docker Compose, age, rclone, and an age identity available to the job.
The job never prints environment values or database credentials.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

NAME = re.compile(r"^safespace-(\d{8}T\d{6}Z)-([a-f0-9]{8})\.dump\.age$")


def run(command: list[str], *, capture: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(command, capture_output=capture, text=True, check=False)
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


def upload_and_verify(path: Path, remote_dir: str) -> None:
    run(["rclone", "copyto", str(path), f"{remote_dir.rstrip('/')}/{path.name}"])
    # check compares directories. Restrict the comparison to this upload.
    run(
        [
            "rclone",
            "check",
            "--download",
            "--one-way",
            "--include",
            f"/{path.name}",
            str(path.parent),
            remote_dir,
        ]
    )


def compose_prefix(args: argparse.Namespace) -> list[str]:
    command = ["docker", "compose"]
    if args.env_file:
        command += ["--env-file", str(args.env_file)]
    if args.project:
        command += ["--project-name", args.project]
    for compose_file in args.compose_file:
        command += ["--file", str(compose_file)]
    return command


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose-file", action="append", type=Path, required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument(
        "--output-dir", type=Path, required=True, help="Encrypted local staging directory"
    )
    parser.add_argument(
        "--remote", required=True, help="Dedicated rclone directory, e.g. remote:safespace/prod-db"
    )
    parser.add_argument("--database", default="safespace")
    parser.add_argument("--service", default="postgres")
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
    if args.retention_days < 1 or not args.remote or ":" not in args.remote:
        parser.error("Use retention-days >= 1 and a configured rclone remote directory")
    for executable in ("docker", "age", "rclone"):
        if not shutil.which(executable):
            parser.error(f"Required executable not found: {executable}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    nonce = os.urandom(4).hex()
    filename = f"safespace-{stamp}-{nonce}.dump.age"
    encrypted = args.output_dir / filename
    container_dump = f"/tmp/{filename[:-4]}"
    prefix = compose_prefix(args)
    dump_created = False
    completed = False

    with tempfile.TemporaryDirectory(prefix="safespace-db-backup-") as temp_dir:
        temp = Path(temp_dir)
        plain = temp / "database.dump"
        restored = temp / "verified.dump"
        manifest_path = encrypted.with_suffix(encrypted.suffix + ".json")
        try:
            dump_created = True
            run(
                prefix
                + [
                    "exec",
                    "-T",
                    args.service,
                    "pg_dump",
                    "-U",
                    "safespace",
                    "-Fc",
                    "-f",
                    container_dump,
                    args.database,
                ]
            )
            run(prefix + ["cp", f"{args.service}:{container_dump}", str(plain)])
            if not plain.is_file() or plain.stat().st_size < 1024:
                raise RuntimeError("pg_dump output is missing or unexpectedly small")

            run(["age", "-e", "-r", recipient, "-o", str(encrypted), str(plain)])
            run(["age", "-d", "-i", str(identity_path), "-o", str(restored), str(encrypted)])
            if sha256(plain) != sha256(restored):
                raise RuntimeError("Decrypted backup does not match pg_dump output")
            run(prefix + ["cp", str(restored), f"{args.service}:{container_dump}.verify"])
            run(
                prefix
                + ["exec", "-T", args.service, "pg_restore", "--list", f"{container_dump}.verify"]
            )

            upload_and_verify(encrypted, args.remote)
            manifest = {
                "created_at_utc": datetime.now(UTC).isoformat(),
                "artifact": filename,
                "sha256": sha256(encrypted),
                "bytes": encrypted.stat().st_size,
                "format": "PostgreSQL custom dump encrypted with age",
                "remote": args.remote,
                "verification": [
                    "age decrypt/hash match",
                    "pg_restore --list",
                    "rclone remote content check",
                ],
            }
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            upload_and_verify(manifest_path, args.remote)

            cutoff = datetime.now(UTC) - timedelta(days=args.retention_days)
            listings = json.loads(
                run(["rclone", "lsjson", "--recursive", "--files-only", args.remote]).stdout
            )
            remote_names = {item.get("Name", "") for item in listings}
            for item in listings:
                match = NAME.fullmatch(item.get("Name", ""))
                if not match:
                    continue
                created = datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
                if created < cutoff:
                    run(["rclone", "deletefile", f"{args.remote.rstrip('/')}/{item['Name']}"])
                    sidecar = f"{item['Name']}.json"
                    if sidecar in remote_names:
                        run(["rclone", "deletefile", f"{args.remote.rstrip('/')}/{sidecar}"])

            for old in args.output_dir.glob("safespace-*.dump.age"):
                match = NAME.fullmatch(old.name)
                if (
                    match
                    and datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
                    < cutoff
                ):
                    old.unlink()
                    old.with_suffix(old.suffix + ".json").unlink(missing_ok=True)
            print(json.dumps(manifest, indent=2))
            completed = True
        finally:
            if dump_created:
                run(
                    prefix
                    + [
                        "exec",
                        "-T",
                        args.service,
                        "rm",
                        "-f",
                        container_dump,
                        f"{container_dump}.verify",
                    ],
                    capture=True,
                )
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
