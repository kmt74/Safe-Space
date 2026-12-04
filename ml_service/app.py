import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from backend.config import settings
from backend.fallback import fallback_enabled, fallback_prediction
from backend.releases import fingerprint, load_release
from backend.schemas import LABELS, MLResponse

model = None
tokenizer = None
manifest = {}
load_error = None
cascade_baseline = None
fallback_manifest = None


@asynccontextmanager
async def lifespan(app):
    global model, tokenizer, manifest, load_error, cascade_baseline, fallback_manifest
    model = None
    tokenizer = None
    manifest = {}
    load_error = None
    cascade_baseline = None
    fallback_manifest = None
    if fallback_enabled():
        try:
            _, fallback_manifest = fallback_prediction("A respectful discussion.")
        except Exception:
            pass  # Primary inference may still be available; fallback is reported unavailable.
    try:
        manifest = load_release(settings.ml_mode, str(Path(settings.model_dir).resolve()), True)
        if settings.ml_mode != "demo":
            path = Path(settings.model_dir)
            if settings.ml_mode == "baseline":
                import joblib

                model = joblib.load(path / "model.joblib")
            elif settings.ml_mode == "transformer":
                from transformers import AutoModelForSequenceClassification, AutoTokenizer

                tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
                model = AutoModelForSequenceClassification.from_pretrained(
                    path, local_files_only=True
                )
                model.eval()
                if manifest.get("quantization") == "dynamic_int8":
                    import torch

                    model = torch.quantization.quantize_dynamic(
                        model, {torch.nn.Linear}, dtype=torch.qint8
                    )
                if manifest.get("pipeline") == "two_tier_cascade":
                    import joblib

                    cascade_baseline = joblib.load(path / "model.joblib")
            else:
                raise ValueError("Unsupported ML_MODE")
        MLResponse.model_validate(
            predict(
                Input(
                    comment_id="startup-probe", content_version=1, text="A respectful discussion."
                )
            )
        )
    except Exception as exc:
        load_error = type(exc).__name__
    yield


app = FastAPI(title="SafeSpace ML Inference", lifespan=lifespan)


class Input(BaseModel):
    comment_id: str
    content_version: int = 1
    text: str = Field(min_length=1, max_length=1000)


def service_auth(authorization: str = Header(default="")):
    if not secrets.compare_digest(authorization, "Bearer " + settings.ml_service_token):
        raise HTTPException(401, "Service authentication required")


@app.get("/health")
def health():
    if load_error and not fallback_manifest:
        raise HTTPException(503, "Model failed to load; check artifact and mode")
    return {
        "status": "degraded" if load_error else "ok",
        "mode": settings.ml_mode,
        "model_version": manifest.get("model_version", "unavailable"),
        "release_id": fingerprint(manifest) if manifest else None,
        "primary_available": load_error is None,
        "fallback_available": fallback_manifest is not None,
        "fallback_model_version": fallback_manifest["model_version"] if fallback_manifest else None,
    }


@app.post("/predict", dependencies=[Depends(service_auth)])
def predict(data: Input):
    start = time.perf_counter()
    if load_error:
        raise HTTPException(503, "Model not available")
    if len(data.text) > settings.max_comment_chars:
        raise HTTPException(422, "Input is too long; no truncation allowed")
    if settings.ml_mode == "demo":
        text = data.text.lower()
        patterns = {
            "toxic": r"\b(idiot|stupid|moron|hate|kill)\b",
            "severe_toxic": r"\b(kill|die)\b",
            "obscene": r"\b(fuck|shit)\b",
            "threat": r"\b(kill you|hurt you|shoot you)\b",
            "insult": r"\b(idiot|stupid|moron)\b",
            "identity_hate": r"\b(all immigrants|all women|all men).{0,30}\b(vermin|inferior|disgusting)\b",
        }
        scores = {label: 0.91 if re.search(patterns[label], text) else 0.03 for label in LABELS}
        version = "demo-rules-v1"
    elif settings.ml_mode == "baseline":
        scores = dict(zip(LABELS, map(float, model.predict_proba([data.text])[0])))
        version = manifest["model_version"]
    else:
        if manifest.get("pipeline") == "two_tier_cascade" and cascade_baseline is not None:
            b_scores = dict(zip(LABELS, map(float, cascade_baseline.predict_proba([data.text])[0])))
            if max(b_scores.values()) < manifest.get("gate_threshold", 0.05):
                return {
                    "scores": b_scores,
                    "model_version": manifest["model_version"],
                    "threshold_version": manifest["threshold_version"],
                    "release_id": fingerprint(manifest),
                    "content_version": data.content_version,
                    "inference_ms": round((time.perf_counter() - start) * 1000, 2),
                    "mode": settings.ml_mode,
                }
        import torch

        inputs = tokenizer(data.text, return_tensors="pt", truncation=False)
        if inputs["input_ids"].shape[1] > manifest.get("max_tokens", 512):
            raise HTTPException(422, "Token limit exceeded; text was not truncated")
        with torch.inference_mode():
            values = torch.sigmoid(model(**inputs).logits)[0].tolist()
        scores = dict(zip(LABELS, values))
        version = manifest["model_version"]
    return {
        "scores": scores,
        "model_version": version,
        "threshold_version": manifest["threshold_version"],
        "release_id": fingerprint(manifest),
        "content_version": data.content_version,
        "inference_ms": round((time.perf_counter() - start) * 1000, 2),
        "mode": settings.ml_mode,
    }
