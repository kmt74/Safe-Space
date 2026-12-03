# Fallback implementation follow-up ? 2026-12-02

Updated `backend/jobs.py` so each job attempt calls the pinned primary first and then the configured fallback for provider errors and invalid output. Provider-specific budgets and leases are evaluated separately. Both outputs pass `validate_brief()`. Failed attempts keep the primary pin; actual provider/model are persisted only when a valid brief succeeds. Fallback budget exhaustion is retried until the job attempt limit. Shared guardrails unavailability remains a retryable infrastructure error rather than a model-provider fallback event.

The prior acceptance criteria that described invalid-output behavior as an intentional baseline were replaced in `fallback_criteria.md`. Existing historical observations in `fallback_followup_20261201.md` remain unchanged.

## Verification

- `python -m pytest -m fallback_case -q`: **54 passed, 2 skipped, 501 deselected** in 205.94 seconds.
- `python -m pytest tests/test_gemini.py tests/test_admin_alerts.py -q`: **14 passed** in 31.62 seconds.
- `python -m compileall -q backend migrations/versions/012_admin_alerts.py`: passed.
- `git diff --check`: passed.

Pytest emitted the known Starlette/httpx deprecation and pytest-cache permission warnings. No live provider API was called.
