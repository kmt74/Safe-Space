#!/usr/bin/env python3
"""Evaluate moderator briefs against a small, fixed sample set.

Live provider calls require --live and use the configured API credentials. Results
contain generated moderation text and are kept under evaluation/brief_results.
"""

import argparse
import csv
import json
import math
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.brief_config import PROMPT_VERSION  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.jobs import _generate  # noqa: E402
from backend.schemas import validate_brief  # noqa: E402

SAMPLES = ROOT / "evaluation" / "brief_samples.json"
OUT = ROOT / "evaluation" / "brief_results"
POLICY = {
    "id": 1,
    "name": "Community Guidelines v1",
    "clauses": [
        {"id": "HATE-01", "title": "Hate speech", "text": "Content targeting identity groups with dehumanizing language.", "labels": ["identity_hate"]},
        {"id": "THREAT-01", "title": "Threats", "text": "Explicit or credible threats of violence or harm.", "labels": ["threat"]},
        {"id": "ABUSE-01", "title": "Personal abuse", "text": "Insults or severe personal attacks targeting individuals.", "labels": ["toxic", "insult", "severe_toxic"]},
        {"id": "OBS-01", "title": "Obscene content", "text": "Grossly offensive language without redeeming context.", "labels": ["obscene"]},
    ],
}


def build_snapshot(sample, provider, model):
    return {
        "text": sample["text"],
        "scores": sample["scores"],
        "policy": POLICY,
        "metadata": {
            "generation": {
                "provider": provider,
                "model": model,
                "prompt_version": PROMPT_VERSION,
            }
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="send sample text to configured LLM provider(s)")
    parser.add_argument("--model", action="append", help="model override; can be repeated for Gemini")
    args = parser.parse_args()
    samples = json.loads(SAMPLES.read_text(encoding="utf-8"))
    providers = []
    if settings.gemini_api_key:
        models = args.model or [settings.gemini_model]
        providers.extend(("gemini", model) for model in models)
    if settings.anthropic_api_key and settings.anthropic_model:
        providers.append(("anthropic", settings.anthropic_model))
    if not args.live:
        print("Live calls skipped. Pass --live to send the fixed sample set to configured providers.")
        configured = [
            name
            for name, available in (
                ("Gemini", bool(settings.gemini_api_key)),
                ("Anthropic", bool(settings.anthropic_api_key and settings.anthropic_model)),
            )
            if available
        ]
        print("Configured credentials:", ", ".join(configured) or "none")
        return 0
    if not providers:
        print("No configured Gemini or Anthropic API credentials; no requests sent.", file=sys.stderr)
        return 2

    OUT.mkdir(parents=True, exist_ok=True)
    all_results = []
    model_key = {}
    manual = ROOT / "evaluation" / "brief_scores.csv"
    if not manual.exists():
        with manual.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "sample_id",
                    "model_alias",
                    "non_fabrication_1_3",
                    "quote_accuracy_1_3",
                    "usefulness_1_3",
                    "notes",
                ]
            )
            for index, (provider, model) in enumerate(providers, start=1):
                for sample in samples:
                    writer.writerow([sample["id"], f"model-{index}", "", "", "", ""])

    for index, (provider, model) in enumerate(providers, start=1):
        model_alias = f"model-{index}"
        model_key[model_alias] = {"provider": provider, "model": model}
        rows = []
        for sample in samples:
            snapshot = build_snapshot(sample, provider, model)
            started = time.perf_counter()
            row = {
                "id": sample["id"],
                "model_alias": model_alias,
                "provider": provider,
                "model": model,
            }
            valid_json = False
            try:
                data, returned_model = _generate(snapshot)
                valid_json = True
                brief = validate_brief(data, snapshot)
                output_chars = len(json.dumps(brief, ensure_ascii=False))
                row.update(
                    {
                        "valid_json": True,
                        "valid_brief": True,
                        "brief": brief,
                        "model": returned_model,
                        "output_chars": output_chars,
                        "output_tokens_estimate": math.ceil(output_chars / 4),
                    }
                )
            except Exception as exc:  # Store only safe type/name, not provider response or comment text.
                row.update({"valid_json": valid_json, "valid_brief": False, "error_type": type(exc).__name__})
            row["latency_s"] = round(time.perf_counter() - started, 3)
            rows.append(row)
            all_results.append(row)
        slug = "".join(c if c.isalnum() or c in "-_." else "_" for c in f"{provider}-{model}")
        (OUT / f"{slug}.json").write_text(
            json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    (OUT / "all_results.json").write_text(
        json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / "model_key.json").write_text(
        json.dumps(model_key, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"{'provider/model':40} {'p50':>8} {'p95':>8} {'valid':>8}")
    for provider, model in providers:
        rows = [r for r in all_results if r["provider"] == provider and r["model"] == model]
        times = sorted(r["latency_s"] for r in rows)
        p95 = times[min(int(0.95 * len(times)), len(times) - 1)]
        valid = sum(r["valid_brief"] for r in rows)
        print(f"{provider + '/' + model:40} {statistics.median(times):7.2f}s {p95:7.2f}s {valid}/{len(rows)}")
    print(f"Manual scoring template: {manual}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
