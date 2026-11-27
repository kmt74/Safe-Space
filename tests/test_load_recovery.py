import json
import time

from conftest import comment, login
from sqlalchemy import func, select

from backend import dispatcher, guardrails, telemetry
from backend.config import settings
from backend.db import Session
from backend.models import Audit, Comment, LoginSession, Prediction, ReviewCase


def test_capacity_retry_recovers_before_crash_grace_without_duplicate_routing(client, monkeypatch):
    monkeypatch.setattr(settings, "ml_max_concurrent", 1)
    login(client)
    with guardrails.lease("ml:global", 1):
        item = comment(client, "Thank you for your helpful explanation.")
    assert item["status"] == "PENDING_ANALYSIS"
    with Session() as db:
        pending = db.get(Comment, item["id"])
        assert pending.analysis_attempts == 0
        assert 0 < pending.analysis_next_attempt - time.time() <= 0.5
        pending.analysis_next_attempt = time.time() - 0.01
        db.commit()
    dispatcher.tick()
    dispatcher.tick()
    with Session() as db:
        assert db.get(Comment, item["id"]).status == "PUBLISHED"
        assert db.scalar(select(func.count()).select_from(Prediction)) == 1
        assert db.scalar(select(func.count()).select_from(ReviewCase)) == 0
        assert (
            db.scalar(
                select(func.count()).select_from(Audit).where(Audit.event == "COMMENT_ROUTED")
            )
            == 1
        )


def test_dispatcher_keeps_fresh_inflight_grace_and_future_retry(monkeypatch, client):
    author = login(client)
    now = time.time()
    with Session() as db:
        items = [
            Comment(
                author_id=author["id"],
                text="Recovery selector fixture.",
                idempotency_key=str(i),
                created=created,
                analysis_next_attempt=due,
                status=status,
            )
            for i, (created, due, status) in enumerate(
                [
                    (now, 0, "PENDING_ANALYSIS"),
                    (now - 31, 0, "PENDING_ANALYSIS"),
                    (now, now - 1, "PENDING_ANALYSIS"),
                    (now - 40, now + 60, "PENDING_ANALYSIS"),
                    (now - 40, now - 1, "DELETED"),
                ]
            )
        ]
        db.add_all(items)
        db.commit()
        expected = {items[1].id, items[2].id}
    selected = []
    monkeypatch.setattr(dispatcher, "analyze", selected.append)
    dispatcher.tick()
    assert set(selected) == expected


def test_budget_retry_waits_for_actual_window_instead_of_polling_every_half_second(
    client, monkeypatch
):
    monkeypatch.setattr(settings, "ml_calls_per_minute", 1)
    login(client)
    comment(client, "First helpful explanation.", key="budget-timing-first")
    item = comment(client, "Second distinct explanation.", key="budget-timing-second")
    assert item["status"] == "PENDING_ANALYSIS"
    with Session() as db:
        pending = db.get(Comment, item["id"])
        assert pending.analysis_attempts == 0
        assert 40 < pending.analysis_next_attempt - time.time() <= 62


def test_accounts_share_ip_without_sharing_account_quota_and_new_session_cannot_reset_it(
    client, monkeypatch
):
    monkeypatch.setattr(settings, "write_account_per_minute", 2)
    monkeypatch.setattr(settings, "write_ip_per_minute", 20)
    login(client)
    comment(client, "One helpful message.", key="shared-ip-one")
    comment(client, "Another helpful message.", key="shared-ip-two")
    login(client)  # A different valid session for the same account.
    response = client.post(
        "/api/comments",
        json={"text": "Third message.", "language": "en"},
        headers={"Idempotency-Key": "shared-ip-three"},
    )
    assert response.status_code == 429 and "Retry-After" in response.headers
    login(client, "other@test.local")
    assert (
        comment(client, "A separate account contribution.", key="shared-ip-other")["status"]
        == "PUBLISHED"
    )


def test_forged_sessions_and_forwarded_headers_cannot_bypass_ip_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "write_ip_per_minute", 2)
    for i, status in enumerate([401, 401, 429]):
        client.cookies.set("ss_session", f"forged-session-{i}")
        response = client.post(
            "/api/comments",
            json={"text": "Test", "language": "en"},
            headers={
                "Idempotency-Key": f"forged-{i}",
                "X-Forwarded-For": f"192.0.2.{i + 1}",
                "CF-Connecting-IP": f"192.0.2.{i + 1}",
            },
        )
        assert response.status_code == status


def test_expired_session_does_not_consume_account_quota(client, monkeypatch):
    monkeypatch.setattr(settings, "write_account_per_minute", 1)
    author = login(client)
    with Session() as db:
        for session in db.scalars(select(LoginSession).where(LoginSession.user_id == author["id"])):
            session.expires = time.time() - 1
        db.commit()
    assert (
        client.post(
            "/api/comments",
            json={"text": "Test", "language": "en"},
            headers={"Idempotency-Key": "expired-session"},
        ).status_code
        == 401
    )
    login(client)
    assert comment(client, "A valid account contribution.")["status"] == "PUBLISHED"


def test_auth_ip_protection_is_independent_of_write_capacity(client, monkeypatch):
    monkeypatch.setattr(settings, "auth_ip_per_minute", 1)
    monkeypatch.setattr(settings, "write_ip_per_minute", 1000)
    login(client)
    assert (
        client.post(
            "/api/auth/login", json={"email": "author@test.local", "password": "TestingPass42!"}
        ).status_code
        == 429
    )


def test_timings_correlate_request_and_comment_without_logging_content_or_cookie(
    client, monkeypatch
):
    lines = []
    monkeypatch.setattr(telemetry.log, "info", lines.append)
    login(client)
    token = client.cookies.get("ss_session")
    secret_text = "Private marker in a respectful contribution."
    response = client.post(
        "/api/comments",
        json={"text": secret_text, "language": "en"},
        headers={
            "Idempotency-Key": "telemetry-private",
            "X-Request-ID": "untrusted-client-request-id",
        },
    )
    assert response.status_code == 201
    events = [json.loads(line) for line in lines]
    request_id = response.headers["X-Request-ID"]
    matched = [e for e in events if e.get("request_id") == request_id]
    assert {
        "auth",
        "db_connect",
        "submission_admission",
        "ml_lease",
        "ml_http",
        "ml_inference",
        "routing",
        "request",
    } <= {e["stage"] for e in matched}
    assert any(e.get("comment_id") == response.json()["id"] for e in matched)
    assert secret_text not in "".join(lines) and token not in "".join(lines)
    assert "untrusted-client-request-id" not in "".join(lines)
