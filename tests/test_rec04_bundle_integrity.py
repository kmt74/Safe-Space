"""Regression tests for model bundle integrity, checksum sealing, and HTTP 503 responses (REC-04)."""

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import settings
from backend.releases import load_release
from ml_service.app import app


@pytest.fixture
def corrupted_bundles_dir(tmp_path):
    root = Path(__file__).resolve().parents[1]
    current_bundle = root / "artifacts" / "current"
    work_dir = tmp_path / "bundles"
    work_dir.mkdir(parents=True, exist_ok=True)
    return current_bundle, work_dir


def assert_ml_service_returns_503(bundle_dir):
    """Verify that ML service fails to load corrupted bundle and returns HTTP 503 on health & predict."""
    old_mode = settings.ml_mode
    old_dir = settings.model_dir
    load_release.cache_clear()
    try:
        settings.ml_mode = "baseline"
        settings.model_dir = str(bundle_dir)
        with TestClient(app) as client:
            r_health = client.get("/health")
            assert r_health.status_code == 503, (
                f"Expected 503 on /health, got {r_health.status_code}"
            )
            assert "detail" in r_health.json() or "error" in r_health.json()

            r_pred = client.post(
                "/predict",
                json={"comment_id": "c1", "content_version": 1, "text": "Hello"},
                headers={"Authorization": f"Bearer {settings.ml_service_token}"},
            )
            assert r_pred.status_code == 503, f"Expected 503 on /predict, got {r_pred.status_code}"
    finally:
        settings.ml_mode = old_mode
        settings.model_dir = old_dir
        load_release.cache_clear()


def test_rec04_modified_threshold_rejected(corrupted_bundles_dir):
    """Case 1: Modified threshold in manifest without re-sealing."""
    current_bundle, work_dir = corrupted_bundles_dir
    b1 = work_dir / "mod_threshold"
    shutil.copytree(current_bundle, b1)

    m1 = json.loads((b1 / "manifest.json").read_text(encoding="utf-8"))
    m1["thresholds"]["toxic"] = 0.99999
    (b1 / "manifest.json").write_text(json.dumps(m1, indent=2), encoding="utf-8")

    load_release.cache_clear()
    with pytest.raises(ValueError, match="Threshold checksum mismatch"):
        load_release("baseline", str(b1))

    assert_ml_service_returns_503(b1)


def test_rec04_tampered_model_file_rejected(corrupted_bundles_dir):
    """Case 2: Tampered model file (altered bytes / foreign tokenizer) causes Artifact checksum mismatch."""
    current_bundle, work_dir = corrupted_bundles_dir
    b2 = work_dir / "tampered_model"
    shutil.copytree(current_bundle, b2)

    # Corrupt model.joblib by appending garbage byte
    with (b2 / "model.joblib").open("ab") as f:
        f.write(b"\x00\xffCORRUPT")

    load_release.cache_clear()
    with pytest.raises(ValueError, match="Artifact checksum mismatch"):
        load_release("baseline", str(b2))

    assert_ml_service_returns_503(b2)


def test_rec04_foreign_file_rejected(corrupted_bundles_dir):
    """Case 3: Extra / unexpected foreign file in bundle."""
    current_bundle, work_dir = corrupted_bundles_dir
    b3 = work_dir / "foreign_file"
    shutil.copytree(current_bundle, b3)
    (b3 / "unexpected_file.txt").write_text("rogue data", encoding="utf-8")

    load_release.cache_clear()
    with pytest.raises(ValueError, match="Seal the complete model bundle"):
        load_release("baseline", str(b3))

    assert_ml_service_returns_503(b3)


def test_rec04_missing_model_file_rejected(corrupted_bundles_dir):
    """Case 4: Mandatory model file missing from bundle."""
    current_bundle, work_dir = corrupted_bundles_dir
    b4 = work_dir / "missing_file"
    shutil.copytree(current_bundle, b4)
    (b4 / "model.joblib").unlink()

    load_release.cache_clear()
    with pytest.raises(ValueError, match="Seal the complete model bundle"):
        load_release("baseline", str(b4))

    assert_ml_service_returns_503(b4)
