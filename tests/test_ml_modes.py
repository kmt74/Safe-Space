"""Rename inference mode without changing sealed releases or rejecting old responses."""

import json

import pytest

from backend.config import Settings
from backend.releases import fingerprint, load_release, seal
from backend.schemas import LABELS, MLResponse
from scripts.evaluate_model import _detect_mode


@pytest.mark.parametrize("mode", ["transformer", "distilbert"])
def test_settings_and_prediction_mode_use_the_public_name(mode):
    assert Settings(_env_file=None, ml_mode=mode).ml_mode == "transformer"
    response = MLResponse.model_validate(
        {
            "scores": dict.fromkeys(LABELS, 0.01),
            "model_version": "fixture-model",
            "threshold_version": "fixture-thresholds",
            "release_id": "sealed-release",
            "content_version": 1,
            "inference_ms": 1.0,
            "mode": mode,
        }
    )
    assert response.model_dump()["mode"] == "transformer"


@pytest.mark.parametrize("manifest_mode", ["transformer", "distilbert"])
def test_mode_alias_keeps_release_fingerprint_and_checksum_validation(tmp_path, manifest_mode):
    for name in ("config.json", "tokenizer_config.json", "model.safetensors"):
        (tmp_path / name).write_text("fixture-only; not inference weights")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "mode": manifest_mode,
                "model_version": "fixture-transformer",
                "threshold_version": "fixture-thresholds",
                "labels": LABELS,
                "thresholds": dict.fromkeys(LABELS, 0.5),
            }
        )
    )
    manifest = seal(tmp_path)
    original = manifest_path.read_bytes()
    expected_id = fingerprint(manifest)
    for requested_mode in ("transformer", "distilbert"):
        loaded = load_release(requested_mode, str(tmp_path))
        assert loaded["mode"] == manifest_mode
        assert fingerprint(loaded) == expected_id
    assert manifest_path.read_bytes() == original
    assert _detect_mode(tmp_path) == "transformer"

    (tmp_path / "config.json").write_text("tampered")
    load_release.cache_clear()
    for requested_mode in ("transformer", "distilbert"):
        with pytest.raises(ValueError, match="Artifact checksum mismatch"):
            load_release(requested_mode, str(tmp_path))
