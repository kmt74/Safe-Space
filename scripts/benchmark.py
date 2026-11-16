"""Measures full submit HTTP latency. Use an isolated evaluation database."""

import argparse
import csv
import json
import math
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx

p = argparse.ArgumentParser()
p.add_argument("--base", default="http://localhost:8000")
p.add_argument("--csv", required=True)
p.add_argument("--email", required=True)
p.add_argument("--count", type=int, default=30)
p.add_argument("--concurrency", type=int, default=1)
a = p.parse_args()
import getpass

password = getpass.getpass("Password: ")
with httpx.Client(base_url=a.base, timeout=60) as client:
    response = client.post("/api/auth/login", json={"email": a.email, "password": password})
    response.raise_for_status()
    rows = list(csv.DictReader(open(a.csv, encoding="utf-8-sig")))[: a.count]

    def submit(row):
        start = time.perf_counter()
        r = client.post(
            "/api/comments",
            json={"text": row["comment_text"]},
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )
        return {
            "ms": (time.perf_counter() - start) * 1000,
            "http_status": r.status_code,
            "status": r.json().get("status"),
        }

    with ThreadPoolExecutor(a.concurrency) as pool:
        results = list(pool.map(submit, rows))
times = sorted(r["ms"] for r in results if r["http_status"] == 201)
print(
    json.dumps(
        {
            "count": len(rows),
            "concurrency": a.concurrency,
            "p95_ms": times[max(0, math.ceil(0.95 * len(times)) - 1)] if times else None,
            "errors": sum(r["http_status"] != 201 for r in results),
            "results": results,
        },
        indent=2,
    )
)
