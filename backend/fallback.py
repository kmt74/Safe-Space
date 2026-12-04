"""Trusted local TF-IDF fallback, independent of the ML service connection."""

import hashlib
import logging
import threading
from functools import lru_cache
from pathlib import Path

import joblib

from . import guardrails
from .config import settings
from .releases import fingerprint, load_release
from .schemas import LABELS, MLResponse

log = logging.getLogger(__name__)
_model_lock = threading.RLock()
_readiness = {"ready": False, "model_version": None, "error": None}


def fallback_enabled():
    return settings.ml_fallback_enabled and settings.ml_mode == "transformer"


@lru_cache(maxsize=2)
def _baseline(directory):
    manifest = load_release("baseline", directory, True)
    model = joblib.load(Path(directory) / "model.joblib")
    return manifest, model


def fallback_prediction(text):
    if not fallback_enabled():
        raise ValueError("ML fallback is disabled")
    if not text or len(text) > settings.max_comment_chars:
        raise ValueError("Unsupported fallback input")
    try:
        with _model_lock:
            manifest, model = _baseline(str(Path(settings.ml_fallback_model_dir).resolve()))
        scope = (
            "fallback:" + fingerprint(manifest) + ":" + hashlib.sha256(text.encode()).hexdigest()
        )
        scores = guardrails.cache_get(scope)
        if scores is None:
            guardrails.take("ml:calls", settings.ml_calls_per_minute, 60)
            values = model.predict_proba([text])[0]
            if len(values) != len(LABELS):
                raise ValueError("Invalid baseline scores")
            scores = dict(zip(LABELS, map(float, values)))
            MLResponse.valid_scores(scores)
            guardrails.cache_put(scope, scores)
        MLResponse.valid_scores(scores)
        with _model_lock:
            _readiness.update(ready=True, model_version=manifest["model_version"], error=None)
        return scores, manifest
    except (guardrails.ResourceBusy, guardrails.GuardUnavailable):
        raise
    except Exception as exc:
        with _model_lock:
            _readiness.update(ready=False, model_version=None, error=type(exc).__name__)
        raise


def fallback_status():
    with _model_lock:
        return {
            "enabled": fallback_enabled(),
            **(
                _readiness
                if fallback_enabled()
                else {"ready": False, "model_version": None, "error": None}
            ),
        }


def verify_runtime(primary_release):
    """A valid fallback permits startup even when the primary bundle cannot load."""
    if fallback_enabled():
        try:
            fallback_prediction("A respectful discussion.")
        except Exception as exc:
            log.warning("TF-IDF startup probe failed (%s)", type(exc).__name__)
    try:
        return primary_release()
    except Exception:
        if not fallback_enabled():
            raise
        _, manifest = fallback_prediction("A respectful discussion.")
        return manifest
