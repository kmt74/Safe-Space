# Fallback test acceptance criteria (updated 2026-12-02)

These criteria replace the previous baseline that intentionally expected invalid primary output to skip fallback. Every provider attempt must produce a parsed, schema-valid brief that passes `validate_brief()` before it is accepted.

| Criterion | Pass condition |
|---|---|
| P1 ? Primary success | F0 produces one valid primary brief, zero fallback calls, and `READY`. |
| P2 ? Provider failure fallback | Timeout, connection failure, HTTP 401/403/404/429/5xx, missing primary credentials/configuration, empty/truncated/malformed output, missing response fields, schema/brief validation failure, and provider-scoped internal budget exhaustion invoke the configured fallback in the same job attempt. |
| P3 ? Validated fallback | Fallback output passes the same `validate_brief()` checks; only then does the job become `READY`. |
| P4 ? Failed fallback and retry | If both providers fail, the job retains its original primary provider/model/snapshot pin, has no brief result, retries from primary on the next attempt, and becomes `FAILED` at the attempt limit with a safe error code. |
| P5 ? Persistence and idempotency | A successful job records the actual provider/model in job fields and `snapshot.metadata.generation_used`, while `snapshot.metadata.generation` remains pinned to primary. Exactly one brief is stored. |
| P6 ? Worker recovery | An expired `RUNNING` lease is recovered by dispatcher without duplicate job/result. |
| P7 ? Safe diagnostics | Logs and public errors contain no API key, bearer token, comment text, or user ID. |
| P8 ? Moderator continuity | For `RETRY` and `FAILED` brief states, moderator can fetch the case and submit a decision. |
| F14 ? Fallback unavailable | Primary failure with fallback disabled or missing fallback key makes no fallback request, records `FALLBACK_NOT_CONFIGURED`, and reports the provider failure safely. |
| F15 ? Fallback budget exhausted | When the primary fails and the fallback provider's internal budget is exhausted, each job attempt starts at primary and ends in `RETRY` until the attempt limit, then `FAILED`. |
| F16 ? Lease per provider call | Each provider call obtains its own lease with TTL at least request timeout + 30 seconds; the primary lease is released before fallback admission. |

Automated tests use an isolated database and local fake provider endpoint. Live-provider calls are separate and require explicit authorization.
