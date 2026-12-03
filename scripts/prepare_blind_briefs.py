#!/usr/bin/env python3
"""Export valid brief results for blind rating, then merge ratings by model alias."""

import argparse
import csv
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def export_blind(results_path, output_dir, seed):
    results = json.loads(results_path.read_text(encoding="utf-8"))
    samples_path = ROOT / "evaluation" / "brief_samples.json"
    samples = json.loads(samples_path.read_text(encoding="utf-8"))
    source_text_by_id = {sample["id"]: sample["text"] for sample in samples}
    items = []
    mapping = []
    eligible = [r for r in results if r.get("valid_brief") and isinstance(r.get("brief"), dict)]
    rng = random.Random(seed)
    rng.shuffle(eligible)
    for n, row in enumerate(eligible, start=1):
        blind_id = f"B{n:03d}"
        items.append(
            {
                "blind_id": blind_id,
                "source_text": source_text_by_id[row["id"]],
                "brief": row["brief"],
            }
        )
        mapping.append(
            {
                "blind_id": blind_id,
                "sample_id": row["id"],
                "model_alias": row["model_alias"],
                "round": row.get("round", 1),
            }
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "blind_items.json").write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "mapping.json").write_text(
        json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"Exported {len(items)} valid briefs. Rate blind_items.json only; keep mapping.json closed until scoring is saved."
    )


def merge_scores(blind_scores_path, mapping_path, score_template_path):
    with blind_scores_path.open(encoding="utf-8-sig", newline="") as f:
        blind_rows = list(csv.DictReader(f))
    with mapping_path.open(encoding="utf-8") as f:
        mapping_rows = json.load(f)
    mapping = {row["blind_id"]: row for row in mapping_rows}
    fields = [
        "sample_id",
        "model_alias",
        "round",
        "non_fabrication_1_3",
        "quote_accuracy_1_3",
        "usefulness_1_3",
        "notes",
    ]
    existing = []
    if score_template_path.exists():
        with score_template_path.open(encoding="utf-8-sig", newline="") as f:
            existing = list(csv.DictReader(f))
    index = {
        (r.get("sample_id"), r.get("model_alias"), str(r.get("round", "1"))): r for r in existing
    }
    for rated in blind_rows:
        link = mapping.get(rated.get("blind_id"))
        if not link:
            raise ValueError(f"No mapping row for {rated.get('blind_id')}")
        key = (link["sample_id"], link["model_alias"], str(link.get("round", 1)))
        record = index.get(key, dict(zip(fields, [*key, "", "", "", ""])))
        for name in fields[3:]:
            if name in rated:
                record[name] = rated[name]
        record.update(dict(zip(fields[:3], key)))
        index[key] = record
    score_template_path.parent.mkdir(parents=True, exist_ok=True)
    with score_template_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(index.values())
    print(f"Merged {len(blind_rows)} blind ratings into {score_template_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results", type=Path, help="path to all_results.json; exports blind files"
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("evaluation/brief_results_v4_openrouter")
    )
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--merge-scores", type=Path, help="blind_scores.csv to merge after rating")
    parser.add_argument("--mapping", type=Path, help="mapping.json created during blind export")
    parser.add_argument(
        "--score-template", type=Path, default=Path("evaluation/brief_scores_v4.csv")
    )
    args = parser.parse_args()

    def resolve(path):
        return path if path is None or path.is_absolute() else ROOT / path

    if args.merge_scores:
        if not args.mapping:
            parser.error("--mapping is required with --merge-scores")
        merge_scores(
            resolve(args.merge_scores), resolve(args.mapping), resolve(args.score_template)
        )
        return 0
    if not args.results:
        parser.error("--results is required unless --merge-scores is used")
    output_dir = resolve(args.output_dir)
    export_blind(resolve(args.results), output_dir, args.seed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
