"""Build a sanitized, offline evidence snapshot. Never read credentials or user content."""

import hashlib
import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "data" / "evidence.json"


def read_json(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def main():
    paths = {
        "baseline": "artifacts/current/manifest.json",
        "minilm": "artifacts/minilm-v1/minilm-v1/manifest.json",
        "protocol": "evaluation/data_protocol.json",
        "load_before": "logs/evaluation/live-load-20261127/result.json",
        "load_after": "logs/evaluation/live-load-fix-20261127/result.json",
        "unit": "logs/evaluation/requirements-review-20261128/final.xml",
        "focused": "logs/evaluation/requirements-review-20261128/final-safety.xml",
        "llm_live": "logs/evaluation/requirements-review-20261128/live-safety.json",
        "llm_diagnostic": "logs/evaluation/requirements-review-20261128/live-diagnostic.json",
        "load_report": "docs/reports/TOI_UU_HIEU_NANG_100_NGUOI_DUNG_2026-11-28.md",
        "safety_report": "docs/reports/LLM_SAFETY_REVIEW_2026-11-28.md",
    }
    evidence = {
        "compiled_on": "2026-12-01",
        "timezone": "Asia/Bangkok",
        "report_source_revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "notice": "Historical runs, not rerun for report. Missing evidence remains missing.",
        "sources": {},
        "models": {},
        "load": {},
        "tests": {},
    }
    for name, path in paths.items():
        raw = (ROOT / path).read_bytes()
        evidence["sources"][name] = {
            "path": path,
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    for name in ("baseline", "minilm"):
        manifest = read_json(paths[name])
        allowed = [
            "model_version",
            "threshold_version",
            "mode",
            "validation",
            "test",
            "split_sizes",
            "split_sha256",
            "architecture",
            "parameters",
            "weights_mb",
        ]
        evidence["models"][name] = {k: manifest[k] for k in allowed if k in manifest}
    protocol = read_json(paths["protocol"])
    evidence["protocol"] = {
        "version": protocol["protocol_version"],
        "clean_splits": protocol["splits"]["clean"],
        "note": "Clean dataset files were absent during report preparation.",
    }
    for phase in ("before", "after"):
        result = read_json(paths["load_" + phase])
        evidence["load"][phase] = {
            k: result[k]
            for k in [
                "users",
                "seconds",
                "elapsed_s",
                "metrics",
                "error_rate",
                "transport_or_5xx",
                "routing",
                "scheduler_lag_p95_ms",
                "halted_early",
            ]
        }
    for name in ("unit", "focused"):
        suite = next(ET.parse(ROOT / paths[name]).getroot().iter("testsuite"))
        evidence["tests"][name] = {
            k: suite.attrib[k]
            for k in ["tests", "errors", "failures", "skipped", "time", "timestamp"]
        }
    # Only outcome counts and timings; exclude prompts, responses and account identifiers.
    live = read_json(paths["llm_live"])
    evidence["llm"] = {
        "provider": live["provider"],
        "model": live["model"],
        "prompt_version": live["prompt_version"],
        "http_attempts": 6,
        "ready": 4,
        "adapter_errors": 1,
        "http_503": 1,
        "blocked_before_http": 1,
        "ready_latency_ms": [
            case["elapsed_ms"] for case in live["cases"] if case["outcome"] == "READY"
        ],
        "note": "Counts include the one diagnostic HTTP 503; not a suitability estimate.",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved sanitized snapshot: {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
