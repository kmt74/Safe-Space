"""Scheduled multi-account HTTP users against the private load clone only."""

import argparse
import asyncio
import json
import math
import random
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path

import httpx

try:
    from .load_stack import compose
except ImportError:  # Direct script invocation.
    from load_stack import compose


def percentile(values, fraction=0.95):
    if not values:
        return None
    values = sorted(values)
    return round(values[max(0, math.ceil(len(values) * fraction) - 1)], 2)


def summarize(records, seconds):
    groups = defaultdict(list)
    for row in records:
        groups[row["kind"]].append(row)
    result = {}
    for name, rows in groups.items():
        result[name] = {
            "requests": len(rows),
            "rps": round(len(rows) / seconds, 3),
            "statuses": dict(Counter(str(row["status"]) for row in rows)),
            "p50_ms": percentile([r["ms"] for r in rows], 0.5),
            "p95_ms": percentile([r["ms"] for r in rows]),
            "p99_ms": percentile([r["ms"] for r in rows], 0.99),
            "unexpected_errors": sum(not 200 <= r["status"] < 300 for r in rows),
        }
    return result


class Load:
    def __init__(self, directory, shared_ip=False):
        self.directory = directory
        self.fixture = json.loads((directory / "fixtures.json").read_text())
        self.meta = json.loads((directory / "metadata.json").read_text())
        if (
            not self.meta["project"].startswith("safespace-load-")
            or self.meta["base"] != "http://127.0.0.1:19030"
        ):
            raise RuntimeError("Load generator refuses a non-isolated target")
        self.shared_ip = shared_ip
        self.records, self.pending, self.routing, self.lags, self.samples = [], [], [], [], []
        self.stop = asyncio.Event()
        self.client = None
        self.stage = ""

    async def request(self, account, index, method, path, kind="read", data=None):
        headers = {
            "Cookie": "ss_session=" + account["token"],
            "X-Load-Client-IP": "198.18.0.1"
            if self.shared_ip
            else f"198.18.{index // 250}.{index % 250 + 1}",
        }
        if method == "POST" and path == "/api/comments":
            headers["Idempotency-Key"] = "load-" + uuid.uuid4().hex
        started = time.perf_counter()
        payload = None
        try:
            response = await self.client.request(method, path, headers=headers, json=data)
            status = response.status_code
            try:
                payload = response.json()
            except ValueError:
                status = 599
        except httpx.RequestError:
            status = 0
        self.records.append(
            {
                "stage": self.stage,
                "kind": kind,
                "path": path.split("?")[0],
                "status": status,
                "ms": round((time.perf_counter() - started) * 1000, 3),
            }
        )
        if kind == "submit" and status == 201:
            if payload.get("status") == "PENDING_ANALYSIS":
                self.pending.append((account, index, payload["id"], started))
            else:
                self.routed(payload, started)
        return status, payload

    def routed(self, payload, started):
        pred = payload.get("prediction") or {}
        self.routing.append(
            {
                "status": payload.get("status"),
                "fallback": pred.get("fallback_used"),
                "ms": round((time.perf_counter() - started) * 1000, 3),
                "error": pred.get("error"),
            }
        )

    async def visitor(self, index, seconds, profile):
        account = self.fixture["accounts"][index]
        randomizer = random.Random(index)
        started = time.perf_counter()
        # Spread initial opens over 15 seconds; retain fixed scheduled arrivals if the server slows.
        due = started + randomizer.uniform(0, min(15, seconds / 4))
        post_due = started + 20 + (index * 17 % 100)
        turn = 0
        while due < started + seconds:
            await asyncio.sleep(max(0, due - time.perf_counter()))
            self.lags.append(max(0, time.perf_counter() - due) * 1000)
            paths = ["/api/notifications?limit=50", "/api/account/moderation"]
            if account["role"] == "moderator":
                paths += [
                    "/api/cases?status=open&limit=50",
                    "/api/stats",
                    "/api/moderation/spam-summary",
                ]
            elif turn % 4 == 1:
                paths.append("/api/comments?q=discussion&offset=0")
            elif turn % 4 == 2:
                paths.append(
                    "/api/comments/conversation/"
                    + self.fixture["roots"][index % len(self.fixture["roots"])]
                )
            else:
                paths.append("/api/comments?offset=" + str(50 if turn % 4 == 3 else 0))
            # Account status also polls independently every 15 seconds in the current UI.
            paths.append("/api/account/moderation")
            await asyncio.gather(*(self.request(account, index, "GET", p) for p in paths))
            writer = profile == "write" or (profile == "mixed" and index % 3 == 1)
            if writer and time.perf_counter() >= post_due:
                text = (
                    (
                        "You are an idiot. "
                        if turn % 5 == 4
                        else "Thank you for this useful explanation. "
                    )
                    + f"Synthetic load discussion {self.stage} visitor {index} record {uuid.uuid4().hex[:12]}."
                )
                await self.request(
                    account, index, "POST", "/api/comments", "submit", {"text": text}
                )
                post_due += 60 if profile == "write" else 120
            turn += 1
            due += 15

    async def observe(self):
        sql = """SELECT json_build_object(
          'pending', (SELECT count(*) FROM comments WHERE status='PENDING_ANALYSIS'),
          'oldest_pending_s', (SELECT coalesce(extract(epoch FROM now())-min(created),0) FROM comments WHERE status='PENDING_ANALYSIS'),
          'comments', (SELECT count(*) FROM comments),
          'predictions', (SELECT count(*) FROM predictions),
          'briefs', (SELECT count(*) FROM brief_jobs),
          'db_connections', (SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()),
          'db_waiting', (SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND wait_event_type='Lock'))"""
        while not self.stop.is_set():
            try:
                data = await asyncio.to_thread(
                    compose,
                    self.directory,
                    "exec",
                    "-T",
                    "postgres",
                    "psql",
                    "-U",
                    "safespace",
                    "-d",
                    "safespace_load",
                    "-Atc",
                    sql,
                )
                row = {"time": time.time(), "database": json.loads(data)}
                process = await asyncio.create_subprocess_exec(
                    "docker",
                    "stats",
                    "--no-stream",
                    "--format",
                    "{{json .}}",
                    *[
                        self.meta["project"] + "-" + name + "-1"
                        for name in ("api", "ml", "worker", "postgres")
                    ],
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                stdout, _ = await process.communicate()
                row["docker"] = [json.loads(line) for line in stdout.decode().splitlines()]
                self.samples.append(row)
                with (self.directory / f"{self.stage}-resource-progress.jsonl").open(
                    "a", encoding="utf-8"
                ) as stream:
                    stream.write(json.dumps(row) + "\n")
                if len(self.samples) % 2 == 0:
                    print(
                        json.dumps(
                            {
                                "progress": self.stage,
                                "requests": len(self.records),
                                "database": row["database"],
                            }
                        ),
                        flush=True,
                    )
            except Exception as exc:
                self.samples.append({"time": time.time(), "error": type(exc).__name__})
            try:
                await asyncio.wait_for(self.stop.wait(), 15)
            except TimeoutError:
                pass

    async def drain(self, timeout=90):
        deadline = time.perf_counter() + timeout
        while self.pending and time.perf_counter() < deadline:
            pending, self.pending = self.pending, []
            for account, index, cid, started in pending:
                status, data = await self.request(
                    account, index, "GET", "/api/comments/" + cid, "routing_probe"
                )
                if status == 200 and data.get("status") != "PENDING_ANALYSIS":
                    self.routed(data, started)
                else:
                    self.pending.append((account, index, cid, started))
            if self.pending:
                await asyncio.sleep(2)

    async def track_routing(self):
        while not self.traffic_done:
            await self.drain(timeout=2)
            await asyncio.sleep(0.5)
        await self.drain()

    async def stage_run(self, users, seconds, profile, label):
        self.stage = label
        self.records, self.pending, self.routing, self.lags, self.samples = [], [], [], [], []
        self.stop = asyncio.Event()
        started = time.time()
        observer = asyncio.create_task(self.observe())
        async with httpx.AsyncClient(
            base_url=self.meta["base"],
            timeout=20,
            limits=httpx.Limits(max_connections=1000, max_keepalive_connections=1000),
        ) as self.client:
            self.traffic_done = False
            tracker = asyncio.create_task(self.track_routing())
            await asyncio.gather(*(self.visitor(i, seconds, profile) for i in range(users)))
            elapsed = time.time() - started
            self.traffic_done = True
            await tracker
        self.stop.set()
        await observer
        summary = summarize(self.records, seconds)
        read = summary.get("read", {})
        errors = sum(
            r["status"] < 200 or r["status"] >= 300
            for r in self.records
            if r["kind"] != "routing_probe"
        )
        count = sum(r["kind"] != "routing_probe" for r in self.records)
        routed_ms = [
            r["ms"] for r in self.routing if r["status"] in ("PUBLISHED", "HELD") and not r["error"]
        ]
        result = {
            "label": label,
            "users": users,
            "seconds": seconds,
            "profile": profile,
            "started": started,
            "workload_elapsed_s": round(elapsed, 2),
            "shared_ip": self.shared_ip,
            "metrics": summary,
            "scheduler_lag_p95_ms": percentile(self.lags),
            "error_rate": errors / max(1, count),
            "routing": {
                "outcomes": dict(Counter(r["status"] for r in self.routing)),
                "fallback_count": sum(r["fallback"] is True for r in self.routing),
                "primary_count": sum(r["fallback"] is False for r in self.routing),
                "unresolved": len(self.pending),
                "p95_ms": percentile(routed_ms),
            },
            "pass": (
                bool(read)
                and read["p95_ms"] <= 1500
                and percentile(self.lags) <= 1000
                and errors / max(1, count) < 0.01
                and not self.pending
                and all(
                    r["status"] in ("PUBLISHED", "HELD")
                    and not r["error"]
                    and r["fallback"] is False
                    for r in self.routing
                )
                and (not routed_ms or percentile(routed_ms) <= 3000)
            ),
        }
        (self.directory / f"{label}.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )
        (self.directory / f"{label}-requests.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in self.records),
            encoding="utf-8",
        )
        (self.directory / f"{label}-resources.json").write_text(
            json.dumps(self.samples, indent=2), encoding="utf-8"
        )
        print(json.dumps(result), flush=True)
        return result


async def main(args):
    directory = Path(args.directory).resolve()
    runner = Load(directory, args.shared_ip)
    users = [int(n) for n in args.users.split(",")]
    if max(users) > len(runner.fixture["accounts"]):
        raise ValueError("Not enough independent fixture accounts")
    for n in users:
        label = f"{args.profile}-{n}u-{args.seconds}s" + ("-shared-ip" if args.shared_ip else "")
        if (directory / f"{label}.json").exists():
            raise RuntimeError(
                "Choose a new duration/profile; existing evidence is never overwritten"
            )
        result = await runner.stage_run(n, args.seconds, args.profile, label)
        if not result["pass"] and not args.keep_going:
            break
        await asyncio.sleep(5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True)
    parser.add_argument("--users", default="5,15,30,50,100,150,250,400")
    parser.add_argument("--seconds", type=int, default=180)
    parser.add_argument("--profile", choices=["read", "mixed", "write"], default="mixed")
    parser.add_argument("--shared-ip", action="store_true")
    parser.add_argument("--keep-going", action="store_true")
    args = parser.parse_args()
    if not 30 <= args.seconds <= 7200:
        parser.error("Stage duration must be 30..7200 seconds")
    asyncio.run(main(args))
