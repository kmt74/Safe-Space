"""Check real ML locally; --check-llm checks the configured primary/fallback LLM chain."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

from backend.config import settings
from backend.ml_modes import normalize_ml_mode
from backend.releases import fingerprint
from backend.schemas import MLResponse, validate_brief
from backend.services import release_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=["gemini", "anthropic", "openrouter"])
    parser.add_argument(
        "--check-llm",
        action="store_true",
        help="Make a synthetic brief request, including configured fallback if needed; API quota/cost may apply.",
    )
    args = parser.parse_args()
    if settings.ml_mode == "demo":
        print("FAIL: set ML_MODE=baseline or transformer and restart the local services.")
        return 2
    with httpx.Client(timeout=15) as client:
        response = client.get(settings.ml_url + "/health")
        response.raise_for_status()
        health = response.json()
        if normalize_ml_mode(health.get("mode")) != settings.ml_mode:
            print("FAIL: running ML mode differs from .env; restart the services.")
            return 2
        response = client.post(
            settings.ml_url + "/predict",
            headers={"Authorization": "Bearer " + settings.ml_service_token},
            json={
                "comment_id": "real-ai-preflight",
                "content_version": 1,
                "text": "Thank you for sharing your thoughts.",
            },
        )
        response.raise_for_status()
        prediction = MLResponse.model_validate(response.json()).model_dump()
        if (
            prediction["content_version"] != 1
            or prediction["mode"] != settings.ml_mode
            or prediction["release_id"] != fingerprint(release_config())
        ):
            print("FAIL: ML response does not match the selected release/content version.")
            return 1
        print("PASS: real ML inference, model=" + str(prediction.get("model_version")))
    from backend.brief_config import generation_config, validate_provider_settings

    if args.provider:
        settings.llm_provider = args.provider  # Probe only; never writes .env.
    if settings.llm_provider == "demo":
        print("NOT_CONFIGURED: select a real LLM_PROVIDER in .env. No LLM request sent.")
        return 2
    validate_provider_settings(settings)
    config = generation_config()
    if not args.check_llm:
        print(
            "CONFIGURED: "
            + config["provider"]
            + ", model="
            + config["model"]
            + ". Use --check-llm to verify the primary/fallback chain."
        )
        return 0
    from backend.jobs import generate

    snapshot = {
        "text": "Thank you for sharing your thoughts.",
        "scores": prediction["scores"],
        "policy": {
            "version": 1,
            "clauses": [
                {
                    "id": "P01",
                    "title": "Respectful discussion",
                    "text": "Do not direct insults or threats at another person.",
                }
            ],
        },
        "metadata": {"content_version": 1, "model_version": prediction["model_version"]},
    }
    result, model = generate(snapshot)
    validate_brief(result, snapshot)
    print(
        "PASS: real provider="
        + snapshot["metadata"].get("generation_used", config)["provider"]
        + ", model="
        + model
        + ", brief schema/quotes/clauses valid."
    )
    print("This connection check does not establish the 90% brief quality target.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except httpx.HTTPStatusError as exc:
        print(
            "FAIL: service returned HTTP "
            + str(exc.response.status_code)
            + ". Check key, model access and quota."
        )
        raise SystemExit(1)
    except Exception as exc:
        # Never print request URLs, credentials or raw provider responses.
        print("FAIL: AI preflight error (" + type(exc).__name__ + ").")
        raise SystemExit(1)
