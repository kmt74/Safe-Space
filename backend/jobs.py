import json
import re
import time
from copy import deepcopy

import httpx
from sqlalchemy import update
from sqlalchemy.orm import sessionmaker

from .alerts import (
    credentials_problem as alert_credentials_problem,
)
from .alerts import (
    fallback_not_configured as alert_fallback_not_configured,
)
from .alerts import (
    fallback_used as alert_fallback_used,
)
from .alerts import (
    guardrails_unavailable as alert_guardrails_unavailable,
)
from .alerts import (
    job_failed as alert_job_failed,
)
from .brief_config import PROMPT_VERSION, SYSTEM_INSTRUCTION, generation_config
from .config import settings
from .db import Session, make_engine
from .guardrails import GuardUnavailable, ResourceBusy, lease, take
from .llm_safety import SafetyError, prepare_context, validate_output
from .models import BriefJob, ReviewCase, uid
from .schemas import Brief, validate_brief
from .telemetry import emit

WorkerSession = (
    sessionmaker(make_engine(settings.worker_database_url), expire_on_commit=False)
    if settings.worker_database_url
    else Session
)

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
                            " Keep privacy placeholders exactly as supplied."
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
    if config.get("prompt_version") != PROMPT_VERSION:
        raise ValueError("PROMPT_VERSION_UNSUPPORTED")
    if config["provider"] != "demo" and not (config.get("model") or "").strip():
        raise ValueError("LLM_NOT_CONFIGURED")
    if len(json.dumps(snapshot, ensure_ascii=False)) > settings.llm_max_input_chars:
        raise ResourceBusy(60)
    # This also covers durable jobs created before the privacy boundary was deployed.
    prepared = prepare_context(snapshot)
    emit("llm_safety", outcome="prepared", redactions=prepared.counts)
    if len(json.dumps(prepared.payload, ensure_ascii=False)) > settings.llm_max_input_chars:
        raise ResourceBusy(60)
    if config["provider"] == "demo":
        result, model = _generate(prepared.payload)
        return validate_output(result, prepared), model

    fallback = _llm_fallback_config(config)
    failures = []
    for provider_config in [config] + ([fallback] if fallback else []):
        call_payload = deepcopy(prepared.payload)
        call_payload.setdefault("metadata", {})["generation"] = provider_config
        provider = provider_config["provider"]
        try:
            with lease(
                "llm:global",
                settings.llm_max_concurrent,
                max(120, int(settings.llm_timeout_seconds) + 30),
            ):
                take(f"llm:minute:{provider}", settings.llm_calls_per_minute, 60)
                take(f"llm:day:{provider}", settings.llm_calls_per_day, 86400)
                raw, model = _generate(call_payload)
            validated = validate_output(raw, prepared)
        except GuardUnavailable:
            raise
        except Exception as exc:  # provider, decoding, schema, and internal budget errors
            status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            if status in (401, 403):
                alert_credentials_problem(provider, status)
            kind = (
                "http"
                if status
                else "timeout"
                if isinstance(exc, httpx.TimeoutException)
                else "transport"
                if isinstance(exc, httpx.TransportError)
                else "budget"
                if isinstance(exc, ResourceBusy)
                else "invalid_output"
                if isinstance(exc, (ValueError, KeyError))
                else "unexpected"
            )
            failures.append({"provider": provider, "kind": kind, "http_status": status})
            continue
        if provider_config is fallback:
            alert_fallback_used(config["provider"], provider)
        snapshot.setdefault("metadata", {})["generation_used"] = {
            "provider": provider,
            "model": model,
        }
        return validated, model
    if fallback is None:
        alert_fallback_not_configured()
    raise AllProvidersFailed(failures)


class AllProvidersFailed(Exception):
    def __init__(self, failures):
        super().__init__("ALL_PROVIDERS_FAILED")
        self.failures = failures


def _llm_fallback_config(primary, require_key=True):
    provider, model = settings.llm_fallback_provider, settings.llm_fallback_model.strip()
    keys = {
        "gemini": settings.gemini_api_key,
        "anthropic": settings.anthropic_api_key,
        "openrouter": settings.openrouter_api_key,
    }
    if (
        provider not in keys
        or (provider, model) == (primary["provider"], (primary.get("model") or "").strip())
        or not model
        or (require_key and not keys[provider])
    ):
        return None
    return {"provider": provider, "model": model, "prompt_version": primary["prompt_version"]}


def _safe_provider_body(body):
    """Return a response body suitable for local failure diagnostics."""
    text = body or ""
    for api_key in (
        settings.openrouter_api_key,
        settings.gemini_api_key,
        settings.anthropic_api_key,
    ):
        if api_key:
            text = text.replace(api_key, "[REDACTED]")
    text = re.sub(r"(?i)\bBearer\s+[^\s\"']+", "Bearer [REDACTED]", text)
    text = re.sub(r"\b(?:sk-or-|sk-ant-|AIza)[A-Za-z0-9_-]{8,}\b", "[REDACTED]", text)
    return text


def _parse_openrouter_result(result, diagnostics=None, *, output_mode="json_schema"):
    choices = result.get("choices") or []
    choice = choices[0] if choices else {}
    message = choice.get("message") or {}
    finish_reason = choice.get("finish_reason")
    if diagnostics is not None:
        diagnostics.update(
            {
                "finish_reason": finish_reason,
                "response_model": result.get("model"),
                "choice_count": len(choices),
                "message_fields": sorted(message.keys()),
                "content_type": type(message.get("content")).__name__,
                "reasoning_present": bool(message.get("reasoning")),
            }
        )
        usage = result.get("usage") or {}
        details = usage.get("completion_tokens_details") or {}
        diagnostics["reasoning_tokens"] = details.get("reasoning_tokens")

    if finish_reason not in ("stop", "tool_calls"):
        raise ValueError("LLM_INCOMPLETE_RESPONSE")
    if output_mode == "tool":
        calls = message.get("tool_calls") or []
        if len(calls) != 1 or calls[0].get("type") != "function":
            raise ValueError("LLM_INCOMPLETE_RESPONSE")
        function = calls[0].get("function") or {}
        if function.get("name") != "moderator_brief":
            raise ValueError("LLM_INCOMPLETE_RESPONSE")
        arguments = function.get("arguments")
        if not isinstance(arguments, str) or not arguments.strip():
            raise ValueError("LLM_INCOMPLETE_RESPONSE")
        return json.loads(arguments)

    content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        )
    if not isinstance(content, str) or not content.strip():
        raise ValueError("LLM_INCOMPLETE_RESPONSE")

    content = content.strip()
    if content.startswith("```"):
        first_newline = content.find("\n")
        last_fence = content.rfind("```")
        if first_newline >= 0 and last_fence > first_newline:
            content = content[first_newline + 1 : last_fence].strip()
    return json.loads(content)


def _generate(snapshot, include_usage=False, diagnostics=None):
    config = snapshot.get("metadata", {}).get("generation") or generation_config()
    provider = config["provider"]
    model = config["model"]
    if config["prompt_version"] != PROMPT_VERSION:
        raise ValueError("PROMPT_VERSION_UNSUPPORTED")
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

    if provider == "openrouter":
        if not settings.openrouter_api_key or not model:
            raise ValueError("LLM_NOT_CONFIGURED")
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(snapshot, ensure_ascii=False)},
            ],
            "max_tokens": settings.llm_max_output_tokens,
        }
        if settings.openrouter_output_mode == "tool":
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": "moderator_brief",
                        "description": (
                            "Trả về brief cho moderator bằng tiếng Việt: summary, ai_assessment, "
                            "explanation và points_to_check đều phải viết tiếng Việt. Chỉ quote "
                            "giữ nguyên văn tiếng Anh từ bình luận. Chỉ khớp điều khoản khi đủ "
                            "điều kiện trong policy. Hàm này không thực hiện hành động kiểm duyệt."
                        ),
                        "parameters": Brief.model_json_schema(),
                    },
                }
            ]
            payload["tool_choice"] = {"type": "function", "function": {"name": "moderator_brief"}}
        else:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "moderator_brief",
                    "strict": True,
                    "schema": Brief.model_json_schema(),
                },
            }
        if settings.openrouter_reasoning != "default":
            payload["reasoning"] = {"enabled": settings.openrouter_reasoning == "enabled"}
        with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
            response = client.post(
                f"{settings.openrouter_base_url.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.openrouter_api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            if diagnostics is not None:
                diagnostics["http_status"] = response.status_code
                diagnostics["raw_response_body"] = _safe_provider_body(response.text)
            response.raise_for_status()
            body = response.json()
        brief = _parse_openrouter_result(
            body, diagnostics, output_mode=settings.openrouter_output_mode
        )
        actual_model = body.get("model") or model
        usage = body.get("usage") or {}
        if include_usage:
            return (
                brief,
                actual_model,
                {
                    "input_tokens": usage.get("prompt_tokens", usage.get("input_tokens")),
                    "output_tokens": usage.get("completion_tokens", usage.get("output_tokens")),
                },
            )
        return brief, actual_model

    if provider == "gemini":
        if not settings.gemini_api_key or not model:
            raise ValueError("LLM_NOT_CONFIGURED")
        url = f"{settings.gemini_api_base_url.rstrip('/')}/{model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
            "contents": [{"parts": [{"text": json.dumps(snapshot, ensure_ascii=False)}]}],
            "generationConfig": {
                "maxOutputTokens": settings.llm_max_output_tokens,
                "responseMimeType": "application/json",
                "responseSchema": GEMINI_BRIEF_SCHEMA,
            },
        }
        if settings.gemini_thinking_level != "default":
            payload["generationConfig"]["thinkingConfig"] = {
                "thinkingLevel": settings.gemini_thinking_level
            }
        # The durable job dispatcher owns retries. One provider call per job attempt
        # keeps nested retries from exceeding Celery's task time limit.
        with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
            r = client.post(url, headers={"x-goog-api-key": settings.gemini_api_key}, json=payload)
            if diagnostics is not None:
                diagnostics["http_status"] = r.status_code
                diagnostics["raw_response_body"] = _safe_provider_body(r.text)
            r.raise_for_status()
            result = r.json()
        if not result:
            raise ValueError("LLM_INCOMPLETE_RESPONSE")
        candidates = result.get("candidates", [])
        if diagnostics is not None:
            diagnostics["finish_reason"] = candidates[0].get("finishReason") if candidates else None
            diagnostics["reasoning_tokens"] = (result.get("usageMetadata") or {}).get(
                "thoughtsTokenCount"
            )
        if not candidates or candidates[0].get("finishReason") != "STOP":
            raise ValueError("LLM_INCOMPLETE_RESPONSE")
        text = "".join(
            p.get("text", "")
            for p in candidates[0].get("content", {}).get("parts", [])
            if not p.get("thought")
        )
        if not text.strip():
            raise ValueError("LLM_INCOMPLETE_RESPONSE")
        brief = json.loads(text)
        if include_usage:
            usage = result.get("usageMetadata", {})
            return (
                brief,
                model,
                {
                    "input_tokens": usage.get("promptTokenCount"),
                    "output_tokens": usage.get("candidatesTokenCount"),
                },
            )
        return brief, model

    if provider != "anthropic":
        raise ValueError("Unsupported LLM provider")
    if not settings.anthropic_api_key or not model:
        raise ValueError("LLM_NOT_CONFIGURED")
    schema = Brief.model_json_schema()
    payload = {
        "model": model,
        "max_tokens": settings.llm_max_output_tokens,
        "system": SYSTEM_INSTRUCTION,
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
    brief = json.loads(text)
    if include_usage:
        usage = result.get("usage", {})
        return (
            brief,
            model,
            {
                "input_tokens": usage.get("input_tokens"),
                "output_tokens": usage.get("output_tokens"),
            },
        )
    return brief, model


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
        if not claimed:
            return
        job = db.get(BriefJob, job_id)
        snapshot = job.snapshot
        model = job.model
    try:
        config = snapshot.get("metadata", {}).get("generation")
        if not config or config["provider"] != job.provider or config["model"] != job.model:
            raise ValueError("GENERATION_CONFIG_UNPINNED")
        result, model = generate(snapshot)
        result = validate_brief(result, snapshot)
        error = None
    except AllProvidersFailed as exc:
        result = None
        if any(failure["kind"] == "budget" for failure in exc.failures):
            error = "LLM_RESOURCE_LIMIT"
        elif all(failure["kind"] == "invalid_output" for failure in exc.failures):
            error = "BRIEF_VALIDATION_FAILED"
        else:
            error = "LLM_API_UNAVAILABLE"
    except Exception as exc:
        if isinstance(exc, GuardUnavailable):
            alert_guardrails_unavailable()
        # No provider response, API keys, or comment content in error logs/UI.
        result = None
        error = (
            str(exc)
            if isinstance(exc, SafetyError)
            else "LLM_RESOURCE_LIMIT"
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
        if isinstance(exc, SafetyError):
            emit("llm_safety", outcome="blocked", reason=error, job_id=job_id)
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
                    "LLM_INPUT_BLOCKED",
                    "LLM_OUTPUT_REJECTED",
                )
                else "RETRY"
            )
        )
        values = dict(
            status=status,
            result=result,
            error=error,
            updated=time.time(),
            duration_ms=round((time.perf_counter() - start) * 1000, 2),
        )
        if result:
            used = snapshot.get("metadata", {}).get("generation_used", {})
            values.update(
                provider=used.get("provider", job.provider), model=model, snapshot=snapshot
            )
        db.execute(
            update(BriefJob).where(BriefJob.id == job.id, BriefJob.lease == lease).values(**values)
        )
        db.commit()
        if status == "FAILED":
            alert_job_failed(job.id, job.case_id, error or "LLM_API_UNAVAILABLE", job.attempts)
