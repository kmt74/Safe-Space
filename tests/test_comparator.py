"""Unit tests for ML-04 comparative model evaluator and slice analysis."""

from __future__ import annotations

import hashlib
import json
import sys

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import precision_recall_fscore_support

from backend.schemas import LABELS
from scripts.compare_models import (
    analyze_discordance,
    compute_slice_metrics,
    define_slices,
    generate_markdown_report,
    load_paired_evaluations,
)


@pytest.fixture
def sample_predictions():
    """Create synthetic prediction dataframe for testing."""
    np.random.seed(42)
    n = 20
    texts = [
        'He said "hello there" to everyone',  # quotes
        "I do not agree with this policy at all",  # negation
        "She is a proud Muslim woman in science",  # neutral_identity (non-toxic)
        "This f***ing movie is crazyyyy!",  # obfuscation
        "Oh sure, like that will ever work /s",  # sarcasm
        "Short text",  # short (<=100)
        "A" * 750,  # long (>=700)
    ] + [f"Regular comment {i}" for i in range(n - 7)]

    data = {"comment_text": texts}
    for label_key in LABELS:
        data[f"true_{label_key}"] = np.random.choice([0, 1], size=n, p=[0.8, 0.2])
        data[f"pred_{label_key}"] = np.random.choice([0, 1], size=n, p=[0.75, 0.25])
        data[f"prob_{label_key}"] = np.random.uniform(0, 1, size=n)

    # Ensure neutral_identity row has all true labels == 0
    for label_key in LABELS:
        data[f"true_{label_key}"][2] = 0

    df = pd.DataFrame(data)
    df["flagged"] = df[[f"pred_{label_key}" for label_key in LABELS]].any(axis=1).astype(int)
    df["any_truly_toxic"] = (
        df[[f"true_{label_key}" for label_key in LABELS]].any(axis=1).astype(int)
    )
    return df


def test_define_slices_coverage(sample_predictions):
    slices = define_slices(sample_predictions)
    assert "quotes" in slices
    assert "negation" in slices
    assert "neutral_identity" in slices
    assert "obfuscation" in slices
    assert "sarcasm" in slices
    assert "short (<=100 chars)" in slices
    assert "long (>=700 chars)" in slices

    # Row 0 has quotes
    assert slices["quotes"].iloc[0]
    # Row 1 has negation
    assert slices["negation"].iloc[1]
    # Row 2 is neutral identity
    assert slices["neutral_identity"].iloc[2]
    # Row 3 has obfuscation
    assert slices["obfuscation"].iloc[3]
    # Row 4 has sarcasm
    assert slices["sarcasm"].iloc[4]
    # Row 5 is short
    assert slices["short (<=100 chars)"].iloc[5]
    # Row 6 is long
    assert slices["long (>=700 chars)"].iloc[6]


def test_compute_slice_metrics(sample_predictions):
    mask = pd.Series([True] * len(sample_predictions))
    metrics = compute_slice_metrics(sample_predictions, mask)

    assert metrics["count"] == len(sample_predictions)
    assert 0.0 <= metrics["any_toxic_recall"] <= 1.0
    assert 0.0 <= metrics["human_review_rate"] <= 1.0
    assert 0.0 <= metrics["non_toxic_fpr"] <= 1.0
    assert 0.0 <= metrics["micro_f1"] <= 1.0
    assert 0.0 <= metrics["macro_f1"] <= 1.0


def test_compute_slice_metrics_empty(sample_predictions):
    mask = pd.Series([False] * len(sample_predictions))
    metrics = compute_slice_metrics(sample_predictions, mask)
    assert metrics["count"] == 0
    assert metrics["non_toxic_count"] == 0
    assert metrics["any_toxic_recall"] == 0.0


def test_analyze_discordance(sample_predictions):
    df_base = sample_predictions.copy()
    df_distil = sample_predictions.copy()

    # Modify one sample so baseline is FP, distilbert is safe
    df_base.loc[0, "any_truly_toxic"] = 0
    df_base.loc[0, "flagged"] = 1
    df_distil.loc[0, "any_truly_toxic"] = 0
    df_distil.loc[0, "flagged"] = 0

    res = analyze_discordance(df_base, df_distil)
    assert res["fp_fixed_count"] >= 1
    assert isinstance(res["fp_fixed_samples"], list)


def test_generate_markdown_report():
    bm = {
        "timestamp": "2026-11-13T22:00:00",
        "provenance": {
            "model_version": "b1",
            "threshold_version": "t1",
            "release_id": "r1",
            "test_sha256": "h1",
        },
        "metrics": {
            "any_toxic_recall": 0.84,
            "human_review_rate": 0.12,
            "non_toxic_fpr": 0.03,
            "micro_f1": 0.74,
            "macro_f1": 0.64,
            "per_label": {
                label_key: {
                    "precision": 0.7,
                    "recall": 0.8,
                    "f1": 0.75,
                    "false_negatives": 10,
                    "support": 100,
                }
                for label_key in LABELS
            },
        },
    }
    dm = {
        "timestamp": "2026-11-13T22:00:00",
        "provenance": {
            "model_version": "d1",
            "threshold_version": "t2",
            "release_id": "r2",
            "test_sha256": "h1",
        },
        "metrics": {
            "any_toxic_recall": 0.85,
            "human_review_rate": 0.10,
            "non_toxic_fpr": 0.015,
            "micro_f1": 0.80,
            "macro_f1": 0.70,
            "per_label": {
                label_key: {
                    "precision": 0.8,
                    "recall": 0.85,
                    "f1": 0.82,
                    "false_negatives": 5,
                    "support": 100,
                }
                for label_key in LABELS
            },
        },
    }
    slice_res = {
        "quotes": {
            "baseline": {
                "count": 10,
                "toxic_count": 2,
                "non_toxic_count": 8,
                "any_toxic_recall": 0.8,
                "non_toxic_fpr": 0.05,
                "micro_f1": 0.75,
            },
            "distilbert": {
                "count": 10,
                "toxic_count": 2,
                "non_toxic_count": 8,
                "any_toxic_recall": 0.9,
                "non_toxic_fpr": 0.02,
                "micro_f1": 0.85,
            },
        },
        "neutral_identity": {
            "baseline": {
                "count": 5,
                "toxic_count": 0,
                "non_toxic_count": 5,
                "any_toxic_recall": 0.0,
                "non_toxic_fpr": 0.10,
                "micro_f1": 0.0,
            },
            "distilbert": {
                "count": 5,
                "toxic_count": 0,
                "non_toxic_count": 5,
                "any_toxic_recall": 0.0,
                "non_toxic_fpr": 0.02,
                "micro_f1": 0.0,
            },
        },
    }
    discord = {
        "fp_fixed_count": 5,
        "fp_fixed_samples": [],
        "fn_recovered_count": 3,
        "fn_recovered_samples": [],
        "regression_count": 1,
        "regression_samples": [],
        "both_missed_count": 2,
        "both_missed_samples": [],
    }

    report = generate_markdown_report(
        bm, dm, slice_res, discord, bm["provenance"], dm["provenance"]
    )
    assert "# SafeSpace ML Model Comparison & Evaluation Report — ML-04" in report
    assert "Executive Summary & Acceptance Verification" in report
    assert "Slice Analysis" in report
    assert "Release Verification and Hand-off" in report
    assert "85.00%" in report
    assert "84.28%" not in report
    assert "Seal Verified" not in report
    assert "MODEL_BUNDLE_PATH" not in report


@pytest.fixture
def paired_outputs(tmp_path, sample_predictions):
    test_csv = tmp_path / "test.csv"
    test = sample_predictions[["comment_text", *[f"true_{label}" for label in LABELS]]].rename(
        columns={f"true_{label}": label for label in LABELS}
    )
    test.to_csv(test_csv, index=False)
    metrics = compute_slice_metrics(
        sample_predictions, pd.Series(True, index=sample_predictions.index)
    )
    truth = sample_predictions[[f"true_{label}" for label in LABELS]].to_numpy()
    predictions = sample_predictions[[f"pred_{label}" for label in LABELS]].to_numpy()
    precision, recall, f1, _ = precision_recall_fscore_support(
        truth, predictions, average=None, zero_division=0
    )
    metrics["per_label"] = {
        label: {
            "precision": float(precision[i]),
            "recall": float(recall[i]),
            "f1": float(f1[i]),
            "false_negatives": int(((truth[:, i] == 1) & (predictions[:, i] == 0)).sum()),
            "support": int(truth[:, i].sum()),
        }
        for i, label in enumerate(LABELS)
    }
    directories = [tmp_path / "baseline", tmp_path / "candidate"]
    for directory in directories:
        directory.mkdir()
        sample_predictions.to_csv(directory / "predictions.csv", index=False)
        (directory / "ml_metrics.json").write_text(
            json.dumps(
                {
                    "provenance": {
                        "test_sha256": hashlib.sha256(test_csv.read_bytes()).hexdigest()
                    },
                    "metrics": metrics,
                }
            )
        )
    return (*directories, test_csv)


@pytest.mark.parametrize(
    "mismatch", ["missing", "hash", "rows", "text", "labels", "flags", "metrics"]
)
def test_comparison_rejects_incomplete_or_unpaired_evidence(paired_outputs, mismatch):
    baseline, candidate, test_csv = paired_outputs
    metrics_path, predictions_path = candidate / "ml_metrics.json", candidate / "predictions.csv"
    metrics = json.loads(metrics_path.read_text())
    predictions = pd.read_csv(predictions_path)
    if mismatch == "missing":
        predictions_path.unlink()
        # A manifest alone must never be treated as another model's predictions.
        (candidate / "manifest.json").write_text(json.dumps(metrics))
    elif mismatch == "hash":
        metrics["provenance"]["test_sha256"] = "different-split"
    elif mismatch == "rows":
        predictions = predictions.iloc[::-1]
    elif mismatch == "text":
        predictions.loc[0, "comment_text"] = "Different sample"
    elif mismatch == "labels":
        predictions.loc[0, "true_toxic"] = 1 - predictions.loc[0, "true_toxic"]
    elif mismatch == "flags":
        predictions.loc[0, "flagged"] = 1 - predictions.loc[0, "flagged"]
    else:
        metrics["metrics"]["human_review_rate"] = -1
    metrics_path.write_text(json.dumps(metrics))
    if mismatch != "missing":
        predictions.to_csv(predictions_path, index=False)
    with pytest.raises((ValueError, FileNotFoundError)):
        load_paired_evaluations(baseline, candidate, test_csv)


def test_comparison_cli_generates_observed_report_and_preserves_existing_output(
    paired_outputs, tmp_path, monkeypatch
):
    from scripts import compare_models

    baseline, candidate, test_csv = paired_outputs
    report, summary = tmp_path / "report.md", tmp_path / "summary.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compare_models.py",
            "--baseline-dir",
            str(baseline),
            "--candidate-dir",
            str(candidate),
            "--test-csv",
            str(test_csv),
            "--output-report",
            str(report),
            "--output-json",
            str(summary),
        ],
    )
    compare_models.main()
    result = json.loads(summary.read_text())
    assert result["baseline"] == result["distilbert"]
    assert "not a fresh seal verification" in report.read_text(encoding="utf-8")
    original = report.read_bytes()
    with pytest.raises(SystemExit):
        compare_models.main()
    assert report.read_bytes() == original
