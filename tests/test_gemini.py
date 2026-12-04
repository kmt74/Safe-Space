import json

import httpx
import pytest

from backend import jobs
from backend.config import settings
from backend.schemas import validate_brief

HttpClient = httpx.Client


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key-not-a-real-secret")
    monkeypatch.setattr(settings, "gemini_model", "gemini-3.6-flash")
    snapshot = {
        "text": "Hello world",
        "scores": None,
        "policy": {"version": 1, "clauses": [{"id": "P01", "text": "Do not insult people."}]},
    }
    brief = {
        "summary": "A greeting",
        "observed_evidence": [{"quote": "Hello", "explanation": "Greeting"}],
        "ai_assessment": "No direct insult is apparent.",
        "matched_policy_clauses": [],
        "suggested_action": "APPROVE",
        "points_to_check": ["Verify context."],
    }
    calls = []

    def respond(body, status=200):
        def handler(request):
            calls.append(request)
            return httpx.Response(status, json=body)

        monkeypatch.setattr(
            jobs.httpx,
            "Client",
            lambda **kwargs: HttpClient(transport=httpx.MockTransport(handler), **kwargs),
        )

    return snapshot, brief, calls, respond


def test_gemini_authenticated_structured_brief(gemini):
    snapshot, brief, calls, respond = gemini
    respond(
        {
            "candidates": [
                {
                    "finishReason": "STOP",
                    "content": {
                        "parts": [
                            {"text": "Internal thought, not output JSON", "thought": True},
                            {"text": json.dumps(brief)},
                        ]
                    },
                }
            ]
        }
    )
    result, model = jobs.generate(snapshot)
    assert validate_brief(result, snapshot) == brief
    assert model == settings.gemini_model
    assert len(calls) == 1
    request = calls[0]
    assert request.url.query == b""
    assert request.headers["x-goog-api-key"] == settings.gemini_api_key
    payload = json.loads(request.content)
    sent = json.loads(payload["contents"][0]["parts"][0]["text"])
    assert sent["text"] == snapshot["text"]
    assert sent["metadata"]["generation"]["provider"] == "gemini"
    assert payload["generationConfig"]["responseMimeType"] == "application/json"
    clauses = payload["generationConfig"]["responseSchema"]["properties"]["matched_policy_clauses"]
    assert "ORIGINAL COMMENT" in clauses["items"]["properties"]["quote"]["description"]
    assert "thinkingConfig" not in payload["generationConfig"]


def test_gemini_sends_explicit_thinking_level(gemini, monkeypatch):
    snapshot, brief, calls, respond = gemini
    monkeypatch.setattr(settings, "gemini_thinking_level", "minimal")
    respond(
        {
            "candidates": [
                {
                    "finishReason": "STOP",
                    "content": {
                        "parts": [{"text": json.dumps(brief)}],
                    },
                }
            ],
            "usageMetadata": {"thoughtsTokenCount": 12},
        }
    )
    diagnostics = {}
    result, _ = jobs._generate(snapshot, diagnostics=diagnostics)
    assert result == brief
    assert json.loads(calls[0].content)["generationConfig"]["thinkingConfig"] == {
        "thinkingLevel": "minimal"
    }
    assert diagnostics["reasoning_tokens"] == 12


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"candidates": []},
        {"candidates": [{"finishReason": "SAFETY", "content": {"parts": [{"text": "{}"}]}}]},
        {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "{}"}]}}]},
        {"candidates": [{"finishReason": "STOP", "content": {"parts": []}}]},
        {
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": "{}", "thought": True}]}}
            ]
        },
    ],
)
def test_gemini_rejects_incomplete_or_blocked_output(gemini, body):
    snapshot, _, _, respond = gemini
    respond(body)
    with pytest.raises(ValueError, match="LLM_INCOMPLETE_RESPONSE"):
        jobs._generate(snapshot)


@pytest.mark.parametrize("status", [401, 429, 503])
def test_gemini_leaves_retry_to_durable_job(gemini, status):
    snapshot, _, calls, respond = gemini
    respond({"error": {"message": "Provider error"}}, status)
    with pytest.raises(httpx.HTTPStatusError):
        jobs._generate(snapshot)
    assert len(calls) == 1


def test_gemini_missing_key_never_calls_provider(gemini, monkeypatch):
    snapshot, _, calls, respond = gemini
    respond({})
    monkeypatch.setattr(settings, "gemini_api_key", "")
    with pytest.raises(ValueError, match="LLM_NOT_CONFIGURED"):
        jobs._generate(snapshot)
    assert calls == []


def test_queued_generation_keeps_provider_model_and_prompt(gemini, monkeypatch):
    from backend.brief_config import generation_config

    snapshot, brief, calls, respond = gemini
    snapshot["metadata"] = {"generation": generation_config()}
    original_model = settings.gemini_model
    monkeypatch.setattr(settings, "llm_provider", "anthropic")
    monkeypatch.setattr(settings, "gemini_model", "different-default")
    respond(
        {
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(brief)}]}}
            ]
        }
    )
    _, model = jobs.generate(snapshot)
    assert model == original_model
    assert f"/models/{original_model}:generateContent" in str(calls[0].url)
