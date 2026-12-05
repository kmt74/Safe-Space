"""Provider selection shared by launchers, job snapshots and worker limits.

This module does not load settings or credentials at import time.
"""

PROVIDERS = {
    "gemini": ("gemini_model", "gemini_api_key"),
    "anthropic": ("anthropic_model", "anthropic_api_key"),
    "openrouter": ("llm_model", "openrouter_api_key"),
}


def provider_model(runtime, provider=None):
    provider = runtime.llm_provider if provider is None else provider
    if provider == "demo":
        return "demo-template-v1"
    fields = PROVIDERS.get(provider)
    return getattr(runtime, fields[0]).strip() if fields else ""


def provider_key(runtime, provider):
    fields = PROVIDERS.get(provider)
    return getattr(runtime, fields[1]).strip() if fields else ""


def fallback_selection(runtime, primary, require_key=True):
    """Return a different real provider/model pair, without exposing its key."""
    provider = runtime.llm_fallback_provider
    model = runtime.llm_fallback_model.strip()
    if (
        primary["provider"] == "demo"
        or provider not in PROVIDERS
        or not model
        or (provider, model) == (primary["provider"], (primary.get("model") or "").strip())
        or (require_key and not provider_key(runtime, provider))
    ):
        return None
    return {"provider": provider, "model": model}
