"""Standalone model evaluator for SafeSpace — ML-02.

Loads a sealed model bundle, runs inference on the test split, and writes
reproducible outputs:
  - predictions.csv  : per-sample probabilities + ground-truth + binary predictions
  - ml_metrics.json  : aggregated metrics with full provenance

Rules (from docs/PLAN.md ML-02 / ML rules):
  * No training, no threshold tuning inside this script.
  * Thresholds are read exclusively from the bundle manifest (frozen by training).
  * Synthetic/fixture data is only allowed for tool tests, never for final metrics.
  * All hashes (model, data, threshold, config) are recorded so results are
    reproducible by anyone with the same bundle and test file.

Usage:
    python scripts/evaluate_model.py \\
        --bundle artifacts/current \\
        --test   data/clean/test.csv \\
        --output logs/evaluation/baseline-run-01

    python scripts/evaluate_model.py \\
        --bundle artifacts/current \\
        --test   data/clean/test.csv \\
        --output logs/evaluation/baseline-run-01 \\
        --mode   baseline

Exit code 0 = success (regardless of PASS/FAIL on targets).
Targets are reported in ml_metrics.json, never enforced here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score, precision_recall_fscore_support

# Allow importing backend modules from the repo root
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.ml_modes import normalize_ml_mode
from backend.releases import fingerprint, load_release
from backend.schemas import LABELS

# Acceptance thresholds from docs/PLAN.md / REQ-01/02
TARGET_ANY_TOXIC_RECALL = 0.85
TARGET_HUMAN_REVIEW_RATE = 0.30


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------


def load_test_csv(path: Path) -> pd.DataFrame:
    """Load and validate the test CSV. Fails fast on schema / label errors."""
    df = pd.read_csv(path)
    missing = [c for c in ["comment_text"] + LABELS if c not in df.columns]
    if missing:
        raise ValueError(f"Test CSV missing required columns: {missing}")
    if df.empty:
        raise ValueError("Test CSV is empty")
    if df["comment_text"].isna().any() or df["comment_text"].astype(str).str.strip().eq("").any():
        raise ValueError("Test CSV contains blank or missing comment_text rows")
    if not df[LABELS].isin([0, 1]).all().all():
        raise ValueError(
            "Test CSV contains non-binary labels (only 0 and 1 are allowed). "
            "Remove rows with -1 or NaN before evaluation."
        )
    df["comment_text"] = df["comment_text"].astype(str)
    return df


# ---------------------------------------------------------------------------
# Inference
# ---------------------------------------------------------------------------


def predict_baseline(model: Any, texts: list[str]) -> np.ndarray:
    """Return probability matrix (N, 6) for a sklearn pipeline."""
    return model.predict_proba(texts)


def predict_transformer(
    model: Any, tokenizer: Any, texts: list[str], max_tokens: int
) -> np.ndarray:
    """Return probability matrix (N, 6) for a HuggingFace DistilBERT model.
    Uses length-sorted dynamic batching for 2-3x faster CPU inference,
    then restores the exact original order.
    """
    import torch

    model.eval()
    indexed_texts = sorted(enumerate(texts), key=lambda x: len(x[1]))
    orig_indices = [x[0] for x in indexed_texts]
    sorted_texts = [x[1] for x in indexed_texts]

    batch_size = 64
    sorted_probs = []
    for start in range(0, len(sorted_texts), batch_size):
        batch = sorted_texts[start : start + batch_size]
        enc = tokenizer(
            batch,
            return_tensors="pt",
            padding=True,
            truncation=False,
            return_token_type_ids=False,
        )
        for ids in enc["input_ids"]:
            if len(ids) > max_tokens:
                raise ValueError(
                    f"A test sample exceeds max_tokens={max_tokens}. "
                    "Filter overlength samples before evaluation; no silent truncation."
                )
        model_inputs = {k: v for k, v in enc.items() if k in ("input_ids", "attention_mask")}
        with torch.inference_mode():
            logits = model(**model_inputs).logits
        probs = torch.sigmoid(logits).cpu().numpy()
        sorted_probs.append(probs)
        if (start // batch_size + 1) % 50 == 0 or (start + batch_size) >= len(sorted_texts):
            done = min(start + batch_size, len(sorted_texts))
            print(f"  [Inference] {done}/{len(sorted_texts)} samples processed...", flush=True)

    all_sorted = np.vstack(sorted_probs)
    reconstructed = np.empty_like(all_sorted)
    for orig_idx, prob in zip(orig_indices, all_sorted):
        reconstructed[orig_idx] = prob
    return reconstructed


def predict_cascade(
    b_model: Any,
    d_model: Any,
    tokenizer: Any,
    texts: list[str],
    max_tokens: int,
    gate_threshold: float,
) -> np.ndarray:
    """Two-tier cascade: fast baseline gate, heavy transformer fallback."""
    b_probs = b_model.predict_proba(texts)
    mask_forward = (b_probs >= gate_threshold).any(axis=1)
    forward_indices = np.where(mask_forward)[0]

    final_probs = np.copy(b_probs)
    if len(forward_indices) > 0:
        forward_texts = [texts[i] for i in forward_indices]
        d_probs = predict_transformer(d_model, tokenizer, forward_texts, max_tokens)
        final_probs[forward_indices] = d_probs

    return final_probs


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


def compute_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    thresholds: np.ndarray,
) -> dict[str, Any]:
    """Compute all required metrics from docs/PLAN.md ML-02 / REQ-01/02."""
    y_pred = y_prob >= thresholds
    truth = y_true.any(axis=1)  # any label = 1  → actually toxic
    flagged = y_pred.any(axis=1)  # any prediction = 1 → model flags for review

    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average=None, zero_division=0
    )

    any_toxic_recall = float((truth & flagged).sum() / max(1, truth.sum()))
    human_review_rate = float(flagged.mean())
    non_toxic_fpr = float((~truth & flagged).sum() / max(1, (~truth).sum()))
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    micro_f1 = float(f1_score(y_true, y_pred, average="micro", zero_division=0))

    per_label = {
        label: {
            "precision": float(precision[i]),
            "recall": float(recall[i]),
            "f1": float(f1[i]),
            "false_negatives": int(((y_true[:, i] == 1) & (~y_pred[:, i])).sum()),
            "support": int(y_true[:, i].sum()),
        }
        for i, label in enumerate(LABELS)
    }

    return {
        "any_toxic_recall": any_toxic_recall,
        "human_review_rate": human_review_rate,
        "non_toxic_fpr": non_toxic_fpr,
        "macro_f1": macro_f1,
        "micro_f1": micro_f1,
        "per_label": per_label,
        # Pass/fail verdict (informational only — does not stop the script)
        "targets": {
            "any_toxic_recall_target": TARGET_ANY_TOXIC_RECALL,
            "human_review_rate_target": TARGET_HUMAN_REVIEW_RATE,
            "any_toxic_recall_met": any_toxic_recall >= TARGET_ANY_TOXIC_RECALL,
            "human_review_rate_met": human_review_rate <= TARGET_HUMAN_REVIEW_RATE,
            "both_targets_met": (
                any_toxic_recall >= TARGET_ANY_TOXIC_RECALL
                and human_review_rate <= TARGET_HUMAN_REVIEW_RATE
            ),
        },
    }


# ---------------------------------------------------------------------------
# Hashing helpers
# ---------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def git_revision() -> tuple[str, bool]:
    try:
        rev = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain"], capture_output=True, text=True
            ).stdout.strip()
        )
        return rev or "unknown", dirty
    except Exception:
        return "unknown", False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def evaluate(
    bundle_dir: Path,
    test_csv: Path,
    output_dir: Path,
    mode: str | None = None,
) -> dict[str, Any]:
    """
    Core evaluation logic. Returns the full metrics report dict.
    Does NOT train, does NOT tune thresholds.
    """
    t_start = time.time()

    # -- Load & verify bundle --------------------------------------------------
    manifest = load_release(
        mode or _detect_mode(bundle_dir),
        str(bundle_dir.resolve()),
        verify_dependencies=False,  # allow mismatched env; logged in report
    )
    detected_mode: str = normalize_ml_mode(manifest["mode"])
    thresholds_dict: dict[str, float] = manifest["thresholds"]
    thresholds = np.array([thresholds_dict[label_key] for label_key in LABELS])
    model_version: str = manifest["model_version"]
    threshold_version: str = manifest["threshold_version"]
    release_id: str = fingerprint(manifest)

    # -- Load test data --------------------------------------------------------
    df = load_test_csv(test_csv)
    texts = df["comment_text"].tolist()
    y_true = df[LABELS].to_numpy(dtype=int)
    test_hash = sha256_file(test_csv)
    n_samples = len(df)

    # -- Run inference (no training, no tuning) --------------------------------
    if detected_mode == "baseline":
        import joblib

        model = joblib.load(bundle_dir / "model.joblib")
        y_prob = predict_baseline(model, texts)

    elif detected_mode == "transformer":
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(str(bundle_dir), local_files_only=True)
        model = AutoModelForSequenceClassification.from_pretrained(
            str(bundle_dir), local_files_only=True
        )
        if manifest.get("quantization") == "dynamic_int8":
            import torch

            model = torch.quantization.quantize_dynamic(model, {torch.nn.Linear}, dtype=torch.qint8)
        max_tokens = manifest.get("max_tokens", 512)
        if manifest.get("pipeline") == "two_tier_cascade":
            import joblib

            b_model = joblib.load(bundle_dir / "model.joblib")
            gate = manifest.get("gate_threshold", 0.05)
            y_prob = predict_cascade(b_model, model, tokenizer, texts, max_tokens, gate)
        else:
            y_prob = predict_transformer(model, tokenizer, texts, max_tokens)

    else:
        raise ValueError(f"Unsupported mode '{detected_mode}' for standalone evaluation")

    # -- Compute metrics -------------------------------------------------------
    metrics = compute_metrics(y_true, y_prob, thresholds)
    elapsed = time.time() - t_start

    # -- Build predictions CSV -------------------------------------------------
    output_dir.mkdir(parents=True, exist_ok=True)
    pred_rows = []
    for i, text in enumerate(texts):
        row: dict[str, Any] = {"comment_text": text}
        for j, label in enumerate(LABELS):
            row[f"prob_{label}"] = float(y_prob[i, j])
            row[f"pred_{label}"] = int(y_prob[i, j] >= thresholds[j])
            row[f"true_{label}"] = int(y_true[i, j])
        row["flagged"] = int((y_prob[i] >= thresholds).any())
        row["any_truly_toxic"] = int(y_true[i].any())
        pred_rows.append(row)

    predictions_path = output_dir / "predictions.csv"
    pd.DataFrame(pred_rows).to_csv(predictions_path, index=False)

    # -- Build provenance record -----------------------------------------------
    code_rev, dirty = git_revision()

    report: dict[str, Any] = {
        "run_id": output_dir.name,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "elapsed_seconds": round(elapsed, 2),
        "verdict": "PASS" if metrics["targets"]["both_targets_met"] else "FAIL",
        # Provenance
        "provenance": {
            "model_version": model_version,
            "threshold_version": threshold_version,
            "release_id": release_id,
            "mode": detected_mode,
            "bundle_dir": str(bundle_dir.resolve()),
            "test_csv": str(test_csv.resolve()),
            "test_sha256": test_hash,
            "test_rows": n_samples,
            "thresholds": thresholds_dict,
            "code_revision": code_rev,
            "working_tree_dirty": dirty,
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
        # Metrics
        "metrics": metrics,
        # Output files
        "outputs": {
            "predictions_csv": str(predictions_path.resolve()),
            "metrics_json": str((output_dir / "ml_metrics.json").resolve()),
        },
    }

    metrics_path = output_dir / "ml_metrics.json"
    metrics_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def _detect_mode(bundle_dir: Path) -> str:
    """Infer mode from manifest.json inside the bundle."""
    manifest_path = bundle_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"No manifest.json found in bundle: {bundle_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    mode = normalize_ml_mode(manifest.get("mode"))
    if mode not in ("baseline", "transformer"):
        raise ValueError(f"Unsupported or missing mode in manifest: {mode!r}")
    return mode


def _print_summary(report: dict[str, Any]) -> None:
    m = report["metrics"]
    t = m["targets"]
    prov = report["provenance"]

    print(f"\n{'=' * 60}")
    print(f"  ML Evaluation Report — {report['verdict']}")
    print(f"{'=' * 60}")
    print(f"  Model   : {prov['model_version']}  ({prov['mode']})")
    print(f"  Test    : {Path(prov['test_csv']).name}  ({prov['test_rows']:,} rows)")
    print(f"  SHA256  : {prov['test_sha256'][:20]}...")
    print(f"  Elapsed : {report['elapsed_seconds']}s")
    print()
    print(f"  {'Metric':<30} {'Value':>10}  {'Target':>10}  {'Met?':>6}")
    print(f"  {'-' * 58}")
    atr = m["any_toxic_recall"]
    hrr = m["human_review_rate"]
    print(
        f"  {'any_toxic_recall':<30} {atr:>10.4f}  {TARGET_ANY_TOXIC_RECALL:>10.2f}  {'✓' if t['any_toxic_recall_met'] else '✗':>6}"
    )
    print(
        f"  {'human_review_rate':<30} {hrr:>10.4f}  {TARGET_HUMAN_REVIEW_RATE:>10.2f}  {'✓' if t['human_review_rate_met'] else '✗':>6}"
    )
    print(f"  {'macro_f1':<30} {m['macro_f1']:>10.4f}")
    print(f"  {'micro_f1':<30} {m['micro_f1']:>10.4f}")
    print(f"  {'non_toxic_fpr':<30} {m['non_toxic_fpr']:>10.4f}")
    print()
    print(f"  {'Label':<18} {'Precision':>10} {'Recall':>8} {'F1':>8} {'FN':>6} {'Support':>8}")
    print(f"  {'-' * 62}")
    for label, s in m["per_label"].items():
        print(
            f"  {label:<18} {s['precision']:>10.4f} {s['recall']:>8.4f} "
            f"{s['f1']:>8.4f} {s['false_negatives']:>6} {s['support']:>8}"
        )
    print(f"\n  Outputs written to: {Path(report['outputs']['metrics_json']).parent}")
    print(f"  Overall: {report['verdict']}")
    print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Evaluate a SafeSpace model bundle on a test split (ML-02). "
            "No training or threshold tuning is performed."
        )
    )
    parser.add_argument(
        "--bundle",
        type=Path,
        default=Path("artifacts/current"),
        help="Path to sealed model bundle directory (default: artifacts/current)",
    )
    parser.add_argument(
        "--test",
        type=Path,
        default=Path("data/clean/test.csv"),
        help="Path to test CSV (default: data/clean/test.csv)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help=(
            "Output directory for predictions.csv and ml_metrics.json. "
            "Defaults to logs/evaluation/<model_version>-<timestamp>"
        ),
    )
    parser.add_argument(
        "--mode",
        choices=["baseline", "transformer", "distilbert"],
        default=None,
        help="Force a specific mode (default: auto-detect from manifest)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the full metrics JSON report to stdout instead of a summary table",
    )
    args = parser.parse_args()

    bundle_dir = args.bundle.resolve()
    test_csv = args.test.resolve()

    if not bundle_dir.is_dir():
        sys.exit(f"ERROR: bundle directory not found: {bundle_dir}")
    if not test_csv.is_file():
        sys.exit(f"ERROR: test CSV not found: {test_csv}")

    # Determine output directory
    if args.output is None:
        mode_tag = args.mode or _detect_mode(bundle_dir)
        ts = time.strftime("%Y%m%d-%H%M%S")
        output_dir = Path("logs/evaluation") / f"{mode_tag}-eval-{ts}"
    else:
        output_dir = args.output.resolve()

    report = evaluate(
        bundle_dir=bundle_dir,
        test_csv=test_csv,
        output_dir=output_dir,
        mode=args.mode,
    )

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print_summary(report)


if __name__ == "__main__":
    main()
