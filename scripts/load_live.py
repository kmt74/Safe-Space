"""Explicit, bounded 100-account load experiment on the user's real Vercel demo.

Preparation uses dedicated synthetic identities, with a verified backup required.
All measured traffic and own-content cleanup traverse the actual HTTPS frontend.
No forwarded IP headers, limiter changes, or production content edits are used.
"""

import argparse
import asyncio
import json
import math
import random
import subprocess
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://thraeds.vercel.app"


def docker_python(code):
    result = subprocess.run(
        ["docker", "exec", "-i", "safespace-demo-api-1", "python", "-"],
        input=code,
        text=True,
        capture_output=True,
        timeout=60,
    )
    if result.returncode:
        raise RuntimeError("Scoped demo fixture operation failed; no credentials echoed")
    return json.loads(result.stdout)


def percentile(values, fraction=0.95):
    values = sorted(values)
    return round(values[max(0, math.ceil(len(values) * fraction) - 1)], 2) if values else None


def snapshot(marker):
    return docker_python(
        """
import json, hashlib, time
from sqlalchemy import select, func
from backend.db import Session
from backend.models import User, Comment, Prediction, Audit
marker = """
        + repr(marker)
        + """
with Session() as db:
    ids = list(db.scalars(select(User.id).where(User.email.startswith(marker + '-'))))
    originals = list(db.execute(select(Comment.id, Comment.status, Comment.text).where(Comment.author_id.not_in(ids)).order_by(Comment.id)))
    audit = list(db.scalars(select(Audit).where(Audit.event=='COMMENT_ROUTED', Audit.object_id.in_(select(Comment.id).where(Comment.author_id.in_(ids))))))
    print(json.dumps({
      'non_test_users': db.scalar(select(func.count()).select_from(User).where(User.id.not_in(ids))),
      'non_test_comments': len(originals),
      'original_comment_fingerprint': hashlib.sha256(json.dumps([list(r) for r in originals]).encode()).hexdigest(),
      'test_users': len(ids),
      'test_comments': db.scalar(select(func.count()).select_from(Comment).where(Comment.author_id.in_(ids))),
      'test_visible_or_pending': db.scalar(select(func.count()).select_from(Comment).where(Comment.author_id.in_(ids),Comment.status!='DELETED')),
      'pending': db.scalar(select(func.count()).select_from(Comment).where(Comment.author_id.in_(ids),Comment.status=='PENDING_ANALYSIS')),
      'oldest_pending_s': max(0,time.time()-(db.scalar(select(func.min(Comment.created)).where(Comment.author_id.in_(ids),Comment.status=='PENDING_ANALYSIS')) or time.time())),
      'routing_audits': len(audit),
      'primary': sum((a.details or {}).get('fallback_used') is False for a in audit),
      'fallback': sum((a.details or {}).get('fallback_used') is True for a in audit),
      'cache_hits': sum(bool((a.details or {}).get('prediction_cache_hit')) for a in audit),
    }))
"""
    )


def prepare(directory):
    backup = json.loads((directory / "backup-verification.json").read_text())
    if (
        backup.get("status") != "PASS"
        or backup.get("source_container") != "safespace-demo-postgres-1"
    ):
        raise RuntimeError("A verified demo backup is required before preparing real fixtures")
    if (directory / "fixtures.json").exists():
        raise RuntimeError("Fixture already exists; never overwrite live cleanup identities")
    marker = "load-live-" + time.strftime("%Y%m%d-%H%M%S")
    before = snapshot(marker)
    (directory / "before.json").write_text(json.dumps(before, indent=2), encoding="utf-8")
    result = docker_python(
        """
import json, secrets, time
from backend.auth import password_hash, token_hash
from backend.db import Session
from backend.models import User, LoginSession, Audit, uid
marker = """
        + repr(marker)
        + """
password = secrets.token_urlsafe(24)
encoded = password_hash(password)
accounts=[]
with Session() as db:
    for i in range(100):
        user=User(id=uid(), email=f'{marker}-{i:03d}@example.test',name=f'Load test {i:03d}',role='author',password_hash=encoded)
        db.add(user); db.flush([user])
        raw=secrets.token_urlsafe(40)
        db.add(LoginSession(user_id=user.id,token_hash=token_hash(raw),expires=time.time()+14400,device=marker))
        db.add(Audit(actor_id=user.id,event='LOAD_TEST_ACCOUNT_SEEDED',object_id=user.id,details={'marker':marker}))
        accounts.append({'id':user.id,'email':user.email,'token':raw})
    db.commit()
print(json.dumps({'marker':marker,'accounts':accounts,'password':password,'roots':[]}))
"""
    )
    (directory / "fixtures.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        json.dumps({"marker": marker, "accounts": len(result["accounts"]), "base": BASE}),
        flush=True,
    )


class LiveLoad:
    def __init__(self, directory):
        self.directory = directory
        self.fixture = json.loads((directory / "fixtures.json").read_text())
        self.marker = self.fixture["marker"]
        if not self.marker.startswith("load-live-") or len(self.fixture["accounts"]) != 100:
            raise RuntimeError("Live load requires exactly 100 dedicated synthetic accounts")
        if not all(
            a["email"].startswith(self.marker + "-") and a["email"].endswith("@example.test")
            for a in self.fixture["accounts"]
        ):
            raise RuntimeError("Refusing non-synthetic account fixtures")
        self.records, self.pending, self.routes, self.lags = [], [], [], []
        self.done = False
        self.halt = False
        self.client = None
        self.content_file = directory / "created.jsonl"
        self.error_examples = {}

    async def request(self, account, method, path, kind, data=None):
        headers = {"Cookie": "ss_session=" + account["token"]}
        if method == "POST" and path == "/api/comments":
            headers["Idempotency-Key"] = self.marker + "-" + uuid.uuid4().hex
        started = time.perf_counter()
        payload = None
        request_id = None
        try:
            response = await self.client.request(method, path, headers=headers, json=data)
            request_id = response.headers.get("x-request-id")
            status = response.status_code
            try:
                payload = response.json()
            except ValueError:
                payload = None
            if (
                status == 200
                and path == "/api/auth/me"
                and (payload or {}).get("id") != account["id"]
            ):
                status = 598
            if not 200 <= status < 300:
                key = f"{kind}:{status}"
                if key not in self.error_examples:
                    self.error_examples[key] = str(
                        (payload or {}).get("detail", response.text[:200])
                    )[:250]
        except httpx.RequestError as exc:
            status = 0
            self.error_examples.setdefault(f"{kind}:transport", type(exc).__name__)
        elapsed = (time.perf_counter() - started) * 1000
        self.records.append(
            {
                "time": time.time(),
                "kind": kind,
                "status": status,
                "ms": round(elapsed, 3),
                "path": path.split("?")[0],
                "request_id": request_id,
            }
        )
        if kind in ("post", "reply", "warmup") and status == 201 and payload:
            created = {
                "id": payload["id"],
                "author_id": account["id"],
                "parent_id": payload.get("parent_id"),
            }
            with self.content_file.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(created) + "\n")
            if kind != "warmup":
                if payload.get("status") == "PENDING_ANALYSIS":
                    self.pending.append((account, payload["id"], started))
                else:
                    self.routed(payload, started)
        return status, payload

    def routed(self, payload, started):
        prediction = payload.get("prediction") or {}
        self.routes.append(
            {
                "status": payload.get("status"),
                "primary": prediction.get("fallback_used") is False,
                "error": prediction.get("error"),
                "ms": (time.perf_counter() - started) * 1000,
            }
        )

    async def warmup(self):
        async with httpx.AsyncClient(
            base_url=BASE, timeout=30, limits=httpx.Limits(max_connections=10)
        ) as self.client:
            semaphore = asyncio.Semaphore(10)

            async def identify(account):
                async with semaphore:
                    return (await self.request(account, "GET", "/api/auth/me", "identity"))[0]

            statuses = await asyncio.gather(*(identify(a) for a in self.fixture["accounts"]))
            if any(s != 200 for s in statuses):
                raise RuntimeError("Not all 100 real HTTPS sessions were verified")
            for i in range(10):
                account = self.fixture["accounts"][i]
                status, data = await self.request(
                    account,
                    "POST",
                    "/api/comments",
                    "warmup",
                    {
                        "text": f"Thank you for sharing your thoughtful explanation with everyone. Synthetic test {self.marker} root {i}.",
                    },
                )
                if status != 201 or data.get("status") != "PUBLISHED":
                    raise RuntimeError(
                        "Public parent fixture was not published; stop before the load stage"
                    )
                self.fixture["roots"].append(data["id"])
                await asyncio.sleep(1)
        (self.directory / "fixtures.json").write_text(
            json.dumps(self.fixture, indent=2), encoding="utf-8"
        )
        (self.directory / "warmup.json").write_text(
            json.dumps(
                {
                    "verified_sessions": statuses.count(200),
                    "roots": len(self.fixture["roots"]),
                    "metrics": self.metrics(),
                    "errors": self.error_examples,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(
            json.dumps(
                {
                    "verified_sessions": statuses.count(200),
                    "public_roots": len(self.fixture["roots"]),
                }
            ),
            flush=True,
        )

    async def visitor(self, index, seconds):
        account = self.fixture["accounts"][index]
        randomizer = random.Random(index)
        started = time.perf_counter()
        due = started + randomizer.uniform(0, 15)
        post_due = started + 15 + index * 0.45
        reply_due = post_due + 20
        like_due = started + 30 + index % 45
        turn = 0
        while due < started + seconds and not self.halt:
            await asyncio.sleep(max(0, due - time.perf_counter()))
            if self.halt:
                break
            self.lags.append(max(0, time.perf_counter() - due) * 1000)
            root = self.fixture["roots"][index % len(self.fixture["roots"])]
            page = (
                "/api/comments?offset=0" if turn % 3 != 1 else "/api/comments/conversation/" + root
            )
            await asyncio.gather(
                *(
                    self.request(account, "GET", p, "read")
                    for p in (
                        page,
                        "/api/notifications?limit=50",
                        "/api/account/moderation",
                    )
                )
            )
            now = time.perf_counter()
            if now >= post_due:
                await self.request(
                    account,
                    "POST",
                    "/api/comments",
                    "post",
                    {
                        "text": f"I appreciate this useful discussion and the ideas shared here. Synthetic test {self.marker} visitor {index} entry {uuid.uuid4().hex[:10]}.",
                    },
                )
                post_due += 60
            if now >= reply_due:
                await self.request(
                    account,
                    "POST",
                    "/api/comments",
                    "reply",
                    {
                        "text": f"Thank you for explaining this clearly. I found the example helpful. Synthetic test {self.marker} reply {index} {uuid.uuid4().hex[:10]}.",
                        "parent_id": root,
                    },
                )
                reply_due += 60
            if now >= like_due:
                await self.request(account, "PUT", "/api/comments/" + root + "/like", "like")
                like_due += 60
            turn += 1
            due += 15

    async def tracker(self):
        finish_deadline = None
        while not self.done or self.pending:
            if self.done and finish_deadline is None:
                finish_deadline = time.perf_counter() + 90
            if finish_deadline and time.perf_counter() > finish_deadline:
                break
            pending, self.pending = self.pending, []
            for account, cid, started in pending:
                status, data = await self.request(
                    account, "GET", "/api/comments/" + cid, "routing_probe"
                )
                if status == 200 and data and data.get("status") != "PENDING_ANALYSIS":
                    self.routed(data, started)
                else:
                    self.pending.append((account, cid, started))
            await asyncio.sleep(1)

    def metrics(self):
        groups = defaultdict(list)
        for row in self.records:
            groups[row["kind"]].append(row)
        return {
            kind: {
                "requests": len(rows),
                "statuses": dict(Counter(str(r["status"]) for r in rows)),
                "p50_ms": percentile([r["ms"] for r in rows], 0.5),
                "p95_ms": percentile([r["ms"] for r in rows]),
                "p99_ms": percentile([r["ms"] for r in rows], 0.99),
            }
            for kind, rows in groups.items()
        }

    async def observe(self):
        while not self.done:
            data = await asyncio.to_thread(snapshot, self.marker)
            recent = [
                r for r in self.records if r["time"] > time.time() - 30 and r["kind"] == "read"
            ]
            errors = sum(r["status"] == 0 or r["status"] >= 500 for r in recent)
            if len(recent) >= 30 and errors / len(recent) > 0.2:
                self.halt = True
            progress = {
                "time": time.time(),
                "database": data,
                "metrics": self.metrics(),
                "halt": self.halt,
            }
            with (self.directory / "progress.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(progress) + "\n")
            print(
                json.dumps(
                    {
                        "progress": True,
                        "requests": len(self.records),
                        "database": data,
                        "halt": self.halt,
                    }
                ),
                flush=True,
            )
            await asyncio.sleep(30)

    async def run(self, seconds):
        if len(self.fixture["roots"]) != 10:
            raise RuntimeError("Warmup must verify 100 sessions and create 10 owned roots first")
        started = time.time()
        async with httpx.AsyncClient(
            base_url=BASE,
            timeout=30,
            limits=httpx.Limits(max_connections=200, max_keepalive_connections=200),
        ) as self.client:
            observer = asyncio.create_task(self.observe())
            tracker = asyncio.create_task(self.tracker())
            try:
                await asyncio.gather(*(self.visitor(i, seconds) for i in range(100)))
            finally:
                self.done = True
            await tracker
            await observer
        metrics = self.metrics()
        rows = [r for r in self.records if r["kind"] != "routing_probe"]
        result = {
            "base": BASE,
            "users": 100,
            "seconds": seconds,
            "elapsed_s": time.time() - started,
            "workload": "each user: 3 GET/15s; 1 post/min; 1 reply/min; 1 like/min; fixed due times; no fake IP",
            "metrics": metrics,
            "error_rate": sum(not 200 <= r["status"] < 300 for r in rows) / max(1, len(rows)),
            "transport_or_5xx": sum(r["status"] == 0 or r["status"] >= 500 for r in rows),
            "routing": {
                "completed": len(self.routes),
                "primary": sum(r["primary"] for r in self.routes),
                "unresolved": len(self.pending),
                "observed_p95_ms": percentile([r["ms"] for r in self.routes]),
            },
            "scheduler_lag_p95_ms": percentile(self.lags),
            "halted_early": self.halt,
            "error_examples": self.error_examples,
        }
        (self.directory / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        (self.directory / "requests.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in self.records), encoding="utf-8"
        )
        print(json.dumps(result), flush=True)

    async def cleanup(self):
        accounts = {a["id"]: a for a in self.fixture["accounts"]}
        rows = (
            [json.loads(line) for line in self.content_file.read_text().splitlines()]
            if self.content_file.exists()
            else []
        )
        # Discover accepted writes even if their HTTPS response timed out at the generator.
        discovered = docker_python(
            """
import json
from sqlalchemy import select
from backend.db import Session
from backend.models import Comment, User
with Session() as db:
    ids=list(db.scalars(select(User.id).where(User.email.startswith("""
            + repr(self.marker + "-")
            + """))))
    rows=db.execute(select(Comment.id,Comment.author_id,Comment.parent_id).where(Comment.author_id.in_(ids),Comment.status!='DELETED')).all()
    print(json.dumps([{'id':r.id,'author_id':r.author_id,'parent_id':r.parent_id} for r in rows]))
"""
        )
        rows = list({r["id"]: r for r in [*rows, *discovered]}.values())
        rows.sort(key=lambda r: r.get("parent_id") is None)
        results = []
        async with httpx.AsyncClient(
            base_url=BASE, timeout=30, limits=httpx.Limits(max_connections=8)
        ) as self.client:
            semaphore = asyncio.Semaphore(8)

            async def remove(row):
                if row["author_id"] not in accounts:
                    raise RuntimeError("Cleanup refuses content outside the synthetic identity set")
                async with semaphore:
                    status, _ = await self.request(
                        accounts[row["author_id"]],
                        "DELETE",
                        "/api/comments/" + row["id"],
                        "cleanup",
                    )
                    results.append({"id": row["id"], "status": status})

            await asyncio.gather(*(remove(row) for row in rows))
        after = snapshot(self.marker)
        before = json.loads((self.directory / "before.json").read_text())
        result = {
            "delete_statuses": dict(Counter(str(r["status"]) for r in results)),
            "after": after,
            "original_content_unchanged": after["original_comment_fingerprint"]
            == before["original_comment_fingerprint"],
            "original_users_unchanged": after["non_test_users"] == before["non_test_users"],
        }
        if after["test_visible_or_pending"] == 0 and result["original_content_unchanged"]:
            result["revocation"] = docker_python(
                """
import json
from sqlalchemy import select,delete
from backend.db import Session
from backend.models import User,LoginSession,Audit
marker="""
                + repr(self.marker)
                + """
with Session() as db:
    ids=list(db.scalars(select(User.id).where(User.email.startswith(marker+'-'))))
    if len(ids)!=100:raise RuntimeError('Unexpected synthetic population')
    removed=db.execute(delete(LoginSession).where(LoginSession.user_id.in_(ids),LoginSession.device==marker)).rowcount
    db.add(Audit(actor_id=ids[0],event='LOAD_TEST_SESSIONS_REVOKED',object_id=ids[0],details={'marker':marker,'sessions':removed}))
    db.commit()
    print(json.dumps({'sessions_revoked':removed}))
"""
            )
            async with httpx.AsyncClient(base_url=BASE, timeout=30) as client:
                check = await client.get(
                    "/api/auth/me",
                    headers={"Cookie": "ss_session=" + self.fixture["accounts"][0]["token"]},
                )
                result["revocation"]["verification_status"] = check.status_code
        (self.directory / "cleanup.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result), flush=True)


async def dispatch(args):
    directory = Path(args.directory).resolve()
    if not directory.is_relative_to(ROOT / "logs/evaluation"):
        raise RuntimeError("Live artifacts must remain in ignored repository logs/evaluation")
    if args.phase == "prepare":
        prepare(directory)
    else:
        runner = LiveLoad(directory)
        if args.phase == "warmup":
            await runner.warmup()
        elif args.phase == "run":
            if (directory / "result.json").exists():
                raise RuntimeError("Refusing to overwrite measured evidence")
            await runner.run(args.seconds)
        else:
            await runner.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["prepare", "warmup", "run", "cleanup"])
    parser.add_argument("--directory", required=True)
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--live", action="store_true", required=True)
    args = parser.parse_args()
    if not 60 <= args.seconds <= 900:
        parser.error("Real demo experiment is bounded to 60..900 seconds")
    asyncio.run(dispatch(args))
