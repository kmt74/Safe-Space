"""Measure moderator case-list HTTP latency on an isolated benchmark stack."""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import httpx


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(fraction * len(ordered)) - 1)], 3)


def request_cases(base_url: str, cookies: dict[str, str], limit: int) -> dict:
    started = time.perf_counter()
    with httpx.Client(base_url=base_url, cookies=cookies, timeout=60) as client:
        response = client.get("/api/cases", params={"status": "open", "limit": limit})
    elapsed = round((time.perf_counter() - started) * 1000, 3)
    try:
        payload = response.json()
    except ValueError:
        payload = None
    return {
        "http_status": response.status_code,
        "elapsed_ms": elapsed,
        "case_count": len(payload) if isinstance(payload, list) else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--email", default="admin@integration.test")
    parser.add_argument("--password-env", default="BENCHMARK_ADMIN_PASSWORD")
    parser.add_argument("--requests", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if args.requests < 1 or args.warmup < 0 or args.concurrency < 1:
        parser.error("requests/concurrency must be positive and warmup cannot be negative")
    password = os.getenv(args.password_env)
    if not password:
        parser.error(f"Set {args.password_env} for the benchmark admin password")

    with httpx.Client(base_url=args.base, timeout=60) as client:
        response = client.post("/api/auth/login", json={"email": args.email, "password": password})
        response.raise_for_status()
        cookies = dict(response.cookies)

    warmup = [request_cases(args.base, cookies, args.limit) for _ in range(args.warmup)]
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        results = list(
            pool.map(lambda _: request_cases(args.base, cookies, args.limit), range(args.requests))
        )
    successful = [item["elapsed_ms"] for item in results if item["http_status"] == 200]
    report = {
        "started_at_utc": datetime.now(UTC).isoformat(),
        "endpoint": "/api/cases?status=open",
        "limit": args.limit,
        "requests": args.requests,
        "warmup": args.warmup,
        "concurrency": args.concurrency,
        "success_count": len(successful),
        "p50_ms": percentile(successful, 0.5),
        "p95_ms": percentile(successful, 0.95),
        "mean_ms": round(statistics.mean(successful), 3) if successful else None,
        "warmup_results": warmup,
        "results": results,
    }
    with open(args.output, "w", encoding="utf-8", newline="\n") as output:
        json.dump(report, output, indent=2)
        output.write("\n")
    print(
        json.dumps(
            {key: value for key, value in report.items() if key not in {"warmup", "results"}}
        )
    )


if __name__ == "__main__":
    main()
