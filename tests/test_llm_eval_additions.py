"""Unit tests for prompt versioning, fallback config, and scores=null handling.

These tests do NOT require a live DB, API keys, or Docker.
They verify the new code added in feat(llm-eval): prompt v3 scores-null handling,
optional fallback, eval scripts and 10 samples.
"""
import pytest
from unittest.mock import patch

from backend.brief_config import system_instruction, PROMPT_VERSION, _SYSTEM_INSTRUCTIONS
from backend.jobs import _llm_fallback_config
from backend.schemas import validate_brief


# ---------------------------------------------------------------------------
# 1. Prompt versioning
# ---------------------------------------------------------------------------

class TestSystemInstruction:
    def test_v2_returns_string(self):
        instr = system_instruction("moderator-brief-v2")
        assert isinstance(instr, str)
        assert len(instr) > 50

    def test_v3_returns_string(self):
        instr = system_instruction("moderator-brief-v3")
        assert isinstance(instr, str)
        assert len(instr) > 50

    def test_v2_and_v3_differ(self):
        v2 = system_instruction("moderator-brief-v2")
        v3 = system_instruction("moderator-brief-v3")
        assert v2 != v3

    def test_v3_contains_null_scores_guidance(self):
        v3 = system_instruction("moderator-brief-v3")
        # Must mention 'absent' or 'null' and 'unavailable' per the brief requirement
        assert "absent" in v3.lower() or "null" in v3.lower()
        assert "unavailable" in v3.lower()

    def test_unknown_version_raises_value_error(self):
        with pytest.raises(ValueError, match="PROMPT_VERSION_UNSUPPORTED"):
            system_instruction("moderator-brief-v99")

    def test_current_prompt_version_is_v3(self):
        assert PROMPT_VERSION == "moderator-brief-v3"

    def test_all_versions_in_dict_are_loadable(self):
        for version in _SYSTEM_INSTRUCTIONS:
            instr = system_instruction(version)
            assert isinstance(instr, str) and instr


# ---------------------------------------------------------------------------
# 2. Fallback LLM config
# ---------------------------------------------------------------------------

_PRIMARY_GEMINI = {"provider": "gemini", "model": "gemini-1.5-flash", "prompt_version": "moderator-brief-v3"}
_PRIMARY_ANTHROPIC = {"provider": "anthropic", "model": "claude-3-haiku-20240307", "prompt_version": "moderator-brief-v3"}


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
        with self._patch(provider="openrouter", model="gpt-4o", gemini_key="k"):
            assert _llm_fallback_config(_PRIMARY_GEMINI) is None

    def test_fallback_same_as_primary_returns_none(self):
        # gemini primary → gemini fallback → no-op
        with self._patch(provider="gemini", model="gemini-1.5-pro", gemini_key="k"):
            assert _llm_fallback_config(_PRIMARY_GEMINI) is None

    def test_no_model_returns_none(self):
        with self._patch(provider="anthropic", model="", anthropic_key="k"):
            assert _llm_fallback_config(_PRIMARY_GEMINI) is None

    def test_no_api_key_returns_none(self):
        with self._patch(provider="anthropic", model="claude-3-haiku-20240307", anthropic_key=""):
            assert _llm_fallback_config(_PRIMARY_GEMINI) is None

    def test_valid_anthropic_fallback_for_gemini_primary(self):
        with self._patch(provider="anthropic", model="claude-3-haiku-20240307", anthropic_key="sk-ant-test"):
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
    "summary": "Bình luận cần xem xét thêm.",
    "observed_evidence": [{"quote": "badword", "explanation": "vi phạm"}],
    "ai_assessment": "Điểm độc hại không có sẵn. Cần kiểm tra thủ công.",
    "matched_policy_clauses": [],
    "suggested_action": "REQUEST_MORE_REVIEW",
    "points_to_check": ["Kiểm tra điểm độc hại còn thiếu."],
}

_POLICY = {"clauses": [{"id": "P-001", "text": "No hate speech"}]}

_SNAPSHOT_NULL_SCORES = {
    "text": "badword",
    "scores": None,
    "metadata": {"generation": {"provider": "demo", "model": "demo-template-v1", "prompt_version": "moderator-brief-v3"}},
    "policy": _POLICY,
}

_SNAPSHOT_NORMAL = {
    "text": "badword",
    "scores": {"toxicity": 0.9},
    "metadata": {"generation": {"provider": "demo", "model": "demo-template-v1", "prompt_version": "moderator-brief-v3"}},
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
        brief = {**_BASE_BRIEF, "suggested_action": "HIDE", "observed_evidence": [], "matched_policy_clauses": []}
        with pytest.raises((ValueError, KeyError)):
            validate_brief(brief, _SNAPSHOT_NORMAL)

    def test_hide_with_evidence_and_matching_clause_passes(self):
        brief = {
            **_BASE_BRIEF,
            "suggested_action": "HIDE",
            "observed_evidence": [{"quote": "badword", "explanation": "vi phạm"}],
            "matched_policy_clauses": [{"clause_id": "P-001", "quote": "badword", "explanation": "hate"}],
        }
        result = validate_brief(brief, _SNAPSHOT_NORMAL)
        assert result["suggested_action"] == "HIDE"
