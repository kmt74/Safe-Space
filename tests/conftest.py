import os
import tempfile
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///" + str(
    Path(tempfile.mkdtemp(prefix="safespace-test-")) / "test.db"
).replace("\\", "/")
os.environ["WORKER_DATABASE_URL"] = ""
os.environ["DEMO_SEED"] = "false"
os.environ["ML_MODE"] = "demo"
os.environ["ML_FALLBACK_ENABLED"] = "false"
os.environ["LLM_PROVIDER"] = "demo"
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


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    limits.clear()
    reset_local()
    primary_circuit.reset()
    FakeML.error = False
    with Session() as db:
        db.add(Policy(name="Policy v1", clauses=CLAUSES))
        for role, email in [
            ("author", "author@test.local"),
            ("author", "other@test.local"),
            ("moderator", "mod@test.local"),
            ("admin", "admin@test.local"),
        ]:
            db.add(
                User(
                    name=role, email=email, password_hash=password_hash("TestingPass42!"), role=role
                )
            )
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
