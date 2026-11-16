import httpx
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


def _json(response, expected_status=200):
    assert response.status_code == expected_status, (
        f"{response.request.method} {response.request.url} returned "
        f"{response.status_code}: {response.text}"
    )
    return response.json()


def _open_held_case(author, moderator, marker):
    response, _ = submit_comment(author, marker)
    submitted = _json(response, 201)
    assert submitted["status"] == "HELD"
    opened = _json(moderator.post(f"/api/cases/{submitted['case_id']}/open"))
    assert opened["status"] == "UNDER_REVIEW"
    return submitted, opened


def _assert_single_decision(admin, moderator, author, opened, submitted, winner):
    case = _json(moderator.get(f"/api/cases/{opened['id']}"))
    decisions = case["comment"]["decisions"]
    assert len(decisions) == 1
    decision = decisions[0]
    assert decision["action"] == winner["action"]
    assert decision["reason"] == winner["reason"]
    assert decision["versions"] == {
        "content_version": 1,
        "case_version": opened["version"] + 1,
        "context_version": opened["context_version"],
        "policy_version": opened["policy_version"],
        "model_version": submitted["prediction"]["model_version"],
        "threshold_version": submitted["prediction"]["threshold_version"],
    }

    audits = _json(
        admin.get(
            "/api/audit",
            params={
                "event": "MODERATOR_DECISION",
                "object_id": submitted["id"],
            },
        )
    )
    assert len(audits) == 1
    assert audits[0]["actor_id"] == winner["actor_id"]
    assert audits[0]["details"] == {
        "action": winner["action"],
        "reason": winner["reason"],
        **decision["versions"],
    }
    notifications = _json(author.get("/api/notifications"))
    assert (
        sum(
            item["comment_id"] == submitted["id"]
            and item["message"] == f"{winner['action']}: {winner['reason']}"
            for item in notifications
        )
        == 1
    )
    return case


def test_decision_decision_race_has_one_winner_and_consistent_trace():
    author, marker = make_author()
    moderator, moderator_user = make_moderator_with_identity()
    second_moderator, second_user = make_second_moderator_with_identity()
    admin, _ = make_admin_with_identity()
    try:
        submitted, opened = _open_held_case(author, moderator, marker)
        first = {"action": "APPROVE", "reason": "Evidence supports publication."}
        second = {"action": "HIDE", "reason": "Evidence supports hiding."}
        responses = run_concurrently(
            lambda: moderator.post(
                f"/api/cases/{opened['id']}/decision",
                json={**first, "expected_version": opened["version"]},
            ),
            lambda: second_moderator.post(
                f"/api/cases/{opened['id']}/decision",
                json={**second, "expected_version": opened["version"]},
            ),
        )
        assert sorted(response.status_code for response in responses) == [200, 409]
        winner_index = next(
            i for i, response in enumerate(responses) if response.status_code == 200
        )
        winner = {
            **(first if winner_index == 0 else second),
            "actor_id": moderator_user["id"] if winner_index == 0 else second_user["id"],
        }
        case = _assert_single_decision(admin, moderator, author, opened, submitted, winner)
        assert case["status"] == "CLOSED"
        assert case["comment"]["status"] == (
            "PUBLISHED" if winner["action"] == "APPROVE" else "HIDDEN"
        )
    finally:
        author.close()
        moderator.close()
        second_moderator.close()
        admin.close()


def test_policy_decision_race_is_serializable_and_keeps_case_trace_pinned():
    author, marker = make_author()
    moderator, moderator_user = make_moderator_with_identity()
    admin, admin_user = make_admin_with_identity()
    try:
        submitted, opened = _open_held_case(author, moderator, marker)
        policy = _json(admin.get("/api/policy"))
        action = {"action": "APPROVE", "reason": "The review supports publication."}
        responses = run_concurrently(
            lambda: moderator.post(
                f"/api/cases/{opened['id']}/decision",
                json={**action, "expected_version": opened["version"]},
            ),
            lambda: admin.post(
                "/api/policy",
                json={
                    "name": f"Race policy {policy['version']}",
                    "clauses": policy["clauses"],
                    "expected_version": policy["version"],
                },
            ),
        )
        decision_response, policy_response = responses
        assert decision_response.status_code in {200, 409}, decision_response.text
        assert policy_response.status_code == 200, policy_response.text

        updated_policy = policy_response.json()
        if decision_response.status_code == 200:
            winner = {**action, "actor_id": moderator_user["id"]}
            case = _assert_single_decision(admin, moderator, author, opened, submitted, winner)
            assert case["status"] == "CLOSED"
            assert case["policy_version"] == opened["policy_version"]
        else:
            case = _json(moderator.get(f"/api/cases/{opened['id']}"))
            assert case["status"] == "UNDER_REVIEW"
            assert case["version"] == opened["version"] + 1
            assert case["policy_version"] == updated_policy["version"]
            assert case["comment"]["decisions"] == []
            audit = _json(
                admin.get(
                    "/api/audit",
                    params={
                        "event": "MODERATOR_DECISION",
                        "object_id": submitted["id"],
                        "actor_id": moderator_user["id"],
                    },
                )
            )
            assert audit == []
            assert not any(
                item["comment_id"] == submitted["id"] and item["message"].startswith("APPROVE:")
                for item in _json(author.get("/api/notifications"))
            )

        policy_audit = _json(
            admin.get(
                "/api/audit",
                params={
                    "event": "POLICY_CREATED",
                    "object_id": str(updated_policy["version"]),
                },
            )
        )
        assert len(policy_audit) == 1
        assert policy_audit[0]["actor_id"] == admin_user["id"]
    finally:
        author.close()
        moderator.close()
        admin.close()


def test_report_racing_closed_case_decision_reopens_without_orphaned_side_effects():
    author, marker = make_author()
    first_reporter, _ = make_author()
    second_reporter, _ = make_author()
    moderator = make_moderator()
    admin, _ = make_admin_with_identity()
    try:
        submitted_response, _ = submit_comment(
            author,
            marker,
            "A respectful comment sharing a thoughtful perspective.",
        )
        submitted = _json(submitted_response, 201)
        assert submitted["status"] == "PUBLISHED"
        assert _json(
            first_reporter.post(
                f"/api/comments/{submitted['id']}/report",
                json={"reason": "Initial report for review."},
            )
        ) == {"ok": True}
        case_items = _json(moderator.get("/api/cases"))
        initial_case = next(item for item in case_items if item["comment"]["id"] == submitted["id"])
        opened = _json(moderator.post(f"/api/cases/{initial_case['id']}/open"))
        approved = _json(
            moderator.post(
                f"/api/cases/{opened['id']}/decision",
                json={
                    "action": "APPROVE",
                    "reason": "The comment is appropriate.",
                    "expected_version": opened["version"],
                },
            )
        )
        assert approved["status"] == "CLOSED"
        assert approved["comment"]["status"] == "PUBLISHED"

        decision_response, report_response = run_concurrently(
            lambda: moderator.post(
                f"/api/cases/{approved['id']}/decision",
                json={
                    "action": "HIDE",
                    "reason": "Attempt to decide while the closed case is reported.",
                    "expected_version": approved["version"],
                },
            ),
            lambda: second_reporter.post(
                f"/api/comments/{submitted['id']}/report",
                json={"reason": "Concurrent report for review."},
            ),
        )
        assert decision_response.status_code == 409, decision_response.text
        assert report_response.status_code == 200, report_response.text
        case = _json(moderator.get(f"/api/cases/{approved['id']}"))
        decisions = case["comment"]["decisions"]
        assert len(decisions) == 1
        assert decisions[0]["action"] == "APPROVE"
        assert decisions[0]["reason"] == "The comment is appropriate."
        reports = case["reports"]
        assert len(reports) == 2
        assert case["status"] == "OPEN"
        assert case["comment"]["status"] == "HELD"

        decision_audits = _json(
            admin.get(
                "/api/audit",
                params={
                    "event": "MODERATOR_DECISION",
                    "object_id": submitted["id"],
                },
            )
        )
        report_audits = _json(
            admin.get(
                "/api/audit",
                params={
                    "event": "COMMENT_REPORTED",
                    "object_id": submitted["id"],
                },
            )
        )
        assert len(decision_audits) == 1
        assert decision_audits[0]["details"]["action"] == "APPROVE"
        assert decision_audits[0]["details"]["reason"] == "The comment is appropriate."
        assert len(report_audits) == 2

        notifications = _json(author.get("/api/notifications"))
        assert (
            sum(
                item["comment_id"] == submitted["id"]
                and item["message"] == "APPROVE: The comment is appropriate."
                for item in notifications
            )
            == 1
        )
        assert (
            sum(
                item["comment_id"] == submitted["id"]
                and item["message"] == "Bình luận được tạm giữ sau report để kiểm duyệt."
                for item in notifications
            )
            == 2
        )
    finally:
        author.close()
        first_reporter.close()
        second_reporter.close()
        moderator.close()
        admin.close()


def test_appeal_ownership_actions_stale_and_closed_state():
    author, marker = make_author()
    other_author, _ = make_author()
    moderator = make_moderator()
    try:
        submitted, opened = _open_held_case(author, moderator, marker)
        _json(author.get("/api/cases"), 403)
        _json(moderator.get("/api/audit"), 403)
        policy = _json(moderator.get("/api/policy"))
        _json(
            moderator.post(
                "/api/policy",
                json={
                    "name": f"Forbidden policy {policy['version']}",
                    "clauses": policy["clauses"],
                    "expected_version": policy["version"],
                },
            ),
            403,
        )
        _json(
            author.post(
                f"/api/comments/{submitted['id']}/report",
                json={"reason": "Authors cannot report their own comment."},
            ),
            400,
        )
        hidden = _json(
            moderator.post(
                f"/api/cases/{opened['id']}/decision",
                json={
                    "action": "HIDE",
                    "reason": "The policy requires this comment to be hidden.",
                    "expected_version": opened["version"],
                },
            )
        )
        assert hidden["status"] == "CLOSED"
        assert hidden["comment"]["status"] == "HIDDEN"
        assert _json(
            other_author.post(
                f"/api/comments/{submitted['id']}/appeal",
                json={"reason": "I want to challenge this decision."},
            ),
            404,
        )

        appeal_payload = {"reason": "The decision overlooked important context."}
        _json(author.post(f"/api/comments/{submitted['id']}/appeal", json=appeal_payload))
        _json(
            author.post(f"/api/comments/{submitted['id']}/appeal", json=appeal_payload),
            409,
        )
        appealed = _json(moderator.get(f"/api/cases/{opened['id']}"))
        assert appealed["status"] == "APPEALED"
        assert appealed["kind"] == "appeal"
        assert len(appealed["appeals"]) == 1
        assert appealed["appeals"][0]["outcome"] is None

        invalid_action = moderator.post(
            f"/api/cases/{opened['id']}/decision",
            json={
                "action": "HIDE",
                "reason": "This action is invalid for an appeal.",
                "expected_version": appealed["version"],
            },
        )
        _json(invalid_action, 422)
        stale = moderator.post(
            f"/api/cases/{opened['id']}/decision",
            json={
                "action": "UPHELD",
                "reason": "The original decision is upheld.",
                "expected_version": opened["version"],
            },
        )
        _json(stale, 409)

        upheld = _json(
            moderator.post(
                f"/api/cases/{opened['id']}/decision",
                json={
                    "action": "UPHELD",
                    "reason": "The original decision is upheld.",
                    "expected_version": appealed["version"],
                },
            )
        )
        assert upheld["status"] == "CLOSED"
        assert upheld["comment"]["status"] == "HIDDEN"
        assert upheld["appeals"][0]["outcome"] == "UPHELD"
        closed_decision = moderator.post(
            f"/api/cases/{opened['id']}/decision",
            json={
                "action": "UPHELD",
                "reason": "A second decision must not be accepted.",
                "expected_version": upheld["version"],
            },
        )
        _json(closed_decision, 409)

        unauthenticated = httpx.Client(base_url=BASE_URL, timeout=10)
        try:
            _json(unauthenticated.get("/api/cases"), 401)
        finally:
            unauthenticated.close()
    finally:
        author.close()
        other_author.close()
        moderator.close()
