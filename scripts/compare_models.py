"""Comparative evaluation and slice analysis for SafeSpace models — ML-04.

Compares Baseline (Logistic Regression / TF-IDF) and a candidate model under the
identical evaluation protocol:
  - Overall metric comparison (Recall, Review Rate, Non-toxic FPR, Micro/Macro F1)
  - Slice analysis:
      * quotes: text containing quotation marks
      * negation: text containing negation words
      * neutral_identity: benign mentions of identity groups (all true labels == 0)
      * obfuscation: disguised profanity, asterisks, leetspeak, repeated chars
      * sarcasm: comments with sarcasm markers
      * short_vs_long: length <= 100 chars vs length >= 700 chars
  - High-risk labels analysis: threat, severe_toxic, identity_hate
  - Error analysis: FP/FN breakdown, discordance, and qualitative cases
  - Release recommendation & verification hashes for Person 1 (BE-04)

Usage:
    python scripts/compare_models.py \\
        --baseline-dir   logs/evaluation/baseline-test \\
        --distilbert-dir logs/evaluation/distilbert-test \\
        --test-csv       data/clean/test.csv \\
        --output-report  logs/evaluation/model-comparison/report.md \\
        --output-json    logs/evaluation/model-comparison/summary.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

# Ensure backend schemas can be imported
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.schemas import LABELS

TARGET_ANY_TOXIC_RECALL = 0.85
TARGET_HUMAN_REVIEW_RATE = 0.30

# Regex patterns for slice extraction (using non-capturing groups to avoid pandas regex warnings)
RE_QUOTES = re.compile(r"[\"“\']|&quot;|``|\'\'", re.IGNORECASE)
RE_NEGATION = re.compile(
    r"\b(?:not|never|no|neither|nor|n't|none|nothing|nowhere)\b", re.IGNORECASE
)
IDENTITY_TERMS = (
    r"\b(?:gay|lesbian|homosexual|transgender|trans|queer|muslim|islam|islamic|"
    r"jew|jewish|judaism|christian|catholic|black|african american|white|asian|"
    r"hispanic|latino|woman|women|female|man|men|male)\b"
)
RE_IDENTITY = re.compile(IDENTITY_TERMS, re.IGNORECASE)
RE_OBFUSCATION = re.compile(
    r"(?:\w*[\*@\$\!]\w+|\b[a-zA-Z]*([a-zA-Z])\1{3,}[a-zA-Z]*\b|"
    r"\b(?:f+u+c+k+|s+h+i+t+|b+i+t+c+h+|d+a+m+n+|a+s+s+|c+u+n+t+)\b)",
    re.IGNORECASE,
)
RE_SARCASM = re.compile(
    r"(?:/s\b|\boh sure\b|\byeah right\b|\btotally\b|\bas if\b|\bwow so\b|\bgeniuses\b|\bgreat job\b)",
    re.IGNORECASE,
)


def compute_slice_metrics(df_pred: pd.DataFrame, mask: pd.Series) -> dict[str, Any]:
    """Compute ML metrics on a slice subset."""
    sub = df_pred[mask]
    n_total = len(sub)
    if n_total == 0:
        return {
            "count": 0,
            "toxic_count": 0,
            "non_toxic_count": 0,
            "any_toxic_recall": 0.0,
            "human_review_rate": 0.0,
            "non_toxic_fpr": 0.0,
            "micro_f1": 0.0,
            "macro_f1": 0.0,
        }

    y_true = sub[[f"true_{label_key}" for label_key in LABELS]].to_numpy()
    y_pred = sub[[f"pred_{label_key}" for label_key in LABELS]].to_numpy()

    truth = y_true.any(axis=1)
    flagged = y_pred.any(axis=1)

    toxic_count = int(truth.sum())
    non_toxic_count = int((~truth).sum())

    any_toxic_recall = float((truth & flagged).sum() / max(1, toxic_count))
    human_review_rate = float(flagged.mean())
    non_toxic_fpr = float((~truth & flagged).sum() / max(1, non_toxic_count))
    micro_f1 = float(f1_score(y_true, y_pred, average="micro", zero_division=0))
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))

    return {
        "count": n_total,
        "toxic_count": toxic_count,
        "non_toxic_count": non_toxic_count,
        "any_toxic_recall": any_toxic_recall,
        "human_review_rate": human_review_rate,
        "non_toxic_fpr": non_toxic_fpr,
        "micro_f1": micro_f1,
        "macro_f1": macro_f1,
    }


def define_slices(df: pd.DataFrame) -> dict[str, pd.Series]:
    """Return dictionary of boolean masks for each required slice."""
    texts = df["comment_text"].fillna("").astype(str)
    y_true = df[[f"true_{label_key}" for label_key in LABELS]].to_numpy()
    non_toxic = ~y_true.any(axis=1)

    return {
        "all_data": pd.Series([True] * len(df), index=df.index),
        "quotes": texts.str.contains(RE_QUOTES),
        "negation": texts.str.contains(RE_NEGATION),
        "neutral_identity": texts.str.contains(RE_IDENTITY) & pd.Series(non_toxic, index=df.index),
        "obfuscation": texts.map(lambda text: bool(RE_OBFUSCATION.search(text))),
        "sarcasm": texts.str.contains(RE_SARCASM),
        "short (<=100 chars)": texts.str.len() <= 100,
        "long (>=700 chars)": texts.str.len() >= 700,
    }


def analyze_discordance(
    df_base: pd.DataFrame, df_distil: pd.DataFrame
) -> dict[str, list[dict[str, Any]]]:
    """Identify key discordance examples between Baseline and DistilBERT."""
    truth = df_base["any_truly_toxic"].to_numpy()
    flag_base = df_base["flagged"].to_numpy()
    flag_distil = df_distil["flagged"].to_numpy()

    # 1. DistilBERT fixes False Positive (Innocent comment flagged by baseline, cleared by DistilBERT)
    fp_fixed_mask = (~truth) & (flag_base == 1) & (flag_distil == 0)

    # 2. DistilBERT catches False Negative (Toxic comment missed by baseline, caught by DistilBERT)
    fn_recovered_mask = truth & (flag_base == 0) & (flag_distil == 1)

    # 3. DistilBERT regression (Caught by baseline, missed by DistilBERT)
    regression_mask = truth & (flag_base == 1) & (flag_distil == 0)

    # 4. Hard cases (Missed by both)
    both_missed_mask = truth & (flag_base == 0) & (flag_distil == 0)

    def extract_cases(mask, limit=5):
        indices = np.where(mask)[0][:limit]
        cases = []
        for idx in indices:
            row_b = df_base.iloc[idx]
            row_d = df_distil.iloc[idx]
            true_labels = [label_key for label_key in LABELS if row_b[f"true_{label_key}"] == 1]
            base_preds = [label_key for label_key in LABELS if row_b[f"pred_{label_key}"] == 1]
            distil_preds = [label_key for label_key in LABELS if row_d[f"pred_{label_key}"] == 1]
            cases.append(
                {
                    "index": int(idx),
                    "text": str(row_b["comment_text"])[:200],
                    "true_labels": true_labels,
                    "baseline_preds": base_preds,
                    "distilbert_preds": distil_preds,
                }
            )
        return cases

    return {
        "fp_fixed_count": int(fp_fixed_mask.sum()),
        "fp_fixed_samples": extract_cases(fp_fixed_mask),
        "fn_recovered_count": int(fn_recovered_mask.sum()),
        "fn_recovered_samples": extract_cases(fn_recovered_mask),
        "regression_count": int(regression_mask.sum()),
        "regression_samples": extract_cases(regression_mask),
        "both_missed_count": int(both_missed_mask.sum()),
        "both_missed_samples": extract_cases(both_missed_mask),
    }


def generate_markdown_report(
    base_metrics: dict[str, Any],
    distil_metrics: dict[str, Any],
    slice_results: dict[str, Any],
    discordance: dict[str, Any],
    base_provenance: dict[str, Any],
    distil_provenance: dict[str, Any],
) -> str:
    """Render observed metrics; never substitute fixed results or infer model readiness."""
    baseline, candidate = base_metrics["metrics"], distil_metrics["metrics"]
    rows = [
        "# SafeSpace ML Model Comparison & Evaluation Report — ML-04",
        "",
        f"Reported run timestamp: {distil_metrics.get('timestamp', 'NOT_RECORDED')}",
        "",
        "## 1. Executive Summary & Acceptance Verification",
        "",
        "| Metric | Baseline | Candidate | Candidate target |",
        "| --- | ---: | ---: | --- |",
    ]
    for key, title, target in [
        ("any_toxic_recall", "Any-toxic recall", TARGET_ANY_TOXIC_RECALL),
        ("human_review_rate", "Human review rate", TARGET_HUMAN_REVIEW_RATE),
        ("non_toxic_fpr", "Non-toxic FPR", None),
        ("micro_f1", "Micro-F1", None),
        ("macro_f1", "Macro-F1", None),
    ]:
        verdict = "No acceptance target"
        if target is not None:
            passed = (
                candidate[key] >= target if key == "any_toxic_recall" else candidate[key] <= target
            )
            direction = ">=" if key == "any_toxic_recall" else "<="
            verdict = f"{'PASS' if passed else 'FAIL'} ({direction} {target:.0%})"
        rows.append(f"| {title} | {baseline[key]:.2%} | {candidate[key]:.2%} | {verdict} |")
    rows += [
        "",
        "Thresholds must be frozen on validation; no tuning on test; FAIL must remain in the report.",
        "Validation performance, training provenance and release readiness are not inferred from these test outputs.",
        "",
        "## 2. Per-Label Detailed Performance",
        "",
        "| Label | Model | Precision | Recall | F1 | FN | Support |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label in LABELS:
        for name, metrics in [("Baseline", baseline), ("Candidate", candidate)]:
            value = metrics["per_label"][label]
            rows.append(
                f"| {label} | {name} | {value['precision']:.2%} | {value['recall']:.2%} | "
                f"{value['f1']:.4f} | {value['false_negatives']} | {value['support']} |"
            )
    rows += [
        "",
        "## 3. Slice Analysis",
        "",
        "| Slice | Count | Toxic | Non-toxic | Baseline recall | Candidate recall | Baseline FPR | Candidate FPR |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, result in slice_results.items():
        base, other = result["baseline"], result["distilbert"]
        rows.append(
            f"| {name} | {base['count']} | {base['toxic_count']} | {base['non_toxic_count']} | "
            f"{base['any_toxic_recall']:.2%} | {other['any_toxic_recall']:.2%} | "
            f"{base['non_toxic_fpr']:.2%} | {other['non_toxic_fpr']:.2%} |"
        )
    rows += [
        "",
        "Slice heuristics identify subsets; they do not establish statistical significance or explain model internals.",
        "",
        "## 4. Error and Discordance Analysis",
        "",
    ]
    for key in ("fp_fixed_count", "fn_recovered_count", "regression_count", "both_missed_count"):
        rows.append(f"- {key}: {discordance[key]}")
    rows += [
        "",
        "## 5. Reported Provenance",
        "",
        "| Identifier | Baseline | Candidate |",
        "| --- | --- | --- |",
    ]
    for key in (
        "model_version",
        "threshold_version",
        "release_id",
        "test_sha256",
        "test_rows",
        "bundle_dir",
    ):
        rows.append(
            f"| {key} | `{base_provenance.get(key, 'NOT_RECORDED')}` | `{distil_provenance.get(key, 'NOT_RECORDED')}` |"
        )
    rows += [
        "",
        "## 6. Release Verification and Hand-off",
        "",
        "These identifiers are reported evidence, not a fresh seal verification.",
        "Verify each actual bundle with scripts/model_release.py verify, run offline/HTTP parity, and review all acceptance gates before promotion.",
        "For rollback select an immutable verified bundle using MODEL_DIR (native) or MODEL_BUNDLE_DIR (Docker), then restart the relevant services and verify workflow.",
        "",
    ]
    return "\n".join(rows)


def load_paired_evaluations(baseline_dir: Path, candidate_dir: Path, test_csv: Path):
    """Require actual paired predictions and the same ordered, hashed test dataset."""
    from scripts.evaluate_model import load_test_csv

    test = load_test_csv(test_csv)
    test_hash = hashlib.sha256(test_csv.read_bytes()).hexdigest()
    columns = ["comment_text", *[f"true_{label}" for label in LABELS]]
    expected = test[["comment_text", *LABELS]].rename(
        columns={label: f"true_{label}" for label in LABELS}
    )
    results = []
    for directory in (baseline_dir, candidate_dir):
        metrics_path, predictions_path = (
            directory / "ml_metrics.json",
            directory / "predictions.csv",
        )
        if not metrics_path.is_file() or not predictions_path.is_file():
            raise FileNotFoundError(
                f"Complete evaluation outputs required in {directory}; rerun evaluate_model.py"
            )
        metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        if metrics.get("provenance", {}).get("test_sha256") != test_hash:
            raise ValueError(f"Evaluation test SHA256 does not match --test-csv: {directory}")
        predictions = pd.read_csv(predictions_path)
        required = [*columns, *[f"pred_{label}" for label in LABELS], "flagged", "any_truly_toxic"]
        if not set(required).issubset(predictions.columns):
            raise ValueError(f"Prediction columns are incomplete: {directory}")
        if not predictions[columns].equals(expected):
            raise ValueError(
                f"Prediction rows/text/labels do not match the ordered test split: {directory}"
            )
        binary = predictions[[f"pred_{label}" for label in LABELS]]
        if not binary.isin([0, 1]).all().all():
            raise ValueError(f"Predictions must be binary: {directory}")
        if not np.array_equal(predictions["flagged"], binary.any(axis=1)) or not np.array_equal(
            predictions["any_truly_toxic"], test[LABELS].any(axis=1)
        ):
            raise ValueError(f"Prediction flag columns are inconsistent: {directory}")
        observed = compute_slice_metrics(predictions, pd.Series(True, index=predictions.index))
        for metric in (
            "any_toxic_recall",
            "human_review_rate",
            "non_toxic_fpr",
            "micro_f1",
            "macro_f1",
        ):
            if not np.isclose(observed[metric], metrics["metrics"][metric], rtol=1e-6, atol=1e-9):
                raise ValueError(f"Reported {metric} disagrees with predictions: {directory}")
        results.append((metrics, predictions))
    return results


def main():
    parser = argparse.ArgumentParser(description="Compare paired model evaluations — ML-04")
    parser.add_argument("--baseline-dir", type=Path, default=Path("logs/evaluation/baseline-test"))
    parser.add_argument(
        "--candidate-dir",
        "--distilbert-dir",
        dest="distilbert_dir",
        type=Path,
        default=Path("logs/evaluation/distilbert-test"),
    )
    parser.add_argument("--test-csv", type=Path, default=Path("data/clean/test.csv"))
    parser.add_argument(
        "--output-report", type=Path, default=Path("logs/evaluation/model-comparison/report.md")
    )
    parser.add_argument(
        "--output-json", type=Path, default=Path("logs/evaluation/model-comparison/summary.json")
    )
    args = parser.parse_args()

    if args.output_report.exists() or args.output_json.exists():
        parser.error("Use new output paths; historical evaluation evidence is never overwritten")
    (base_metrics, df_base), (distil_metrics, df_distil) = load_paired_evaluations(
        args.baseline_dir, args.distilbert_dir, args.test_csv
    )

    # Compute Slices
    slices = define_slices(df_base)
    slice_results = {}
    for name, mask in slices.items():
        base_slice_m = compute_slice_metrics(df_base, mask)
        distil_slice_m = compute_slice_metrics(df_distil, mask)
        slice_results[name] = {
            "baseline": base_slice_m,
            "distilbert": distil_slice_m,
        }

    # Error & Discordance Analysis
    discordance = analyze_discordance(df_base, df_distil)

    # Generate Markdown Report
    report_md = generate_markdown_report(
        base_metrics=base_metrics,
        distil_metrics=distil_metrics,
        slice_results=slice_results,
        discordance=discordance,
        base_provenance=base_metrics["provenance"],
        distil_provenance=distil_metrics["provenance"],
    )

    args.output_report.parent.mkdir(parents=True, exist_ok=True)
    args.output_report.write_text(report_md, encoding="utf-8")

    # Generate Summary JSON
    summary_json = {
        "baseline_provenance": base_metrics["provenance"],
        "candidate_provenance": distil_metrics["provenance"],
        "baseline": base_metrics["metrics"],
        "distilbert": distil_metrics["metrics"],
        "slices": slice_results,
        "discordance": {
            "fp_fixed_count": discordance["fp_fixed_count"],
            "fn_recovered_count": discordance["fn_recovered_count"],
            "regression_count": discordance["regression_count"],
            "both_missed_count": discordance["both_missed_count"],
        },
    }
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    with args.output_json.open("w", encoding="utf-8") as f:
        json.dump(summary_json, f, indent=2)

    print(f"Comparison report generated: {args.output_report}")
    print(f"Comparison summary JSON generated: {args.output_json}")


if __name__ == "__main__":
    main()
