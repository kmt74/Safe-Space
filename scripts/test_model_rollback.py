"""Verify model rollback workflow (REC-06/07)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.releases import fingerprint, load_release

ROOT = Path(__file__).resolve().parents[1]
current = ROOT / "artifacts" / "current"
bundle_a_copy = ROOT / "logs" / "evaluation" / "be-final" / "bundle_a"
bundle_b = ROOT / "logs" / "evaluation" / "be-final" / "bundle_b"

if bundle_a_copy.exists(): shutil.rmtree(bundle_a_copy)
if bundle_b.exists(): shutil.rmtree(bundle_b)

# 1. Save bundle A
shutil.copytree(current, bundle_a_copy)
manifest_a = json.loads((bundle_a_copy / "manifest.json").read_text(encoding="utf-8"))
fp_a = fingerprint(manifest_a)
print("Bundle A release_id:", fp_a)

# 2. Create bundle B using prepare
res_prep = subprocess.run([sys.executable, "scripts/model_release.py", "prepare", str(current), "--output", str(bundle_b)], capture_output=True, text=True, check=True)
manifest_b = json.loads((bundle_b / "manifest.json").read_text(encoding="utf-8"))
manifest_b["model_version"] = "baseline-v2-test"
manifest_b["threshold_version"] = "baseline-v2-thresholds"
(bundle_b / "manifest.json").write_text(json.dumps(manifest_b, indent=2), encoding="utf-8")
res_seal = subprocess.run([sys.executable, "scripts/model_release.py", "seal", str(bundle_b)], capture_output=True, text=True, check=True)
manifest_b = json.loads((bundle_b / "manifest.json").read_text(encoding="utf-8"))
fp_b = fingerprint(manifest_b)
print("Bundle B release_id:", fp_b)
assert fp_a != fp_b, "Bundle B must have a different release_id"

# 3. Simulate promotion to B
temp_swapped = ROOT / "artifacts" / "current_swapped"
if temp_swapped.exists(): shutil.rmtree(temp_swapped)
shutil.copytree(bundle_b, temp_swapped)
load_release.cache_clear()
m_swapped = load_release("baseline", str(temp_swapped))
assert fingerprint(m_swapped) == fp_b, "Promoted bundle must match B"

# 4. Rollback to A
print("Rolling back to Bundle A...")
shutil.rmtree(temp_swapped)
shutil.copytree(bundle_a_copy, temp_swapped)
load_release.cache_clear()
m_rollback = load_release("baseline", str(temp_swapped))
fp_rollback = fingerprint(m_rollback)
assert fp_rollback == fp_a, f"Rollback failed: {fp_rollback} != {fp_a}"
assert m_rollback["thresholds"] == manifest_a["thresholds"], "Thresholds must belong to A"
assert m_rollback["artifact_sha256"] == manifest_a["artifact_sha256"], "Artifacts must belong to A"
shutil.rmtree(temp_swapped)

print("REC-07 Model rollback verified: Bundle B -> Bundle A with exact hash and threshold preservation!")
