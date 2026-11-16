import json
import subprocess
import sys

import joblib
import pandas as pd

from backend.schemas import LABELS


def test_baseline_bundle_is_trainable_and_loadable(tmp_path):
    words = ["rude", "horrible", "obscene", "threatening", "insulting", "hateful"]
    for split in ["train", "validation", "test"]:
        rows = []
        for i in range(24):
            row = {
                "comment_text": f"{split} example {i} "
                + (
                    "kind respectful discussion"
                    if i % 7 == 6
                    else words[i % 6] + " language directed at another person"
                )
            }
            row.update({label: int(i % 7 != 6 and j == i % 6) for j, label in enumerate(LABELS)})
            rows.append(row)
        pd.DataFrame(rows).to_csv(tmp_path / (split + ".csv"), index=False)
    output = tmp_path / "bundle"
    args = [sys.executable, "training/train.py", "--mode", "baseline", "--output", str(output)]
    for split in ["train", "validation", "test"]:
        args += ["--" + split, str(tmp_path / (split + ".csv"))]
    result = subprocess.run(args, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stderr
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["labels"] == LABELS
    model = joblib.load(output / "model.joblib")
    scores = model.predict_proba(["A respectful discussion"])
    assert scores.shape == (1, 6)
    assert set(manifest["thresholds"]) == set(LABELS)
    assert all("false_negatives" in manifest["test"]["per_label"][label] for label in LABELS)
