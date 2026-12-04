"""Pipeline for minuva/MiniLMv2-toxic-jigsaw:
1. Download model and tokenizer into artifacts/minilm-v1.
2. Run inference on data/clean/validation.csv and calibrate thresholds (Recall >= 86.8%, Review <= 30%).
3. Save manifest.json and seal release.
4. Run test evaluation on data/clean/test.csv (14,566 rows) and write logs/evaluation/minilm-test/.
"""

import importlib.metadata
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import f1_score, precision_recall_fscore_support
from transformers import AutoModelForSequenceClassification, AutoTokenizer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.releases import fingerprint, seal
from backend.schemas import LABELS


def compute_metrics(y_true: np.ndarray, y_prob: np.ndarray, thresholds: np.ndarray):
    pred = y_prob >= thresholds
    truth = y_true.any(axis=1)
    flag = pred.any(axis=1)
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, pred, average=None, zero_division=0
    )
    return {
        "macro_f1": float(f1_score(y_true, pred, average="macro", zero_division=0)),
        "micro_f1": float(f1_score(y_true, pred, average="micro", zero_division=0)),
        "any_toxic_recall": float((truth & flag).sum() / max(1, truth.sum())),
        "human_review_rate": float(flag.mean()),
        "non_toxic_fpr": float((~truth & flag).sum() / max(1, (~truth).sum())),
        "per_label": {
            label: {
                "precision": float(precision[i]),
                "recall": float(recall[i]),
                "f1": float(f1[i]),
                "false_negatives": int(((y_true[:, i] == 1) & (~pred[:, i])).sum()),
                "support": int(y_true[:, i].sum()),
            }
            for i, label in enumerate(LABELS)
        },
    }


def predict_model(model, tokenizer, texts: list[str], batch_size: int = 64) -> np.ndarray:
    model.eval()
    indexed_texts = sorted(enumerate(texts), key=lambda x: len(x[1]))
    orig_indices = [x[0] for x in indexed_texts]
    sorted_texts = [x[1] for x in indexed_texts]

    sorted_probs = []
    n_batches = (len(sorted_texts) + batch_size - 1) // batch_size
    t_start = time.time()

    for idx, start in enumerate(range(0, len(sorted_texts), batch_size)):
        batch = sorted_texts[start : start + batch_size]
        enc = tokenizer(
            batch,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=512,
            return_token_type_ids=False,
        )
        model_inputs = {k: v for k, v in enc.items() if k in ("input_ids", "attention_mask")}
        with torch.inference_mode():
            logits = model(**model_inputs).logits
        probs = torch.sigmoid(logits).cpu().numpy()
        sorted_probs.append(probs)

        if (idx + 1) % 50 == 0 or (idx + 1) == n_batches:
            done = min(start + batch_size, len(sorted_texts))
            elapsed = time.time() - t_start
            print(
                f"  Processed {done}/{len(sorted_texts)} ({done / elapsed:.1f} samples/s)",
                flush=True,
            )

    all_sorted = np.vstack(sorted_probs)
    reconstructed = np.empty_like(all_sorted)
    for orig_idx, prob in zip(orig_indices, all_sorted):
        reconstructed[orig_idx] = prob
    return reconstructed


def tune_thresholds(y_true: np.ndarray, y_prob: np.ndarray, min_recall: float = 0.868):
    base = []
    for i in range(len(LABELS)):
        best_t = max(
            np.linspace(0.05, 0.90, 35),
            key=lambda t: f1_score(y_true[:, i], y_prob[:, i] >= t, zero_division=0),
        )
        base.append(best_t)
    base = np.array(base)

    candidates = []
    for mul in np.linspace(0.1, 2.0, 100):
        t = np.clip(base * mul, 0.01, 0.99)
        m = compute_metrics(y_true, y_prob, t)
        feasible = (m["any_toxic_recall"] >= min_recall) and (m["human_review_rate"] <= 0.30)
        score = (
            (10.0 + m["micro_f1"])
            if feasible
            else (m["any_toxic_recall"] - max(0, m["human_review_rate"] - 0.30))
        )
        candidates.append((feasible, score, t, m))

    best_candidate = max(candidates, key=lambda c: (c[0], c[1]))
    return best_candidate[2], best_candidate[3], best_candidate[0]


def main():
    bundle_dir = Path("artifacts/minilm-v1")
    bundle_dir.mkdir(parents=True, exist_ok=True)
    model_id = "minuva/MiniLMv2-toxic-jigsaw"

    print("=== STEP 1: Saving model to artifacts/minilm-v1 ===", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    model = AutoModelForSequenceClassification.from_pretrained(model_id)

    model.save_pretrained(bundle_dir)
    tokenizer.save_pretrained(bundle_dir)
    print("Model and tokenizer saved in:", bundle_dir, flush=True)

    print("\n=== STEP 2: Running validation inference & threshold calibration ===", flush=True)
    val_df = pd.read_csv("data/clean/validation.csv")
    val_texts = val_df["comment_text"].astype(str).tolist()
    y_val = val_df[LABELS].to_numpy(dtype=int)

    val_probs = predict_model(model, tokenizer, val_texts, batch_size=64)
    best_thresholds, val_metrics, feasible = tune_thresholds(y_val, val_probs, min_recall=0.868)
    thresholds_dict = {label: float(best_thresholds[i]) for i, label in enumerate(LABELS)}

    print("\nCalibrated Thresholds:", flush=True)
    for label, v in thresholds_dict.items():
        print(f"  {label:<15}: {v:.4f}", flush=True)

    print("\n=== STEP 3: Writing manifest.json & sealing release ===", flush=True)
    manifest = {
        "model_version": "minilm-v1",
        "threshold_version": "minilm-v1-calibrated-thresholds",
        "mode": "transformer",
        "labels": LABELS,
        "max_tokens": 512,
        "thresholds": thresholds_dict,
        "validation_targets_met": feasible,
        "validation": val_metrics,
        "split_sizes": {"validation": len(val_df)},
        "inference_dependencies": {"transformers": importlib.metadata.version("transformers")},
    }
    manifest_path = bundle_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    sealed_manifest = seal(bundle_dir)
    print(f"Release sealed! ID: {fingerprint(sealed_manifest)}", flush=True)

    print("\n=== STEP 4: Running full evaluation on test.csv (14,566 samples) ===", flush=True)
    cmd = [
        sys.executable,
        "scripts/evaluate_model.py",
        "--bundle",
        str(bundle_dir),
        "--test",
        "data/clean/test.csv",
        "--output",
        "logs/evaluation/minilm-test",
        "--mode",
        "transformer",
    ]
    subprocess.run(cmd)


if __name__ == "__main__":
    main()
