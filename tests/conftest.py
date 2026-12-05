import csv
import os
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ["DATABASE_URL"] = "sqlite:///" + str(
    Path(tempfile.mkdtemp(prefix="safespace-test-")) / "test.db"
).replace("\\", "/")
os.environ["WORKER_DATABASE_URL"] = ""
os.environ["DEMO_SEED"] = "false"
os.environ["ML_MODE"] = "demo"
os.environ["ML_FALLBACK_ENABLED"] = "false"
os.environ["LLM_PROVIDER"] = "demo"
os.environ["LLM_FALLBACK_PROVIDER"] = ""
os.environ["LLM_FALLBACK_MODEL"] = ""
os.environ["OPENROUTER_OUTPUT_MODE"] = "json_schema"
os.environ["OPENROUTER_REASONING"] = "default"
os.environ["GEMINI_THINKING_LEVEL"] = "default"
os.environ["APP_ENV"] = "development"
os.environ["COOKIE_SECURE"] = "false"
import pytest
from fastapi.testclient import TestClient

from backend import services
from backend.api import app, limits
from backend.auth import password_hash
from backend.circuit import primary_circuit
from backend.db import Base, Session, engine
from backend.guardrails import reset_local
from backend.models import Policy, User
from backend.schemas import LABELS
from backend.seed import CLAUSES

FALLBACK_RUN_ID = None
FALLBACK_RUN_TIMESTAMP = None


def _fallback_results_path():
    root = Path(__file__).resolve().parents[1]
    return Path(
        os.environ.get("FALLBACK_RESULTS_PATH", root / ".cache/pytest/fallback_results.csv")
    )


def _mark_prior_fallback_rows_not_latest():
    path = _fallback_results_path()
    if not path.exists() or path.stat().st_size == 0:
        return
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        old_fields = reader.fieldnames or []
        rows = list(reader)
    fields = list(old_fields)
    for field in ("tier", "run_id", "timestamp", "is_latest_run"):
        if field not in fields:
            fields.append(field)
    for row in rows:
        row.setdefault("tier", "legacy-unknown")
        row.setdefault("run_id", "legacy-unknown")
        row.setdefault("timestamp", "")
        row["is_latest_run"] = "false"
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def pytest_sessionstart(session):
    global FALLBACK_RUN_ID, FALLBACK_RUN_TIMESTAMP
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    FALLBACK_RUN_TIMESTAMP = now.isoformat(timespec="seconds")
    FALLBACK_RUN_ID = f"fallback-{now:%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}"
    _mark_prior_fallback_rows_not_latest()


@pytest.fixture
def fallback_result_record(request):
    """Collect one sanitized result row for each marked fallback scenario."""
    record = {
        "scenario_id": request.node.name,
        "tier": "A" if Path(str(request.node.path)).name == "test_llm_eval_additions.py" else "B",
        "started": time.perf_counter(),
        "job_ids": [],
        "provider_calls": "",
        "design_gap": "",
        "notes": "",
    }
    request.node._fallback_result_record = record
    return record


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    record = getattr(item, "_fallback_result_record", None)
    if report.when != "call" or record is None:
        return

    from backend.models import BriefJob

    jobs = []
    if record["job_ids"]:
        with Session() as db:
            jobs = [db.get(BriefJob, job_id) for job_id in record["job_ids"]]
            jobs = [job for job in jobs if job is not None]
    result = {
        "scenario_id": record["scenario_id"],
        "tier": record["tier"],
        "pytest_result": "PASSED" if report.passed else "SKIPPED" if report.skipped else "FAILED",
        "final_status": ";".join(job.status for job in jobs),
        "provider": ";".join(job.provider for job in jobs),
        "model": ";".join(job.model for job in jobs),
        "attempts": ";".join(str(job.attempts) for job in jobs),
        "brief_count": str(sum(job.result is not None for job in jobs)),
        "total_elapsed_ms": ";".join(
            str(round(max(0, (job.updated - job.created) * 1000), 2)) for job in jobs
        )
        or str(round((time.perf_counter() - record["started"]) * 1000, 2)),
        "error": ";".join(job.error or "" for job in jobs),
        "provider_calls": (
            f"openrouter={record['fake_server'].count('openrouter')};"
            f"gemini={record['fake_server'].count('gemini')}"
            if record.get("fake_server")
            else record["provider_calls"]
        ),
        "design_gap": record["design_gap"],
        "notes": record["notes"],
        "run_id": FALLBACK_RUN_ID or "unknown",
        "timestamp": FALLBACK_RUN_TIMESTAMP or "",
        "is_latest_run": "true",
    }
    path = _fallback_results_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Match the established CSV header order; keep tier last for older result files.
    fields = [
        "scenario_id",
        "pytest_result",
        "final_status",
        "provider",
        "model",
        "attempts",
        "brief_count",
        "total_elapsed_ms",
        "error",
        "provider_calls",
        "design_gap",
        "notes",
        "run_id",
        "timestamp",
        "is_latest_run",
        "tier",
    ]
    needs_header = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        if needs_header:
            writer.writeheader()
        writer.writerow(result)


class FakeML:
    error = False

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def post(self, url, json, **kwargs):
        import httpx

        if self.error:
            raise httpx.ConnectError("offline")
        text = json["text"].lower()
        scores = {label_key: 0.03 for label_key in LABELS}
        if "idiot" in text:
            scores["insult"] = 0.9
            scores["toxic"] = 0.9
        from backend.releases import fingerprint

        config = services.release_config()
        return httpx.Response(
            200,
            json={
                "scores": scores,
                "model_version": "demo-rules-v1",
                "threshold_version": config["threshold_version"],
                "release_id": fingerprint(config),
                "content_version": json["content_version"],
                "inference_ms": 1.0,
                "mode": "demo",
            },
            request=httpx.Request("POST", url),
        )


@pytest.fixture(scope="session")
def seed_password_hashes():
    # Seed data is identical across isolated DBs. Compute real, independently salted
    # production hashes once; login verification and authentication tests stay real.
    return tuple(password_hash("TestingPass42!") for _ in range(4))


@pytest.fixture(autouse=True)
def isolated(monkeypatch, seed_password_hashes):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    limits.clear()
    reset_local()
    primary_circuit.reset()
    FakeML.error = False
    with Session() as db:
        db.add(Policy(name="Policy v1", clauses=CLAUSES))
        users = [
            ("author", "author@test.local"),
            ("author", "other@test.local"),
            ("moderator", "mod@test.local"),
            ("admin", "admin@test.local"),
        ]
        for (role, email), hashed_password in zip(users, seed_password_hashes, strict=True):
            db.add(User(name=role, email=email, password_hash=hashed_password, role=role))
        db.commit()
    monkeypatch.setattr(services.httpx, "Client", FakeML)
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def login(c, email="author@test.local"):
    r = c.post("/api/auth/login", json={"email": email, "password": "TestingPass42!"})
    assert r.status_code == 200, r.text
    return r.json()


def comment(c, text="You are an idiot.", key="test-idempotency-001"):
    r = c.post(
        "/api/comments", json={"text": text, "language": "en"}, headers={"Idempotency-Key": key}
    )
    assert r.status_code == 201, r.text
    return r.json()
