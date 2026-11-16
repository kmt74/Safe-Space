"""Compare direct model inference with the running HTTP inference service."""

import argparse
import asyncio
import csv
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def route(scores, thresholds):
    return "HELD" if any(scores[label] >= thresholds[label] for label in scores) else "PUBLISHED"


def score_diffs(offline, remote):
    return {label: abs(float(offline[label]) - float(remote[label])) for label in offline}


async def check(args):
    from backend.releases import fingerprint
    from backend.schemas import LABELS
    from ml_service import app as service
    from ml_service.app import Input, predict

    if service.settings.ml_mode == "demo":
        raise RuntimeError("Parity requires a real model mode, not demo")
    token = service.settings.ml_service_token
    if not token:
        raise RuntimeError("Set ML_SERVICE_TOKEN to authenticate with the HTTP service")
    headers = {"Authorization": f"Bearer {token}"}

    async with service.app.router.lifespan_context(service.app):
        manifest = service.manifest
        if service.load_error:
            raise RuntimeError(f"Offline model did not load: {service.load_error}")
        with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=args.timeout) as client:
            health = client.get("/health")
            health.raise_for_status()
            remote_health = health.json()
            expected_release = fingerprint(manifest)
            if remote_health.get("release_id") != expected_release:
                raise RuntimeError("HTTP service release differs from the offline model bundle")

            rows = []
            failed = False
            for index, text in enumerate(args.text, start=1):
                payload = {"comment_id": f"parity-{index}", "content_version": 1, "text": text}
                offline_result = predict(Input(**payload))
                response = client.post("/predict", json=payload, headers=headers)
                response.raise_for_status()
                remote_result = response.json()
                if remote_result.get("release_id") != expected_release:
                    raise RuntimeError(
                        "HTTP prediction release differs from the offline model bundle"
                    )
                diffs = score_diffs(offline_result["scores"], remote_result["scores"])
                offline_route = route(offline_result["scores"], manifest["thresholds"])
                remote_route = route(remote_result["scores"], manifest["thresholds"])
                failed |= (
                    max(diffs.values(), default=0) > args.tolerance or offline_route != remote_route
                )
                row = {
                    "text_id": f"text-{index}",
                    "routing_offline": offline_route,
                    "routing_http": remote_route,
                    "max_abs_diff": max(diffs.values(), default=0),
                }
                for label in LABELS:
                    row[f"{label}_offline"] = offline_result["scores"][label]
                    row[f"{label}_http"] = remote_result["scores"][label]
                    row[f"{label}_diff"] = diffs[label]
                rows.append(row)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    fields = ["text_id"]
    for label in LABELS:
        fields.extend((f"{label}_offline", f"{label}_http", f"{label}_diff"))
    fields.extend(("max_abs_diff", "routing_offline", "routing_http"))
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(
        json.dumps(
            {
                "status": "FAIL" if failed else "PASS",
                "release_id": fingerprint(manifest),
                "tolerance": args.tolerance,
                "max_abs_diff": max((row["max_abs_diff"] for row in rows), default=0),
                "output": str(output),
                "rows": len(rows),
            }
        )
    )
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url", required=True, help="ML service base URL, e.g. http://localhost:8001"
    )
    parser.add_argument(
        "--text",
        action="append",
        default=[],
        help="Text to compare; may be supplied more than once",
    )
    parser.add_argument("--file", help="Path to a text file with one sample per line to compare")
    parser.add_argument("--output", default="parity.csv")
    parser.add_argument("--tolerance", type=float, default=1e-4)
    parser.add_argument("--timeout", type=float, default=10)
    args = parser.parse_args()
    if args.tolerance < 0 or args.timeout <= 0:
        parser.error("--tolerance must be non-negative and --timeout must be positive")
    if args.file:
        file_path = Path(args.file)
        if not file_path.exists():
            parser.error(f"File not found: {args.file}")
        with file_path.open(encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s and not s.startswith("#"):
                    args.text.append(s)
    if not args.text:
        parser.error("At least one --text or a non-empty --file must be provided")
    try:
        return asyncio.run(check(args))
    except (httpx.HTTPError, RuntimeError, ValueError, KeyError) as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
