import time

import httpx
import pytest
from conftest import comment, login
from sqlalchemy import func, select
from test_ml_fallback import BASELINE, configure_primary

from backend import reanalysis, services
from backend.circuit import primary_circuit
from backend.config import settings
from backend.db import Session
from backend.dispatcher import tick
from backend.models import (
    AdminAlert,
    Audit,
    Comment,
    Prediction,
    ReanalysisJob,
    ReviewCase,
)
from backend.releases import load_release
from backend.schemas import LABELS


def fallback_publication(client, monkeypatch):
    configure_primary(monkeypatch, "offline")
    baseline = load_release("baseline", str(BASELINE))
    monkeypatch.setattr(
        services, "fallback_prediction", lambda text: (dict.fromkeys(LABELS, 0.001), baseline)
    )
    login(client)
    item = comment(client, "A contribution that the fallback allowed.")
    assert item["status"] == "PUBLISHED"
    assert item["reanalysis"]["status"] == "QUEUED"
    return item


def recover(monkeypatch, *, toxic=False, during=None):
    configure_primary(monkeypatch, 200)
    base = services.httpx.Client

    class Primary(base):
        def post(self, *args, **kwargs):
            response = super().post(*args, **kwargs)
            if during:
                during()
            payload = response.json()
            if toxic:
                payload["scores"]["threat"] = 0.99
            return httpx.Response(200, json=payload, request=response.request)

    monkeypatch.setattr(services.httpx, "Client", Primary)
    monkeypatch.setattr(
        services,
        "fallback_prediction",
        lambda text: pytest.fail("Recovery must never call the fallback"),
    )
    primary_circuit.reset()


def job_for(item):
    with Session() as db:
        return db.get(ReanalysisJob, item["reanalysis"]["id"])


def test_primary_recovery_keeps_publication_and_original_prediction(client, monkeypatch):
    item = fallback_publication(client, monkeypatch)
    recover(monkeypatch)
    tick()
    tick()
    job = job_for(item)
    assert job.status == "DONE" and job.attempts == 1
    assert job.result["model_version"] == "test-primary"
    with Session() as db:
        assert db.get(Comment, item["id"]).status == "PUBLISHED"
        assert db.scalar(select(func.count()).select_from(ReviewCase)) == 0
        pred = db.scalar(select(Prediction).where(Prediction.comment_id == item["id"]))
        assert pred.mode == "baseline" and pred.scores == item["prediction"]["scores"]


def test_recovered_toxicity_holds_once_and_review_uses_primary_evidence(client, monkeypatch):
    item = fallback_publication(client, monkeypatch)
    recover(monkeypatch, toxic=True)
    tick()
    tick()
    login(client, "mod@test.local")
    case = client.get("/api/cases").json()[0]
    assert case["comment"]["status"] == "HELD"
    assert case["reason"] == "ML_REANALYSIS: threat"
    assert case["priority"] == 3
    assert case["comment"]["prediction"]["mode"] == "baseline"
    assert case["comment"]["reanalysis"]["result"]["scores"]["threat"] == 0.99
    with Session() as db:
        stored = db.get(ReviewCase, case["id"])
        brief = services.make_job(db, stored)
        assert brief.snapshot["scores"]["threat"] == 0.99
        assert brief.snapshot["metadata"]["reanalysis_job_id"] == item["reanalysis"]["id"]
        db.commit()
    decided = client.post(
        f"/api/cases/{case['id']}/decision",
        json={
            "action": "HIDE",
            "reason": "Human confirms the threat.",
            "expected_version": case["version"],
        },
    )
    assert decided.status_code == 200, decided.text
    decision = decided.json()["comment"]["decisions"][0]
    assert decision["versions"]["model_version"] == "test-primary"
    assert decision["versions"]["reanalysis_job_id"] == item["reanalysis"]["id"]


def test_primary_failure_retries_then_alerts_and_can_be_retried_by_moderator(client, monkeypatch):
    item = fallback_publication(client, monkeypatch)
    monkeypatch.setattr(settings, "ml_reanalysis_max_attempts", 1)
    monkeypatch.setattr(services, "fallback_prediction", lambda text: pytest.fail("No fallback"))
    primary_circuit.reset()
    tick()
    job = job_for(item)
    assert job.status == "FAILED" and job.result is None and job.attempts == 1
    with Session() as db:
        assert db.get(Comment, item["id"]).status == "PUBLISHED"
        alert = db.scalar(
            select(AdminAlert).where(AdminAlert.key == "ML_REANALYSIS_FAILED:" + job.id)
        )
        assert alert.details["comment_id"] == item["id"]
    url = f"/api/comments/{item['id']}/reanalysis/retry"
    assert client.post(url).status_code == 403
    login(client, "mod@test.local")
    assert client.post(url).status_code == 200
    with Session() as db:
        assert db.get(AdminAlert, alert.id).resolved_at is not None
    assert client.post(url).status_code == 409
    recover(monkeypatch)
    tick()
    assert job_for(item).status == "DONE"


@pytest.mark.parametrize("during", [False, True])
def test_deletion_before_or_during_inference_is_never_reversed(client, monkeypatch, during):
    item = fallback_publication(client, monkeypatch)

    def delete():
        assert client.delete("/api/comments/" + item["id"]).status_code == 200

    if during:
        recover(monkeypatch, toxic=True, during=delete)
    else:
        delete()
        monkeypatch.setattr(reanalysis, "_primary", lambda *args: pytest.fail("Deleted content"))
    primary_circuit.reset()
    tick()
    assert job_for(item).status == "SKIPPED"
    with Session() as db:
        assert db.get(Comment, item["id"]).status == "DELETED"
        assert db.scalar(select(func.count()).select_from(ReviewCase)) == 0


def test_human_approval_during_inference_is_not_overridden(client, monkeypatch):
    item = fallback_publication(client, monkeypatch)

    def approve():
        login(client, "other@test.local")
        assert (
            client.post(
                f"/api/comments/{item['id']}/report", json={"reason": "Please review this context."}
            ).status_code
            == 200
        )
        login(client, "mod@test.local")
        case = client.get("/api/cases").json()[0]
        response = client.post(
            f"/api/cases/{case['id']}/decision",
            json={
                "action": "APPROVE",
                "reason": "Context is acceptable.",
                "expected_version": case["version"],
            },
        )
        assert response.status_code == 200, response.text

    recover(monkeypatch, toxic=True, during=approve)
    tick()
    assert job_for(item).result["applied"] is False
    with Session() as db:
        assert db.get(Comment, item["id"]).status == "PUBLISHED"
        case = db.scalar(select(ReviewCase))
        assert case.status == "CLOSED"
        assert case.reason == "USER_REPORT"


def test_report_case_keeps_assignment_and_invalidates_old_brief(client, monkeypatch):
    item = fallback_publication(client, monkeypatch)
    login(client, "other@test.local")
    assert (
        client.post(
            f"/api/comments/{item['id']}/report", json={"reason": "Please review this context."}
        ).status_code
        == 200
    )
    moderator = login(client, "mod@test.local")
    with Session() as db:
        case = db.scalar(select(ReviewCase))
        case.status, case.assigned_to = "UNDER_REVIEW", moderator["id"]
        before = case.context_version
        db.commit()
    recover(monkeypatch, toxic=True)
    tick()
    with Session() as db:
        case = db.scalar(select(ReviewCase))
        assert case.assigned_to == moderator["id"] and case.status == "UNDER_REVIEW"
        assert case.context_version != before
        assert case.reason.startswith("USER_REPORT; ML_REANALYSIS")
        assert db.scalar(select(func.count()).select_from(ReviewCase)) == 1


def test_changed_content_discards_stale_scores(client, monkeypatch):
    item = fallback_publication(client, monkeypatch)

    def edit():
        with Session() as db:
            db.get(Comment, item["id"]).content_version += 1
            db.commit()

    recover(monkeypatch, toxic=True, during=edit)
    tick()
    assert job_for(item).status == "SKIPPED"
    with Session() as db:
        assert db.get(Comment, item["id"]).status == "PUBLISHED"


def test_expired_worker_recovers_and_stale_worker_cannot_commit(client, monkeypatch):
    item = fallback_publication(client, monkeypatch)
    with Session() as db:
        job = db.get(ReanalysisJob, item["reanalysis"]["id"])
        job.status, job.lease = "RUNNING", "old-worker"
        job.attempts, job.updated = 1, time.time() - 1000
        db.commit()
    recover(monkeypatch)
    tick()
    assert job_for(item).status == "RETRY"
    with Session() as db:
        db.get(ReanalysisJob, item["reanalysis"]["id"]).next_attempt = 0
        db.commit()
    tick()
    assert job_for(item).status == "DONE"
    data, config = reanalysis._primary("Old result", item["id"], 1)
    data.scores["threat"] = 1
    reanalysis._finish(item["reanalysis"]["id"], "old-worker", data, config, 1)
    with Session() as db:
        assert db.get(Comment, item["id"]).status == "PUBLISHED"
        assert (
            db.scalar(
                select(func.count()).select_from(Audit).where(Audit.event == "REANALYSIS_DONE")
            )
            == 1
        )


def test_circuit_wait_does_not_exhaust_attempts(client, monkeypatch):
    item = fallback_publication(client, monkeypatch)
    primary_circuit.complete(primary_circuit.acquire(), False, 1, 300)
    tick()
    job = job_for(item)
    assert job.status == "RETRY" and job.attempts == 0
    assert job.error == "ML_CIRCUIT_OPEN"


def test_duplicate_dispatch_during_http_does_not_run_a_second_inference(client, monkeypatch):
    item = fallback_publication(client, monkeypatch)
    calls = []

    def dispatch_again():
        calls.append(True)
        reanalysis.process(item["reanalysis"]["id"])

    recover(monkeypatch, during=dispatch_again)
    tick()
    assert len(calls) == 1
    assert job_for(item).status == "DONE" and job_for(item).attempts == 1


@pytest.mark.parametrize(
    "field,value", [("release_id", "wrong-release"), ("content_version", 99), ("mode", "baseline")]
)
def test_untrusted_primary_response_cannot_finish_reanalysis(client, monkeypatch, field, value):
    item = fallback_publication(client, monkeypatch)
    recover(monkeypatch)
    primary = services.httpx.Client

    class Invalid(primary):
        def post(self, *args, **kwargs):
            response = super().post(*args, **kwargs)
            payload = response.json()
            payload[field] = value
            return httpx.Response(200, json=payload, request=response.request)

    monkeypatch.setattr(services.httpx, "Client", Invalid)
    tick()
    assert job_for(item).status == "RETRY" and job_for(item).result is None
    with Session() as db:
        assert db.get(Comment, item["id"]).status == "PUBLISHED"
