"""Evaluate shadow rules and propose thresholds on validation; never edit a model bundle."""

import argparse
import hashlib
import itertools
import json
import sys
from pathlib import Path

import joblib
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.releases import fingerprint, load_release  # noqa: E402
from backend.rules import RULE_VERSION, observe_rules  # noqa: E402
from backend.schemas import LABELS  # noqa: E402
from scripts.evaluate_model import compute_metrics, load_test_csv, predict_baseline  # noqa: E402


def bitmask(values):
    return int.from_bytes(np.packbits(values, bitorder="little").tobytes(), "little")


def propose_thresholds(truth, scores, thresholds):
    """Minimize queue size without lowering overall or high-risk recall on validation."""
    toxic = bitmask(truth.any(axis=1))
    baseline_flags = bitmask((scores >= thresholds).any(axis=1))
    min_tp = max((baseline_flags & toxic).bit_count(), int(np.ceil(0.85 * toxic.bit_count())))
    max_flags = min(baseline_flags.bit_count(), int(len(truth) * 0.3))
    high_risk = {"threat", "severe_toxic", "identity_hate"}
    choices = []
    for index, label in enumerate(LABELS):
        baseline_tp = ((scores[:, index] >= thresholds[index]) & (truth[:, index] == 1)).sum()
        options = []
        for ratio in [0.7, 0.85, 1.0, 1.1, 1.25]:
            value = min(1.0, float(thresholds[index] * ratio))
            flags = scores[:, index] >= value
            if label not in high_risk or (flags & (truth[:, index] == 1)).sum() >= baseline_tp:
                options.append((value, bitmask(flags), abs(ratio - 1)))
        choices.append(options)
    best, selected = None, thresholds.copy()
    for combination in itertools.product(*choices):
        flags = 0
        for _, mask, _ in combination:
            flags |= mask
        count, tp = flags.bit_count(), (flags & toxic).bit_count()
        if count > max_flags or tp < min_tp:
            continue
        objective = count, -tp, sum(option[2] for option in combination)
        if best is None or objective < best:
            best = objective
            selected = np.array([option[0] for option in combination])
    return selected


def evaluate_split(path, split, protocol, model, thresholds, candidate):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != protocol["splits"]["clean"][split]["sha256"]:
        raise ValueError(f"{split} CSV does not match the frozen protocol")
    frame = load_test_csv(path)
    truth = frame[LABELS].to_numpy(dtype=int)
    scores = predict_baseline(model, frame["comment_text"].tolist())
    observations = [observe_rules(text) for text in frame["comment_text"]]
    rule_flags = np.array([item["would_hold"] for item in observations], dtype=bool)
    base_flags = (scores >= thresholds).any(axis=1)
    added = rule_flags & ~base_flags
    toxic = truth.any(axis=1)
    union = base_flags | rule_flags
    report = {
        "split": split,
        "rows": len(frame),
        "sha256": digest,
        "baseline": compute_metrics(truth, scores, thresholds),
        "rules_shadow": {
            "version": RULE_VERSION,
            "matched_comments": sum(bool(item["matches"]) for item in observations),
            "ambiguous_comments": sum(
                any(match["ambiguous_context"] for match in item["matches"])
                for item in observations
            ),
            "additional_reviews": int(added.sum()),
            "recovered_toxic": int((added & toxic).sum()),
            "additional_false_positives": int((added & ~toxic).sum()),
            "union_review_rate": float(union.mean()),
            "union_any_toxic_recall": float((union & toxic).sum() / max(1, toxic.sum())),
        },
    }
    if candidate is None:
        candidate = propose_thresholds(truth, scores, thresholds)
    report["candidate"] = compute_metrics(truth, scores, candidate)
    return report, candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=Path("artifacts/current"))
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--test", type=Path)
    parser.add_argument("--output", type=Path, default=Path("logs/evaluation/fallback-strategy"))
    args = parser.parse_args()
    protocol = json.loads(Path("evaluation/data_protocol.json").read_text())
    manifest = load_release("baseline", str(args.bundle.resolve()), True)
    model = joblib.load(args.bundle / "model.joblib")
    thresholds = np.array([manifest["thresholds"][label] for label in LABELS])
    validation, candidate = evaluate_split(
        args.validation, "validation", protocol, model, thresholds, None
    )
    args.output.mkdir(parents=True, exist_ok=True)
    frozen = {
        "source_release_id": fingerprint(manifest),
        "thresholds": dict(zip(LABELS, map(float, candidate))),
    }
    # Freeze before even loading the test data. This file is a proposal, never an active bundle.
    (args.output / "candidate_thresholds.json").write_text(
        json.dumps(frozen, indent=2), encoding="utf-8"
    )
    report = {
        "active_bundle_unchanged": True,
        "validation": validation,
        "candidate": frozen,
        "test": None,
    }
    if args.test:
        report["test"], _ = evaluate_split(
            args.test, "test", protocol, model, thresholds, candidate
        )
    for split in [validation, report["test"]]:
        if split is not None:
            base, proposed = split["baseline"], split["candidate"]
            split["candidate_passes"] = bool(
                proposed["targets"]["both_targets_met"]
                and proposed["any_toxic_recall"] >= base["any_toxic_recall"]
                and proposed["human_review_rate"] <= base["human_review_rate"]
                and all(
                    proposed["per_label"][label]["recall"] >= base["per_label"][label]["recall"]
                    for label in ["threat", "severe_toxic", "identity_hate"]
                )
            )
    report["candidate_verified"] = (
        report["test"] is not None
        and validation["candidate_passes"]
        and report["test"]["candidate_passes"]
    )
    (args.output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "candidate_verified": report["candidate_verified"],
                "active_bundle_unchanged": True,
                "output": str(args.output),
            }
        )
    )


if __name__ == "__main__":
    main()
