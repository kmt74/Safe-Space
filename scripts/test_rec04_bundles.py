"""Verify corrupted bundle handling (REC-04)."""
import copy
import json
import shutil
import sys
from pathlib import Path
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.releases import seal, load_release, fingerprint
from backend.config import settings

ROOT = Path(__file__).resolve().parents[1]
current_bundle = ROOT / "artifacts" / "current"
tmp_base = ROOT / "logs" / "evaluation" / "be-final" / "corrupted_bundles"
if tmp_base.exists():
    shutil.rmtree(tmp_base)
tmp_base.mkdir(parents=True, exist_ok=True)

# Bundle 1: Modified threshold in manifest without re-sealing
print("=== Bundle 1: Modified threshold ===")
b1 = tmp_base / "bundle_mod_threshold"
shutil.copytree(current_bundle, b1)
m1 = json.loads((b1 / "manifest.json").read_text(encoding="utf-8"))
m1["thresholds"]["toxic"] = 0.99999
(b1 / "manifest.json").write_text(json.dumps(m1, indent=2), encoding="utf-8")

load_release.cache_clear()
b1_caught = False
try:
    load_release("baseline", str(b1))
except ValueError as e:
    b1_caught = True
    print("Bundle 1 caught by load_release:", e)
assert b1_caught, "load_release should have rejected modified threshold"

# Test ML service with Bundle 1
settings.ml_mode = "baseline"
settings.model_dir = str(b1)
from ml_service.app import app
with TestClient(app) as client:
    r_health = client.get("/health")
    assert r_health.status_code == 503, f"Expected 503, got {r_health.status_code}"
    r_pred = client.post("/predict", json={"comment_id": "c1", "content_version": 1, "text": "Hello"}, headers={"Authorization": f"Bearer {settings.ml_service_token}"})
    assert r_pred.status_code == 503, f"Expected 503, got {r_pred.status_code}"
    print("Bundle 1 ML service /health status:", r_health.status_code, "/predict status:", r_pred.status_code)

# Bundle 2: Foreign tokenizer / extra file
print("\n=== Bundle 2: Foreign file / wrong tokenizer ===")
b2 = tmp_base / "bundle_wrong_tokenizer"
shutil.copytree(current_bundle, b2)
(b2 / "tokenizer_config.json").write_text('{"tokenizer_class": "BertTokenizer"}', encoding="utf-8")

load_release.cache_clear()
b2_caught = False
try:
    load_release("baseline", str(b2))
except ValueError as e:
    b2_caught = True
    print("Bundle 2 caught by load_release:", e)
assert b2_caught, "load_release should have rejected foreign file"

settings.model_dir = str(b2)
with TestClient(app) as client:
    r_health = client.get("/health")
    assert r_health.status_code == 503, f"Expected 503, got {r_health.status_code}"
    r_pred = client.post("/predict", json={"comment_id": "c1", "content_version": 1, "text": "Hello"}, headers={"Authorization": f"Bearer {settings.ml_service_token}"})
    assert r_pred.status_code == 503, f"Expected 503, got {r_pred.status_code}"
    print("Bundle 2 ML service /health status:", r_health.status_code, "/predict status:", r_pred.status_code)

# Bundle 3: Deleted file (model.joblib removed)
print("\n=== Bundle 3: Missing file ===")
b3 = tmp_base / "bundle_missing_file"
shutil.copytree(current_bundle, b3)
(b3 / "model.joblib").unlink()

load_release.cache_clear()
b3_caught = False
try:
    load_release("baseline", str(b3))
except ValueError as e:
    b3_caught = True
    print("Bundle 3 caught by load_release:", e)
assert b3_caught, "load_release should have rejected missing model.joblib"

settings.model_dir = str(b3)
with TestClient(app) as client:
    r_health = client.get("/health")
    assert r_health.status_code == 503, f"Expected 503, got {r_health.status_code}"
    r_pred = client.post("/predict", json={"comment_id": "c1", "content_version": 1, "text": "Hello"}, headers={"Authorization": f"Bearer {settings.ml_service_token}"})
    assert r_pred.status_code == 503, f"Expected 503, got {r_pred.status_code}"
    print("Bundle 3 ML service /health status:", r_health.status_code, "/predict status:", r_pred.status_code)

print("\nREC-04 ALL 3 CORRUPTED BUNDLES PASS!")
