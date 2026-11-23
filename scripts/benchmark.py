"""Measure comment submit-to-routing latency against an isolated evaluation stack."""

import argparse
import csv
import getpass
import json
import math
import os
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx

ROUTED_GROUPS = {"primary_routed", "fallback_routed"}


def percentile(values, fraction=0.95):
    """Nearest-rank percentile; return None when no observations qualify."""
    ordered = sorted(values)
    if not ordered:
        return None
    return round(ordered[max(0, math.ceil(fraction * len(ordered)) - 1)], 3)


def classify(status_code, payload):
    """Classify transport-independent submit outcomes without treating 201 as routed."""
    if status_code != 201:
        return f"http_{status_code}"
    if not isinstance(payload, dict):
        return "invalid_response"

    status = payload.get("status")
    if status == "PENDING_ANALYSIS":
        return "pending_analysis"
    if status == "UNANALYZED":
        return "manual_review"
    if status not in {"PUBLISHED", "HELD"}:
        return "unexpected_status"

    prediction = payload.get("prediction")
    if not isinstance(prediction, dict):
        return "routed_source_unknown"
    if prediction.get("error"):
        return "routed_with_model_error"
    fallback_used = prediction.get("fallback_used")
    if fallback_used is True:
        return "fallback_routed"
    if fallback_used is False:
        return "primary_routed"
    return "routed_source_unknown"


def load_rows(path, count):
    with open(path, encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if "comment_text" not in (reader.fieldnames or []):
            raise ValueError("CSV must contain a comment_text column")
        rows = list(reader)[:count]
    if not rows:
        raise ValueError("CSV contains no benchmark rows")
    if any(not row.get("comment_text", "").strip() for row in rows):
        raise ValueError("CSV contains an empty comment_text value")
    return rows


def run_benchmark(base_url, email, password, rows, concurrency, warmup_count=3):
    with httpx.Client(base_url=base_url, timeout=60) as auth_client:
        response = auth_client.post("/api/auth/login", json={"email": email, "password": password})
        response.raise_for_status()
        cookies = dict(response.cookies)

    local = threading.local()
    clients = []
    clients_lock = threading.Lock()

    def client_for_thread():
        client = getattr(local, "client", None)
        if client is None:
            client = httpx.Client(base_url=base_url, timeout=60, cookies=cookies)
            local.client = client
            with clients_lock:
                clients.append(client)
        return client

    def submit(index_and_row):
        index, row = index_and_row
        started = time.perf_counter()
        try:
            response = client_for_thread().post(
                "/api/comments",
                json={"text": row["comment_text"].strip()},
                headers={"Idempotency-Key": str(uuid.uuid4())},
            )
            elapsed_ms = (time.perf_counter() - started) * 1000
            try:
                payload = response.json()
            except ValueError:
                payload = None
            group = classify(response.status_code, payload)
            prediction = payload.get("prediction") if isinstance(payload, dict) else None
            return {
                "sample": index,
                "elapsed_ms": round(elapsed_ms, 3),
                "http_status": response.status_code,
                "status": payload.get("status") if isinstance(payload, dict) else None,
                "group": group,
                "mode": prediction.get("mode") if isinstance(prediction, dict) else None,
                "fallback_used": (
                    prediction.get("fallback_used") if isinstance(prediction, dict) else None
                ),
            }
        except httpx.RequestError as exc:
            return {
                "sample": index,
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
                "http_status": None,
                "status": None,
                "group": "transport_error",
                "transport_error": type(exc).__name__,
                "mode": None,
                "fallback_used": None,
            }

    warmup_results = []
    try:
        for row in rows[:warmup_count]:
            warmup_results.append(submit((0, row)))
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            results = list(pool.map(submit, enumerate(rows, start=1)))
    finally:
        for client in clients:
            client.close()

    counts = Counter(result["group"] for result in results)
    routed = [result["elapsed_ms"] for result in results if result["group"] in ROUTED_GROUPS]
    primary = [result["elapsed_ms"] for result in results if result["group"] == "primary_routed"]
    fallback = [result["elapsed_ms"] for result in results if result["group"] == "fallback_routed"]
    accepted = [result["elapsed_ms"] for result in results if result["http_status"] == 201]
    return {
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "base_url": base_url,
        "requested_count": len(rows),
        "concurrency": concurrency,
        "warmup_count": len(warmup_results),
        "comment_length_chars": {
            "min": min(len(row["comment_text"].strip()) for row in rows),
            "max": max(len(row["comment_text"].strip()) for row in rows),
            "average": round(sum(len(row["comment_text"].strip()) for row in rows) / len(rows), 1),
        },
        "warmup_outcome_counts": dict(
            sorted(Counter(result["group"] for result in warmup_results).items())
        ),
        "outcome_counts": dict(sorted(counts.items())),
        "routing_success_count": len(routed),
        "routing_p95_ms": percentile(routed),
        "primary_routing_p95_ms": percentile(primary),
        "fallback_routing_p95_ms": percentile(fallback),
        "all_http_201_p95_ms": percentile(accepted),
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://localhost:8000")
    parser.add_argument("--csv", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--password-env", help="Read the password from this environment variable")
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--output", help="Write the JSON report to this path")
    args = parser.parse_args()
    if args.count < 1 or args.concurrency < 1 or args.warmup < 0:
        parser.error("--count and --concurrency must be positive; --warmup cannot be negative")

    password = os.getenv(args.password_env) if args.password_env else getpass.getpass("Password: ")
    if not password:
        parser.error("Benchmark password is empty or the selected environment variable is unset")
    report = run_benchmark(
        args.base,
        args.email,
        password,
        load_rows(args.csv, args.count),
        args.concurrency,
        args.warmup,
    )
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="\n") as output:
            output.write(rendered + "\n")
    print(rendered)


if __name__ == "__main__":
    main()
