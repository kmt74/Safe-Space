import httpx
import pytest
from integration_support import (
    CONTROL_TOKEN,
    LLM_CONTROL_URL,
    ML_CONTROL_URL,
    docker_compose,
    make_author,
    make_moderator,
    poll_until,
    read_fault,
    run_in_api_container,
    run_sql,
    set_fault,
    submit_comment,
)

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def reset_fault_controls():
    set_fault(ML_CONTROL_URL, "forward")
    set_fault(LLM_CONTROL_URL, "success")
    yield
    set_fault(ML_CONTROL_URL, "forward")
    set_fault(LLM_CONTROL_URL, "success")
    docker_compose("start", "redis", check=False)
    docker_compose("up", "-d", "worker", check=False)


def _json(response, expected_status=200):
    assert response.status_code == expected_status, (
        f"{response.request.method} {response.request.url} returned "
        f"{response.status_code}: {response.text}"
    )
    return response.json()


def _case(client, case_id):
    return _json(client.get(f"/api/cases/{case_id}"))


def _wait_brief(client, case_id, predicate, description, timeout=35):
    return poll_until(
        lambda: _case(client, case_id)["brief"],
        predicate,
        timeout=timeout,
        description=description,
    )


@pytest.mark.parametrize(
    ("mode", "expected_error"),
    [
        ("down", "ML_OR_MODEL_UNAVAILABLE"),
        ("slow", "ML_OR_MODEL_UNAVAILABLE"),
        ("invalid-schema", "ML_OR_MODEL_UNAVAILABLE"),
    ],
)
def test_ml_fault_never_publishes_and_manual_review_remains_available(mode, expected_error):
    author, marker = make_author()
    moderator = make_moderator()
    try:
        set_fault(ML_CONTROL_URL, mode)
        response, text = submit_comment(author, marker)
        submitted = _json(response, 201)
        assert submitted["status"] == "UNANALYZED"
        assert submitted["prediction"]["error"] == expected_error
        assert submitted["case_id"]
        assert not any(item["text"] == text for item in _json(author.get("/api/comments")))

        set_fault(ML_CONTROL_URL, "forward")
        case = _json(moderator.post(f"/api/cases/{submitted['case_id']}/open"))
        assert case["status"] == "UNDER_REVIEW"
        assert case["brief"] is not None
        brief = _wait_brief(
            moderator,
            case["id"],
            lambda value: value["status"] == "READY",
            "manual review brief after ML failure",
        )
        assert brief["result"]["observed_evidence"][0]["quote"] == text
    finally:
        author.close()
        moderator.close()


def test_missing_policy_still_allows_manual_review_without_a_brief():
    author, marker = make_author()
    moderator = make_moderator()
    try:
        run_sql("DELETE FROM policies")
        response, _ = submit_comment(author, marker)
        submitted = _json(response, 201)
        assert submitted["status"] == "UNANALYZED"
        assert submitted["prediction"]["error"] == "POLICY_UNAVAILABLE"
        assert submitted["case_id"]

        case = _json(moderator.post(f"/api/cases/{submitted['case_id']}/open"))
        assert case["status"] == "UNDER_REVIEW"
        assert case["policy"] is None
        assert case["brief"] is None
        assert case["brief_unavailable_reason"] == "POLICY_UNAVAILABLE"
    finally:
        run_in_api_container("from backend.seed import seed; seed()")
        author.close()
        moderator.close()


def test_redis_outage_returns_explicit_error_and_service_recovers():
    author, marker = make_author()
    try:
        docker_compose("stop", "redis")
        response, text = submit_comment(author, marker)
        assert response.status_code == 503
        assert "gián đoạn" in response.text
        assert not any(item["text"] == text for item in _json(author.get("/api/comments/mine")))

        docker_compose("start", "redis")
        poll_until(
            lambda: docker_compose("exec", "-T", "redis", "redis-cli", "ping").stdout.strip(),
            lambda value: value == "PONG",
            timeout=20,
            description="Redis health after restart",
        )
        response, _ = submit_comment(author, marker, text)
        assert _json(response, 201)["status"] == "HELD"
    finally:
        author.close()


@pytest.mark.parametrize(
    ("mode", "expected_error"),
    [
        ("429", "LLM_API_UNAVAILABLE"),
        ("503", "LLM_API_UNAVAILABLE"),
        ("timeout", "LLM_API_UNAVAILABLE"),
        ("invalid-json", "BRIEF_VALIDATION_FAILED"),
    ],
)
def test_llm_provider_fault_is_recorded_and_job_recovers(mode, expected_error):
    author, marker = make_author()
    moderator = make_moderator()
    try:
        submitted = _json(submit_comment(author, marker)[0], 201)
        assert submitted["status"] == "HELD"
        set_fault(LLM_CONTROL_URL, mode)
        case = _json(moderator.post(f"/api/cases/{submitted['case_id']}/open"))

        def first_failed_attempt():
            return _case(moderator, case["id"])["brief"]

        failed = poll_until(
            first_failed_attempt,
            lambda brief: brief is not None
            and brief["status"] in {"RETRY", "FAILED"}
            and brief["attempts"] >= 1,
            timeout=25,
            description=f"first {mode} provider failure",
        )
        assert failed["error"] == expected_error

        set_fault(LLM_CONTROL_URL, "success")
        recovered = _wait_brief(
            moderator,
            case["id"],
            lambda brief: brief["status"] == "READY",
            f"job recovery after provider {mode}",
            timeout=30,
        )
        assert recovered["attempts"] >= 2
        assert recovered["result"]["observed_evidence"][0]["quote"] in submitted["text"]
    finally:
        author.close()
        moderator.close()


def test_worker_lost_after_claim_is_recovered_by_lease_and_dispatcher():
    author, marker = make_author()
    moderator = make_moderator()
    try:
        # The effective lease includes worker time limits, even when the configured
        # JOB_LEASE_SECONDS is smaller. Allow dispatch and startup after expiry.
        recovery_timeout = float(
            run_in_api_container(
                "from backend.config import settings; "
                "print(settings.brief_time_limits()['lease'] "
                "+ 2 * settings.dispatcher_interval_seconds + 20)"
            )
        )
        submitted = _json(submit_comment(author, marker)[0], 201)
        assert submitted["status"] == "HELD"
        set_fault(LLM_CONTROL_URL, "hold")
        case = _json(moderator.post(f"/api/cases/{submitted['case_id']}/open"))
        poll_until(
            lambda: read_fault(LLM_CONTROL_URL)["request_count"],
            lambda count: count >= 1,
            timeout=25,
            description="worker entering the held provider request",
        )
        assert _case(moderator, case["id"])["brief"]["status"] == "RUNNING"

        docker_compose("kill", "--signal", "SIGKILL", "worker")
        set_fault(LLM_CONTROL_URL, "success")
        _json(
            httpx.post(
                f"{LLM_CONTROL_URL}/__control/release",
                headers={"X-Test-Control-Token": CONTROL_TOKEN},
                timeout=5,
            )
        )
        docker_compose("up", "-d", "worker")

        recovered = _wait_brief(
            moderator,
            case["id"],
            lambda brief: brief["status"] == "READY",
            "worker recovery after death while holding a job lease",
            timeout=recovery_timeout,
        )
        assert recovered["attempts"] >= 2
        assert recovered["result"]["observed_evidence"][0]["quote"] == submitted["text"]
    finally:
        author.close()
        moderator.close()


def test_database_failure_before_submit_commit_does_not_save_comment():
    author, marker = make_author()
    trigger = "test_fail_comment_insert"
    try:
        run_sql(
            f"CREATE TRIGGER {trigger} BEFORE INSERT ON comments "
            "BEGIN SELECT RAISE(FAIL, 'injected before commit'); END"
        )
        response, text = submit_comment(author, marker)
        assert response.status_code == 503
        assert "chưa xác nhận" in response.text
        assert not any(item["text"] == text for item in _json(author.get("/api/comments/mine")))
    finally:
        run_sql(f"DROP TRIGGER IF EXISTS {trigger}")
        author.close()


def test_database_failure_after_submit_commit_preserves_and_recovers_comment():
    author, marker = make_author()
    trigger = "test_fail_prediction_insert"
    try:
        run_sql(
            f"CREATE TRIGGER {trigger} BEFORE INSERT ON predictions "
            "BEGIN SELECT RAISE(FAIL, 'injected after submit commit'); END"
        )
        response, text = submit_comment(author, marker)
        assert response.status_code == 503
        assert "chưa xác nhận" in response.text
        comments = _json(author.get("/api/comments/mine"))
        persisted = next(item for item in comments if item["text"] == text)
        assert persisted["status"] == "PENDING_ANALYSIS"

        run_sql(f"DROP TRIGGER IF EXISTS {trigger}")
        run_sql(f"UPDATE comments SET created = created - 31 WHERE id = '{persisted['id']}'")
        recovered = poll_until(
            lambda: next(
                (
                    item
                    for item in _json(author.get("/api/comments/mine"))
                    if item["id"] == persisted["id"]
                ),
                None,
            ),
            lambda item: item is not None and item["status"] == "HELD",
            timeout=30,
            description="dispatcher recovery of committed comment after DB failure",
        )
        assert recovered["id"] == persisted["id"]
        assert recovered["case_id"]
    finally:
        run_sql(f"DROP TRIGGER IF EXISTS {trigger}")
        author.close()
