import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from conftest import FakeML, comment, login
from sqlalchemy import func, select

from backend import guardrails, jobs, services
from backend.config import settings
from backend.db import Session
from backend.models import AccountAction, Comment, Prediction, ReviewCase, SpamAlert, User


def send(client, text, key, parent=None):
    return client.post(
        "/api/comments", json={"text": text, "parent_id": parent}, headers={"Idempotency-Key": key}
    )


def decide(client, user_id, action="BAN", **extra):
    profile = client.get("/api/moderation/users/" + user_id).json()
    return client.post(
        "/api/moderation/users/" + user_id + "/actions",
        json={
            "action": action,
            "reason": "Reviewed the linked evidence and account history.",
            "expected_version": profile["restriction"]["version"],
            **extra,
        },
    )


def test_active_bans_are_private_and_follow_current_restrictions(client):
    path = "/api/moderation/bans"
    assert client.get(path).status_code == 401
    author = login(client)
    assert client.get(path).status_code == 403
    other = login(client, "other@test.local")
    login(client, "mod@test.local")
    old = decide(client, author["id"], hours=1).json()["action"]
    decide(client, author["id"], action="LIFT")
    current = decide(client, author["id"], hours=6).json()["action"]
    decide(client, other["id"], hours=1)
    with Session() as db:
        db.get(User, other["id"]).posting_banned_until = time.time() - 1
        db.commit()
    before = time.time()
    response = client.get(path)
    assert response.status_code == 200, response.text
    data = response.json()
    assert before <= data["server_time"] <= time.time()
    assert data["total"] == 1
    row = data["items"][0]
    assert row["user"]["id"] == author["id"]
    assert row["restriction"]["action_id"] == current["id"] != old["id"]
    assert row["restriction"]["reason"] == current["reason"]
    assert row["can_manage"] is True
    assert "password_hash" not in str(data) and "email" not in row["user"]
    assert client.get(path + "?offset=-1").status_code == 422
    assert client.get(path + "?q=" + "x" * 201).status_code == 422
    decide(client, author["id"], action="LIFT")
    assert client.get(path).json()["items"] == []
    assert client.get(path).json()["total"] == 0


def test_active_bans_search_pagination_order_and_staff_permissions(client):
    moderator = login(client, "mod@test.local")
    with Session() as db:
        password = db.get(User, moderator["id"]).password_hash
        now = time.time()
        for index in range(23):
            user = User(
                name=f"Banned {index:02d}" if index else "Literal %_ name",
                email=f"banned-{index}@test.local",
                role="author",
                password_hash=password,
                posting_banned_until=now + 3600 + index,
            )
            db.add(user)
        db.get(User, moderator["id"]).posting_banned_until = now + 7200
        db.commit()
    first = client.get("/api/moderation/bans").json()
    second = client.get("/api/moderation/bans?offset=20").json()
    assert first["total"] == second["total"] == 24
    assert len(first["items"]) == 20 and len(second["items"]) == 4
    rows = first["items"] + second["items"]
    assert len({row["user"]["id"] for row in rows}) == 24
    assert [row["restriction"]["until"] for row in rows] == sorted(
        row["restriction"]["until"] for row in rows
    )
    assert rows[-1]["user"]["id"] == moderator["id"]
    assert rows[-1]["can_manage"] is False  # Cannot lift one's own restriction.
    literal = client.get("/api/moderation/bans", params={"q": "%_"}).json()
    assert literal["total"] == 1 and literal["items"][0]["user"]["name"] == "Literal %_ name"
    login(client, "admin@test.local")
    staff = client.get("/api/moderation/bans", params={"q": moderator["name"]}).json()
    assert staff["total"] == 1 and staff["items"][0]["can_manage"] is True


def test_duplicate_alert_preserves_normal_analysis_and_publication(client, monkeypatch):
    author = login(client)
    calls = []
    original = FakeML.post
    monkeypatch.setattr(
        FakeML, "post", lambda self, *a, **k: (calls.append(1), original(self, *a, **k))[1]
    )
    first = comment(client, "Thank you for sharing.", "duplicate-0001")
    comment(client, "Thank you for sharing.", "duplicate-0002")
    third = comment(client, "Thank you for sharing.", "duplicate-0003")
    assert len(calls) == 1  # The second exact input reuses the versioned prediction.
    assert third["status"] == "PUBLISHED" and third["prediction"] is not None
    assert third["case_id"] is None
    fourth = comment(client, "A different message during this alert.", "duplicate-0004")
    assert fourth["status"] == "PUBLISHED" and fourth["prediction"] is not None
    assert len(calls) == 2
    assert client.get("/api/moderation/spam-alerts").status_code == 403
    login(client, "mod@test.local")
    alerts = client.get("/api/moderation/spam-alerts").json()
    assert len(alerts) == 1 and alerts[0]["user_id"] == author["id"]
    detail = client.get("/api/moderation/spam-alerts/" + alerts[0]["id"]).json()
    assert len(detail["evidence"]) == 4
    assert detail["evidence"][0]["comment"]["id"] == first["id"]
    feed = client.get("/api/comments").json()
    assert third["id"] in {c["id"] for c in feed}
    assert all("spam_alert" not in c for c in feed)


def test_repeated_model_flags_open_one_account_alert_without_auto_ban(client):
    author = login(client)
    for i in range(3):
        assert (
            comment(client, f"You are an idiot. Message {i}.", f"toxic-repeat-{i}")["status"]
            == "HELD"
        )
    fourth = comment(client, "You are an idiot. Another message.", "toxic-repeat-four")
    assert fourth["status"] == "HELD" and fourth["case_id"] and fourth["prediction"]
    assert client.get("/api/account/moderation").json()["restriction"]["banned"] is False
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(ReviewCase)) == 4
        assert db.scalar(select(func.count()).select_from(Prediction)) == 4
        assert db.scalar(select(func.count()).select_from(SpamAlert)) == 1
        assert db.get(User, author["id"]).posting_banned_until == 0
    login(client, "mod@test.local")
    opened = client.post("/api/cases/" + fourth["case_id"] + "/open").json()
    assert opened["spam_alert"]["user_id"] == author["id"]
    jobs.process_job(opened["brief"]["id"])
    assert client.get("/api/cases/" + fourth["case_id"]).json()["brief"]["status"] == "READY"
    assert (
        decide(client, author["id"], hours=1, alert_id=opened["spam_alert"]["id"]).status_code
        == 201
    )
    login(client)
    # A confirmed account ban rejects new work before ML and creates no fifth comment.
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Comment)) == 4
    assert send(client, "You are an idiot. Blocked now.", "after-confirmed-ban").status_code == 403
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Comment)) == 4
        assert db.scalar(select(func.count()).select_from(Prediction)) == 4


def test_evidence_sample_limit_never_blocks_submission_or_analysis(client, monkeypatch):
    monkeypatch.setattr(settings, "spam_evidence_limit", 3)
    login(client)
    for i in range(3):
        comment(client, "The same repeated message.", f"evidence-limit-{i}")
    accepted = send(client, "Something else.", "evidence-limit-over")
    assert accepted.status_code == 201 and accepted.json()["status"] == "PUBLISHED"
    assert accepted.json()["prediction"] is not None
    with Session() as db:
        from backend.models import SpamEvidence

        assert db.scalar(select(func.count()).select_from(Comment)) == 4
        assert db.scalar(select(func.count()).select_from(SpamEvidence)) == 3
        assert db.scalar(select(SpamAlert)).rejected_count == 0


@pytest.mark.parametrize("hours", [1, 3, 6, 24])
def test_ban_duration_enforced_for_posts_and_replies_and_idempotency_preserved(client, hours):
    author = login(client)
    post = comment(client, "A thoughtful contribution.", "before-ban-post")
    login(client, "mod@test.local")
    before = time.time()
    result = decide(client, author["id"], hours=hours)
    assert result.status_code == 201, result.text
    assert (
        before + hours * 3600 <= result.json()["restriction"]["until"] <= time.time() + hours * 3600
    )
    login(client)
    assert send(client, "Another post.", "during-ban-post").status_code == 403
    assert send(client, "A reply.", "during-ban-reply", post["id"]).status_code == 403
    replay = send(client, post["text"], "before-ban-post")
    assert replay.status_code == 201 and replay.json()["id"] == post["id"]
    assert client.get("/api/comments").json()[0]["status"] == "PUBLISHED"
    assert client.get("/api/auth/me").status_code == 200
    assert client.get("/api/account/moderation").json()["restriction"]["banned"] is True
    with Session() as db:
        db.get(User, author["id"]).posting_banned_until = time.time() - 1
        db.commit()
    assert send(client, "Allowed after expiry.", "after-ban-expiry").status_code == 201


def test_stale_decisions_and_invalid_duration_do_not_overwrite_history(client):
    author = login(client)
    mod = login(client, "mod@test.local")
    result = decide(client, author["id"], hours=1)
    assert result.status_code == 201
    stale = client.post(
        "/api/moderation/users/" + author["id"] + "/actions",
        json={"action": "LIFT", "reason": "A stale moderation decision.", "expected_version": 0},
    )
    assert stale.status_code == 409
    assert decide(client, author["id"], hours=2).status_code == 422
    assert decide(client, author["id"], action="WARN", hours=1).status_code == 422
    assert decide(client, mod["id"], hours=1).status_code == 403
    assert decide(client, author["id"], hours=3).status_code == 409
    assert decide(client, author["id"], action="LIFT").status_code == 201
    assert decide(client, author["id"], action="LIFT").status_code == 409


def test_appeal_is_private_unique_and_can_overturn_without_erasing_history(client):
    author = login(client)
    login(client, "mod@test.local")
    action = decide(client, author["id"], hours=3).json()["action"]
    login(client, "other@test.local")
    path = "/api/account/moderation/" + action["id"] + "/appeal"
    assert client.post(path, json={"reason": "I cannot appeal another account."}).status_code == 404
    assert client.get("/api/moderation/users/" + author["id"]).status_code == 403
    login(client)
    response = client.post(
        path, json={"reason": "Please review the original conversation context."}
    )
    assert response.status_code == 201
    assert client.post(path, json={"reason": "Duplicate appeal."}).status_code == 409
    login(client, "mod@test.local")
    appeals = client.get("/api/moderation/account-appeals").json()
    assert len(appeals) == 1 and appeals[0]["user_id"] == author["id"]
    resolve = "/api/moderation/account-appeals/" + response.json()["id"] + "/resolve"
    body = {
        "outcome": "OVERTURNED",
        "reason": "The quoted conversation was misinterpreted.",
        "expected_version": 1,
    }
    assert client.post(resolve, json=body).status_code == 200
    assert client.post(resolve, json=body).status_code == 409
    login(client)
    history = client.get("/api/account/moderation").json()
    assert not history["restriction"]["banned"]
    original = next(a for a in history["actions"] if a["id"] == action["id"])
    assert original["overturned"] and original["appeal"]["outcome"] == "OVERTURNED"


def test_overturning_an_older_ban_does_not_lift_a_new_ban(client):
    author = login(client)
    login(client, "mod@test.local")
    old = decide(client, author["id"], hours=1).json()["action"]
    decide(client, author["id"], action="LIFT")
    new = decide(client, author["id"], hours=6).json()["action"]
    login(client)
    appeal = client.post(
        "/api/account/moderation/" + old["id"] + "/appeal",
        json={"reason": "The old decision was incorrect."},
    ).json()
    login(client, "mod@test.local")
    response = client.post(
        "/api/moderation/account-appeals/" + appeal["id"] + "/resolve",
        json={
            "outcome": "OVERTURNED",
            "reason": "Only the old decision is overturned.",
            "expected_version": 3,
        },
    )
    assert response.status_code == 200
    assert (
        client.get("/api/moderation/users/" + author["id"]).json()["restriction"]["action_id"]
        == new["id"]
    )


def test_legacy_spam_hold_still_supports_individual_review_without_auto_publication(client):
    author = login(client)
    for i in range(3):
        held = comment(client, "Repeated but polite message.", f"dismiss-duplicate-{i}")
    with Session() as db:
        db.get(Comment, held["id"]).status = "SPAM_HELD"
        db.commit()
    login(client, "mod@test.local")
    alert = client.get("/api/moderation/spam-alerts").json()[0]
    assert decide(client, author["id"], action="DISMISS", alert_id=alert["id"]).status_code == 201
    assert client.get("/api/moderation/comments/" + held["id"]).json()["status"] == "SPAM_HELD"
    path = "/api/moderation/spam-alerts/" + alert["id"] + "/evidence/" + held["id"] + "/review"
    case = client.post(path).json()
    assert case["comment"]["status"] == "HELD" and case["brief"] is None
    assert client.post(path).json()["id"] == case["id"]
    opened = client.post("/api/cases/" + case["id"] + "/open").json()
    result = client.post(
        "/api/cases/" + case["id"] + "/decision",
        json={
            "action": "APPROVE",
            "reason": "Read manually: this is a polite contribution.",
            "expected_version": opened["version"],
        },
    )
    assert result.status_code == 200
    login(client)
    assert (
        comment(client, "Repeated but polite message.", "dismiss-after-reset")["status"]
        == "PUBLISHED"
    )


def test_global_ml_budget_defers_without_fallback_or_moderator_flood(client, monkeypatch):
    monkeypatch.setattr(settings, "ml_calls_per_minute", 1)
    login(client)
    comment(client, "First unique contribution.", "budget-first")
    second = comment(client, "Another unique contribution.", "budget-second")
    assert second["status"] == "PENDING_ANALYSIS" and second["prediction"] is None
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(ReviewCase)) == 0
        assert db.get(Comment, second["id"]).analysis_attempts == 0


def test_simultaneous_exact_inputs_only_run_one_inference(client, monkeypatch):
    author = login(client)
    with Session() as db:
        items = [
            Comment(
                author_id=author["id"],
                text="Concurrent duplicate input.",
                idempotency_key=f"flight-{i}",
            )
            for i in range(2)
        ]
        db.add_all(items)
        db.commit()
        ids = [c.id for c in items]
    started, release = Event(), Event()
    original = FakeML.post
    calls = []

    def slow(self, *args, **kwargs):
        calls.append(1)
        started.set()
        assert release.wait(10)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(FakeML, "post", slow)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(services.analyze, ids[0])
        assert started.wait(10)
        second = pool.submit(services.analyze, ids[1])
        try:
            second.result(timeout=10)
        finally:
            release.set()
        first.result(timeout=10)
    with Session() as db:
        c = db.get(Comment, ids[1])
        c.analysis_next_attempt = 0
        db.commit()
    services.analyze(ids[1])
    assert len(calls) == 1
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Prediction)) == 2


def test_account_quota_and_guard_outage_do_not_admit_unbounded_work(client, monkeypatch):
    monkeypatch.setattr(settings, "submission_per_minute", 1)
    login(client)
    comment(client, "One accepted message.", "quota-first")
    assert send(client, "A different message.", "quota-second").status_code == 429
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Comment)) == 1
    monkeypatch.setattr(
        guardrails, "_client", lambda: (_ for _ in ()).throw(guardrails.RedisError())
    )
    monkeypatch.setattr(settings, "rate_limit_backend", "redis")
    with pytest.raises(guardrails.GuardUnavailable):
        guardrails.take("test-outage", 1, 60)


def test_llm_budget_limits_actual_provider_calls(monkeypatch):
    monkeypatch.setattr(settings, "llm_calls_per_minute", 1)
    from backend.brief_config import PROMPT_VERSION

    snapshot = {
        "text": "A respectful contribution.",
        "policy": {"version": 1, "clauses": []},
        "metadata": {
            "generation": {
                "provider": "gemini",
                "model": "test-model",
                "prompt_version": PROMPT_VERSION,
            }
        },
    }
    brief = {
        "summary": "A contribution.",
        "observed_evidence": [],
        "ai_assessment": "Check context.",
        "matched_policy_clauses": [],
        "suggested_action": "REQUEST_MORE_REVIEW",
        "points_to_check": [],
    }
    calls = []
    monkeypatch.setattr(jobs, "_generate", lambda s: (calls.append(1) or brief, "test-model"))
    assert jobs.generate(snapshot) == (brief, "test-model")
    with pytest.raises(jobs.AllProvidersFailed):
        jobs.generate(snapshot)
    assert len(calls) == 1


def test_moderator_cannot_sanction_admin_or_change_account_role(client):
    admin = login(client, "admin@test.local")
    login(client, "mod@test.local")
    assert decide(client, admin["id"], hours=24).status_code == 403
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(AccountAction)) == 0
        assert db.get(User, admin["id"]).role == "admin"


def test_global_pending_capacity_rejects_before_model_or_new_rows(client, monkeypatch):
    author = login(client)
    monkeypatch.setattr(settings, "pending_global_limit", 1)
    with Session() as db:
        db.add(
            Comment(
                author_id=author["id"],
                text="Already waiting.",
                idempotency_key="queue-cap-existing",
            )
        )
        db.commit()
    response = send(client, "A new message.", "queue-cap-new")
    assert response.status_code == 429
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Comment)) == 1
        assert db.scalar(select(func.count()).select_from(Prediction)) == 0


def test_fallback_exact_cache_reuses_only_validated_scores(monkeypatch):
    from backend import fallback
    from backend.releases import load_release
    from backend.schemas import LABELS

    monkeypatch.setattr(settings, "ml_mode", "transformer")
    monkeypatch.setattr(settings, "ml_fallback_enabled", True)
    config = {**load_release("demo", ""), "mode": "baseline", "model_version": "cached-baseline"}
    calls = []

    class Model:
        def predict_proba(self, values):
            calls.append(values)
            return [[0.02 for _ in LABELS]]

    monkeypatch.setattr(fallback, "_baseline", lambda path: (config, Model()))
    first = fallback.fallback_prediction("An exact input for fallback.")
    second = fallback.fallback_prediction("An exact input for fallback.")
    assert first == second and len(calls) == 1
    fallback.fallback_prediction("A different input for fallback.")
    assert len(calls) == 2


def test_primary_cache_invalidates_when_release_changes(client, monkeypatch):
    login(client)
    calls = []
    original = FakeML.post
    monkeypatch.setattr(
        FakeML, "post", lambda self, *a, **k: (calls.append(1), original(self, *a, **k))[1]
    )
    comment(client, "A shared exact input.", "cache-release-first")
    login(client, "other@test.local")
    second = comment(client, "A shared exact input.", "cache-release-second")
    assert len(calls) == 1 and second["status"] == "PUBLISHED"
    release = {**services.release_config(), "threshold_version": "changed-threshold-release"}
    monkeypatch.setattr(services, "release_config", lambda: release)
    third = comment(client, "A shared exact input.", "cache-release-third")
    assert third["status"] == "PUBLISHED" and len(calls) == 2


def test_llm_capacity_failure_still_allows_manual_decisions(client, monkeypatch):
    from backend.models import BriefJob

    login(client)
    item = comment(client)
    login(client, "mod@test.local")
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_model", "test-model")
    opened = client.post("/api/cases/" + item["case_id"] + "/open").json()
    monkeypatch.setattr(
        jobs, "take", lambda *args: (_ for _ in ()).throw(guardrails.ResourceBusy())
    )
    jobs.process_job(opened["brief"]["id"])
    with Session() as db:
        job = db.get(BriefJob, opened["brief"]["id"])
        assert job.status == "RETRY" and job.error == "LLM_RESOURCE_LIMIT"
    response = client.post(
        "/api/cases/" + item["case_id"] + "/decision",
        json={
            "action": "HIDE",
            "reason": "Read manually and confirmed the direct insult.",
            "expected_version": opened["version"],
        },
    )
    assert response.status_code == 200


def test_deleted_spam_evidence_is_retained_for_moderators(client):
    login(client)
    for i in range(3):
        item = comment(client, "A repeated message for evidence.", f"deleted-evidence-{i}")
    assert client.delete("/api/comments/" + item["id"]).status_code == 200
    assert client.get("/api/moderation/comments/" + item["id"]).status_code == 403
    login(client, "mod@test.local")
    alert = client.get("/api/moderation/spam-alerts").json()[0]
    evidence = client.get("/api/moderation/spam-alerts/" + alert["id"]).json()["evidence"]
    removed = next(e for e in evidence if e["comment"]["id"] == item["id"])
    assert removed["comment"]["status"] == "DELETED" and removed["comment"]["text"] == item["text"]


def test_opening_spam_evidence_cannot_resurrect_a_concurrently_deleted_comment(client, monkeypatch):
    from backend import abuse

    login(client)
    for i in range(3):
        item = comment(client, "A message for concurrent deletion.", f"review-delete-{i}")
    login(client, "mod@test.local")
    alert = client.get("/api/moderation/spam-alerts").json()[0]
    original_lock = abuse.lock_user

    def delete_before_lock(db, user_id):
        with Session() as deleting:
            deleting.get(Comment, item["id"]).status = "DELETED"
            deleting.commit()
        return original_lock(db, user_id)

    monkeypatch.setattr(abuse, "lock_user", delete_before_lock)
    response = client.post(
        "/api/moderation/spam-alerts/" + alert["id"] + "/evidence/" + item["id"] + "/review"
    )
    assert response.status_code == 410
    with Session() as db:
        assert db.get(Comment, item["id"]).status == "DELETED"
        assert db.scalar(select(func.count()).select_from(ReviewCase)) == 0
