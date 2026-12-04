"""Immutable, verified release metadata shared by the API and inference service."""

import hashlib
import importlib.metadata
import json
from functools import lru_cache
from pathlib import Path

from .ml_modes import normalize_ml_mode
from .schemas import LABELS


def fingerprint(manifest):
    return hashlib.sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def artifact_files(path):
    return sorted(
        p
        for p in path.rglob("*")
        if p.is_file()
        and p.name != "manifest.json"
        and "checkpoints" not in p.relative_to(path).parts
    )


def seal(path):
    """Run explicitly on a trusted, complete bundle before promotion."""
    path = Path(path)
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    manifest["artifact_sha256"] = {
        p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in artifact_files(path)
    }
    manifest["thresholds_sha256"] = hashlib.sha256(
        json.dumps(manifest.get("thresholds", {}), sort_keys=True).encode()
    ).hexdigest()
    (path / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    load_release.cache_clear()
    load_release(manifest["mode"], str(path.resolve()))
    return manifest


@lru_cache(maxsize=8)
def load_release(mode, directory, verify_dependencies=False):
    mode = normalize_ml_mode(mode)
    if mode not in ("demo", "baseline", "transformer"):
        raise ValueError("Unsupported release mode")
    if mode == "demo":
        return {
            "mode": "demo",
            "labels": LABELS,
            "model_version": "demo-rules-v1",
            "threshold_version": "demo-thresholds-v1",
            "thresholds": {k: 0.5 for k in LABELS},
        }
    path = Path(directory).resolve()
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    if normalize_ml_mode(manifest.get("mode")) != mode or manifest.get("labels") != LABELS:
        raise ValueError("Release mode/labels do not match runtime")
    for name in ("model_version", "threshold_version"):
        if not isinstance(manifest.get(name), str) or not manifest[name].strip():
            raise ValueError("Missing release version")
    thresholds = manifest.get("thresholds", {})
    if set(thresholds) != set(LABELS) or any(
        type(v) not in (int, float) or not 0 < v <= 1 for v in thresholds.values()
    ):
        raise ValueError("Invalid thresholds")
    expected_th_hash = manifest.get("thresholds_sha256")
    if (
        expected_th_hash
        and hashlib.sha256(json.dumps(thresholds, sort_keys=True).encode()).hexdigest()
        != expected_th_hash
    ):
        raise ValueError("Threshold checksum mismatch: thresholds modified after sealing")
    hashes = manifest.get("artifact_sha256", {})
    actual = {p.relative_to(path).as_posix() for p in artifact_files(path)}
    if not hashes or set(hashes) != actual:
        raise ValueError("Seal the complete model bundle with scripts/model_release.py first")
    for name, expected in hashes.items():
        target = (path / name).resolve()
        if (
            not target.is_relative_to(path)
            or hashlib.sha256(target.read_bytes()).hexdigest() != expected
        ):
            raise ValueError("Artifact checksum mismatch")
    for package, version in (
        manifest.get("inference_dependencies", {}) if verify_dependencies else {}
    ).items():
        if importlib.metadata.version(package) != version:
            raise ValueError(f"Inference dependency mismatch: {package}; use the release lockfile")
    if mode == "baseline" and "model.joblib" not in hashes:
        raise ValueError("Missing baseline model")
    if mode == "transformer" and (
        not {"config.json", "tokenizer_config.json"}.issubset(hashes)
        or not any(
            n in hashes
            for n in (
                "model.safetensors",
                "pytorch_model.bin",
                "model.safetensors.index.json",
                "pytorch_model.bin.index.json",
            )
        )
    ):
        raise ValueError("Missing transformer model/tokenizer")
    return manifest
