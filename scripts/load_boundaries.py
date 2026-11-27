"""Bounded authentication and real-provider brief probes on the isolated load stack."""

import argparse
import asyncio
import json
import time
from collections import Counter
from pathlib import Path

import httpx

try:
    from .load_users import Load, percentile
except ImportError:
    from load_users import Load, percentile


async def auth(directory):
    load = Load(directory)
    results = []
    async with httpx.AsyncClient(base_url=load.meta["base"], timeout=30) as client:
        for shared in (True, False):

            async def login(index):
                await asyncio.sleep(index / 5)
                ip = "198.19.1.1" if shared else f"198.19.2.{index + 1}"
                started = time.perf_counter()
                response = await client.post(
                    "/api/auth/login",
                    headers={"X-Load-Client-IP": ip},
                    json={
                        "email": load.fixture["accounts"][index]["email"],
                        "password": load.fixture["password"],
                    },
                )
                return {
                    "status": response.status_code,
                    "ms": (time.perf_counter() - started) * 1000,
                }

            rows = await asyncio.gather(*(login(i) for i in range(40)))
            results.append(
                {
                    "shared_ip": shared,
                    "attempts": len(rows),
                    "arrival_rate_per_s": 5,
                    "statuses": dict(Counter(str(r["status"]) for r in rows)),
                    "success_p95_ms": percentile([r["ms"] for r in rows if r["status"] == 200]),
                    "all_p95_ms": percentile([r["ms"] for r in rows]),
                }
            )
    (directory / "auth-boundary.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results), flush=True)


async def llm(directory):
    load = Load(directory)
    account = next(a for a in load.fixture["accounts"] if a["role"] == "moderator")
    results = []
    async with httpx.AsyncClient(
        base_url=load.meta["base"],
        timeout=30,
        headers={
            "Cookie": "ss_session=" + account["token"],
            "X-Load-Client-IP": "198.19.3.1",
        },
    ) as client:

        async def probe(cid):
            started = time.perf_counter()
            response = await client.post(f"/api/cases/{cid}/open")
            result = {"case_id": cid, "open_status": response.status_code}
            if response.status_code != 200:
                return result
            deadline = started + 120
            while time.perf_counter() < deadline:
                response = await client.get(f"/api/cases/{cid}")
                if response.status_code != 200:
                    result["poll_status"] = response.status_code
                    break
                brief = response.json().get("brief") or {}
                if brief.get("status") in ("READY", "FAILED", "STALE"):
                    result.update(
                        {
                            key: brief.get(key)
                            for key in (
                                "status",
                                "provider",
                                "model",
                                "attempts",
                                "duration_ms",
                                "error",
                            )
                        }
                    )
                    break
                await asyncio.sleep(2.5)
            else:
                result["status"] = "TIMEOUT"
            result["observed_end_to_end_ms"] = round((time.perf_counter() - started) * 1000, 2)
            return result

        results = await asyncio.gather(*(probe(cid) for cid in load.fixture["case_ids"][:2]))
    (directory / "llm-boundary.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["auth", "llm"])
    parser.add_argument("--directory", required=True)
    args = parser.parse_args()
    directory = Path(args.directory).resolve()
    if (
        directory / ("auth-boundary.json" if args.phase == "auth" else "llm-boundary.json")
    ).exists():
        parser.error("Boundary evidence already exists; refuse to repeat calls silently")
    asyncio.run(auth(directory) if args.phase == "auth" else llm(directory))
