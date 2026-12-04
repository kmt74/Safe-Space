"""Train on separate Jigsaw-format splits; tune exclusively on validation."""

import argparse
import hashlib
import importlib.metadata
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, precision_recall_fscore_support
from sklearn.multiclass import OneVsRestClassifier
from sklearn.pipeline import FeatureUnion, Pipeline

from backend.ml_modes import normalize_ml_mode
from backend.releases import seal

LABELS = ["toxic", "severe_toxic", "obscene", "threat", "insult", "identity_hate"]


def load(path):
    df = pd.read_csv(path)
    if "comment_text" not in df or not all(label in df for label in LABELS):
        raise ValueError("CSV requires comment_text and six Jigsaw labels")
    if df.empty or df.comment_text.isna().any():
        raise ValueError(
            "Empty split or missing text; apply the agreed exclusion protocol explicitly"
        )
    df.comment_text = df.comment_text.astype(str)
    if not df[LABELS].isin([0, 1]).all().all():
        raise ValueError("All labels must be 0/1; remove unlabeled test rows (-1)")
    return df


def metrics(y, p, thresholds):
    pred = p >= thresholds
    truth = y.any(axis=1)
    flag = pred.any(axis=1)
    precision, recall, f1, _ = precision_recall_fscore_support(
        y, pred, average=None, zero_division=0
    )
    return {
        "macro_f1": float(f1_score(y, pred, average="macro", zero_division=0)),
        "micro_f1": float(f1_score(y, pred, average="micro", zero_division=0)),
        "any_toxic_recall": float((truth & flag).sum() / max(1, truth.sum())),
        "human_review_rate": float(flag.mean()),
        "non_toxic_fpr": float((~truth & flag).sum() / max(1, (~truth).sum())),
        "per_label": {
            label: {
                "precision": float(precision[i]),
                "recall": float(recall[i]),
                "f1": float(f1[i]),
                "false_negatives": int(((y[:, i] == 1) & (~pred[:, i])).sum()),
                "support": int(y[:, i].sum()),
            }
            for i, label in enumerate(LABELS)
        },
    }


def tune(y, p):
    base = np.array(
        [
            max(
                np.linspace(0.05, 0.9, 18),
                key=lambda t: f1_score(y[:, i], p[:, i] >= t, zero_division=0),
            )
            for i in range(6)
        ]
    )
    candidates = []
    for multiplier in np.linspace(0.2, 2, 50):
        t = np.clip(base * multiplier, 0.01, 0.99)
        m = metrics(y, p, t)
        feasible = m["any_toxic_recall"] >= 0.85 and m["human_review_rate"] <= 0.30
        candidates.append(
            (
                feasible,
                m["micro_f1"]
                if feasible
                else m["any_toxic_recall"] - max(0, m["human_review_rate"] - 0.3),
                t,
                m,
            )
        )
    feasible, _, t, m = max(candidates, key=lambda x: (x[0], x[1]))
    return t, m, bool(feasible)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["baseline", "transformer", "distilbert"], required=True)
    for name in ["train", "validation", "test", "output"]:
        ap.add_argument("--" + name, required=True)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--max-tokens", type=int, default=512)
    ap.add_argument("--base-model", default="distilbert/distilbert-base-uncased")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--learning-rate", type=float, default=2e-5)
    ap.add_argument("--max-chars", type=int, default=1000)
    args = ap.parse_args()
    args.mode = normalize_ml_mode(args.mode)
    out = Path(args.output)
    if (
        args.epochs < 1
        or args.batch_size < 1
        or args.learning_rate <= 0
        or not 1 <= args.max_tokens <= 512
        or not 1 <= args.max_chars <= 1000
    ):
        ap.error(
            "Positive epochs/batch-size/learning-rate, max-tokens 1–512 and max-chars 1–1000 are required"
        )
    if out.exists() and any(out.iterdir()):
        raise SystemExit("Output must be empty. Use a new version directory.")
    out.mkdir(parents=True, exist_ok=True)
    train, val, test = map(load, [args.train, args.validation, args.test])
    for split, df in [("train", train), ("validation", val), ("test", test)]:
        if (
            df.comment_text.astype(str).str.strip().eq("").any()
            or df.comment_text.astype(str).str.len().gt(args.max_chars).any()
        ):
            raise SystemExit(
                f"{split}: blank/overlength rows; apply the agreed exclusion protocol explicitly before training."
            )
    sets = [set(df.comment_text.astype(str).str.strip().str.lower()) for df in [train, val, test]]
    if any(sets[i] & sets[j] for i, j in [(0, 1), (0, 2), (1, 2)]):
        raise SystemExit("Text overlap between splits. Fix leakage before training.")
    if any(train[label].nunique() != 2 for label in LABELS):
        raise SystemExit("Training needs positive and negative examples for every label.")
    yv = val[LABELS].to_numpy()
    yt = test[LABELS].to_numpy()
    if args.mode == "baseline":
        model = Pipeline(
            [
                (
                    "features",
                    FeatureUnion(
                        [
                            (
                                "word",
                                TfidfVectorizer(
                                    ngram_range=(1, 2), max_features=80000, sublinear_tf=True
                                ),
                            ),
                            (
                                "char",
                                TfidfVectorizer(
                                    analyzer="char",
                                    ngram_range=(3, 5),
                                    max_features=100000,
                                    sublinear_tf=True,
                                ),
                            ),
                        ]
                    ),
                ),
                (
                    "classifier",
                    OneVsRestClassifier(
                        LogisticRegression(
                            max_iter=1000, C=2, solver="liblinear", random_state=args.seed
                        ),
                        n_jobs=1,
                    ),
                ),
            ]
        )
        model.fit(train.comment_text, train[LABELS])
        pv = model.predict_proba(val.comment_text)
        pt = model.predict_proba(test.comment_text)
        joblib.dump(model, out / "model.joblib")
    else:
        import torch
        from torch.utils.data import Dataset
        from transformers import (
            AutoModelForSequenceClassification,
            AutoTokenizer,
            Trainer,
            TrainingArguments,
            set_seed,
        )

        set_seed(args.seed)
        tokenizer = AutoTokenizer.from_pretrained(args.base_model)

        class Comments(Dataset):
            def __init__(self, df):
                self.df = df

            def __len__(self):
                return len(self.df)

            def __getitem__(self, i):
                r = self.df.iloc[i]
                encoded = tokenizer(
                    r.comment_text,
                    truncation=False,
                    padding="max_length",
                    max_length=args.max_tokens,
                )
                if len(encoded["input_ids"]) > args.max_tokens:
                    raise ValueError(
                        "Overlength training row. Filter/document exclusions explicitly; no silent truncation."
                    )
                return {
                    **{k: torch.tensor(v) for k, v in encoded.items()},
                    "labels": torch.tensor(r[LABELS].to_numpy(dtype="float32")),
                }

        model = AutoModelForSequenceClassification.from_pretrained(
            args.base_model,
            num_labels=6,
            problem_type="multi_label_classification",
            id2label=dict(enumerate(LABELS)),
            label2id={label: i for i, label in enumerate(LABELS)},
        )
        # Preflight every split: fail before training instead of discovering long inputs at final test.
        for df in (train, val, test):
            for start in range(0, len(df), 256):
                if any(
                    len(ids) > args.max_tokens
                    for ids in tokenizer(
                        df.comment_text.iloc[start : start + 256].tolist(), truncation=False
                    )["input_ids"]
                ):
                    raise SystemExit(
                        "Token limit exceeded; prepare/document exclusions before training. No silent truncation."
                    )
        training = TrainingArguments(
            output_dir=str(out / "checkpoints"),
            num_train_epochs=args.epochs,
            per_device_train_batch_size=args.batch_size,
            per_device_eval_batch_size=args.batch_size,
            learning_rate=args.learning_rate,
            weight_decay=0.01,
            eval_strategy="epoch",
            save_strategy="epoch",
            load_best_model_at_end=True,
            metric_for_best_model="micro_f1",
            greater_is_better=True,
            save_total_limit=1,
            report_to=[],
            seed=args.seed,
        )

        def validation_metrics(result):
            return {
                "micro_f1": float(
                    f1_score(
                        result.label_ids, result.predictions >= 0, average="micro", zero_division=0
                    )
                )
            }

        trainer = Trainer(
            model=model,
            args=training,
            train_dataset=Comments(train),
            eval_dataset=Comments(val),
            compute_metrics=validation_metrics,
        )
        trainer.train()
        pv = 1 / (1 + np.exp(-trainer.predict(Comments(val)).predictions))
        pt = 1 / (1 + np.exp(-trainer.predict(Comments(test)).predictions))
        model.save_pretrained(out)
        tokenizer.save_pretrained(out)
    thresholds, validation, feasible = tune(yv, pv)
    test_metrics = metrics(yt, pt, thresholds)
    version = args.mode + "-" + time.strftime("%Y%m%d-%H%M%S")
    result = {
        "model_version": version,
        "threshold_version": version + "-thresholds",
        "mode": args.mode,
        "labels": LABELS,
        "max_tokens": args.max_tokens,
        "thresholds": dict(zip(LABELS, map(float, thresholds))),
        "validation_targets_met": feasible,
        "validation": validation,
        "test": test_metrics,
        "split_sizes": {"train": len(train), "validation": len(val), "test": len(test)},
        "split_sha256": {
            n: hashlib.sha256(Path(p).read_bytes()).hexdigest()
            for n, p in [
                ("train", args.train),
                ("validation", args.validation),
                ("test", args.test),
            ]
        },
    }
    packages = ["numpy", "scipy", "scikit-learn", "joblib"] + (
        ["torch", "transformers", "accelerate"] if args.mode == "transformer" else []
    )
    dependencies = {name: importlib.metadata.version(name) for name in packages}
    try:
        revision = (
            subprocess.run(
                ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False
            ).stdout.strip()
            or "unknown"
        )
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], capture_output=True, text=True, check=False
        ).stdout.strip()
    except FileNotFoundError:
        revision, dirty = "unknown", ""
    result["training"] = {
        "arguments": vars(args),
        "command": sys.argv,
        "seed": args.seed,
        "code_revision": revision,
        "working_tree_dirty": bool(dirty),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "dependencies": dependencies,
        "hardware": torch.cuda.get_device_name(0)
        if args.mode == "transformer" and torch.cuda.is_available()
        else platform.processor() or "CPU",
    }
    result["inference_dependencies"] = {
        name: dependencies[name]
        for name in (["scikit-learn", "joblib"] if args.mode == "baseline" else ["transformers"])
    }
    (out / "manifest.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    result = seal(out)
    print(json.dumps(result, indent=2))
    print("No quality targets are assumed achieved. Review manifest before promoting this version.")


if __name__ == "__main__":
    main()
