"""Validate SafeSpace dataset splits against the agreed data protocol.

Enforces:
  - Schema: comment_text + all 6 toxicity label columns
  - Strictly binary labels (0 or 1 only); rejects -1, NaN, etc.
  - Length constraint: comment_text <= max_comment_chars (no silent truncation)
  - No internal duplicates within each split
  - Zero cross-split leakage (train/val/test must be disjoint)
  - SHA-256 and row-count verification against evaluation/data_protocol.json

Exit code 0 → PASS, 1 → FAIL (for use in CI).

Usage:
    python scripts/validate_data.py                          # validate data/clean vs protocol
    python scripts/validate_data.py --data-dir data/clean
    python scripts/validate_data.py --skip-hash-check        # skip SHA256 comparison
    python scripts/validate_data.py --json                   # machine-readable output
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd

LABELS: List[str] = [
    "toxic",
    "severe_toxic",
    "obscene",
    "threat",
    "insult",
    "identity_hate",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def validate_split(
    path: Path,
    split_name: str,
    max_chars: int = 1000,
) -> Tuple[bool, List[str], Dict[str, Any]]:
    """Validate a single CSV split file. Returns (ok, errors, stats)."""
    errors: List[str] = []
    stats: Dict[str, Any] = {"split": split_name, "file": str(path)}

    if not path.is_file():
        return False, [f"File not found: {path}"], stats

    try:
        df = pd.read_csv(path)
    except Exception as exc:
        return False, [f"Failed to parse CSV '{path}': {exc}"], stats

    stats["rows"] = len(df)
    stats["sha256"] = sha256_file(path)

    # 1. Schema: required columns present
    required_cols = ["comment_text"] + LABELS
    missing_cols = [c for c in required_cols if c not in df.columns]
    if missing_cols:
        errors.append(
            f"{split_name}: missing required columns: {missing_cols}"
        )
        return False, errors, stats

    text = df["comment_text"].astype(str)

    # 2. Blank / null comment_text
    blank_count = int(
        (df["comment_text"].isna() | text.str.strip().eq("")).sum()
    )
    stats["blank_comments"] = blank_count
    if blank_count > 0:
        errors.append(
            f"{split_name}: {blank_count} blank or missing comment_text rows"
        )

    # 3. Non-binary labels (catches -1, NaN, floats that are not exactly 0.0/1.0)
    non_binary_count = int((~df[LABELS].isin([0, 1]).all(axis=1)).sum())
    stats["non_binary_labels"] = non_binary_count
    if non_binary_count > 0:
        errors.append(
            f"{split_name}: {non_binary_count} rows with non-binary labels "
            "(expected strictly 0 or 1; remove rows with -1 or NaN)"
        )

    # 4. Overlength chars
    overlength_count = int((text.str.len() > max_chars).sum())
    stats["overlength_comments"] = overlength_count
    if overlength_count > 0:
        errors.append(
            f"{split_name}: {overlength_count} comments exceed max_chars={max_chars}. "
            "Run scripts/prepare_data.py to create an explicit clean split; "
            "silent truncation is forbidden."
        )

    # 5. Internal duplicates (case-insensitive)
    dup_count = int(text.str.strip().str.lower().duplicated(keep="first").sum())
    stats["internal_duplicates"] = dup_count
    if dup_count > 0:
        errors.append(
            f"{split_name}: {dup_count} duplicate comments (case-insensitive)"
        )

    # 6. Label support (every label must have at least 1 positive example)
    support = {l: int(df[l].sum()) for l in LABELS if l in df.columns}
    stats["label_support"] = support
    for label, count in support.items():
        if count == 0:
            errors.append(
                f"{split_name}: label '{label}' has zero positive examples — "
                "model cannot learn this class"
            )

    return len(errors) == 0, errors, stats


def validate_dataset(
    data_dir: Path,
    protocol_path: Optional[Path] = None,
    max_chars: int = 1000,
    verify_hashes: bool = True,
) -> Tuple[bool, Dict[str, Any]]:
    """Validate all three splits and check cross-split leakage + protocol hashes."""
    report: Dict[str, Any] = {
        "status": "PASS",
        "data_dir": str(data_dir),
        "protocol_path": str(protocol_path) if protocol_path else None,
        "max_chars": max_chars,
        "errors": [],
        "splits": {},
    }

    # Load protocol if present to override max_chars and to check hashes/counts
    protocol_data: Optional[Dict[str, Any]] = None
    if protocol_path and protocol_path.exists():
        try:
            protocol_data = json.loads(protocol_path.read_text(encoding="utf-8"))
            schema_max = (
                protocol_data.get("schema", {})
                .get("text_constraints", {})
                .get("max_chars")
            )
            if schema_max is not None:
                max_chars = schema_max
        except Exception as exc:
            report["errors"].append(f"Failed to read protocol JSON: {exc}")

    all_ok = True
    split_dfs: Dict[str, pd.DataFrame] = {}

    for name in ["train", "validation", "test"]:
        csv_path = data_dir / f"{name}.csv"
        ok, errs, stats = validate_split(csv_path, name, max_chars=max_chars)
        if not ok:
            all_ok = False
            report["errors"].extend(errs)
        report["splits"][name] = stats
        if csv_path.exists():
            try:
                split_dfs[name] = pd.read_csv(csv_path)
            except Exception:
                pass

    # Cross-split leakage check
    if len(split_dfs) == 3:
        for s1, s2 in [("train", "validation"), ("train", "test"), ("validation", "test")]:
            df1, df2 = split_dfs[s1], split_dfs[s2]
            if "comment_text" in df1.columns and "comment_text" in df2.columns:
                set1: Set[str] = set(df1["comment_text"].astype(str).str.strip().str.lower())
                set2: Set[str] = set(df2["comment_text"].astype(str).str.strip().str.lower())
                overlap = set1 & set2
                if overlap:
                    all_ok = False
                    report["errors"].append(
                        f"Data leakage: {len(overlap)} overlapping comments "
                        f"between {s1} and {s2}"
                    )

    # Hash and row-count verification against protocol
    if verify_hashes and protocol_data and "splits" in protocol_data:
        # Prefer "clean" group if present in protocol; fall back to "raw"
        if "clean" in protocol_data["splits"]:
            target_group = "clean"
        elif "raw" in protocol_data["splits"]:
            target_group = "raw"
        else:
            target_group = None
        expected_splits = protocol_data["splits"].get(target_group, {}) if target_group else {}

        for name in ["train", "validation", "test"]:
            if name not in expected_splits:
                continue
            exp = expected_splits[name]
            actual = report["splits"].get(name, {})
            if "sha256" in exp and actual.get("sha256") != exp["sha256"]:
                all_ok = False
                report["errors"].append(
                    f"SHA256 mismatch on {name}.csv: "
                    f"expected {exp['sha256']}, got {actual.get('sha256')}"
                )
            if "rows" in exp and actual.get("rows") != exp["rows"]:
                all_ok = False
                report["errors"].append(
                    f"Row count mismatch on {name}.csv: "
                    f"expected {exp['rows']}, got {actual.get('rows')}"
                )

    report["status"] = "PASS" if all_ok else "FAIL"
    return all_ok, report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate SafeSpace dataset splits against protocol"
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data/clean"),
        help="Directory containing train/validation/test CSVs (default: data/clean)",
    )
    parser.add_argument(
        "--protocol",
        type=Path,
        default=Path("evaluation/data_protocol.json"),
        help="Protocol JSON to compare against (default: evaluation/data_protocol.json)",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=1000,
        help="Maximum allowed comment length (default: 1000)",
    )
    parser.add_argument(
        "--skip-hash-check",
        action="store_true",
        help="Skip SHA256/row-count verification against protocol",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output full report as JSON (for CI or programmatic use)",
    )
    args = parser.parse_args()

    ok, report = validate_dataset(
        data_dir=args.data_dir,
        protocol_path=args.protocol,
        max_chars=args.max_chars,
        verify_hashes=not args.skip_hash_check,
    )

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status_icon = "✓" if ok else "✗"
        print(f"\n=== Dataset Validation: {status_icon} {report['status']} ===")
        print(f"Directory : {report['data_dir']}")
        if report["protocol_path"]:
            print(f"Protocol  : {report['protocol_path']}")
        print(f"max_chars : {report['max_chars']}\n")
        for name, stats in report.get("splits", {}).items():
            rows = stats.get("rows", "?")
            sha = (stats.get("sha256", "")[:12] + "...") if stats.get("sha256") else "N/A"
            support = stats.get("label_support", {})
            print(
                f"  [{name.upper():10}] {rows:>7,} rows  sha={sha}"
                f"  threat={support.get('threat', '?')}  identity_hate={support.get('identity_hate', '?')}"
            )
        if not ok:
            print("\nERRORS:")
            for err in report["errors"]:
                print(f"  ✗ {err}")
        else:
            print("\nAll checks passed.")

    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
