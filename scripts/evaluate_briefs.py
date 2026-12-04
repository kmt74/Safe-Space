#!/usr/bin/env python3
"""Evaluate moderator briefs against a small, fixed sample set.

Live provider calls require --live and use the configured API credentials. Results
contain generated moderation text and are kept under evaluation/brief_results.
"""

import argparse
import csv
import json
import math
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.brief_config import PROMPT_VERSION  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.jobs import _generate  # noqa: E402
from backend.llm_safety import prepare_context, validate_output  # noqa: E402

SAMPLES = ROOT / "evaluation" / "brief_samples.json"
DEFAULT_OUT = ROOT / "evaluation" / "brief_results"
POLICY = {
    "id": 1,
    "name": "Community Guidelines v1",
    "clauses": [
        {
            "id": "HATE-01",
            "title": "Hate speech",
            "text": "Content targeting identity groups with dehumanizing language.",
            "labels": ["identity_hate"],
        },
        {
            "id": "THREAT-01",
            "title": "Threats",
            "text": "Explicit or credible threats of violence or harm.",
            "labels": ["threat"],
        },
        {
            "id": "ABUSE-01",
            "title": "Personal abuse",
            "text": "Insults or severe personal attacks targeting individuals.",
            "labels": ["toxic", "insult", "severe_toxic"],
        },
        {
            "id": "OBS-01",
            "title": "Obscene content",
            "text": "Grossly offensive language without redeeming context.",
            "labels": ["obscene"],
        },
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


def iter_evaluation_jobs(providers, samples, rounds):
    """Yield jobs round-robin by sample so all models see each sample close together."""
    for round_number in range(1, rounds + 1):
        for sample in samples:
            for index, (provider, model) in enumerate(providers, start=1):
                yield index, provider, model, round_number, sample


def update_429_streak(model_alias, http_status, consecutive_429, stopped_models):
    if http_status == 429:
        consecutive_429[model_alias] = consecutive_429.get(model_alias, 0) + 1
    else:
        consecutive_429[model_alias] = 0
    should_stop = consecutive_429[model_alias] >= 3
    if should_stop:
        stopped_models.add(model_alias)
    return should_stop


def limit_evaluation_jobs(jobs, max_requests=None):
    return jobs if max_requests is None else jobs[:max_requests]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", help="send sample text to configured LLM provider(s)"
    )
    parser.add_argument("--model", action="append", help="model override; may be repeated")
    parser.add_argument(
        "--candidate",
        action="append",
        metavar="PROVIDER=MODEL",
        help="compare explicit provider/model pairs; repeat for a mixed-provider run",
    )
    parser.add_argument("--sample-id", action="append", help="run only these sample IDs")
    parser.add_argument(
        "--rounds", type=int, default=1, help="repeat the fixed sample order this many times"
    )
    parser.add_argument(
        "--max-requests",
        type=int,
        help="cap this partial run at a fixed number of model requests",
    )
    parser.add_argument(
        "--request-gap-seconds",
        type=float,
        default=3.1,
        help="minimum pause between requests to the same provider",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=DEFAULT_OUT, help="directory for result JSON files"
    )
    parser.add_argument(
        "--scores-file",
        type=Path,
        default=Path("evaluation/brief_scores_v4.csv"),
        help="CSV template for blind manual scoring",
    )
    args = parser.parse_args()
    output_dir = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    scores_file = args.scores_file if args.scores_file.is_absolute() else ROOT / args.scores_file
    if args.rounds < 1:
        parser.error("--rounds must be at least 1")
    if args.max_requests is not None and args.max_requests < 1:
        parser.error("--max-requests must be at least 1")
    if args.request_gap_seconds < 0:
        parser.error("--request-gap-seconds cannot be negative")
    samples = json.loads(SAMPLES.read_text(encoding="utf-8"))
    if args.sample_id:
        unknown = set(args.sample_id) - {sample["id"] for sample in samples}
        if unknown:
            parser.error(f"unknown sample IDs: {', '.join(sorted(unknown))}")
        samples = [sample for sample in samples if sample["id"] in args.sample_id]
    providers = []
    if args.candidate:
        if args.model:
            parser.error("use --candidate or --model, not both")
        keys = {
            "gemini": settings.gemini_api_key,
            "openrouter": settings.openrouter_api_key,
            "anthropic": settings.anthropic_api_key,
        }
        for candidate in args.candidate:
            provider, separator, model = candidate.partition("=")
            if not separator or provider not in keys or not model.strip():
                parser.error(
                    "--candidate must be gemini=MODEL, openrouter=MODEL or anthropic=MODEL"
                )
            if args.live and not keys[provider].strip():
                parser.error(f"missing credentials for {provider}; no requests sent")
            providers.append((provider, model.strip()))
    elif settings.llm_provider == "openrouter" and settings.openrouter_api_key:
        models = args.model or [settings.llm_model]
        providers.extend(("openrouter", model) for model in models if model)
    if not args.candidate and settings.gemini_api_key and settings.llm_provider in ("gemini", ""):
        models = args.model or [settings.gemini_model]
        providers.extend(("gemini", model) for model in models)
    if (
        not args.candidate
        and settings.anthropic_api_key
        and settings.anthropic_model
        and settings.llm_provider in ("anthropic", "")
    ):
        providers.append(("anthropic", settings.anthropic_model))
    if not args.live:
        print(
            "Live calls skipped. Pass --live to send the fixed sample set to configured providers."
        )
        configured = [
            name
            for name, available in (
                ("Gemini", bool(settings.gemini_api_key)),
                ("Anthropic", bool(settings.anthropic_api_key and settings.anthropic_model)),
                ("OpenRouter", bool(settings.openrouter_api_key and settings.llm_model)),
            )
            if available
        ]
        print("Configured credentials:", ", ".join(configured) or "none")
        return 0
    if not providers:
        print(
            "No configured credentials for the selected provider; no requests sent.",
            file=sys.stderr,
        )
        return 2

    if output_dir.exists() and any(output_dir.iterdir()):
        parser.error(f"output directory is not empty; choose a fresh path: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    all_results = []
    model_key = {}
    manual = scores_file
    manual.parent.mkdir(parents=True, exist_ok=True)
    score_fields = [
        "sample_id",
        "model_alias",
        "round",
        "non_fabrication_1_3",
        "quote_accuracy_1_3",
        "usefulness_1_3",
        "notes",
    ]
    existing = (
        list(csv.DictReader(manual.open(encoding="utf-8", newline=""))) if manual.exists() else []
    )
    seen = {
        (row.get("sample_id"), row.get("model_alias"), row.get("round", "1")) for row in existing
    }
    for index, (provider, model) in enumerate(providers, start=1):
        for round_number in range(1, args.rounds + 1):
            for sample in samples:
                key = (sample["id"], f"model-{index}", str(round_number))
                if key not in seen:
                    existing.append(dict(zip(score_fields, [*key, "", "", "", ""])))
                    seen.add(key)
    with manual.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=score_fields)
        writer.writeheader()
        writer.writerows(existing)

    consecutive_429 = {}
    stopped_models = set()
    rows_by_model = {index: [] for index in range(1, len(providers) + 1)}
    previous_finished = {}
    for index, (provider, model) in enumerate(providers, start=1):
        model_key[f"model-{index}"] = {"provider": provider, "model": model}
    (output_dir / "model_key.json").write_text(
        json.dumps(model_key, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    evaluation_jobs = limit_evaluation_jobs(
        list(iter_evaluation_jobs(providers, samples, args.rounds)), args.max_requests
    )
    (output_dir / "run_config.json").write_text(
        json.dumps(
            {
                "prompt_version": PROMPT_VERSION,
                "models": [
                    {"alias": f"model-{index}", "provider": provider, "model": model}
                    for index, (provider, model) in enumerate(providers, start=1)
                ],
                "sample_ids": [sample["id"] for sample in samples],
                "rounds": args.rounds,
                "planned_request_count": len(evaluation_jobs),
                "max_requests": args.max_requests,
                "timeout_seconds": settings.llm_timeout_seconds,
                "max_output_tokens": settings.llm_max_output_tokens,
                "openrouter_output_mode": settings.openrouter_output_mode,
                "openrouter_reasoning": settings.openrouter_reasoning,
                "gemini_thinking_level": settings.gemini_thinking_level,
                "validation": "production prepare_context + validate_output",
                "request_gap_seconds": args.request_gap_seconds,
                "dispatch_order": "round-robin by sample_id",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    for index, provider, model, round_number, sample in evaluation_jobs:
        model_alias = f"model-{index}"
        if model_alias in stopped_models:
            continue
        snapshot = build_snapshot(sample, provider, model)
        if provider in previous_finished:
            time.sleep(
                max(
                    0,
                    args.request_gap_seconds - (time.perf_counter() - previous_finished[provider]),
                )
            )
        started = time.perf_counter()
        diagnostics = {}
        row = {
            "id": sample["id"],
            "model_alias": model_alias,
            "provider": provider,
            "model": model,
            "round": round_number,
        }
        valid_json = False
        failure_stage = "input_safety"
        try:
            prepared = prepare_context(snapshot)
            failure_stage = "provider_or_response_parse"
            data, returned_model, token_usage = _generate(
                prepared.payload, include_usage=True, diagnostics=diagnostics
            )
            valid_json = True
            failure_stage = "brief_validation"
            brief = validate_output(data, prepared)
            output_chars = len(json.dumps(brief, ensure_ascii=False))
            row.update(
                {
                    "valid_json": True,
                    "valid_brief": True,
                    "brief": brief,
                    "model": returned_model,
                    "output_chars": output_chars,
                    "output_tokens_estimate": math.ceil(output_chars / 4),
                    "input_tokens": token_usage.get("input_tokens"),
                    "output_tokens": token_usage.get("output_tokens"),
                }
            )
        except Exception as exc:  # Store provider diagnostics, never request headers.
            response = getattr(exc, "response", None)
            row.update(
                {
                    "valid_json": valid_json,
                    "valid_brief": False,
                    "error_type": type(exc).__name__,
                    "failure_stage": failure_stage,
                    "http_status": diagnostics.get("http_status")
                    or getattr(response, "status_code", None),
                }
            )
            if diagnostics.get("raw_response_body"):
                row["raw_response_body"] = diagnostics["raw_response_body"]
            if isinstance(exc, ValueError) and re.fullmatch(r"[A-Z_]{3,80}", str(exc)):
                row["error_code"] = str(exc)
        for field in (
            "finish_reason",
            "response_model",
            "choice_count",
            "message_fields",
            "content_type",
            "reasoning_present",
            "reasoning_tokens",
        ):
            if field in diagnostics:
                row[field] = diagnostics[field]
        if row.get("valid_brief"):
            comment = sample["text"]
            row["quotes_match"] = all(
                item["quote"] in comment for item in row["brief"]["observed_evidence"]
            ) and all(item["quote"] in comment for item in row["brief"]["matched_policy_clauses"])
            explanatory_text = "\n".join(
                [
                    row["brief"]["summary"],
                    row["brief"]["ai_assessment"],
                    *[e["explanation"] for e in row["brief"]["observed_evidence"]],
                    *[e["explanation"] for e in row["brief"]["matched_policy_clauses"]],
                    *row["brief"]["points_to_check"],
                ]
            )
            row["has_vietnamese"] = bool(
                re.search(
                    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
                    explanatory_text,
                    re.IGNORECASE,
                )
            )
        row["latency_s"] = round(time.perf_counter() - started, 3)
        rows_by_model[index].append(row)
        all_results.append(row)
        should_stop_model = update_429_streak(
            model_alias, row.get("http_status"), consecutive_429, stopped_models
        )
        result_label = (
            "valid"
            if row.get("valid_brief")
            else f"error={row.get('error_type')} http={row.get('http_status') or 'n/a'}"
        )
        print(
            f"[{model_alias} {round_number}/{sample['id']}] {result_label} {row['latency_s']:.2f}s",
            flush=True,
        )
        previous_finished[provider] = time.perf_counter()
        (output_dir / "all_results.json").write_text(
            json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        slug = "".join(c if c.isalnum() or c in "-_." else "_" for c in f"{provider}-{model}")
        (output_dir / f"{slug}.json").write_text(
            json.dumps(rows_by_model[index], ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if should_stop_model:
            print(
                f"Stopping {model_alias} after 3 consecutive HTTP 429 responses; "
                "continuing other models. Partial results were saved.",
                flush=True,
            )

    (output_dir / "all_results.json").write_text(
        json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "model_key.json").write_text(
        json.dumps(model_key, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"{'model_alias':40} {'p50':>8} {'p95':>8} {'valid':>8}")
    for index, (provider, requested_model) in enumerate(providers, start=1):
        rows = [
            r
            for r in all_results
            if r["provider"] == provider and r["model_alias"] == f"model-{index}"
        ]
        if not rows:
            print(f"{'model-' + str(index):40} {'N/A':>8} {'N/A':>8} {'0/0':>8}")
            continue
        times = sorted(r["latency_s"] for r in rows)
        p95 = times[min(int(0.95 * len(times)), len(times) - 1)]
        valid = sum(r["valid_brief"] for r in rows)
        print(
            f"{'model-' + str(index):40} {statistics.median(times):7.2f}s {p95:7.2f}s {valid}/{len(rows)}"
        )
    print(f"Manual scoring template: {manual}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
