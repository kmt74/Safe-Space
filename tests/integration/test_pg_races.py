import os
import subprocess
from pathlib import Path

import httpx
import psycopg
import pytest

from integration_support import (
    BASE_URL,
    make_admin_with_identity,
    make_author,
    make_moderator,
    make_moderator_with_identity,
    make_second_moderator_with_identity,
    run_concurrently,
    submit_comment,
)


pytestmark = pytest.mark.integration
ROUNDS = 30
ROOT = Path(__file__).resolve().parents[2]
PG_DSN = os.environ.get("SAFESPACE_TEST_PG_DSN")
COMPOSE_PROJECT = os.environ.get("SAFESPACE_PG_RACE_PROJECT", "safespace-pg-races")
COMPOSE_FILES = ("deploy/compose/test.yml", "deploy/compose/pg-races.yml")


def _json(response, expected_status=200):
    assert response.status_code == expected_status, (
        f"{response.request.method} {response.request.url} returned "
        f"{response.status_code}: {response.text}"
    )
    return response.json()


def _compose(*args):
    command = ["docker", "compose", "-p", COMPOSE_PROJECT]
    for compose_file in COMPOSE_FILES:
        command.extend(["-f", compose_file])
    command.extend(args)
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            f"docker compose {' '.join(args)} failed:\n{result.stdout}\n{result.stderr}"
        )
    return result.stdout.strip()


def _reset_round():
    if not PG_DSN:
        raise RuntimeError("SAFESPACE_TEST_PG_DSN must point to the isolated race-test DB")
    with psycopg.connect(PG_DSN, autocommit=True) as db:
        database_name = db.execute("SELECT current_database()").fetchone()[0]
        if database_name != "safespace_pg_races":
            raise RuntimeError(
                f"Refusing to reset unexpected PostgreSQL database {database_name!r}"
            )
        db.execute(
            """
            TRUNCATE TABLE
                notifications, comment_likes, reports, appeals, decisions,
                outbox, brief_jobs, predictions, audit, review_cases, comments, sessions
            RESTART IDENTITY CASCADE
            """
        )
        db.execute("DELETE FROM users WHERE role = 'author'")
        db.execute("DELETE FROM policies WHERE id <> (SELECT MIN(id) FROM policies)")
        if not db.execute("SELECT 1 FROM policies LIMIT 1").fetchone():
            raise RuntimeError("The isolated PostgreSQL test DB has no seeded policy")
    _compose("exec", "-T", "redis", "redis-cli", "FLUSHDB")


@pytest.fixture(autouse=True)
def isolate_each_race_round():
    _reset_round()


def _held_case(author, moderator, marker):
    response, text = submit_comment(author, marker)
    submitted = _json(response, 201)
    assert submitted["status"] == "HELD"
    case = _json(moderator.get(f"/api/cases/{submitted['case_id']}"))
    assert case["status"] == "OPEN"
    return submitted, case, text


def _counts(comment_id, case_id):
    with psycopg.connect(PG_DSN) as db:
        row = db.execute(
            """
            SELECT
                (SELECT count(*) FROM decisions WHERE case_id = %s),
                (SELECT count(*) FROM audit
                    WHERE event = 'MODERATOR_DECISION' AND object_id = %s),
                (SELECT count(*) FROM audit
                    WHERE event = 'COMMENT_REPORTED' AND object_id = %s),
                (SELECT count(*) FROM audit
                    WHERE event = 'APPEAL_SUBMITTED' AND object_id = %s),
                (SELECT count(*) FROM notifications WHERE comment_id = %s),
                (SELECT count(*) FROM reports WHERE comment_id = %s),
                (SELECT count(*) FROM appeals WHERE case_id = %s)
            """,
            (
                case_id,
                comment_id,
                comment_id,
                comment_id,
                comment_id,
                comment_id,
                case_id,
            ),
        ).fetchone()
    return dict(
        zip(
            (
                "decisions",
                "decision_audits",
                "report_audits",
                "appeal_audits",
                "notifications",
                "reports",
                "appeals",
            ),
            row,
        )
    )


def _expected_versions(submitted, case):
    with psycopg.connect(PG_DSN) as db:
        content_version, model_version, threshold_version = db.execute(
            """
            SELECT c.content_version, p.model_version, p.threshold_version
            FROM comments c
            LEFT JOIN predictions p ON p.comment_id = c.id
            WHERE c.id = %s
            """,
            (submitted["id"],),
        ).fetchone()
    return {
        "content_version": content_version,
        "case_version": case["version"] + 1,
        "context_version": case["context_version"],
        "policy_version": case["policy_version"],
        "model_version": model_version,
        "threshold_version": threshold_version,
    }


@pytest.mark.parametrize("round_index", range(1, ROUNDS + 1))
def test_race01_decision_decision_one_winner(round_index):
    author, marker = make_author()
    moderator, first_user = make_moderator_with_identity()
    second_moderator, second_user = make_second_moderator_with_identity()
    admin, _ = make_admin_with_identity()
    try:
        submitted, case, _ = _held_case(author, moderator, marker)
        first = {"action": "APPROVE", "reason": f"Approve in round {round_index}."}
        second = {"action": "HIDE", "reason": f"Hide in round {round_index}."}
        before = _counts(submitted["id"], case["id"])
        responses = run_concurrently(
            lambda: moderator.post(
                f"/api/cases/{case['id']}/decision",
                json={**first, "expected_version": case["version"]},
            ),
            lambda: second_moderator.post(
                f"/api/cases/{case['id']}/decision",
                json={**second, "expected_version": case["version"]},
            ),
        )
        assert sorted(response.status_code for response in responses) == [200, 409]
        winner_index = next(i for i, response in enumerate(responses) if response.status_code == 200)
        winner_action = first if winner_index == 0 else second
        winner_actor = first_user["id"] if winner_index == 0 else second_user["id"]
        result = _json(moderator.get(f"/api/cases/{case['id']}"))
        decisions = result["comment"]["decisions"]
        assert len(decisions) == 1
        decision = decisions[0]
        assert decision["action"] == winner_action["action"]
        assert decision["reason"] == winner_action["reason"]
        assert decision["versions"] == _expected_versions(submitted, case)
        assert result["status"] == "CLOSED"
        assert result["comment"]["status"] == (
            "PUBLISHED" if decision["action"] == "APPROVE" else "HIDDEN"
        )

        audits = _json(
            admin.get(
                "/api/audit",
                params={"event": "MODERATOR_DECISION", "object_id": submitted["id"]},
            )
        )
        assert len(audits) == 1
        assert audits[0]["actor_id"] == winner_actor
        assert audits[0]["details"]["action"] == winner_action["action"]
        assert audits[0]["details"]["reason"] == winner_action["reason"]
        notification = f"{winner_action['action']}: {winner_action['reason']}"
        assert sum(
            item["comment_id"] == submitted["id"] and item["message"] == notification
            for item in _json(author.get("/api/notifications"))
        ) == 1
        after = _counts(submitted["id"], case["id"])
        assert after["decisions"] == before["decisions"] + 1
        assert after["decision_audits"] == before["decision_audits"] + 1
        assert after["notifications"] == before["notifications"] + 1
        assert after["reports"] == before["reports"]
        assert after["appeals"] == before["appeals"]
    finally:
        author.close()
        moderator.close()
        second_moderator.close()
        admin.close()


@pytest.mark.parametrize("round_index", range(1, ROUNDS + 1))
def test_race02_policy_decision_version_is_serializable(round_index):
    author, marker = make_author()
    moderator, moderator_user = make_moderator_with_identity()
    admin, admin_user = make_admin_with_identity()
    try:
        submitted, case, _ = _held_case(author, moderator, marker)
        current_policy = _json(admin.get("/api/policy"))
        expected_policy = current_policy["version"]
        action = {"action": "APPROVE", "reason": f"Approve against policy in round {round_index}."}
        before = _counts(submitted["id"], case["id"])
        decision_response, policy_response = run_concurrently(
            lambda: moderator.post(
                f"/api/cases/{case['id']}/decision",
                json={**action, "expected_version": case["version"]},
            ),
            lambda: admin.post(
                "/api/policy",
                json={
                    "name": f"PostgreSQL race policy {round_index}",
                    "clauses": current_policy["clauses"],
                    "expected_version": expected_policy,
                },
            ),
        )
        assert decision_response.status_code in {200, 409}, decision_response.text
        updated_policy = _json(policy_response, 200)
        assert updated_policy["version"] > expected_policy
        policy_audits = _json(
            admin.get(
                "/api/audit",
                params={
                    "event": "POLICY_CREATED",
                    "object_id": str(updated_policy["version"]),
                },
            )
        )
        assert len(policy_audits) == 1
        assert policy_audits[0]["actor_id"] == admin_user["id"]

        result = _json(moderator.get(f"/api/cases/{case['id']}"))
        if decision_response.status_code == 200:
            assert result["status"] == "CLOSED"
            assert result["policy_version"] == expected_policy
            decision = result["comment"]["decisions"][0]
            assert decision["versions"]["policy_version"] == expected_policy
            assert decision["reason"] == action["reason"]
            decision_audits = _json(
                admin.get(
                    "/api/audit",
                    params={
                        "event": "MODERATOR_DECISION",
                        "object_id": submitted["id"],
                    },
                )
            )
            assert len(decision_audits) == 1
            assert decision_audits[0]["actor_id"] == moderator_user["id"]
            assert decision_audits[0]["details"]["policy_version"] == expected_policy
            after = _counts(submitted["id"], case["id"])
            assert after["decisions"] == before["decisions"] + 1
            assert after["decision_audits"] == before["decision_audits"] + 1
            assert after["notifications"] == before["notifications"] + 1
        else:
            assert result["status"] == "OPEN"
            assert result["version"] == case["version"] + 1
            assert result["policy_version"] == updated_policy["version"]
            assert result["comment"]["decisions"] == []
            after = _counts(submitted["id"], case["id"])
            assert after["decisions"] == before["decisions"]
            assert after["decision_audits"] == before["decision_audits"]
            assert after["notifications"] == before["notifications"]
        assert after["reports"] == before["reports"]
        assert after["appeals"] == before["appeals"]
    finally:
        author.close()
        moderator.close()
        admin.close()


@pytest.mark.parametrize("round_index", range(1, ROUNDS + 1))
def test_race03_report_and_closed_case_decision_are_explicit(round_index):
    author, marker = make_author()
    first_reporter, _ = make_author()
    second_reporter, _ = make_author()
    moderator = make_moderator()
    admin, _ = make_admin_with_identity()
    try:
        submitted_response, _ = submit_comment(
            author,
            marker,
            f"A respectful comment for PostgreSQL round {round_index}.",
        )
        submitted = _json(submitted_response, 201)
        assert submitted["status"] == "PUBLISHED"
        _json(
            first_reporter.post(
                f"/api/comments/{submitted['id']}/report",
                json={"reason": f"Initial report in round {round_index}."},
            )
        )
        cases = _json(moderator.get("/api/cases"))
        case = next(item for item in cases if item["comment"]["id"] == submitted["id"])
        approved = _json(
            moderator.post(
                f"/api/cases/{case['id']}/decision",
                json={
                    "action": "APPROVE",
                    "reason": f"Approve in round {round_index}.",
                    "expected_version": case["version"],
                },
            )
        )
        assert approved["status"] == "CLOSED"
        assert approved["comment"]["status"] == "PUBLISHED"
        before = _counts(submitted["id"], case["id"])

        decision_response, report_response = run_concurrently(
            lambda: moderator.post(
                f"/api/cases/{case['id']}/decision",
                json={
                    "action": "HIDE",
                    "reason": f"Stale decision in round {round_index}.",
                    "expected_version": approved["version"],
                },
            ),
            lambda: second_reporter.post(
                f"/api/comments/{submitted['id']}/report",
                json={"reason": f"Concurrent report in round {round_index}."},
            ),
        )
        assert decision_response.status_code == 409, decision_response.text
        _json(report_response, 200)
        refreshed = _json(moderator.get(f"/api/cases/{case['id']}"))
        assert refreshed["status"] == "OPEN"
        assert refreshed["comment"]["status"] == "HELD"
        assert len(refreshed["reports"]) == 2
        after_race = _counts(submitted["id"], case["id"])
        assert after_race["decisions"] == before["decisions"]
        assert after_race["decision_audits"] == before["decision_audits"]
        assert after_race["report_audits"] == before["report_audits"] + 1
        assert after_race["reports"] == before["reports"] + 1
        assert after_race["notifications"] == before["notifications"] + 1

        retry = _json(
            moderator.post(
                f"/api/cases/{case['id']}/decision",
                json={
                    "action": "HIDE",
                    "reason": f"Retry after report in round {round_index}.",
                    "expected_version": refreshed["version"],
                },
            ),
            200,
        )
        assert retry["status"] == "CLOSED"
        assert retry["comment"]["status"] == "HIDDEN"
        after_retry = _counts(submitted["id"], case["id"])
        assert after_retry["decisions"] == after_race["decisions"] + 1
        assert after_retry["decision_audits"] == after_race["decision_audits"] + 1
        assert after_retry["notifications"] == after_race["notifications"] + 1
        audits = _json(
            admin.get(
                "/api/audit",
                params={"event": "MODERATOR_DECISION", "object_id": submitted["id"]},
            )
        )
        assert {
            (item["details"]["action"], item["details"]["reason"])
            for item in audits
        } == {
            ("APPROVE", f"Approve in round {round_index}."),
            ("HIDE", f"Retry after report in round {round_index}."),
        }
    finally:
        author.close()
        first_reporter.close()
        second_reporter.close()
        moderator.close()
        admin.close()


@pytest.mark.parametrize("round_index", range(1, ROUNDS + 1))
def test_race03_both_valid_serial_orders_succeed(round_index):
    author, marker = make_author()
    first_reporter, _ = make_author()
    second_reporter, _ = make_author()
    moderator = make_moderator()
    try:
        submitted_response, _ = submit_comment(
            author,
            marker,
            f"A respectful comment for serial-order round {round_index}.",
        )
        submitted = _json(submitted_response, 201)
        assert submitted["status"] == "PUBLISHED"

        report_first = _json(
            first_reporter.post(
                f"/api/comments/{submitted['id']}/report",
                json={"reason": f"Report before decision in round {round_index}."},
            )
        )
        assert report_first == {"ok": True}
        case_items = _json(moderator.get("/api/cases"))
        case = next(
            item for item in case_items if item["comment"]["id"] == submitted["id"]
        )
        assert case["status"] == "OPEN"
        assert case["comment"]["status"] == "HELD"
        after_report = _counts(submitted["id"], case["id"])

        approved = _json(
            moderator.post(
                f"/api/cases/{case['id']}/decision",
                json={
                    "action": "APPROVE",
                    "reason": f"Decision after report in round {round_index}.",
                    "expected_version": case["version"],
                },
            )
        )
        assert approved["status"] == "CLOSED"
        assert approved["comment"]["status"] == "PUBLISHED"
        after_decision = _counts(submitted["id"], case["id"])
        assert after_decision["reports"] == after_report["reports"]
        assert after_decision["report_audits"] == after_report["report_audits"]
        assert after_decision["decisions"] == after_report["decisions"] + 1
        assert after_decision["decision_audits"] == after_report["decision_audits"] + 1
        assert after_decision["notifications"] == after_report["notifications"] + 1

        report_after_decision = _json(
            second_reporter.post(
                f"/api/comments/{submitted['id']}/report",
                json={"reason": f"Report after decision in round {round_index}."},
            )
        )
        assert report_after_decision == {"ok": True}
        reopened = _json(moderator.get(f"/api/cases/{case['id']}"))
        assert reopened["status"] == "OPEN"
        assert reopened["comment"]["status"] == "HELD"
        assert len(reopened["reports"]) == 2
        assert len(reopened["comment"]["decisions"]) == 1
        after_second_report = _counts(submitted["id"], case["id"])
        assert after_second_report["reports"] == after_decision["reports"] + 1
        assert after_second_report["report_audits"] == after_decision["report_audits"] + 1
        assert after_second_report["decisions"] == after_decision["decisions"]
        assert after_second_report["decision_audits"] == after_decision["decision_audits"]
        assert after_second_report["notifications"] == after_decision["notifications"] + 1
    finally:
        author.close()
        first_reporter.close()
        second_reporter.close()
        moderator.close()


@pytest.mark.parametrize("round_index", range(1, ROUNDS + 1))
def test_race04_duplicate_appeals_race_to_one_record(round_index):
    author, marker = make_author()
    moderator = make_moderator()
    duplicate_author = None
    try:
        submitted, case, _ = _held_case(author, moderator, marker)
        hidden = _json(
            moderator.post(
                f"/api/cases/{case['id']}/decision",
                json={
                    "action": "HIDE",
                    "reason": f"Hide before appeal in round {round_index}.",
                    "expected_version": case["version"],
                },
            )
        )
        duplicate_author = httpx.Client(base_url=BASE_URL, timeout=20)
        duplicate_author.cookies.update(author.cookies)
        before = _counts(submitted["id"], case["id"])
        payload = {"reason": f"Appeal reason in round {round_index}."}
        responses = run_concurrently(
            lambda: author.post(
                f"/api/comments/{submitted['id']}/appeal", json=payload
            ),
            lambda: duplicate_author.post(
                f"/api/comments/{submitted['id']}/appeal", json=payload
            ),
        )
        assert sorted(response.status_code for response in responses) == [200, 409]
        result = _json(moderator.get(f"/api/cases/{case['id']}"))
        assert result["status"] == "APPEALED"
        assert len(result["appeals"]) == 1
        assert result["appeals"][0]["outcome"] is None
        after = _counts(submitted["id"], case["id"])
        assert after["appeals"] == before["appeals"] + 1
        assert after["appeal_audits"] == before["appeal_audits"] + 1
        assert after["decisions"] == before["decisions"]
        assert after["decision_audits"] == before["decision_audits"]
        assert after["notifications"] == before["notifications"]
        assert hidden["status"] == "CLOSED"
    finally:
        author.close()
        if duplicate_author is not None:
            duplicate_author.close()
        moderator.close()


@pytest.mark.parametrize("round_index", range(1, ROUNDS + 1))
def test_race05_stale_and_closed_decisions_leave_no_side_effects(round_index):
    author, marker = make_author()
    moderator = make_moderator()
    try:
        submitted, case, _ = _held_case(author, moderator, marker)
        stale_version = case["version"]
        closed = _json(
            moderator.post(
                f"/api/cases/{case['id']}/decision",
                json={
                    "action": "HIDE",
                    "reason": f"Close before stale checks in round {round_index}.",
                    "expected_version": stale_version,
                },
            )
        )
        assert closed["status"] == "CLOSED"
        snapshot = _counts(submitted["id"], case["id"])
        stale_response = moderator.post(
            f"/api/cases/{case['id']}/decision",
            json={
                "action": "APPROVE",
                "reason": f"Stale request in round {round_index}.",
                "expected_version": stale_version,
            },
        )
        assert stale_response.status_code == 409, stale_response.text
        assert _counts(submitted["id"], case["id"]) == snapshot
        closed_response = moderator.post(
            f"/api/cases/{case['id']}/decision",
            json={
                "action": "APPROVE",
                "reason": f"Closed request in round {round_index}.",
                "expected_version": closed["version"],
            },
        )
        assert closed_response.status_code == 409, closed_response.text
        assert _counts(submitted["id"], case["id"]) == snapshot
        result = _json(moderator.get(f"/api/cases/{case['id']}"))
        assert result["status"] == "CLOSED"
        assert result["comment"]["status"] == "HIDDEN"
        assert len(result["comment"]["decisions"]) == 1
    finally:
        author.close()
        moderator.close()


@pytest.mark.parametrize("round_index", range(1, ROUNDS + 1))
def test_race06_rbac_ownership_and_denied_request_invariants(round_index):
    author, marker = make_author()
    other_author, _ = make_author()
    moderator = make_moderator()
    admin, _ = make_admin_with_identity()
    anonymous = httpx.Client(base_url=BASE_URL, timeout=20)
    try:
        submitted, case, _ = _held_case(author, moderator, marker)
        current_policy = _json(admin.get("/api/policy"))
        policy_payload = {
            "name": f"Unauthorized policy {round_index}",
            "clauses": current_policy["clauses"],
            "expected_version": current_policy["version"],
        }
        denied_snapshot = _counts(submitted["id"], case["id"])
        denied_requests = [
            anonymous.get("/api/cases"),
            anonymous.get(f"/api/cases/{case['id']}"),
            anonymous.post(f"/api/cases/{case['id']}/open"),
            anonymous.post(
                f"/api/cases/{case['id']}/decision",
                json={
                    "action": "HIDE",
                    "reason": f"Anonymous decision in round {round_index}.",
                    "expected_version": case["version"],
                },
            ),
            anonymous.post(
                f"/api/comments/{submitted['id']}/report",
                json={"reason": f"Anonymous report in round {round_index}."},
            ),
            anonymous.post(
                f"/api/comments/{submitted['id']}/appeal",
                json={"reason": f"Anonymous appeal in round {round_index}."},
            ),
            anonymous.post("/api/policy", json=policy_payload),
            anonymous.get("/api/audit"),
            anonymous.get("/api/decisions"),
            anonymous.get("/api/notifications"),
        ]
        assert [response.status_code for response in denied_requests] == [401] * len(
            denied_requests
        )
        assert _counts(submitted["id"], case["id"]) == denied_snapshot

        author_denied = author.post(
            f"/api/cases/{case['id']}/decision",
            json={
                "action": "HIDE",
                "reason": f"Author decision attempt in round {round_index}.",
                "expected_version": case["version"],
            },
        )
        assert author_denied.status_code == 403
        assert _counts(submitted["id"], case["id"]) == denied_snapshot
        assert author.get("/api/cases").status_code == 403
        assert author.get("/api/audit").status_code == 403
        assert author.post("/api/policy", json=policy_payload).status_code == 403
        assert _counts(submitted["id"], case["id"]) == denied_snapshot

        _json(
            moderator.post(
                f"/api/cases/{case['id']}/decision",
                json={
                    "action": "HIDE",
                    "reason": f"Hide for appeal ownership checks in round {round_index}.",
                    "expected_version": case["version"],
                },
            )
        )
        hidden_snapshot = _counts(submitted["id"], case["id"])
        other_appeal = other_author.post(
            f"/api/comments/{submitted['id']}/appeal",
            json={"reason": f"Other user's appeal in round {round_index}."},
        )
        moderator_appeal = moderator.post(
            f"/api/comments/{submitted['id']}/appeal",
            json={"reason": f"Moderator impersonation in round {round_index}."},
        )
        assert other_appeal.status_code == 404
        assert moderator_appeal.status_code == 404
        assert _counts(submitted["id"], case["id"]) == hidden_snapshot

        second_submitted, second_case, _ = _held_case(
            author, moderator, f"{marker}-concurrent"
        )
        before_race = _counts(second_submitted["id"], second_case["id"])
        decision_payload = {
            "action": "APPROVE",
            "reason": f"Moderator decision in round {round_index}.",
            "expected_version": second_case["version"],
        }
        moderator_response, author_response = run_concurrently(
            lambda: moderator.post(
                f"/api/cases/{second_case['id']}/decision",
                json=decision_payload,
            ),
            lambda: author.post(
                f"/api/cases/{second_case['id']}/decision",
                json=decision_payload,
            ),
        )
        assert moderator_response.status_code == 200, moderator_response.text
        assert author_response.status_code == 403, author_response.text
        after_race = _counts(second_submitted["id"], second_case["id"])
        assert after_race["decisions"] == before_race["decisions"] + 1
        assert after_race["decision_audits"] == before_race["decision_audits"] + 1
        assert after_race["notifications"] == before_race["notifications"] + 1
        assert after_race["appeals"] == before_race["appeals"]
        assert after_race["reports"] == before_race["reports"]
    finally:
        anonymous.close()
        author.close()
        other_author.close()
        moderator.close()
        admin.close()


@pytest.mark.parametrize("round_index", range(1, ROUNDS + 1))
def test_race07_decision_audit_notification_versions_match(round_index):
    author, marker = make_author()
    moderator, moderator_user = make_moderator_with_identity()
    admin, _ = make_admin_with_identity()
    try:
        submitted, case, _ = _held_case(author, moderator, marker)
        expected_versions = _expected_versions(submitted, case)
        before = _counts(submitted["id"], case["id"])
        reason = f"Traceable decision in round {round_index}."
        result = _json(
            moderator.post(
                f"/api/cases/{case['id']}/decision",
                json={
                    "action": "APPROVE",
                    "reason": reason,
                    "expected_version": case["version"],
                },
            )
        )
        decisions = result["comment"]["decisions"]
        assert len(decisions) == 1
        decision = decisions[0]
        assert decision["action"] == "APPROVE"
        assert decision["reason"] == reason
        assert decision["versions"] == expected_versions

        audits = _json(
            admin.get(
                "/api/audit",
                params={"event": "MODERATOR_DECISION", "object_id": submitted["id"]},
            )
        )
        assert len(audits) == 1
        assert audits[0]["actor_id"] == moderator_user["id"]
        assert audits[0]["details"] == {
            "action": "APPROVE",
            "reason": reason,
            **expected_versions,
        }
        notifications = _json(author.get("/api/notifications"))
        assert sum(
            item["comment_id"] == submitted["id"] and item["message"] == f"APPROVE: {reason}"
            for item in notifications
        ) == 1
        after = _counts(submitted["id"], case["id"])
        assert after["decisions"] == before["decisions"] + 1
        assert after["decision_audits"] == before["decision_audits"] + 1
        assert after["notifications"] == before["notifications"] + 1
        assert after["reports"] == before["reports"]
        assert after["appeals"] == before["appeals"]
    finally:
        author.close()
        moderator.close()
        admin.close()
