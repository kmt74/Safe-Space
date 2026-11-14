"""Regression tests for model bundle integrity and threshold sealing (REC-04)."""
import json
import shutil
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.releases import seal, load_release
from backend.config import settings
from ml_service.app import app


@pytest.fixture
def corrupted_bundles_dir(tmp_path):
    root = Path(__file__).resolve().parents[1]
    current_bundle = root / "artifacts" / "current"
    work_dir = tmp_path / "bundles"
    work_dir.mkdir(parents=True, exist_ok=True)
    return current_bundle, work_dir


def test_rec04_modified_threshold_rejected(corrupted_bundles_dir):
    current_bundle, work_dir = corrupted_bundles_dir
    b1 = work_dir / "mod_threshold"
    shutil.copytree(current_bundle, b1)

    m1 = json.loads((b1 / "manifest.json").read_text(encoding="utf-8"))
    m1["thresholds"]["toxic"] = 0.99999
    (b1 / "manifest.json").write_text(json.dumps(m1, indent=2), encoding="utf-8")

    load_release.cache_clear()
    with pytest.raises(ValueError, match="Threshold checksum mismatch"):
        load_release("baseline", str(b1))

    old_mode = settings.ml_mode
    old_dir = settings.model_dir
    try:
        settings.ml_mode = "baseline"
        settings.model_dir = str(b1)
        with TestClient(app) as client:
            r_health = client.get("/health")
            assert r_health.status_code == 503
            r_pred = client.post(
                "/predict",
                json={"comment_id": "c1", "content_version": 1, "text": "Hello"},
                headers={"Authorization": f"Bearer {settings.ml_service_token}"},
            )
            assert r_pred.status_code == 503
    finally:
        settings.ml_mode = old_mode
        settings.model_dir = old_dir
        load_release.cache_clear()


def test_rec04_foreign_file_rejected(corrupted_bundles_dir):
    current_bundle, work_dir = corrupted_bundles_dir
    b2 = work_dir / "foreign_file"
    shutil.copytree(current_bundle, b2)
    (b2 / "tokenizer_config.json").write_text('{"tokenizer_class": "ForeignTokenizer"}', encoding="utf-8")

    load_release.cache_clear()
    with pytest.raises(ValueError, match="Seal the complete model bundle"):
        load_release("baseline", str(b2))


def test_rec04_missing_model_file_rejected(corrupted_bundles_dir):
    current_bundle, work_dir = corrupted_bundles_dir
    b3 = work_dir / "missing_file"
    shutil.copytree(current_bundle, b3)
    (b3 / "model.joblib").unlink()

    load_release.cache_clear()
    with pytest.raises(ValueError, match="Seal the complete model bundle"):
        load_release("baseline", str(b3))
