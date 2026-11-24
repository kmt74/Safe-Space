# Database release checklist

Complete on an isolated clone/staging environment for every schema or database release. Record the run URL/ID, operator, UTC time, code revision, database engine/version, old/new Alembic revision, backup artifact ID, and PASS/FAIL evidence. Never run destructive verification against a user database.

| Gate | Evidence required | Result |
| --- | --- | --- |
| Preflight | Change reviewed; maintenance window and rollback owner identified; no unresolved migration branches | ☐ |
| Backup | Fresh backup completed; age/hash verification passed; encrypted artifact exists on independent remote; retention is correct | ☐ |
| Restore | Restore into a new DB completed; `pg_restore --list` or SQLite integrity/FK checks passed; restored revision and key counts recorded | ☐ |
| Migration | Upgrade from previous supported revision to target head on clone; schema/index/extension checks passed | ☐ |
| Roles | API/worker/owner privilege tests pass; API cannot perform owner-only changes | ☐ |
| Workflow | Health, author submit, moderation case/brief, decision, audit, notification and appeal smoke pass with test accounts | ☐ |
| Performance | Staging query plans and route p95 meet agreed budgets; failures/fallback/pending classes reported separately | ☐ |
| Monitoring | Backup-age, API/DB health, queue/lease and migration alerts tested; named on-call recipient confirms receipt | ☐ |
| Recovery | Restore elapsed time and backup age/data-loss window measured; agreed RPO/RTO met; app points to restored DB only after smoke | ☐ |
| Decision | All blockers resolved or explicitly accepted; release and rollback decision recorded | ☐ |

PostgreSQL recovery targets are RPO ≤24 hours and RTO ≤60 minutes. Record the backup timestamp and measure recovery from off-site download through workflow verification on a dataset and host representative of the deployment. A pilot drill counts as evidence for its tested size and topology.
