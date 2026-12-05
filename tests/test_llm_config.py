"""The launcher, worker and recovery limits agree on provider/model selection."""

import pytest

from backend import jobs
from backend.brief_config import generation_config, validate_provider_settings
from backend.config import Settings
from backend.llm_config import PROVIDERS


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("key", [" fixture-key ", "   "])
def test_same_provider_fallback_has_consistent_validation_and_worker_limits(
    provider, key, monkeypatch
):
    model_field, key_field = PROVIDERS[provider]
    runtime = Settings(
        _env_file=None,
        llm_provider=provider,
        llm_fallback_provider=provider,
        llm_fallback_model=" fixture/fallback ",
        llm_timeout_seconds=40,
        **{model_field: " fixture/primary ", key_field: key},
    )
    monkeypatch.setattr(jobs, "settings", runtime)
    primary = generation_config(runtime)
    assert primary["model"] == "fixture/primary"
    assert runtime.brief_time_limits()["soft"] == 95  # API needs no worker credentials.
    selected = jobs._llm_fallback_config(primary)
    if key.strip():
        validate_provider_settings(runtime)
        assert selected == {
            "provider": provider,
            "model": "fixture/fallback",
            "prompt_version": primary["prompt_version"],
        }
    else:
        with pytest.raises(ValueError, match="API key"):
            validate_provider_settings(runtime)
        assert selected is None
    assert jobs._llm_fallback_config(primary, require_key=False)["model"] == "fixture/fallback"


@pytest.mark.parametrize("provider", PROVIDERS)
def test_same_model_with_whitespace_is_not_a_fallback(provider, monkeypatch):
    model_field, key_field = PROVIDERS[provider]
    runtime = Settings(
        _env_file=None,
        llm_provider=provider,
        llm_fallback_provider=provider,
        llm_fallback_model=" fixture/primary ",
        llm_timeout_seconds=40,
        **{model_field: "fixture/primary", key_field: "fixture-key"},
    )
    monkeypatch.setattr(jobs, "settings", runtime)
    assert jobs._llm_fallback_config(generation_config(runtime)) is None
    assert runtime.brief_time_limits()["soft"] == 55
    with pytest.raises(ValueError, match="different provider/model pair"):
        validate_provider_settings(runtime)
