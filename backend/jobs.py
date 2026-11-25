import json
import logging
import time
from copy import deepcopy

import httpx
from sqlalchemy import update
from sqlalchemy.orm import sessionmaker

from .brief_config import generation_config, system_instruction
from .config import settings
from .db import Session, make_engine
from .guardrails import GuardUnavailable, ResourceBusy, lease, take
from .models import BriefJob, ReviewCase, uid
from .schemas import Brief, validate_brief

WorkerSession = (
    sessionmaker(make_engine(settings.worker_database_url), expire_on_commit=False)
    if settings.worker_database_url
    else Session
)
log = logging.getLogger("brief.timing")

GEMINI_BRIEF_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "observed_evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "quote": {
                        "type": "string",
                        "description": (
                            "Copy one exact, contiguous, nonempty substring of the original "
                            "comment text. Preserve spelling, punctuation and case; do not "
                            "translate, paraphrase or join separate passages with ellipses."
                        ),
                    },
                    "explanation": {"type": "string"},
                },
                "required": ["quote", "explanation"],
            },
        },
        "ai_assessment": {"type": "string"},
        "matched_policy_clauses": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "clause_id": {"type": "string"},
                    "quote": {
                        "type": "string",
                        "description": (
                            "Evidence copied verbatim from the ORIGINAL COMMENT text, "
                            "not from the policy clause, report, appeal or explanation. "
                            "Use one exact contiguous substring without added ellipses."
                        ),
                    },
                    "explanation": {"type": "string"},
                },
                "required": ["clause_id", "quote", "explanation"],
            },
        },
        "suggested_action": {"type": "string", "enum": ["APPROVE", "HIDE", "REQUEST_MORE_REVIEW"]},
        "points_to_check": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "summary",
        "observed_evidence",
        "ai_assessment",
        "matched_policy_clauses",
        "suggested_action",
        "points_to_check",
    ],
}


def generate(snapshot):
    config = snapshot.get("metadata", {}).get("generation") or generation_config()
    if config["provider"] == "demo":
        return _generate(snapshot)
    if len(json.dumps(snapshot, ensure_ascii=False)) > settings.llm_max_input_chars:
        raise ResourceBusy(60)
    with lease(
        "llm:global", settings.llm_max_concurrent, max(120, int(settings.llm_timeout_seconds) + 10)
    ):
        take("llm:minute", settings.llm_calls_per_minute, 60)
        take("llm:day", settings.llm_calls_per_day, 86400)
        try:
            return _generate(snapshot)
        except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError):
            fallback = _llm_fallback_config(config)
            if not fallback:
                raise
            fallback_snapshot = deepcopy(snapshot)
            fallback_snapshot.setdefault("metadata", {})["generation"] = fallback
            take("llm:minute", settings.llm_calls_per_minute, 60)
            take("llm:day", settings.llm_calls_per_day, 86400)
            result, model = _generate(fallback_snapshot)
            snapshot.setdefault("metadata", {})["generation"] = fallback
            return result, model


def _llm_fallback_config(primary):
    provider = settings.llm_fallback_provider
    model = settings.llm_fallback_model
    if provider not in ("gemini", "anthropic") or provider == primary["provider"] or not model:
        return None
    api_key = settings.gemini_api_key if provider == "gemini" else settings.anthropic_api_key
    if not api_key:
        return None
    return {"provider": provider, "model": model, "prompt_version": primary["prompt_version"]}


def _generate(snapshot):
    config = snapshot.get("metadata", {}).get("generation") or generation_config()
    provider = config["provider"]
    model = config["model"]
    instruction = system_instruction(config["prompt_version"])
    if provider == "demo":
        # Explicit, deterministic preview. This is NOT an LLM result or a trained classifier.
        return {
            "summary": "Bản minh họa: đọc bình luận gốc và kiểm tra các điểm được gắn cờ.",
            "observed_evidence": [
                {
                    "quote": snapshot["text"],
                    "explanation": "Nguyên văn được cung cấp; chưa xác nhận vi phạm.",
                }
            ],
            "ai_assessment": "Demo không sử dụng LLM. Moderator cần đối chiếu policy và ngữ cảnh.",
            "matched_policy_clauses": [],
            "suggested_action": "REQUEST_MORE_REVIEW",
            "points_to_check": [
                "Đây có phải trích dẫn hay công kích trực tiếp?",
                "Đối chiếu điều khoản và xem xét kết quả ML.",
            ],
        }, "demo-template-v1"

    if provider == "gemini":
        if not settings.gemini_api_key or not model:
            raise ValueError("LLM_NOT_CONFIGURED")
        url = f"{settings.gemini_api_base_url.rstrip('/')}/{model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": instruction}]},
            "contents": [{"parts": [{"text": json.dumps(snapshot, ensure_ascii=False)}]}],
            "generationConfig": {
                "maxOutputTokens": settings.llm_max_output_tokens,
                "responseMimeType": "application/json",
                "responseSchema": GEMINI_BRIEF_SCHEMA,
            },
        }
        # The durable job dispatcher owns retries. One provider call per job attempt
        # keeps nested retries from exceeding Celery's task time limit.
        with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
            r = client.post(url, headers={"x-goog-api-key": settings.gemini_api_key}, json=payload)
            r.raise_for_status()
            result = r.json()
        if not result:
            raise ValueError("LLM_INCOMPLETE_RESPONSE")
        candidates = result.get("candidates", [])
        if not candidates or candidates[0].get("finishReason") != "STOP":
            raise ValueError("LLM_INCOMPLETE_RESPONSE")
        text = "".join(
            p.get("text", "")
            for p in candidates[0].get("content", {}).get("parts", [])
            if not p.get("thought")
        )
        if not text.strip():
            raise ValueError("LLM_INCOMPLETE_RESPONSE")
        return json.loads(text), model

    if provider != "anthropic":
        raise ValueError("Unsupported LLM provider")
    if not settings.anthropic_api_key or not model:
        raise ValueError("LLM_NOT_CONFIGURED")
    schema = Brief.model_json_schema()
    payload = {
        "model": model,
        "max_tokens": settings.llm_max_output_tokens,
        "system": instruction,
        "messages": [{"role": "user", "content": json.dumps(snapshot, ensure_ascii=False)}],
        "output_config": {"format": {"type": "json_schema", "schema": schema}},
    }
    with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
        r = client.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": settings.anthropic_api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json=payload,
        )
        r.raise_for_status()
        result = r.json()
    if result.get("stop_reason") != "end_turn":
        raise ValueError("LLM_INCOMPLETE_RESPONSE")
    text = "".join(b.get("text", "") for b in result["content"] if b.get("type") == "text")
    return json.loads(text), model


def process_job(job_id):
    lease = uid()
    start = time.perf_counter()
    with WorkerSession() as db:
        claimed = db.execute(
            update(BriefJob)
            .where(
                BriefJob.id == job_id,
                BriefJob.status.in_(["QUEUED", "RETRY"]),
                BriefJob.attempts < settings.job_max_attempts,
            )
            .values(
                status="RUNNING", lease=lease, updated=time.time(), attempts=BriefJob.attempts + 1
            )
        ).rowcount
        db.commit()
        claimed_elapsed = time.perf_counter() - start
        if not claimed:
            return
        job = db.get(BriefJob, job_id)
        snapshot = job.snapshot
        model = job.model
        queued_seconds = max(0, time.time() - job.created)
        snapshot_elapsed = time.perf_counter() - start
    if settings.brief_timing_enabled:
        log.info(
            "TIMING job=%s T1_claimed=%.3f queue=%.3f",
            job_id,
            claimed_elapsed,
            queued_seconds,
        )
        log.info("TIMING job=%s T2_snapshot_ready=%.3f", job_id, snapshot_elapsed)
    try:
        config = snapshot.get("metadata", {}).get("generation")
        if not config or config["provider"] != job.provider or config["model"] != job.model:
            raise ValueError("GENERATION_CONFIG_UNPINNED")
        result, model = generate(snapshot)
        result = validate_brief(result, snapshot)
        error = None
    except Exception as exc:
        # No provider response, API keys, or comment content in error logs/UI.
        result = None
        error = (
            "LLM_RESOURCE_LIMIT"
            if isinstance(exc, (ResourceBusy, GuardUnavailable))
            else (
                str(exc)
                if str(exc)
                in (
                    "LLM_NOT_CONFIGURED",
                    "GENERATION_CONFIG_UNPINNED",
                    "PROMPT_VERSION_UNSUPPORTED",
                )
                else (
                    "BRIEF_VALIDATION_FAILED"
                    if isinstance(exc, (ValueError, KeyError))
                    else "LLM_API_UNAVAILABLE"
                )
            )
        )
    if settings.brief_timing_enabled:
        log.info(
            "TIMING job=%s T3_llm_done=%.3f model=%s error=%s",
            job_id,
            time.perf_counter() - start,
            model,
            error or "none",
        )
    with WorkerSession() as db:
        job = db.get(BriefJob, job_id)
        if not job or job.lease != lease:
            return
        case = db.get(ReviewCase, job.case_id)
        stale = not case or case.context_version != job.context_version or case.status == "CLOSED"
        status = (
            "STALE"
            if stale
            else (
                "READY"
                if result
                else "FAILED"
                if job.attempts >= settings.job_max_attempts
                or error
                in (
                    "LLM_NOT_CONFIGURED",
                    "GENERATION_CONFIG_UNPINNED",
                    "PROMPT_VERSION_UNSUPPORTED",
                    "LLM_RESOURCE_LIMIT",
                )
                else "RETRY"
            )
        )
        used_provider = (
            snapshot.get("metadata", {}).get("generation", {}).get("provider", job.provider)
        )
        db.execute(
            update(BriefJob)
            .where(BriefJob.id == job.id, BriefJob.lease == lease)
            .values(
                status=status,
                result=result,
                error=error,
                provider=used_provider,
                model=model,
                snapshot=snapshot,
                updated=time.time(),
                duration_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        )
        db.commit()
        if settings.brief_timing_enabled:
            log.info(
                "TIMING job=%s T4_db_saved=%.3f status=%s",
                job_id,
                time.perf_counter() - start,
                status,
            )
