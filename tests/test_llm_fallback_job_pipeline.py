"""Tier B-style job/DB fault tests against a local fake provider HTTP server."""

import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fake_llm_server import REAL_HTTPX_CLIENT, FakeLlmServer, server_url
from sqlalchemy import func, select

from backend.config import settings
from backend.db import Session
from backend.dispatcher import tick
from backend.jobs import process_job
from backend.models import (
    BriefJob,
    Comment,
    Outbox,
    Policy,
    Prediction,
    ReviewCase,
    User,
    uid,
)

pytestmark = pytest.mark.fallback_case
_ACTIVE_RESULT_RECORD = None


@pytest.fixture
def fallback_stack(monkeypatch, fallback_result_record):
    monkeypatch.setattr("httpx.Client", REAL_HTTPX_CLIENT)
    global _ACTIVE_RESULT_RECORD
    _ACTIVE_RESULT_RECORD = fallback_result_record
    server = FakeLlmServer()
    fallback_result_record["fake_server"] = server
    for name, value in {
        "llm_provider": "openrouter",
        "llm_model": "fake/primary",
        "openrouter_api_key": "test-openrouter-key",
        "openrouter_base_url": server_url(server.port, "openrouter"),
        "llm_fallback_provider": "gemini",
        "llm_fallback_model": "fake-fallback",
        "gemini_api_key": "test-gemini-key",
        "gemini_api_base_url": server_url(server.port, "gemini"),
        "llm_timeout_seconds": 0.12,
        "job_max_attempts": 3,
        "job_lease_seconds": 1,
        "brief_timing_enabled": True,
        "llm_calls_per_minute": 100,
        "llm_calls_per_day": 100,
        "llm_max_concurrent": 8,
    }.items():
        monkeypatch.setattr(settings, name, value)
    try:
        yield server
    finally:
        fallback_result_record["provider_calls"] = (
            f"openrouter={server.count('openrouter')};gemini={server.count('gemini')}"
        )
        server.close()
        _ACTIVE_RESULT_RECORD = None


def _create_job():
    with Session() as db:
        author = db.scalar(select(User).where(User.role == "author"))
        moderator = db.scalar(select(User).where(User.role == "moderator"))
        policy = db.scalar(select(Policy))
        comment = Comment(
            author_id=author.id,
            text="test comment",
            idempotency_key=uid(),
            status="UNDER_REVIEW",
        )
        db.add(comment)
        db.flush()
        db.add(
            Prediction(
                comment_id=comment.id,
                scores=None,
                model_version="test-ml",
                threshold_version="test-threshold",
                thresholds={},
                policy_version=policy.id,
                content_version=1,
                duration_ms=1,
                mode="demo",
            )
        )
        case = ReviewCase(
            comment_id=comment.id,
            status="UNDER_REVIEW",
            reason="test review",
            policy_version=policy.id,
            assigned_to=moderator.id,
        )
        db.add(case)
        db.flush()
        snapshot = {
            "text": comment.text,
            "scores": None,
            "policy": {"version": policy.id, "clauses": policy.clauses},
            "metadata": {
                "content_version": 1,
                "generation": {
                    "provider": "openrouter",
                    "model": "fake/primary",
                    "prompt_version": "moderator-brief-v3-safety",
                },
            },
        }
        job = BriefJob(
            case_id=case.id,
            context_version=case.context_version,
            snapshot=snapshot,
            provider="openrouter",
            model="fake/primary",
        )
        db.add(job)
        db.flush()
        db.add(Outbox(job_id=job.id))
        db.commit()
        if _ACTIVE_RESULT_RECORD is not None:
            _ACTIVE_RESULT_RECORD["job_ids"].append(job.id)
        return job.id, case.id


def _job(job_id):
    with Session() as db:
        return db.get(BriefJob, job_id)


def _process_to_final(job_id):
    while _job(job_id).status in {"QUEUED", "RETRY"}:
        process_job(job_id)
    return _job(job_id)


def test_f0_job_completes_on_primary_without_fallback(fallback_stack):
    job_id, _case_id = _create_job()

    process_job(job_id)
    job = _job(job_id)

    assert job.status == "READY"
    assert job.provider == "openrouter"
    assert job.model == "fake/openrouter-model"
    assert job.result is not None
    assert fallback_stack.count("openrouter") == 1
    assert fallback_stack.count("gemini") == 0


@pytest.mark.parametrize(("primary_mode", "delay"), [("success", 0.3), ("disconnect", 0)])
def test_f1_f2_transport_fault_completes_through_fallback(fallback_stack, primary_mode, delay):
    fallback_stack.set_mode("openrouter", primary_mode, delay=delay)
    job_id, _case_id = _create_job()

    process_job(job_id)
    job = _job(job_id)

    assert job.status == "READY"
    assert job.provider == "gemini"
    assert job.model == "fake-fallback"
    assert job.result is not None
    assert fallback_stack.count("openrouter") == fallback_stack.count("gemini") == 1


@pytest.mark.parametrize("primary_mode", ["http-429", "http-503", "http-401"])
def test_f3_f4_f5_job_falls_back_and_persists_actual_provider(fallback_stack, primary_mode):
    fallback_stack.set_mode("openrouter", primary_mode)
    job_id, _case_id = _create_job()

    process_job(job_id)
    job = _job(job_id)

    assert job.status == "READY"
    assert job.provider == "gemini"
    assert job.model == "fake-fallback"
    assert job.result["observed_evidence"][0]["quote"] == "test comment"
    assert fallback_stack.count("openrouter") == fallback_stack.count("gemini") == 1
    with Session() as db:
        job_count = db.scalar(
            select(func.count()).select_from(BriefJob).where(BriefJob.id == job_id)
        )
        outbox_count = db.scalar(
            select(func.count()).select_from(Outbox).where(Outbox.job_id == job_id)
        )
        assert job_count == outbox_count == 1


@pytest.mark.parametrize("invalid_mode", ["empty", "invalid-json"])
def test_f6_invalid_primary_brief_uses_fallback_in_same_attempt(
    fallback_stack, invalid_mode, fallback_result_record
):
    fallback_stack.set_mode("openrouter", invalid_mode)
    job_id, _case_id = _create_job()

    job = _process_to_final(job_id)

    assert job.status == "READY"
    assert job.error is None
    assert job.attempts == 1
    assert job.result is not None
    assert job.provider == "gemini"
    assert job.snapshot["metadata"]["generation"]["provider"] == "openrouter"
    assert job.snapshot["metadata"]["generation_used"]["provider"] == "gemini"
    assert fallback_stack.count("openrouter") == 1
    assert fallback_stack.count("gemini") == 1


def test_f6b_invalid_schema_with_matching_model_name_uses_fallback(
    fallback_stack, fallback_result_record
):
    fallback_stack.set_mode("openrouter", "invalid-brief")
    fallback_stack.set_response_model("openrouter", "fake/primary")
    job_id, _case_id = _create_job()

    job = _process_to_final(job_id)

    assert job.status == "READY"
    assert job.error is None
    assert job.model == "fake-fallback"
    assert job.provider == "gemini"
    assert job.attempts == 1
    assert job.result is not None
    assert fallback_stack.count("openrouter") == 1
    assert fallback_stack.count("gemini") == 1


def test_f6c_invalid_schema_with_mismatched_model_uses_fallback_without_repinning(
    fallback_stack, fallback_result_record
):
    fallback_stack.set_mode("openrouter", "invalid-brief")
    job_id, _case_id = _create_job()

    job = _process_to_final(job_id)

    assert job.status == "READY"
    assert job.error is None
    assert job.model == "fake-fallback"
    assert job.attempts == 1
    assert job.result is not None
    assert job.snapshot["metadata"]["generation"]["provider"] == "openrouter"
    assert fallback_stack.count("openrouter") == 1
    assert fallback_stack.count("gemini") == 1


def test_f7b_primary_http_failure_then_invalid_fallback_schema(fallback_stack):
    fallback_stack.set_mode("openrouter", "http-503")
    fallback_stack.set_mode("gemini", "invalid-brief")
    job_id, _case_id = _create_job()

    job = _process_to_final(job_id)

    assert job.status == "FAILED"
    assert job.error == "LLM_API_UNAVAILABLE"
    assert job.attempts == 3
    assert job.provider == "openrouter"
    assert job.model == "fake/primary"
    assert job.result is None
    assert fallback_stack.count("openrouter") == 3
    assert fallback_stack.count("gemini") == 3


def test_f7_timeout_then_invalid_fallback_eventually_fails(fallback_stack):
    fallback_stack.set_mode("openrouter", "success", delay=0.3)
    fallback_stack.set_mode("gemini", "invalid-json")
    job_id, _case_id = _create_job()

    job = _process_to_final(job_id)

    assert job.status == "FAILED"
    assert job.attempts == 3
    assert job.result is None
    assert fallback_stack.count("openrouter") == 3
    assert fallback_stack.count("gemini") == 3


def test_f9_both_providers_429_reaches_failed_state(fallback_stack, caplog):
    fallback_stack.set_mode("openrouter", "http-429")
    fallback_stack.set_mode("gemini", "http-429")
    job_id, _case_id = _create_job()

    job = _process_to_final(job_id)

    assert job.status == "FAILED"
    assert job.error == "LLM_API_UNAVAILABLE"
    assert job.attempts == 3
    assert job.result is None
    assert fallback_stack.count("openrouter") == fallback_stack.count("gemini") == 3
    assert "test-openrouter-key" not in caplog.text
    assert "test-gemini-key" not in caplog.text
    assert "test comment" not in caplog.text
    assert "user_id" not in caplog.text


def test_f10_expired_worker_lease_recovers_once_via_dispatcher(fallback_stack):
    job_id, _case_id = _create_job()
    with Session() as db:
        job = db.get(BriefJob, job_id)
        job.status = "RUNNING"
        job.attempts = 1
        job.lease = uid()
        job.updated = time.time() - settings.brief_time_limits()["lease"] - 10
        db.scalar(select(Outbox).where(Outbox.job_id == job_id)).last_sent = 0
        db.commit()

    tick()
    job = _job(job_id)

    assert job.status == "READY"
    assert job.attempts == 2
    assert job.result is not None
    with Session() as db:
        job_count = db.scalar(
            select(func.count()).select_from(BriefJob).where(BriefJob.case_id == job.case_id)
        )
        outbox_count = db.scalar(
            select(func.count()).select_from(Outbox).where(Outbox.job_id == job_id)
        )
        assert job_count == outbox_count == 1


def test_f11_five_concurrent_jobs_each_reach_one_ready_result(fallback_stack):
    job_ids = [_create_job()[0] for _ in range(5)]

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(process_job, job_ids))

    jobs = [_job(job_id) for job_id in job_ids]
    assert all(job.status == "READY" and job.result for job in jobs)
    assert all(job.provider == "openrouter" for job in jobs)
    with Session() as db:
        for job_id in job_ids:
            job_count = db.scalar(
                select(func.count()).select_from(BriefJob).where(BriefJob.id == job_id)
            )
            outbox_count = db.scalar(
                select(func.count()).select_from(Outbox).where(Outbox.job_id == job_id)
            )
            assert job_count == outbox_count == 1
    assert fallback_stack.count("openrouter") == 5
    assert fallback_stack.count("gemini") == 0


@pytest.mark.parametrize("final_status", ["RETRY", "FAILED"])
def test_f12_moderator_can_read_case_and_decide_with_failed_brief(
    client, fallback_stack, final_status
):
    job_id, case_id = _create_job()
    with Session() as db:
        job = db.get(BriefJob, job_id)
        job.status = final_status
        job.error = "LLM_API_UNAVAILABLE"
        job.attempts = 1 if final_status == "RETRY" else 3
        db.commit()

    login = client.post(
        "/api/auth/login", json={"email": "mod@test.local", "password": "TestingPass42!"}
    )
    assert login.status_code == 200
    response = client.get(f"/api/cases/{case_id}")
    assert response.status_code == 200
    case = response.json()
    assert case["brief"]["status"] == final_status
    decision = client.post(
        f"/api/cases/{case_id}/decision",
        json={
            "action": "REQUEST_MORE_REVIEW",
            "reason": "Brief unavailable; review original evidence manually.",
            "expected_version": case["version"],
        },
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["status"] == "NEEDS_MORE_REVIEW"


def test_f13_total_job_elapsed_time_is_observable(fallback_stack):
    fallback_stack.set_mode("openrouter", "success", delay=0.3)
    job_id, _case_id = _create_job()
    started = time.perf_counter()

    process_job(job_id)
    elapsed = time.perf_counter() - started
    job = _job(job_id)

    assert job.status == "READY"
    assert job.duration_ms is not None and job.duration_ms >= 0
    assert elapsed >= job.duration_ms / 1000
    assert fallback_stack.count("gemini") == 1


def test_f13_slow_uses_real_60_second_timeout_on_held_fake_server(
    fallback_stack, monkeypatch, fallback_result_record
):
    monkeypatch.setattr(settings, "llm_timeout_seconds", 60)
    fallback_stack.set_mode("openrouter", "hold")
    job_id, _case_id = _create_job()
    started = time.perf_counter()

    process_job(job_id)
    elapsed = time.perf_counter() - started
    job = _job(job_id)

    assert 59 <= elapsed <= 75
    assert job.status == "READY"
    assert job.provider == "gemini"
    assert job.attempts == 1
    assert job.duration_ms is not None and job.duration_ms >= 59_000
    assert fallback_stack.count("openrouter") == 1
    assert fallback_stack.count("gemini") == 1
    fallback_result_record["notes"] = f"Held primary request timed out after {elapsed:.2f}s."


@pytest.mark.parametrize("unavailable", ["disabled", "missing-key"])
def test_f14_unavailable_fallback_retries_primary_and_never_calls_gemini(
    fallback_stack, monkeypatch, unavailable
):
    fallback_stack.set_mode("openrouter", "http-401")
    if unavailable == "disabled":
        monkeypatch.setattr(settings, "llm_fallback_provider", "")
    else:
        monkeypatch.setattr(settings, "gemini_api_key", "")
    job_id, _case_id = _create_job()

    job = _process_to_final(job_id)

    assert job.status == "FAILED"
    assert job.attempts == 3
    assert job.error == "LLM_API_UNAVAILABLE"
    assert job.result is None
    assert fallback_stack.count("openrouter") == 3
    assert fallback_stack.count("gemini") == 0


def test_f15_internal_fallback_budget_retries_job_until_attempt_limit(
    fallback_stack, monkeypatch, fallback_result_record
):
    import backend.jobs as jobs
    from backend.guardrails import ResourceBusy

    fallback_stack.set_mode("openrouter", "http-503")
    calls = []

    def limited_take(scope, limit, seconds):
        calls.append(scope)
        if scope == "llm:minute:gemini":
            raise ResourceBusy(17)

    monkeypatch.setattr(jobs, "take", limited_take)
    job_id, _case_id = _create_job()
    job = _process_to_final(job_id)

    assert job.status == "FAILED"
    assert job.error == "LLM_RESOURCE_LIMIT"
    assert job.attempts == 3
    assert fallback_stack.count("openrouter") == 3
    assert fallback_stack.count("gemini") == 0
    assert calls == ["llm:minute:openrouter", "llm:day:openrouter", "llm:minute:gemini"] * 3


def test_f16_global_lease_has_no_budget_for_two_long_provider_calls(
    fallback_stack, monkeypatch, fallback_result_record
):
    import contextlib

    import httpx

    import backend.jobs as jobs

    monkeypatch.setattr(settings, "llm_timeout_seconds", 75)
    observed_lease_seconds = []
    providers = []

    @contextlib.contextmanager
    def tracked_lease(scope, capacity, seconds):
        observed_lease_seconds.append(seconds)
        yield

    def timeout_then_fallback(snapshot):
        provider = snapshot["metadata"]["generation"]["provider"]
        providers.append(provider)
        if provider == "openrouter":
            raise httpx.ReadTimeout("injected timeout")
        return {}, "fake-fallback"

    monkeypatch.setattr(jobs, "lease", tracked_lease)
    monkeypatch.setattr(jobs, "_generate", timeout_then_fallback)
    monkeypatch.setattr(jobs, "validate_output", lambda result, _prepared: result)
    snapshot = {
        "text": "test comment",
        "scores": None,
        "policy": {"version": 1, "clauses": []},
        "metadata": {
            "generation": {
                "provider": "openrouter",
                "model": "fake/primary",
                "prompt_version": "moderator-brief-v3-safety",
            }
        },
    }

    jobs.generate(snapshot)

    assert observed_lease_seconds == [max(120, int(settings.llm_timeout_seconds) + 30)] * 2
    assert observed_lease_seconds[0] >= int(settings.llm_timeout_seconds) + 30
    assert providers == ["openrouter", "gemini"]
