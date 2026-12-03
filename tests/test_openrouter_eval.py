import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from backend import jobs
from backend.config import settings
from scripts import evaluate_briefs
from scripts.evaluate_briefs import iter_evaluation_jobs, limit_evaluation_jobs, update_429_streak

HttpClient = httpx.Client


def _snapshot():
    return {
        "text": "Hello world",
        "scores": None,
        "policy": {"clauses": []},
        "metadata": {
            "generation": {
                "provider": "openrouter",
                "model": "baidu/ernie-5.5-flash-preview:free",
                "prompt_version": "moderator-brief-v3-safety",
            }
        },
    }


def _brief():
    return {
        "summary": "A neutral greeting.",
        "observed_evidence": [],
        "ai_assessment": "No violation is apparent.",
        "matched_policy_clauses": [],
        "suggested_action": "APPROVE",
        "points_to_check": [],
    }


def _mock_openrouter(response_body, *, status=200, api_key="test-api-key"):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, json=response_body)

    settings.openrouter_api_key = api_key
    jobs.httpx.Client = lambda **kwargs: HttpClient(
        transport=httpx.MockTransport(handler), **kwargs
    )
    return calls


class OpenRouterEvalTests(unittest.TestCase):
    def setUp(self):
        self.original = {
            "openrouter_api_key": settings.openrouter_api_key,
            "llm_max_output_tokens": settings.llm_max_output_tokens,
            "llm_provider": settings.llm_provider,
            "llm_model": settings.llm_model,
            "client": jobs.httpx.Client,
        }

    def tearDown(self):
        settings.openrouter_api_key = self.original["openrouter_api_key"]
        settings.llm_max_output_tokens = self.original["llm_max_output_tokens"]
        settings.llm_provider = self.original["llm_provider"]
        settings.llm_model = self.original["llm_model"]
        jobs.httpx.Client = self.original["client"]

    def test_parser_accepts_json_string_and_records_finish_reason(self):
        body = {
            "model": "baidu/ernie-5.5-flash-preview:free",
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": json.dumps(_brief())},
                }
            ],
            "usage": {
                "prompt_tokens": 20,
                "completion_tokens": 140,
                "completion_tokens_details": {"reasoning_tokens": 70},
            },
        }
        calls = _mock_openrouter(body)
        settings.llm_max_output_tokens = 4096
        diagnostics = {}

        data, model, usage = jobs._generate(
            _snapshot(), include_usage=True, diagnostics=diagnostics
        )

        self.assertEqual(data, _brief())
        self.assertEqual(model, body["model"])
        self.assertEqual(usage["output_tokens"], 140)
        self.assertEqual(diagnostics["finish_reason"], "stop")
        self.assertEqual(diagnostics["reasoning_tokens"], 70)
        self.assertEqual(json.loads(calls[0].content)["max_tokens"], 4096)

    def test_missing_content_records_safe_body_and_finish_reason(self):
        api_key = "sk-or-v1-test-secret-value"
        body = {
            "model": "baidu/ernie-5.5-flash-preview:free",
            "choices": [
                {
                    "finish_reason": "length",
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "reasoning": f"hidden {api_key}",
                    },
                }
            ],
        }
        _mock_openrouter(body, api_key=api_key)
        diagnostics = {}

        with self.assertRaisesRegex(ValueError, "LLM_INCOMPLETE_RESPONSE"):
            jobs._generate(_snapshot(), diagnostics=diagnostics)

        self.assertEqual(diagnostics["finish_reason"], "length")
        self.assertTrue(diagnostics["reasoning_present"])
        self.assertNotIn(api_key, diagnostics["raw_response_body"])
        self.assertIn("[REDACTED]", diagnostics["raw_response_body"])

    def test_parser_handles_fenced_and_block_content(self):
        contents = [
            "```json\n" + json.dumps(_brief()) + "\n```",
            [{"type": "text", "text": json.dumps(_brief())}],
        ]
        for content in contents:
            with self.subTest(content_type=type(content).__name__):
                result = {"choices": [{"finish_reason": "stop", "message": {"content": content}}]}
                self.assertEqual(jobs._parse_openrouter_result(result), _brief())

    def test_evaluation_jobs_are_interleaved_by_sample(self):
        providers = [("openrouter", "model-a"), ("openrouter", "model-b")]
        samples = [{"id": "s01"}, {"id": "s02"}]
        jobs_in_order = list(iter_evaluation_jobs(providers, samples, rounds=1))

        self.assertEqual(
            [(job[0], job[4]["id"]) for job in jobs_in_order],
            [(1, "s01"), (2, "s01"), (1, "s02"), (2, "s02")],
        )

    def test_max_request_cap_selects_prefix_of_interleaved_jobs(self):
        providers = [("openrouter", f"model-{index}") for index in range(1, 6)]
        samples = [{"id": f"s{index:02d}"} for index in range(1, 11)]
        planned = list(iter_evaluation_jobs(providers, samples, rounds=1))

        capped = limit_evaluation_jobs(planned, max_requests=17)

        self.assertEqual(len(capped), 17)
        self.assertEqual(capped[-1][4]["id"], "s04")
        self.assertEqual(capped[-1][0], 2)

    def test_three_429s_stop_only_the_affected_model(self):
        counts = {}
        stopped = set()
        self.assertFalse(update_429_streak("model-1", 429, counts, stopped))
        self.assertFalse(update_429_streak("model-1", 429, counts, stopped))
        self.assertTrue(update_429_streak("model-1", 429, counts, stopped))
        self.assertEqual(stopped, {"model-1"})
        self.assertFalse(update_429_streak("model-2", 200, counts, stopped))
        self.assertNotIn("model-2", stopped)

    def test_evaluator_saves_error_body_without_request_headers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            samples_path = temp_path / "samples.json"
            samples_path.write_text(
                json.dumps([{"id": "s01", "text": "Hello world", "scores": None}]),
                encoding="utf-8",
            )
            output_path = temp_path / "results"
            score_path = temp_path / "scores.csv"
            settings.llm_provider = "openrouter"
            settings.openrouter_api_key = "test-key"

            def incomplete_response(snapshot, include_usage=False, diagnostics=None):
                diagnostics.update(
                    {
                        "http_status": 200,
                        "finish_reason": "length",
                        "raw_response_body": '{"choices":[],"finish_reason":"length"}',
                    }
                )
                raise ValueError("LLM_INCOMPLETE_RESPONSE")

            with (
                patch.object(evaluate_briefs, "SAMPLES", samples_path),
                patch.object(evaluate_briefs, "_generate", incomplete_response),
                patch(
                    "sys.argv",
                    [
                        "evaluate_briefs",
                        "--live",
                        "--model",
                        "baidu/ernie-5.5-flash-preview:free",
                        "--output-dir",
                        str(output_path),
                        "--scores-file",
                        str(score_path),
                    ],
                ),
            ):
                self.assertEqual(evaluate_briefs.main(), 0)

            row = json.loads((output_path / "all_results.json").read_text(encoding="utf-8"))[0]
            self.assertEqual(row["failure_stage"], "provider_or_response_parse")
            self.assertEqual(row["finish_reason"], "length")
            self.assertIn("raw_response_body", row)
            self.assertNotIn("Authorization", row)
            run_config = json.loads((output_path / "run_config.json").read_text(encoding="utf-8"))
            self.assertEqual(run_config["dispatch_order"], "round-robin by sample_id")
