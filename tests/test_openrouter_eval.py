import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from backend import jobs
from backend.config import settings
from backend.llm_safety import SafetyError, prepare_context, validate_output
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
            "openrouter_output_mode": settings.openrouter_output_mode,
            "openrouter_reasoning": settings.openrouter_reasoning,
            "client": jobs.httpx.Client,
        }

    def tearDown(self):
        settings.openrouter_api_key = self.original["openrouter_api_key"]
        settings.llm_max_output_tokens = self.original["llm_max_output_tokens"]
        settings.llm_provider = self.original["llm_provider"]
        settings.llm_model = self.original["llm_model"]
        settings.openrouter_output_mode = self.original["openrouter_output_mode"]
        settings.openrouter_reasoning = self.original["openrouter_reasoning"]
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
        self.assertEqual(json.loads(calls[0].content)["response_format"]["type"], "json_schema")

    def test_free_model_tool_output_crosses_production_safety_boundary(self):
        snapshot = _snapshot()
        snapshot["metadata"]["generation"]["model"] = "nvidia/nemotron-3.5-lightning:free"
        prepared = prepare_context(snapshot)
        response = {
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "type": "function",
                                "function": {
                                    "name": "moderator_brief",
                                    "arguments": json.dumps(_brief()),
                                },
                            }
                        ],
                    },
                }
            ]
        }
        calls = _mock_openrouter(response)
        settings.openrouter_output_mode = "tool"
        settings.openrouter_reasoning = "disabled"
        data, _ = jobs._generate(prepared.payload)
        self.assertEqual(validate_output(data, prepared), _brief())
        payload = json.loads(calls[0].content)
        self.assertNotIn("response_format", payload)
        self.assertEqual(payload["tool_choice"]["function"]["name"], "moderator_brief")
        self.assertEqual(payload["reasoning"], {"enabled": False})
        data["suggested_action"] = "HIDE"
        with self.assertRaises(SafetyError):
            validate_output(data, prepared)

    def test_tool_parser_rejects_wrong_multiple_and_truncated_calls(self):
        call = {
            "type": "function",
            "function": {
                "name": "moderator_brief",
                "arguments": json.dumps(_brief()),
            },
        }
        for finish, calls in (
            ("tool_calls", []),
            ("tool_calls", [call, call]),
            ("length", [call]),
            ("error", [call]),
            (
                "tool_calls",
                [
                    {
                        "type": "function",
                        "function": {
                            "name": "delete_comment",
                            "arguments": "{}",
                        },
                    }
                ],
            ),
        ):
            with self.subTest(finish=finish, calls=len(calls)):
                with self.assertRaisesRegex(ValueError, "LLM_INCOMPLETE_RESPONSE"):
                    jobs._parse_openrouter_result(
                        {
                            "choices": [
                                {
                                    "finish_reason": finish,
                                    "message": {"tool_calls": calls},
                                }
                            ]
                        },
                        output_mode="tool",
                    )

    def test_valid_json_from_truncated_response_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "LLM_INCOMPLETE_RESPONSE"):
            jobs._parse_openrouter_result(
                {
                    "choices": [
                        {"finish_reason": "length", "message": {"content": json.dumps(_brief())}}
                    ]
                }
            )

    def test_invalid_tool_brief_uses_configured_gemini_fallback(self):
        calls = []

        def handler(request):
            calls.append(request)
            if request.url.path.endswith("/chat/completions"):
                invalid = _brief() | {"suggested_action": "HIDE"}
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "finish_reason": "tool_calls",
                                "message": {
                                    "tool_calls": [
                                        {
                                            "type": "function",
                                            "function": {
                                                "name": "moderator_brief",
                                                "arguments": json.dumps(invalid),
                                            },
                                        }
                                    ]
                                },
                            }
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {"parts": [{"text": json.dumps(_brief())}]},
                        }
                    ]
                },
            )

        with (
            patch.multiple(
                settings,
                openrouter_api_key="fake-primary",
                gemini_api_key="fake-fallback",
                openrouter_output_mode="tool",
                llm_fallback_provider="gemini",
                llm_fallback_model="test-fallback",
            ),
            patch.object(
                jobs.httpx,
                "Client",
                lambda **kw: HttpClient(transport=httpx.MockTransport(handler), **kw),
            ),
        ):
            snapshot = _snapshot()
            result, model = jobs.generate(snapshot)
        self.assertEqual(result, _brief())
        self.assertEqual(model, "test-fallback")
        self.assertEqual(len(calls), 2)
        self.assertEqual(snapshot["metadata"]["generation_used"]["provider"], "gemini")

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

    def test_same_openrouter_provider_falls_back_to_second_model(self):
        for failure in ("http", "timeout", "schema", "evidence"):
            with self.subTest(failure=failure):
                calls = []

                def handler(request):
                    payload = json.loads(request.content)
                    calls.append(payload["model"])
                    if len(calls) == 1:
                        if failure == "http":
                            return httpx.Response(503)
                        if failure == "timeout":
                            raise httpx.ReadTimeout("fixture timeout", request=request)
                        invalid = {"summary": "incomplete"}
                        if failure == "evidence":
                            invalid = {
                                **_brief(),
                                "observed_evidence": [
                                    {"quote": "invented quote", "explanation": "Invalid."}
                                ],
                            }
                        content = invalid
                    else:
                        content = _brief()
                    return httpx.Response(
                        200,
                        json={
                            "model": payload["model"],
                            "choices": [
                                {
                                    "finish_reason": "stop",
                                    "message": {"content": json.dumps(content)},
                                }
                            ],
                        },
                    )

                with (
                    patch.multiple(
                        settings,
                        openrouter_api_key="fixture-key",
                        openrouter_output_mode="json_schema",
                        llm_fallback_provider="openrouter",
                        llm_fallback_model="fixture/fallback",
                    ),
                    patch.object(
                        jobs.httpx,
                        "Client",
                        lambda **kw: HttpClient(transport=httpx.MockTransport(handler), **kw),
                    ),
                    patch.object(jobs, "alert_fallback_used") as alert,
                ):
                    snapshot = _snapshot()
                    original = snapshot["metadata"]["generation"].copy()
                    result, model = jobs.generate(snapshot)
                self.assertEqual(result, _brief())
                self.assertEqual(calls, [original["model"], "fixture/fallback"])
                self.assertEqual(model, "fixture/fallback")
                self.assertEqual(snapshot["metadata"]["generation"], original)
                self.assertEqual(
                    snapshot["metadata"]["generation_used"],
                    {
                        "provider": "openrouter",
                        "model": "fixture/fallback",
                    },
                )
                alert.assert_called_once_with("openrouter", "openrouter")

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

    def test_mixed_provider_evaluation_uses_production_privacy_and_validation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            samples = root / "samples.json"
            samples.write_text(
                json.dumps(
                    [
                        {
                            "id": "privacy",
                            "text": "Contact test@example.test",
                            "scores": None,
                        }
                    ]
                ),
                encoding="utf-8",
            )
            captured = []

            def provider(snapshot, include_usage=False, diagnostics=None):
                captured.append(snapshot)
                result = _brief()
                result["observed_evidence"] = [
                    {
                        "quote": "fabricated evidence",
                        "explanation": "Not in the comment.",
                    }
                ]
                return result, snapshot["metadata"]["generation"]["model"], {}

            with (
                patch.object(settings, "openrouter_api_key", "fake-key"),
                patch.object(settings, "gemini_api_key", "fake-key"),
                patch.object(evaluate_briefs, "SAMPLES", samples),
                patch.object(evaluate_briefs, "_generate", provider),
                patch(
                    "sys.argv",
                    [
                        "evaluate_briefs",
                        "--live",
                        "--candidate",
                        "gemini=test-model",
                        "--candidate",
                        "openrouter=test/model:free",
                        "--output-dir",
                        str(root / "results"),
                        "--scores-file",
                        str(root / "scores.csv"),
                    ],
                ),
            ):
                self.assertEqual(evaluate_briefs.main(), 0)
            self.assertEqual(len(captured), 2)
            for snapshot in captured:
                self.assertNotIn("test@example.test", json.dumps(snapshot))
                self.assertIn("[PRIVATE_EMAIL_1]", snapshot["text"])
            rows = json.loads((root / "results/all_results.json").read_text(encoding="utf-8"))
            self.assertEqual([row["provider"] for row in rows], ["gemini", "openrouter"])
            self.assertTrue(all(row["valid_json"] and not row["valid_brief"] for row in rows))
            self.assertTrue(all(row["error_code"] == "LLM_OUTPUT_REJECTED" for row in rows))
