# LLM Moderator Brief evaluation - preliminary

## Results

- Prompt updated to `moderator-brief-v3`: missing or null toxicity scores must be stated as unavailable, never inferred, in `ai_assessment` and `points_to_check`. Prompt v2 remains supported for already queued jobs.
- Optional cross-provider fallback is implemented through `LLM_FALLBACK_PROVIDER` and `LLM_FALLBACK_MODEL`; it stays disabled unless a distinct provider, model, and matching API key are configured. Fallback attempts count against provider call quotas and save the actual provider/model used.
- Schema review: `Brief` has six required fields; `suggested_action` is constrained to `APPROVE`, `HIDE`, or `REQUEST_MORE_REVIEW`; `validate_brief()` checks quote substrings and supplied clause IDs.
- No live model comparison was run: no Gemini or Anthropic credentials are configured in this environment. The evaluation script requires an explicit `--live` option before sending samples to a provider.
- No timing run or Locust load run was captured: local API/worker services were not listening. Locust is not installed in the project environment.
- Read-only SQLite query plan: brief recovery uses `ix_brief_jobs_status`. The comment analysis query could not run because the configured local database schema lacks `comments.analysis_next_attempt`; migration `007_analysis_recovery` exists in the repository. No index change was made without a working plan measurement.
- Static contract review: F01 accepts `POST /api/comments`, requires an `Idempotency-Key` header, and returns the existing comment or 409 if the key is reused for different content. F02 case responses include `brief`. F04 validates exactly six ML labels. F09 stores nullable prediction scores. F10 has the six required fields and validates comment quote substrings and supplied clause IDs. These were not exercised end to end because Python dependencies are unavailable.
- The plan's example uses `/decide`; the implemented decision route is `/api/cases/{case_id}/decision`. F03 and F05-F08 and end-to-end state transitions still need runtime checks.

## Artifacts

- `brief_samples.json`: 10 fixed samples, including a null-score case.
- `brief_scores.csv`: blank manual score sheet with two masked model columns.
- `brief_timing.txt`: timing capture status and enablement instructions.
- `brief_results/`: generated after API credentials are configured and `python scripts/evaluate_briefs.py --live` is run.
- Provider token counts are not returned by the current adapter; results include a rough output-token estimate based on output character count.

## Run commands

```powershell
$env:BRIEF_TIMING_ENABLED = 'true'
python scripts/evaluate_briefs.py --live
python scripts/explain_brief_query.py
locust -f evaluation/locustfile.py --host http://localhost:8000 --users 5 --spawn-rate 1 --run-time 60s
```

Use a disposable local database for the Locust run. The load script creates test accounts and submits comments.
