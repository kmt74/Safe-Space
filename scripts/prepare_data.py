"""Prepare clean dataset splits under the agreed SafeSpace data protocol.

Exclusions are explicitly identified, counted, and recorded; no silent filtering.

Usage:
    python scripts/prepare_data.py
    python scripts/prepare_data.py --input-dir data --output-dir data/clean --max-chars 1000
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Set

import pandas as pd

LABELS: List[str] = [
    "toxic",
    "severe_toxic",
    "obscene",
    "threat",
    "insult",
    "identity_hate",
]


def normalize_text(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.lower()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def process_split(
    df: pd.DataFrame,
    split_name: str,
    max_chars: int = 1000,
    seen_texts: Set[str] | None = None,
) -> tuple[pd.DataFrame, Dict[str, Any]]:
    if seen_texts is None:
        seen_texts = set()

    total_rows = len(df)
    exclusions: Dict[str, int] = {
        "missing_or_blank_text": 0,
        "non_binary_labels": 0,
        "overlength_chars": 0,
        "internal_duplicates": 0,
        "cross_split_duplicates": 0,
    }

    # 1. Missing or blank comment_text
    blank_mask = df["comment_text"].isna() | (
        df["comment_text"].astype(str).str.strip() == ""
    )
    exclusions["missing_or_blank_text"] = int(blank_mask.sum())
    curr = df[~blank_mask].copy()

    # 2. Non-binary labels (catches -1 and any other non-0/1 value)
    curr["comment_text"] = curr["comment_text"].astype(str)
    non_binary_mask = ~curr[LABELS].isin([0, 1]).all(axis=1)
    exclusions["non_binary_labels"] = int(non_binary_mask.sum())
    curr = curr[~non_binary_mask].copy()

    # 3. Overlength chars (must match backend config.max_comment_chars)
    overlength_mask = curr["comment_text"].str.len() > max_chars
    exclusions["overlength_chars"] = int(overlength_mask.sum())
    curr = curr[~overlength_mask].copy()

    # 4. Internal duplicates (case-insensitive normalized)
    norm = normalize_text(curr["comment_text"])
    dup_mask = norm.duplicated(keep="first")
    exclusions["internal_duplicates"] = int(dup_mask.sum())
    curr = curr[~dup_mask].copy()

    # 5. Cross-split duplicates (against previously seen texts)
    norm = normalize_text(curr["comment_text"])
    cross_mask = norm.isin(seen_texts)
    exclusions["cross_split_duplicates"] = int(cross_mask.sum())
    curr = curr[~cross_mask].copy()

    # Register this split's texts so subsequent splits can detect leakage
    for t in normalize_text(curr["comment_text"]):
        seen_texts.add(t)

    total_excluded = total_rows - len(curr)

    stats: Dict[str, Any] = {
        "split": split_name,
        "raw_rows": total_rows,
        "clean_rows": len(curr),
        "total_excluded": total_excluded,
        "exclusion_details": exclusions,
        "label_support": {l: int(curr[l].sum()) for l in LABELS},
        "label_percentages": {
            l: round(float(curr[l].sum() / max(1, len(curr)) * 100), 2)
            for l in LABELS
        },
    }

    return curr, stats


def prepare_dataset(
    input_dir: Path,
    output_dir: Path,
    max_chars: int = 1000,
) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    report: Dict[str, Any] = {
        "protocol_version": "safespace-data-protocol-v1",
        "max_comment_chars": max_chars,
        "splits": {},
        "hashes": {},
    }

    seen_texts: Set[str] = set()

    for split_name in ["train", "validation", "test"]:
        input_csv = input_dir / f"{split_name}.csv"
        if not input_csv.exists():
            raise FileNotFoundError(f"Missing required split input: {input_csv}")

        df = pd.read_csv(input_csv)
        for col in ["comment_text"] + LABELS:
            if col not in df.columns:
                raise ValueError(
                    f"{input_csv} is missing required column '{col}'"
                )

        clean_df, stats = process_split(
            df,
            split_name,
            max_chars=max_chars,
            seen_texts=seen_texts,
        )

        output_csv = output_dir / f"{split_name}.csv"
        clean_df.to_csv(output_csv, index=False)

        h = sha256_file(output_csv)
        stats["sha256"] = h
        report["splits"][split_name] = stats
        report["hashes"][split_name] = h

    exclusions_path = output_dir / "exclusions.json"
    exclusions_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare clean SafeSpace dataset splits"
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path("data"),
        help="Directory containing raw splits (default: data)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/clean"),
        help="Output directory for clean splits (default: data/clean)",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=1000,
        help="Maximum comment character length matching backend API limit (default: 1000)",
    )
    args = parser.parse_args()

    print(f"Preparing clean dataset from '{args.input_dir}' → '{args.output_dir}'...")
    report = prepare_dataset(args.input_dir, args.output_dir, max_chars=args.max_chars)
    print(json.dumps(report, indent=2))
    print(f"\nDone. Clean files written to '{args.output_dir}'.")
    print("Review exclusions.json for full exclusion details.")


if __name__ == "__main__":
    main()

