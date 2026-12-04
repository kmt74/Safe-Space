import copy
import shutil
from pathlib import Path

import httpx
import pytest
from conftest import FakeML, comment, login
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend import fallback, services
from backend.config import settings
from backend.db import Session
from backend.models import Audit
from backend.releases import fingerprint, load_release
from backend.schemas import LABELS
from ml_service.app import app as ml_app

BASELINE = Path(__file__).resolve().parents[1] / "artifacts/current"


def configure_primary(monkeypatch, response=503):
    primary = copy.deepcopy(load_release("demo", ""))
    primary.update(mode="transformer", model_version="test-primary", threshold_version="primary-v1")
    primary["thresholds"] = {label: 0.8 for label in LABELS}
    monkeypatch.setattr(settings, "ml_mode", "transformer")
    monkeypatch.setattr(settings, "ml_fallback_enabled", True)
    monkeypatch.setattr(settings, "ml_fallback_model_dir", str(BASELINE))
    monkeypatch.setattr(services, "release_config", lambda: primary)

    class PrimaryClient(FakeML):
        def post(self, url, json, **kwargs):
            if response == "offline":
                raise httpx.ConnectError("private transport details")
            if response == "timeout":
                raise httpx.ReadTimeout("private timeout details")
            data = {
                "scores": {label: 0.02 for label in LABELS},
                "model_version": primary["model_version"],
                "threshold_version": primary["threshold_version"],
                "release_id": fingerprint(primary),
                "content_version": json["content_version"],
                "inference_ms": 1.0,
                "mode": "transformer",
            }
            if response == "mismatch":
                data["release_id"] = "untrusted-release"
            if response == "legacy-mode":
                data["mode"] = "distilbert"
            return httpx.Response(
                response if isinstance(response, int) else 200,
                json=data,
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr(services.httpx, "Client", PrimaryClient)
    return primary


def test_legacy_primary_response_does_not_trigger_fallback(client, monkeypatch):
    configure_primary(monkeypatch, "legacy-mode")
    monkeypatch.setattr(
        services, "fallback_prediction", lambda text: pytest.fail("Healthy primary should be used")
    )
    login(client)
    result = comment(client, "Thank you for sharing your thoughts.")
    assert result["prediction"]["mode"] == "transformer"
    assert result["prediction"]["fallback_used"] is False


@pytest.mark.parametrize("failure", ["offline", "timeout", 503, 429, "mismatch"])
def test_fallback_uses_its_own_model_thresholds_and_audit(client, monkeypatch, failure):
    configure_primary(monkeypatch, failure)
    baseline = load_release("baseline", str(BASELINE))
    scores = {label: 0.02 for label in LABELS}
    scores["insult"] = 0.2  # Above the baseline threshold; below the primary threshold.
    monkeypatch.setattr(services, "fallback_prediction", lambda text: (scores, baseline))
    login(client)
    result = comment(client)
    assert result["status"] == "HELD"
    prediction = result["prediction"]
    assert prediction["mode"] == "baseline"
    assert prediction["model_version"] == baseline["model_version"]
    assert prediction["threshold_version"] == baseline["threshold_version"]
    assert prediction["thresholds"] == baseline["thresholds"]
    assert prediction["scores"] == scores and prediction["error"] is None
    assert prediction["fallback_used"] is True
    with Session() as db:
        routed = db.scalar(
            select(Audit).where(Audit.object_id == result["id"], Audit.event == "COMMENT_ROUTED")
        )
        assert routed.details["fallback_used"] is True
        assert routed.details["primary_error"] in {
            "ML_OR_MODEL_UNAVAILABLE",
            "MODEL_THRESHOLD_VERSION_MISMATCH",
        }


@pytest.mark.parametrize("status", [401, 403, 422])
def test_fallback_does_not_bypass_rejected_input_or_service_auth(client, monkeypatch, status):
    configure_primary(monkeypatch, status)
    monkeypatch.setattr(
        services, "fallback_prediction", lambda text: pytest.fail("Must not fallback")
    )
    login(client)
    result = comment(client)
    assert result["status"] == "UNANALYZED"
    assert result["prediction"]["scores"] is None


def test_primary_success_does_not_use_fallback(client, monkeypatch):
    configure_primary(monkeypatch, "offline")
    login(client)
    first = comment(client, "Thank you for sharing your thoughts.", key="before-ml-recovery")
    assert first["prediction"]["mode"] == "baseline"
    configure_primary(monkeypatch, 200)
    monkeypatch.setattr(
        services, "fallback_prediction", lambda text: pytest.fail("Must use primary")
    )
    result = comment(client, "Thank you for sharing your thoughts.")
    assert result["status"] == "PUBLISHED"
    assert result["prediction"]["model_version"] == "test-primary"
    assert result["prediction"]["fallback_used"] is False


def test_both_models_unavailable_still_requires_manual_review_when_retries_disabled(
    client, monkeypatch, tmp_path
):
    configure_primary(monkeypatch)
    monkeypatch.setattr(settings, "ml_analysis_retry_enabled", False)
    monkeypatch.setattr(settings, "ml_fallback_model_dir", str(tmp_path / "missing"))
    login(client)
    result = comment(client, "Thank you for sharing your thoughts.")
    assert result["status"] == "UNANALYZED"
    assert result["prediction"]["scores"] is None
    assert result["case_id"]
    assert client.get("/api/comments").json() == []


def test_real_baseline_and_corrupt_bundle_are_checked_before_loading(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ml_mode", "transformer")
    monkeypatch.setattr(settings, "ml_fallback_enabled", True)
    monkeypatch.setattr(settings, "ml_fallback_model_dir", str(BASELINE))
    scores, manifest = fallback.fallback_prediction("Thank you for your thoughtful explanation.")
    assert manifest["mode"] == "baseline" and set(scores) == set(LABELS)
    assert all(0 <= score <= 1 for score in scores.values())
    broken = tmp_path / "baseline"
    shutil.copytree(BASELINE, broken)
    with (broken / "model.joblib").open("ab") as stream:
        stream.write(b"tampered")
    monkeypatch.setattr(settings, "ml_fallback_model_dir", str(broken))
    monkeypatch.setattr(
        fallback.joblib, "load", lambda path: pytest.fail("Unverified model loaded")
    )
    with pytest.raises(ValueError, match="Artifact checksum mismatch"):
        fallback.fallback_prediction("Thank you for your thoughts.")


def test_failed_primary_can_start_with_explicit_degraded_health(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ml_mode", "transformer")
    monkeypatch.setattr(settings, "model_dir", str(tmp_path / "missing-primary"))
    monkeypatch.setattr(settings, "ml_fallback_enabled", True)
    monkeypatch.setattr(settings, "ml_fallback_model_dir", str(BASELINE))
    with TestClient(ml_app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "degraded"
        assert health.json()["primary_available"] is False
        assert health.json()["fallback_available"] is True
        assert (
            client.post(
                "/predict",
                json={"comment_id": "probe", "text": "Hello there."},
                headers={"Authorization": "Bearer " + settings.ml_service_token},
            ).status_code
            == 503
        )
    assert fallback.verify_runtime(services.release_config)["mode"] == "baseline"
    monkeypatch.setattr(settings, "ml_fallback_enabled", False)
    with pytest.raises(FileNotFoundError):
        fallback.verify_runtime(services.release_config)
