# Fallback follow-up — 2026-12-01

Tier A/B automated fallback cases used the isolated test database and local fake LLM endpoint. The C-lite live attempts are recorded in the final section below.

## F6c and F7b observations

| Scenario | Final status | Error | Attempts | Stored provider/model | Brief result | Fake provider calls |
|---|---|---|---:|---|---|---|
| F6c — schema-invalid OpenRouter response with mismatched response model | `FAILED` | `GENERATION_CONFIG_UNPINNED` | 2 | `openrouter` / `fake/openrouter-model` | none | OpenRouter 1, Gemini 0 |
| F7b — primary HTTP 503; fallback returns schema-invalid brief | `FAILED` | `BRIEF_VALIDATION_FAILED` | 3 | `gemini` / `fake-fallback` | none | OpenRouter 1, Gemini 3 |

F7b did not reproduce the predicted `GENERATION_CONFIG_UNPINNED`: the first job attempt used OpenRouter, then fallback generation persisted Gemini and `fake-fallback` in the snapshot/job. The following attempts stayed pinned to Gemini and ended after three schema validation failures. The prediction remains in `fallback_criteria.md` as requested.

## Full automated fallback suite

Command: `python -m pytest -m fallback_case -q` using the repository `.venv`.

Result: **52 passed, 0 failed, 499 deselected** in 161.37 seconds. Pytest reported two environment warnings: the installed Starlette/httpx deprecation and inability to write the pytest cache under `.cache`.

## SIGKILL worker recovery

Docker Desktop was launched, but its daemon did not become available: `docker info` could not connect to `//./pipe/docker_engine`, and `com.docker.service` remained stopped. Retrying the integration test with `-m integration` failed during fixture setup because the local fault-injection service at `127.0.0.1:19001` refused the connection. The test body never reached the worker `SIGKILL`; recovery remains unverified.


## Full suite rerun (2026-12-01)

Command: `python -m pytest -q` from the repository `.venv`. Result: **262 passed, 8 failed, 10 skipped, 271 deselected**, plus 2 passing subtests, in 671.80 seconds. The default pytest configuration deselects integration tests. The eight failures are in `tests/test_account_migration.py`: six expect Alembic head `010` while this checkout upgrades to `011`; two legacy upgrade cases fail when revision `011` attempts to create `ix_brief_jobs_updated` because the seeded database lacks `brief_jobs`.

F6c and F7b passed in this suite with the recorded outcomes above. CSV run ID `fallback-20261201T102536-259d3cf6` (run started `2026-12-01T10:25:36+07:00`) has 33 fallback scenario rows and is marked `is_latest_run=true`; older rows retain blank timestamps and `legacy-unknown` IDs where their original run metadata was unavailable.

### SIGKILL integration retry

Docker Desktop was launched, but Windows would not open `com.docker.service` (service is stopped) and the Docker Engine named pipe remained absent. The targeted worker-kill integration test failed during setup with `httpx.ConnectError` to `127.0.0.1:19001`; it did not reach the worker kill. SIGKILL recovery remains unverified.

## Corrective migration and rerun (2026-12-01)

The six old migration assertions were stale because the checkout's Alembic head had advanced from `010` to `011`. The other two failures were caused directly by revision `011`: its SQLite path attempted to add `ix_brief_jobs_updated` without checking that legacy schemas contained `brief_jobs`. Revision `011` now checks that each indexed table and column exists before creating its index. The regular migrated schema still gets the `brief_jobs.updated` index; legacy schemas without that table can complete the upgrade. The two legacy tests now assert head `011` and complete successfully.

Focused command: `python -m pytest -q tests/test_account_migration.py tests/test_llm_fallback_job_pipeline.py::test_f15_internal_fallback_rate_limit_stops_before_second_provider tests/test_llm_fallback_job_pipeline.py::test_f16_global_lease_has_no_budget_for_two_long_provider_calls` — **11 passed**.

Full command: `python -m pytest -q` — **272 passed, 0 failed, 10 skipped, 273 deselected, 3 warnings, 2 subtests passed** in 572.28 seconds. The deselected tests include the two `live` tests; integration tests remain deselected by default.

F15 confirms that when the primary provider fails and the internal minute limiter blocks the fallback admission, the job becomes `FAILED` with `LLM_RESOURCE_LIMIT` after one attempt; OpenRouter was called once and Gemini zero times. F16 reads the fixed-expiry, non-renewing `guardrails.lease`: at a 75-second request timeout it reserves 120 seconds while the sequential primary-plus-fallback timeout budget is 150 seconds. At the configured 60-second timeout, the lease has exactly zero margin for two 60-second calls, before overhead.

The latest CSV run is `fallback-20261201T110508-01722459` (`2026-12-01T11:05:08+07:00`), with 35 rows marked latest: 12 Tier A and 23 Tier B. Its `tier` column is last to preserve the established schema; `run_id`, `timestamp`, and `is_latest_run` identify the run. The two new F15/F16 rows include their design gaps.

Seven saved `.log` files under `evaluation/` were scanned for API-key prefixes (`sk-or-`, `sk-ant-`, `AIza`), non-redacted bearer values, and `user_id`: zero matches. The full-suite rerun itself was captured in the command session rather than saved as a separate log. No provider API was called during the Tier A/B run.

Tier C-lite tests are in `tests/live/test_fallback_live.py`. They require explicit marker selection and `RUN_LIVE_FALLBACK=1`, use `JOB_MAX_ATTEMPTS=1`, and record only sanitized outcome metadata. They were run as detailed below. A non-disclosing check confirmed `.env` contains a nonempty `GEMINI_API_KEY`; comparing its value in memory against all seven saved logs found no exact match. The AI Studio quota page could not be inspected because it redirected to Google sign-in, which the browser tool cannot access. C1's one real Gemini request remains pending the user's quota check and explicit approval.

## C-lite live run (2026-12-01)

The user authorized C1/C2. Command: `RUN_LIVE_FALLBACK=1 python -m pytest -o addopts= -m live tests/live/test_fallback_live.py -q`; the actual Gemini key was passed to the child test process from `.env` without printing it. **2 passed** in 4.60 seconds; no retry was made.

| Case | Result | Attempts | Job result | Brief | Requests |
|---|---|---:|---|---|---|
| C1: invalid OpenRouter key, configured Gemini fallback, sample s10 | pytest passed (outcome captured) | 1 | `FAILED / LLM_API_UNAVAILABLE` | none returned; no brief to assess | OpenRouter 1, Gemini fallback attempted 1 |
| C2: invalid test-generated keys for both providers | pytest passed (expected failure path) | 1 | `FAILED / LLM_API_UNAVAILABLE` | none | OpenRouter 1, Gemini 1 |

The app intentionally exposes only the generic error, so C1 does not identify whether Gemini failed due to quota, credentials, model availability, or another HTTP failure. Do not infer a 429. The `.env` key presence check was non-disclosing; no exact key match was found in saved logs. The sanitized pytest output is `evaluation/fallback_live.log`, and the two CSV rows use run ID `fallback-20261201T112438-bc1d2253`. The AI Studio quota page redirected to Google sign-in and could not be checked from this session. C1's Gemini response was unsuccessful, so live fallback recovery remains unproven.


## Design-gap disposition

The remaining F6/F6b behavior, F15 rate-limit behavior, and F16 lease sizing are documented recommendations; no fallback-runtime fix was made in `backend/jobs.py`. Keep invalid-output behavior explicit in acceptance criteria, decide whether `LLM_RESOURCE_LIMIT` after a primary failure should be retryable, and size/renew the global lease to cover the total attempt budget (both provider calls plus overhead). The 011 migration guard is a separate production fix, verified on a full migrated schema and minimal legacy schemas.
