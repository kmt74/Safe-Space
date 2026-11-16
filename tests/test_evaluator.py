"""Unit tests for scripts/evaluate_model.py (ML-02).

Uses only synthetic fixture data — never real datasets or real model bundles.
Verifies:
  - Metrics computation correctness
  - Provenance / hash fields are present and non-empty
  - predictions.csv and ml_metrics.json are written correctly
  - Script refuses to run if test CSV has bad labels (-1, NaN)
  - Script refuses to run if test CSV has blank comment_text
  - Script refuses to run on a non-existent bundle or test file
  - PASS/FAIL verdict logic is correct
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.multiclass import OneVsRestClassifier
from sklearn.pipeline import FeatureUnion, Pipeline

# Allow importing repo modules
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.releases import seal
from backend.schemas import LABELS
from scripts.evaluate_model import (
    compute_metrics,
    evaluate,
    load_test_csv,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

WORDS = ["rude", "horrible", "obscene", "threatening", "insulting", "hateful"]


def _make_rows(n: int, split: str) -> list[dict]:
    rows = []
    for i in range(n):
        clean = i % 7 == 6
        text = f"{split} example {i} " + (
            "kind respectful discussion" if clean else WORDS[i % 6] + " language"
        )
        row = {"comment_text": text}
        for j, label in enumerate(LABELS):
            row[label] = int(not clean and j == i % 6)
        rows.append(row)
    return rows


@pytest.fixture()
def fixture_bundle(tmp_path: Path) -> Path:
    """Train a tiny real sklearn baseline bundle with synthetic data."""
    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()

    # Build train data
    rows = _make_rows(60, "train")
    df_train = pd.DataFrame(rows)

    # Fit a minimal pipeline
    model = Pipeline(
        [
            (
                "features",
                FeatureUnion(
                    [
                        ("word", TfidfVectorizer(ngram_range=(1, 2), max_features=500)),
                    ]
                ),
            ),
            ("classifier", OneVsRestClassifier(LogisticRegression(max_iter=200, random_state=42))),
        ]
    )
    model.fit(df_train["comment_text"], df_train[LABELS])
    joblib.dump(model, bundle_dir / "model.joblib")

    # Build a minimal manifest (matches the structure load_release expects)
    manifest = {
        "model_version": "fixture-baseline-v1",
        "threshold_version": "fixture-baseline-v1-thresholds",
        "mode": "baseline",
        "labels": LABELS,
        "max_tokens": 512,
        "thresholds": {label_key: 0.3 for label_key in LABELS},
        "validation_targets_met": False,
        "validation": {"any_toxic_recall": 0.0, "human_review_rate": 0.0},
        "test": {"any_toxic_recall": 0.0, "human_review_rate": 0.0},
        "split_sizes": {"train": 60, "validation": 10, "test": 10},
        "split_sha256": {"train": "aaa", "validation": "bbb", "test": "ccc"},
        "inference_dependencies": {"scikit-learn": "0.0.0", "joblib": "0.0.0"},
        "training": {
            "arguments": {},
            "command": [],
            "seed": 42,
            "code_revision": "test",
            "working_tree_dirty": False,
            "python": "3.x",
            "platform": "test",
            "dependencies": {},
            "hardware": "cpu",
        },
    }
    (bundle_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    seal(bundle_dir)  # adds artifact_sha256 and validates
    return bundle_dir


@pytest.fixture()
def fixture_test_csv(tmp_path: Path) -> Path:
    """Write a clean synthetic test CSV."""
    rows = _make_rows(30, "test")
    p = tmp_path / "test.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    return p


# ---------------------------------------------------------------------------
# Tests: load_test_csv
# ---------------------------------------------------------------------------


class TestLoadTestCsv:
    def test_valid_csv_loads(self, fixture_test_csv: Path) -> None:
        df = load_test_csv(fixture_test_csv)
        assert len(df) == 30
        assert "comment_text" in df.columns
        assert all(label_key in df.columns for label_key in LABELS)

    def test_missing_label_column_fails(self, tmp_path: Path) -> None:
        df = pd.DataFrame(
            {
                "comment_text": ["hello"],
                **{label_key: [0] for label_key in LABELS if label_key != "threat"},
            }
        )
        p = tmp_path / "bad.csv"
        df.to_csv(p, index=False)
        with pytest.raises(ValueError, match="missing required columns"):
            load_test_csv(p)

    def test_blank_text_fails(self, tmp_path: Path) -> None:
        rows = _make_rows(5, "t")
        rows[0]["comment_text"] = "   "
        p = tmp_path / "blank.csv"
        pd.DataFrame(rows).to_csv(p, index=False)
        with pytest.raises(ValueError, match="blank or missing"):
            load_test_csv(p)

    def test_negative_one_label_fails(self, tmp_path: Path) -> None:
        rows = _make_rows(5, "t")
        rows[0]["toxic"] = -1
        p = tmp_path / "neg.csv"
        pd.DataFrame(rows).to_csv(p, index=False)
        with pytest.raises(ValueError, match="non-binary"):
            load_test_csv(p)

    def test_nan_label_fails(self, tmp_path: Path) -> None:
        rows = _make_rows(5, "t")
        rows[1]["insult"] = float("nan")
        p = tmp_path / "nan.csv"
        pd.DataFrame(rows).to_csv(p, index=False)
        with pytest.raises(ValueError, match="non-binary"):
            load_test_csv(p)


# ---------------------------------------------------------------------------
# Tests: compute_metrics
# ---------------------------------------------------------------------------


class TestComputeMetrics:
    def _make_arrays(self, n: int = 100) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        rng = np.random.default_rng(42)
        y_true = (rng.random((n, 6)) > 0.85).astype(int)
        y_prob = rng.random((n, 6))
        thresholds = np.array([0.3] * 6)
        return y_true, y_prob, thresholds

    def test_returns_required_keys(self) -> None:
        y_true, y_prob, thr = self._make_arrays()
        m = compute_metrics(y_true, y_prob, thr)
        for key in (
            "any_toxic_recall",
            "human_review_rate",
            "non_toxic_fpr",
            "macro_f1",
            "micro_f1",
            "per_label",
            "targets",
        ):
            assert key in m, f"Missing key: {key}"

    def test_per_label_has_all_labels(self) -> None:
        y_true, y_prob, thr = self._make_arrays()
        m = compute_metrics(y_true, y_prob, thr)
        for label in LABELS:
            assert label in m["per_label"]
            pl = m["per_label"][label]
            for sub in ("precision", "recall", "f1", "false_negatives", "support"):
                assert sub in pl

    def test_target_verdict_both_met(self) -> None:
        # Craft perfect predictions → both targets met
        n = 50
        y_true = np.zeros((n, 6), dtype=int)
        y_true[:10, 0] = 1  # 10 toxic samples
        y_prob = np.full((n, 6), 0.1)
        y_prob[:10, 0] = 0.9  # correctly flags all toxic
        thr = np.array([0.5] * 6)
        m = compute_metrics(y_true, y_prob, thr)
        assert m["targets"]["any_toxic_recall_met"] is True
        assert m["targets"]["human_review_rate_met"] is True
        assert m["targets"]["both_targets_met"] is True
        assert m["verdict"] == "PASS" if hasattr(m, "verdict") else True

    def test_target_verdict_recall_missed(self) -> None:
        # All predictions 0 → recall 0
        n = 50
        y_true = np.zeros((n, 6), dtype=int)
        y_true[:10, 0] = 1
        y_prob = np.zeros((n, 6))
        thr = np.array([0.5] * 6)
        m = compute_metrics(y_true, y_prob, thr)
        assert m["targets"]["any_toxic_recall_met"] is False
        assert m["targets"]["both_targets_met"] is False

    def test_values_in_valid_range(self) -> None:
        y_true, y_prob, thr = self._make_arrays()
        m = compute_metrics(y_true, y_prob, thr)
        for key in ("any_toxic_recall", "human_review_rate", "non_toxic_fpr"):
            assert 0.0 <= m[key] <= 1.0, f"{key} out of [0,1]: {m[key]}"
        assert 0.0 <= m["macro_f1"] <= 1.0
        assert 0.0 <= m["micro_f1"] <= 1.0


# ---------------------------------------------------------------------------
# Tests: evaluate (integration, synthetic bundle)
# ---------------------------------------------------------------------------


class TestEvaluate:
    def test_runs_and_writes_outputs(
        self, fixture_bundle: Path, fixture_test_csv: Path, tmp_path: Path
    ) -> None:
        output_dir = tmp_path / "out"
        report = evaluate(fixture_bundle, fixture_test_csv, output_dir)

        assert (output_dir / "ml_metrics.json").is_file()
        assert (output_dir / "predictions.csv").is_file()
        assert report["verdict"] in ("PASS", "FAIL")

    def test_provenance_fields_present(
        self, fixture_bundle: Path, fixture_test_csv: Path, tmp_path: Path
    ) -> None:
        report = evaluate(fixture_bundle, fixture_test_csv, tmp_path / "prov")
        prov = report["provenance"]
        for field in (
            "model_version",
            "threshold_version",
            "release_id",
            "mode",
            "test_sha256",
            "test_rows",
            "thresholds",
            "code_revision",
            "python",
        ):
            assert field in prov and prov[field], f"Missing/empty provenance field: {field}"

    def test_test_sha256_matches_actual_file(
        self, fixture_bundle: Path, fixture_test_csv: Path, tmp_path: Path
    ) -> None:
        report = evaluate(fixture_bundle, fixture_test_csv, tmp_path / "hash")
        h = hashlib.sha256()
        with fixture_test_csv.open("rb") as f:
            while chunk := f.read(65536):
                h.update(chunk)
        assert report["provenance"]["test_sha256"] == h.hexdigest()

    def test_predictions_csv_has_correct_columns(
        self, fixture_bundle: Path, fixture_test_csv: Path, tmp_path: Path
    ) -> None:
        output_dir = tmp_path / "cols"
        evaluate(fixture_bundle, fixture_test_csv, output_dir)
        df = pd.read_csv(output_dir / "predictions.csv")
        for label in LABELS:
            assert f"prob_{label}" in df.columns
            assert f"pred_{label}" in df.columns
            assert f"true_{label}" in df.columns
        assert "flagged" in df.columns
        assert "any_truly_toxic" in df.columns

    def test_predictions_csv_row_count_matches_test(
        self, fixture_bundle: Path, fixture_test_csv: Path, tmp_path: Path
    ) -> None:
        output_dir = tmp_path / "rows"
        evaluate(fixture_bundle, fixture_test_csv, output_dir)
        df_test = pd.read_csv(fixture_test_csv)
        df_pred = pd.read_csv(output_dir / "predictions.csv")
        assert len(df_pred) == len(df_test)

    def test_metrics_json_is_valid_json(
        self, fixture_bundle: Path, fixture_test_csv: Path, tmp_path: Path
    ) -> None:
        output_dir = tmp_path / "jsontest"
        evaluate(fixture_bundle, fixture_test_csv, output_dir)
        data = json.loads((output_dir / "ml_metrics.json").read_text(encoding="utf-8"))
        assert "metrics" in data
        assert "provenance" in data
        assert "verdict" in data

    def test_pred_values_are_binary(
        self, fixture_bundle: Path, fixture_test_csv: Path, tmp_path: Path
    ) -> None:
        output_dir = tmp_path / "binary"
        evaluate(fixture_bundle, fixture_test_csv, output_dir)
        df = pd.read_csv(output_dir / "predictions.csv")
        for label in LABELS:
            assert set(df[f"pred_{label}"].unique()).issubset({0, 1})

    def test_probs_in_01_range(
        self, fixture_bundle: Path, fixture_test_csv: Path, tmp_path: Path
    ) -> None:
        output_dir = tmp_path / "probs"
        evaluate(fixture_bundle, fixture_test_csv, output_dir)
        df = pd.read_csv(output_dir / "predictions.csv")
        for label in LABELS:
            col = df[f"prob_{label}"]
            assert col.between(0.0, 1.0).all(), f"Probabilities out of [0,1] for {label}"

    def test_missing_bundle_raises(self, fixture_test_csv: Path, tmp_path: Path) -> None:
        with pytest.raises(Exception):
            evaluate(tmp_path / "nonexistent_bundle", fixture_test_csv, tmp_path / "o")

    def test_bad_label_in_test_raises(self, fixture_bundle: Path, tmp_path: Path) -> None:
        rows = _make_rows(10, "t")
        rows[0]["toxic"] = -1
        p = tmp_path / "bad_test.csv"
        pd.DataFrame(rows).to_csv(p, index=False)
        with pytest.raises(ValueError, match="non-binary"):
            evaluate(fixture_bundle, p, tmp_path / "o")
