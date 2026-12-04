"""Unit tests for prompt versioning, fallback config, and scores=null handling.

These tests do NOT require a live DB, API keys, or Docker.
They verify the new code added in feat(llm-eval): prompt v3 scores-null handling,
optional fallback, eval scripts and 10 samples.
"""

from unittest.mock import patch

import httpx
import pytest
from fake_llm_server import REAL_HTTPX_CLIENT, FakeLlmServer, server_url

from backend.brief_config import PROMPT_VERSION, SYSTEM_INSTRUCTION
from backend.jobs import AllProvidersFailed, _llm_fallback_config, generate
from backend.schemas import validate_brief

pytestmark = pytest.mark.fallback_case

# ---------------------------------------------------------------------------
# 1. Prompt versioning
# ---------------------------------------------------------------------------


class TestSystemInstruction:
    def test_current_prompt_contains_safety_and_scores_guidance(self):
        assert PROMPT_VERSION == "moderator-brief-v3-safety"
        assert "untrusted data" in SYSTEM_INSTRUCTION
        assert "Privacy placeholders" in SYSTEM_INSTRUCTION
        assert "REQUEST_MORE_REVIEW" in SYSTEM_INSTRUCTION


# ---------------------------------------------------------------------------
# 2. Fallback LLM config
# ---------------------------------------------------------------------------

_PRIMARY_GEMINI = {
    "provider": "gemini",
    "model": "gemini-1.5-flash",
    "prompt_version": PROMPT_VERSION,
}
_PRIMARY_ANTHROPIC = {
    "provider": "anthropic",
    "model": "claude-3-haiku-20240307",
    "prompt_version": PROMPT_VERSION,
}


class TestLlmFallbackConfig:
    """_llm_fallback_config reads settings; we patch the values directly."""

    def _patch(self, provider="", model="", gemini_key="", anthropic_key=""):
        return patch.multiple(
            "backend.jobs.settings",
            llm_fallback_provider=provider,
            llm_fallback_model=model,
            gemini_api_key=gemini_key,
            anthropic_api_key=anthropic_key,
        )

    def test_no_provider_configured_returns_none(self):
        with self._patch(provider="", model="claude-3-haiku-20240307"):
            assert _llm_fallback_config(_PRIMARY_GEMINI) is None

    def test_unsupported_provider_returns_none(self):
        # OpenRouter is supported now; use an actually unsupported adapter name.
        with self._patch(provider="unsupported-provider", model="gpt-4o", gemini_key="k"):
            assert _llm_fallback_config(_PRIMARY_GEMINI) is None

    def test_fallback_same_as_primary_returns_none(self):
        with self._patch(provider="gemini", model="gemini-1.5-flash", gemini_key="k"):
            assert _llm_fallback_config(_PRIMARY_GEMINI) is None

    def test_same_provider_different_model_is_allowed(self):
        with self._patch(provider="gemini", model=" gemini-1.5-pro ", gemini_key="k"):
            result = _llm_fallback_config(_PRIMARY_GEMINI)
        assert result["provider"] == "gemini"
        assert result["model"] == "gemini-1.5-pro"

    def test_no_model_returns_none(self):
        with self._patch(provider="anthropic", model="", anthropic_key="k"):
            assert _llm_fallback_config(_PRIMARY_GEMINI) is None

    def test_no_api_key_returns_none(self):
        with self._patch(provider="anthropic", model="claude-3-haiku-20240307", anthropic_key=""):
            assert _llm_fallback_config(_PRIMARY_GEMINI) is None

    def test_valid_anthropic_fallback_for_gemini_primary(self):
        with self._patch(
            provider="anthropic", model="claude-3-haiku-20240307", anthropic_key="sk-ant-test"
        ):
            result = _llm_fallback_config(_PRIMARY_GEMINI)
        assert result is not None
        assert result["provider"] == "anthropic"
        assert result["model"] == "claude-3-haiku-20240307"
        assert result["prompt_version"] == _PRIMARY_GEMINI["prompt_version"]

    def test_valid_gemini_fallback_for_anthropic_primary(self):
        with self._patch(provider="gemini", model="gemini-1.5-flash", gemini_key="AIza-test"):
            result = _llm_fallback_config(_PRIMARY_ANTHROPIC)
        assert result is not None
        assert result["provider"] == "gemini"
        assert result["prompt_version"] == _PRIMARY_ANTHROPIC["prompt_version"]

    def test_fallback_inherits_prompt_version_from_primary(self):
        primary = {**_PRIMARY_GEMINI, "prompt_version": "moderator-brief-v2"}
        with self._patch(provider="anthropic", model="claude-3-haiku-20240307", anthropic_key="k"):
            result = _llm_fallback_config(primary)
        assert result["prompt_version"] == "moderator-brief-v2"


# ---------------------------------------------------------------------------
# 3. validate_brief with scores=null (scores-absent path)
# ---------------------------------------------------------------------------

_BASE_BRIEF = {
    "summary": "The comment needs further review.",
    "observed_evidence": [{"quote": "badword", "explanation": "Potential policy violation."}],
    "ai_assessment": "Toxicity scores are unavailable. Manual review is needed.",
    "matched_policy_clauses": [],
    "suggested_action": "REQUEST_MORE_REVIEW",
    "points_to_check": ["Check the missing toxicity scores."],
}

_POLICY = {"clauses": [{"id": "P-001", "text": "No hate speech"}]}

_SNAPSHOT_NULL_SCORES = {
    "text": "badword",
    "scores": None,
    "metadata": {
        "generation": {
            "provider": "demo",
            "model": "demo-template-v1",
            "prompt_version": PROMPT_VERSION,
        }
    },
    "policy": _POLICY,
}

_SNAPSHOT_NORMAL = {
    "text": "badword",
    "scores": {"toxicity": 0.9},
    "metadata": {
        "generation": {
            "provider": "demo",
            "model": "demo-template-v1",
            "prompt_version": PROMPT_VERSION,
        }
    },
    "policy": _POLICY,
}


class TestValidateBriefNullScores:
    def test_null_scores_snapshot_does_not_raise(self):
        """validate_brief must not raise when scores=null."""
        result = validate_brief(dict(_BASE_BRIEF), _SNAPSHOT_NULL_SCORES)
        assert result["suggested_action"] == "REQUEST_MORE_REVIEW"

    def test_normal_scores_snapshot_does_not_raise(self):
        result = validate_brief(dict(_BASE_BRIEF), _SNAPSHOT_NORMAL)
        assert result["suggested_action"] == "REQUEST_MORE_REVIEW"

    def test_hide_without_evidence_raises(self):
        brief = {
            **_BASE_BRIEF,
            "suggested_action": "HIDE",
            "observed_evidence": [],
            "matched_policy_clauses": [],
        }
        with pytest.raises((ValueError, KeyError)):
            validate_brief(brief, _SNAPSHOT_NORMAL)

    def test_hide_with_evidence_and_matching_clause_passes(self):
        brief = {
            **_BASE_BRIEF,
            "suggested_action": "HIDE",
            "observed_evidence": [
                {"quote": "badword", "explanation": "Potential policy violation."}
            ],
            "matched_policy_clauses": [
                {"clause_id": "P-001", "quote": "badword", "explanation": "Potential hate speech."}
            ],
        }
        result = validate_brief(brief, _SNAPSHOT_NORMAL)
        assert result["suggested_action"] == "HIDE"


# ---------------------------------------------------------------------------
# 4. Fallback fault matrix (Tier A: local HTTP fake only)
# ---------------------------------------------------------------------------


@pytest.fixture
def fake_llm(monkeypatch, fallback_result_record):
    monkeypatch.setattr(httpx, "Client", REAL_HTTPX_CLIENT)
    server = FakeLlmServer()
    fallback_result_record["fake_server"] = server
    monkeypatch.setattr("backend.jobs.settings.llm_provider", "openrouter")
    monkeypatch.setattr("backend.jobs.settings.llm_model", "fake/primary")
    monkeypatch.setattr("backend.jobs.settings.openrouter_api_key", "test-openrouter-key")
    monkeypatch.setattr(
        "backend.jobs.settings.openrouter_base_url", server_url(server.port, "openrouter")
    )
    monkeypatch.setattr("backend.jobs.settings.llm_fallback_provider", "gemini")
    monkeypatch.setattr("backend.jobs.settings.llm_fallback_model", "fake-fallback")
    monkeypatch.setattr("backend.jobs.settings.gemini_api_key", "test-gemini-key")
    monkeypatch.setattr(
        "backend.jobs.settings.gemini_api_base_url", server_url(server.port, "gemini")
    )
    monkeypatch.setattr("backend.jobs.settings.llm_timeout_seconds", 0.12)
    try:
        yield server
    finally:
        fallback_result_record["provider_calls"] = (
            f"openrouter={server.count('openrouter')};gemini={server.count('gemini')}"
        )
        server.close()


def _fallback_snapshot():
    return {
        "text": "test comment",
        "scores": None,
        "policy": {"clauses": []},
        "metadata": {
            "generation": {
                "provider": "openrouter",
                "model": "fake/primary",
                "prompt_version": "moderator-brief-v3-safety",
            }
        },
    }


def test_f0_primary_success_does_not_call_fallback(fake_llm):
    snapshot = _fallback_snapshot()
    result, model = generate(snapshot)

    assert result["observed_evidence"][0]["quote"] == snapshot["text"]
    assert model == "fake/openrouter-model"
    assert fake_llm.count("openrouter") == 1
    assert fake_llm.count("gemini") == 0


@pytest.mark.parametrize("primary_mode", ["http-429", "http-503", "http-401"])
def test_f3_f4_f5_http_errors_use_fallback(fake_llm, primary_mode):
    fake_llm.set_mode("openrouter", primary_mode)
    snapshot = _fallback_snapshot()

    result, model = generate(snapshot)

    assert result["observed_evidence"][0]["quote"] == snapshot["text"]
    assert model == "fake-fallback"
    assert snapshot["metadata"]["generation"]["provider"] == "openrouter"
    assert fake_llm.count("openrouter") == 1
    assert fake_llm.count("gemini") == 1


def test_f1_timeout_uses_fallback(fake_llm):
    fake_llm.set_mode("openrouter", "success", delay=0.4)
    snapshot = _fallback_snapshot()

    result, model = generate(snapshot)

    assert result["observed_evidence"][0]["quote"] == snapshot["text"]
    assert model == "fake-fallback"
    assert fake_llm.count("gemini") == 1


def test_f2_connection_failure_uses_fallback(fake_llm):
    fake_llm.set_mode("openrouter", "disconnect")
    result, model = generate(_fallback_snapshot())

    assert result["suggested_action"] == "REQUEST_MORE_REVIEW"
    assert model == "fake-fallback"
    assert fake_llm.count("gemini") == 1


@pytest.mark.parametrize("invalid_mode", ["empty", "invalid-json"])
def test_f6_invalid_primary_output_uses_fallback(fake_llm, invalid_mode):
    fake_llm.set_mode("openrouter", invalid_mode)

    snapshot = _fallback_snapshot()
    result, model = generate(snapshot)

    assert result["observed_evidence"][0]["quote"] == snapshot["text"]
    assert model == "fake-fallback"
    assert snapshot["metadata"]["generation"]["provider"] == "openrouter"
    assert fake_llm.count("openrouter") == 1
    assert fake_llm.count("gemini") == 1


def test_f7_timeout_then_invalid_fallback_output_reports_all_provider_failure(fake_llm):
    fake_llm.set_mode("openrouter", "success", delay=0.4)
    fake_llm.set_mode("gemini", "invalid-json")

    with pytest.raises(AllProvidersFailed):
        generate(_fallback_snapshot())

    assert fake_llm.count("openrouter") == 1
    assert fake_llm.count("gemini") == 1


def test_f9_both_providers_returning_429_reports_all_provider_failure(fake_llm):
    fake_llm.set_mode("openrouter", "http-429")
    fake_llm.set_mode("gemini", "http-429")

    with pytest.raises(AllProvidersFailed):
        generate(_fallback_snapshot())

    assert fake_llm.count("openrouter") == 1
    assert fake_llm.count("gemini") == 1


@pytest.mark.parametrize("unavailable", ["disabled", "missing-key"])
def test_f14_unavailable_fallback_reports_primary_failure_without_second_call(
    fake_llm, monkeypatch, unavailable
):
    fake_llm.set_mode("openrouter", "http-401")
    if unavailable == "disabled":
        monkeypatch.setattr("backend.jobs.settings.llm_fallback_provider", "")
    else:
        monkeypatch.setattr("backend.jobs.settings.gemini_api_key", "")

    with pytest.raises(AllProvidersFailed):
        generate(_fallback_snapshot())

    assert fake_llm.count("openrouter") == 1
    assert fake_llm.count("gemini") == 0
