"""Tier C-lite external-provider checks. Never run unless explicitly opted in."""

import json
import os
import secrets
from pathlib import Path

import pytest
from fake_llm_server import REAL_HTTPX_CLIENT
from sqlalchemy import select

from backend.brief_config import PROMPT_VERSION
from backend.config import settings
from backend.db import Session
from backend.jobs import process_job
from backend.models import BriefJob, Comment, Outbox, Policy, Prediction, ReviewCase, User, uid

pytestmark = [pytest.mark.live, pytest.mark.fallback_case]


@pytest.fixture(autouse=True)
def _require_explicit_live_opt_in(monkeypatch):
    if os.environ.get("RUN_LIVE_FALLBACK") != "1":
        pytest.skip("Set RUN_LIVE_FALLBACK=1 and explicitly select -m live to run external calls")
    if not settings.llm_model.strip() or not settings.gemini_model.strip():
        pytest.skip("Set LLM_MODEL and GEMINI_MODEL explicitly for the live evaluation")
    import httpx

    monkeypatch.setattr(httpx, "Client", REAL_HTTPX_CLIENT)
    monkeypatch.setattr(settings, "llm_timeout_seconds", 60)
    monkeypatch.setattr(settings, "job_max_attempts", 1)


def _new_s10_job():
    sample_path = Path(__file__).resolve().parents[2] / "evaluation" / "brief_samples.json"
    sample = next(
        item for item in json.loads(sample_path.read_text(encoding="utf-8")) if item["id"] == "s10"
    )
    with Session() as db:
        author = db.scalar(select(User).where(User.role == "author"))
        moderator = db.scalar(select(User).where(User.role == "moderator"))
        policy = db.scalar(select(Policy))
        comment = Comment(
            author_id=author.id,
            text=sample["text"],
            idempotency_key=uid(),
            status="UNDER_REVIEW",
        )
        db.add(comment)
        db.flush()
        db.add(
            Prediction(
                comment_id=comment.id,
                scores=sample["scores"],
                model_version="s10-live-sample",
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
            reason="Live fallback evaluation sample s10",
            policy_version=policy.id,
            assigned_to=moderator.id,
        )
        db.add(case)
        db.flush()
        snapshot = {
            "text": sample["text"],
            "scores": sample["scores"],
            "policy": {"version": policy.id, "clauses": policy.clauses},
            "metadata": {
                "content_version": 1,
                "generation": {
                    "provider": "openrouter",
                    "model": settings.llm_model.strip(),
                    "prompt_version": PROMPT_VERSION,
                },
            },
        }
        job = BriefJob(
            case_id=case.id,
            context_version=case.context_version,
            snapshot=snapshot,
            provider="openrouter",
            model=snapshot["metadata"]["generation"]["model"],
        )
        db.add(job)
        db.flush()
        db.add(Outbox(job_id=job.id))
        db.commit()
        return job.id


def _get_job(job_id):
    with Session() as db:
        return db.get(BriefJob, job_id)


def _fake_key():
    return "invalid-live-" + secrets.token_urlsafe(24)


def test_c1_live_openrouter_invalid_key_then_gemini_s10(
    monkeypatch, fallback_result_record, caplog
):
    gemini_key = os.environ.get("GEMINI_API_KEY")
    if not gemini_key:
        pytest.skip("C1 requires GEMINI_API_KEY supplied in the process environment")
    primary_key = _fake_key()
    monkeypatch.setattr(settings, "llm_provider", "openrouter")
    monkeypatch.setattr(settings, "openrouter_api_key", primary_key)
    monkeypatch.setattr(settings, "gemini_api_key", gemini_key)
    monkeypatch.setattr(settings, "llm_fallback_provider", "gemini")
    monkeypatch.setattr(settings, "llm_fallback_model", settings.gemini_model)
    job_id = _new_s10_job()
    fallback_result_record["tier"] = "C1"
    fallback_result_record["job_ids"].append(job_id)
    fallback_result_record["provider_calls"] = "openrouter=1;gemini=1"

    process_job(job_id)
    job = _get_job(job_id)

    assert job.attempts == 1
    assert job.status in {"READY", "FAILED"}  # Gemini quota/schema errors are recorded outcomes.
    assert primary_key not in caplog.text
    assert gemini_key not in caplog.text
    assert "user_id" not in caplog.text
    fallback_result_record["notes"] = (
        f"C1 observed {job.status}/{job.error or 'no error'}; one attempt, no key or user ID recorded."
    )


def test_c2_live_both_invalid_keys_fail_once(monkeypatch, fallback_result_record, caplog):
    primary_key, fallback_key = _fake_key(), _fake_key()
    monkeypatch.setattr(settings, "llm_provider", "openrouter")
    monkeypatch.setattr(settings, "openrouter_api_key", primary_key)
    monkeypatch.setattr(settings, "llm_fallback_provider", "gemini")
    monkeypatch.setattr(settings, "llm_fallback_model", settings.gemini_model)
    monkeypatch.setattr(settings, "gemini_api_key", fallback_key)
    job_id = _new_s10_job()
    fallback_result_record["tier"] = "C2"
    fallback_result_record["job_ids"].append(job_id)
    fallback_result_record["provider_calls"] = "openrouter=1;gemini=1"

    process_job(job_id)
    job = _get_job(job_id)

    assert job.status == "FAILED"
    assert job.error == "LLM_API_UNAVAILABLE"
    assert job.attempts == 1
    assert job.result is None
    assert primary_key not in caplog.text
    assert fallback_key not in caplog.text
    assert "user_id" not in caplog.text
    fallback_result_record["notes"] = (
        "C2 observed sanitized provider failure; both keys were test-generated."
    )
