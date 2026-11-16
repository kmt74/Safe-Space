import pytest
from conftest import FakeML, comment, login
from sqlalchemy import event, select
from sqlalchemy.exc import SQLAlchemyError

from backend import jobs
from backend.db import Session
from backend.jobs import process_job
from backend.models import Audit, BriefJob, Comment, Decision, Notification, Prediction
from backend.schemas import validate_brief
from backend.services import analyze


def test_publish_and_idempotency(client):
    login(client)
    a = comment(client, "Thank you for sharing your thoughts.")
    assert a["status"] == "PUBLISHED"
    assert comment(client, "Thank you for sharing your thoughts.")["id"] == a["id"]
    assert (
        client.post(
            "/api/comments",
            json={"text": "Different text"},
            headers={"Idempotency-Key": "test-idempotency-001"},
        ).status_code
        == 409
    )
    assert len(client.get("/api/comments").json()) == 1


def test_hold_brief_hide_appeal_restore(client):
    login(client)
    c = comment(client)
    assert c["status"] == "HELD"
    assert client.get("/api/comments").json() == []
    login(client, "mod@test.local")
    case = client.post("/api/cases/" + c["case_id"] + "/open").json()
    process_job(case["brief"]["id"])
    case = client.get("/api/cases/" + c["case_id"]).json()
    assert case["brief"]["status"] == "READY"
    assert case["brief"]["provider"] == "demo"
    response = client.post(
        "/api/cases/" + case["id"] + "/decision",
        json={
            "action": "HIDE",
            "reason": "Direct personal insult under P01.",
            "expected_version": case["version"],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["comment"]["status"] == "HIDDEN"
    login(client)
    assert (
        client.post(
            "/api/comments/" + c["id"] + "/appeal",
            json={"reason": "This was a quote, please reconsider."},
        ).status_code
        == 200
    )
    login(client, "mod@test.local")
    case = client.post("/api/cases/" + c["case_id"] + "/open").json()
    assert case["kind"] == "appeal"
    r = client.post(
        "/api/cases/" + case["id"] + "/decision",
        json={
            "action": "OVERTURNED",
            "reason": "Quotation context is acceptable.",
            "expected_version": case["version"],
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["comment"]["status"] == "PUBLISHED"
    assert [d["action"] for d in r.json()["comment"]["decisions"]] == ["HIDE", "OVERTURNED"]
    assert r.json()["appeals"][0]["outcome"] == "OVERTURNED"


def test_rbac_and_ownership(client):
    assert client.get("/api/cases").status_code == 401
    login(client)
    c = comment(client)
    assert client.get("/api/cases").status_code == 403
    assert client.get("/api/audit").status_code == 403
    assert (
        client.post(
            "/api/cases/" + c["case_id"] + "/decision",
            json={"action": "HIDE", "reason": "Fake decision", "expected_version": 1},
        ).status_code
        == 403
    )
    login(client, "other@test.local")
    assert client.get("/api/comments/mine").json() == []
    assert (
        client.post(
            "/api/comments/" + c["id"] + "/appeal", json={"reason": "Not my comment"}
        ).status_code
        == 404
    )


def test_report_published_content(client):
    login(client)
    c = comment(client, "Thank you for the explanation.")
    login(client, "other@test.local")
    r = client.post(
        "/api/comments/" + c["id"] + "/report", json={"reason": "Please check the context."}
    )
    assert r.status_code == 200
    assert client.get("/api/comments").json() == []
    assert client.post(
        "/api/comments/" + c["id"] + "/report", json={"reason": "Please check the context."}
    ).json()["duplicate"]


def test_ml_failure_never_publishes(client):
    FakeML.error = True
    login(client)
    c = comment(client, "A thoughtful comment about community guidelines.")
    assert c["status"] == "UNANALYZED"
    assert c["prediction"]["scores"] is None
    assert c["case_id"]
    assert client.get("/api/comments").json() == []
    login(client, "mod@test.local")
    case = client.post("/api/cases/" + c["case_id"] + "/open").json()
    with Session() as db:
        assert db.get(BriefJob, case["brief"]["id"]).snapshot["scores"] is None


def test_conflicting_decision_rejected(client):
    login(client)
    c = comment(client)
    login(client, "mod@test.local")
    case = client.post("/api/cases/" + c["case_id"] + "/open").json()
    body = {
        "action": "APPROVE",
        "reason": "Reviewed in full context",
        "expected_version": case["version"],
    }
    assert client.post("/api/cases/" + case["id"] + "/decision", json=body).status_code == 200
    body["action"] = "HIDE"
    assert client.post("/api/cases/" + case["id"] + "/decision", json=body).status_code == 409
    with Session() as db:
        assert len(list(db.scalars(select(Decision)))) == 1


def test_late_brief_and_duplicate_job(client):
    login(client)
    c = comment(client)
    login(client, "mod@test.local")
    case = client.post("/api/cases/" + c["case_id"] + "/open").json()
    j = case["brief"]["id"]
    client.post(
        "/api/cases/" + case["id"] + "/decision",
        json={
            "action": "APPROVE",
            "reason": "Manual decision without AI",
            "expected_version": case["version"],
        },
    )
    process_job(j)
    process_job(j)
    with Session() as db:
        assert db.get(BriefJob, j).status == "STALE"
        assert db.get(BriefJob, j).attempts == 1
        assert db.get(Comment, c["id"]).status == "PUBLISHED"


def test_policy_version_invalidates_brief(client):
    login(client)
    c = comment(client)
    login(client, "mod@test.local")
    case = client.post("/api/cases/" + c["case_id"] + "/open").json()
    old_context = case["context_version"]
    process_job(case["brief"]["id"])
    login(client, "admin@test.local")
    p = client.get("/api/policy").json()
    r = client.post(
        "/api/policy",
        json={"name": "Policy v2", "expected_version": p["version"], "clauses": p["clauses"]},
    )
    assert r.status_code == 200, r.text
    case = client.get("/api/cases/" + case["id"]).json()
    assert case["context_version"] != old_context
    assert case["brief"] is None
    assert (
        client.post(
            "/api/policy",
            json={"name": "Stale write", "expected_version": p["version"], "clauses": p["clauses"]},
        ).status_code
        == 409
    )


def test_more_review_then_approve(client):
    login(client)
    c = comment(client)
    login(client, "mod@test.local")
    case = client.post("/api/cases/" + c["case_id"] + "/open").json()
    r = client.post(
        "/api/cases/" + case["id"] + "/decision",
        json={
            "action": "REQUEST_MORE_REVIEW",
            "reason": "Need another moderator to check",
            "expected_version": case["version"],
        },
    )
    assert r.json()["status"] == "NEEDS_MORE_REVIEW"
    assert len(client.get("/api/cases").json()) == 1


def test_invalid_language_length_and_cross_origin(client):
    login(client)
    assert (
        client.post(
            "/api/comments", json={"text": "x" * 1001}, headers={"Idempotency-Key": "long-test-key"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/comments",
            json={"text": "Tôi rất thích những bài viết trong cộng đồng này"},
            headers={"Idempotency-Key": "lang-test-key"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/comments",
            json={"text": "Hello everyone"},
            headers={"Idempotency-Key": "csrf-test-key", "Origin": "https://evil.example"},
        ).status_code
        == 403
    )


def test_validator_rejects_unknown_clauses_and_fake_quotes():
    snapshot = {"text": "Hello world", "policy": {"clauses": [{"id": "P01"}]}}
    valid = {
        "summary": "Hello",
        "observed_evidence": [],
        "ai_assessment": "Check context",
        "matched_policy_clauses": [],
        "suggested_action": "APPROVE",
        "points_to_check": [],
    }
    assert validate_brief(valid, snapshot)
    with pytest.raises(ValueError):
        validate_brief(
            {**valid, "observed_evidence": [{"quote": "made up", "explanation": "bad"}]}, snapshot
        )
    with pytest.raises(ValueError):
        validate_brief(
            {
                **valid,
                "matched_policy_clauses": [
                    {"clause_id": "FAKE", "quote": "Hello", "explanation": "bad"}
                ],
            },
            snapshot,
        )


def test_llm_retries_are_bounded_and_do_not_block_decision(client, monkeypatch):
    login(client)
    c = comment(client)
    login(client, "mod@test.local")
    case = client.post("/api/cases/" + c["case_id"] + "/open").json()

    def broken(_):
        raise RuntimeError("provider timeout")

    monkeypatch.setattr(jobs, "generate", broken)
    for _ in range(5):
        process_job(case["brief"]["id"])
    with Session() as db:
        job = db.get(BriefJob, case["brief"]["id"])
        assert job.status == "FAILED"
        assert job.attempts == 3
    assert (
        client.post(
            "/api/cases/" + case["id"] + "/decision",
            json={
                "action": "HIDE",
                "reason": "Human review still available",
                "expected_version": case["version"],
            },
        ).status_code
        == 200
    )


def test_decision_and_audit_rollback_together(client):
    login(client)
    c = comment(client)
    login(client, "mod@test.local")
    case = client.post("/api/cases/" + c["case_id"] + "/open").json()

    def reject(session, flush_context, instances):
        if any(isinstance(x, Notification) for x in session.new):
            raise SQLAlchemyError("simulated write failure")

    event.listen(Session, "before_flush", reject)
    try:
        r = client.post(
            "/api/cases/" + case["id"] + "/decision",
            json={
                "action": "HIDE",
                "reason": "Atomicity test decision",
                "expected_version": case["version"],
            },
        )
    finally:
        event.remove(Session, "before_flush", reject)
    assert r.status_code == 503
    with Session() as db:
        assert db.get(Comment, c["id"]).status == "UNDER_REVIEW"
        assert list(db.scalars(select(Decision))) == []
        assert list(db.scalars(select(Audit).where(Audit.event == "MODERATOR_DECISION"))) == []


def test_pending_recovery_only_applies_once(client):
    login(client)
    c = comment(client, "Thanks for helping everyone.")
    analyze(c["id"])
    analyze(c["id"])
    with Session() as db:
        assert (
            len(list(db.scalars(select(Prediction).where(Prediction.comment_id == c["id"])))) == 1
        )


def test_comment_likes_and_favorites(client):
    login(client)
    c = comment(client, "This is a great day for community.")
    assert c["status"] == "PUBLISHED"
    assert c["likes_count"] == 0
    assert c["liked_by_me"] is False

    # Like comment
    r = client.post(f"/api/comments/{c['id']}/like")
    assert r.status_code == 200
    data = r.json()
    assert data["liked"] is True
    assert data["likes_count"] == 1

    # In feed
    feed = client.get("/api/comments").json()
    matched = [item for item in feed if item["id"] == c["id"]][0]
    assert matched["likes_count"] == 1
    assert matched["liked_by_me"] is True

    # In favorites
    favs = client.get("/api/comments/favorites").json()
    assert len(favs) == 1
    assert favs[0]["id"] == c["id"]

    # Another user checks feed
    login(client, "other@test.local")
    feed_other = client.get("/api/comments").json()
    matched_other = [item for item in feed_other if item["id"] == c["id"]][0]
    assert matched_other["likes_count"] == 1
    assert matched_other["liked_by_me"] is False
    assert client.get("/api/comments/favorites").json() == []

    # Second user also likes comment
    r2 = client.post(f"/api/comments/{c['id']}/like")
    assert r2.status_code == 200
    assert r2.json()["likes_count"] == 2
    assert r2.json()["liked"] is True
    assert len(client.get("/api/comments/favorites").json()) == 1

    # First user unlikes comment
    login(client)
    r_unlike = client.post(f"/api/comments/{c['id']}/like")
    assert r_unlike.status_code == 200
    assert r_unlike.json()["liked"] is False
    assert r_unlike.json()["likes_count"] == 1
    assert client.get("/api/comments/favorites").json() == []
