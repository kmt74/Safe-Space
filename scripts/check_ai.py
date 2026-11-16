"""Check real ML locally; --check-llm explicitly sends one synthetic brief to a provider."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

from backend.config import settings
from backend.releases import fingerprint
from backend.schemas import MLResponse, validate_brief
from backend.services import release_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=["gemini", "anthropic"], default="gemini")
    parser.add_argument(
        "--check-llm",
        action="store_true",
        help="Make one real LLM request; API quota/cost may apply.",
    )
    args = parser.parse_args()
    if settings.ml_mode == "demo":
        print("FAIL: set ML_MODE=baseline or distilbert and restart the local services.")
        return 2
    with httpx.Client(timeout=15) as client:
        response = client.get(settings.ml_url + "/health")
        response.raise_for_status()
        health = response.json()
        if health.get("mode") != settings.ml_mode:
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
    key = settings.gemini_api_key if args.provider == "gemini" else settings.anthropic_api_key
    model = settings.gemini_model if args.provider == "gemini" else settings.anthropic_model
    if not key.strip() or not model.strip():
        print(
            "NOT_CONFIGURED: fill the provider API key and model in .env on this machine. No LLM request sent."
        )
        return 2
    if not args.check_llm:
        print(
            "CONFIGURED: " + args.provider + ". Use --check-llm to verify one real brief request."
        )
        return 0
    from backend.jobs import generate

    settings.llm_provider = args.provider  # Probe only; does not change .env or the running app.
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
        + args.provider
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
