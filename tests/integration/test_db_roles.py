"""Optional privilege tests against a separately provisioned PostgreSQL database."""

import os
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[2]
OWNER_URL = os.getenv("SS_PG_OWNER_URL")
API_URL = os.getenv("SS_PG_API_URL")
WORKER_URL = os.getenv("SS_PG_WORKER_URL")
pytestmark = pytest.mark.skipif(
    not all((OWNER_URL, API_URL, WORKER_URL)),
    reason="Set SS_PG_OWNER_URL, SS_PG_API_URL, and SS_PG_WORKER_URL to run PostgreSQL role tests",
)


def execute_as(url, statement):
    normalized = url.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(normalized, autocommit=True) as connection:
        return connection.execute(statement)


def test_worker_cannot_modify_comments_or_decisions():
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(WORKER_URL, "UPDATE comments SET text = text WHERE false")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(WORKER_URL, "DELETE FROM decisions WHERE false")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(
            WORKER_URL,
            "INSERT INTO decisions (id, case_id, actor_id, action, reason, versions) SELECT '', '', '', '', '', '{}'::json WHERE false",
        )


def test_worker_cannot_select_sensitive_tables():
    """Worker role must NOT have SELECT on sensitive user/content/policy tables."""
    for table in (
        "users",
        "sessions",
        "account_tokens",
        "account_emails",
        "comments",
        "policies",
        "decisions",
        "audit",
        "notifications",
        "comment_saves",
        "comment_reposts",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            execute_as(WORKER_URL, f"SELECT 1 FROM {table} WHERE false")


def test_worker_can_select_allowed_tables_and_update_jobs():
    """Worker role has SELECT on review_cases and brief_jobs, and UPDATE on brief_jobs."""
    execute_as(WORKER_URL, "SELECT 1 FROM review_cases WHERE false")
    execute_as(WORKER_URL, "SELECT 1 FROM brief_jobs WHERE false")
    execute_as(WORKER_URL, "UPDATE brief_jobs SET status = status WHERE false")
    execute_as(
        WORKER_URL,
        "UPDATE brief_jobs SET status='READY', result='{}'::json, error=NULL, "
        "updated=0, duration_ms=1, model=model, provider=provider, snapshot=snapshot WHERE false",
    )


def test_worker_persists_ready_brief_and_generation_audit_with_actual_role(monkeypatch):
    from sqlalchemy import create_engine, delete, select
    from sqlalchemy.orm import Session, sessionmaker

    from backend import jobs
    from backend.brief_config import PROMPT_VERSION
    from backend.models import BriefJob, Comment, Policy, ReviewCase, User
    from backend.schemas import LABELS

    owner_engine = create_engine(OWNER_URL)
    worker_engine = create_engine(WORKER_URL)
    monkeypatch.setattr(jobs, "WorkerSession", sessionmaker(worker_engine, expire_on_commit=False))
    user_id = comment_id = case_id = job_id = None
    try:
        with Session(owner_engine) as db:
            policy = db.scalar(select(Policy))
            user = User(
                name="Brief role test",
                email=f"brief-{uuid.uuid4().hex}@example.test",
                role="author",
                password_hash="unused",
            )
            db.add(user)
            db.flush()
            user_id = user.id
            comment = Comment(
                author_id=user.id,
                text="You are an idiot.",
                status="HELD",
                idempotency_key=uuid.uuid4().hex,
            )
            db.add(comment)
            db.flush()
            comment_id = comment.id
            case = ReviewCase(
                comment_id=comment.id,
                reason="Synthetic privilege regression",
                policy_version=policy.id,
            )
            db.add(case)
            db.flush()
            case_id = case.id
            snapshot = {
                "text": comment.text,
                "scores": dict.fromkeys(LABELS, 0.9),
                "policy": {"version": policy.id, "clauses": policy.clauses},
                "metadata": {
                    "content_version": 1,
                    "generation": {
                        "provider": "demo",
                        "model": "demo-template-v1",
                        "prompt_version": PROMPT_VERSION,
                    },
                },
            }
            job = BriefJob(
                case_id=case.id,
                context_version=case.context_version,
                snapshot=snapshot,
                provider="demo",
                model="demo-template-v1",
            )
            db.add(job)
            db.flush()
            job_id = job.id
            db.commit()
        # The local demo generator exercises persistence without sending data to a provider.
        jobs.process_job(job_id)
        with Session(owner_engine) as db:
            job = db.get(BriefJob, job_id)
            assert job.status == "READY" and job.result and job.error is None
            assert job.snapshot["metadata"]["generation"]["provider"] == "demo"
            assert job.provider == "demo" and job.attempts == 1
            assert db.get(Comment, comment_id).status == "HELD"
    finally:
        with Session(owner_engine) as db:
            if job_id:
                db.execute(delete(BriefJob).where(BriefJob.id == job_id))
            if case_id:
                db.execute(delete(ReviewCase).where(ReviewCase.id == case_id))
            if comment_id:
                db.execute(delete(Comment).where(Comment.id == comment_id))
            if user_id:
                db.execute(delete(User).where(User.id == user_id))
            db.commit()
        worker_engine.dispose()
        owner_engine.dispose()


def test_api_can_update_comment_status_but_not_content():
    execute_as(
        API_URL,
        "UPDATE comments SET status = status, deleted_at = deleted_at, analysis_attempts = analysis_attempts, "
        "analysis_next_attempt = analysis_next_attempt WHERE false",
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(API_URL, "UPDATE comments SET text = text WHERE false")


def test_api_can_recover_expired_worker_leases():
    # Dispatcher uses the API role for this compare-and-swap recovery update.
    execute_as(
        API_URL,
        "UPDATE brief_jobs SET status = 'RETRY', error = 'WORKER_LEASE_EXPIRED', lease = NULL, updated = 0 WHERE false",
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(API_URL, "UPDATE brief_jobs SET result = '{}'::json WHERE false")


def test_api_can_manage_reanalysis_without_rewriting_identity_or_deleting_history():
    execute_as(API_URL, "INSERT INTO reanalysis_jobs (id) SELECT '' WHERE false")
    execute_as(API_URL, "SELECT * FROM reanalysis_jobs WHERE false")
    execute_as(
        API_URL,
        "UPDATE reanalysis_jobs SET status=status, attempts=attempts, "
        "next_attempt=next_attempt, lease=NULL, result=result, error=NULL, "
        "updated=updated WHERE false",
    )
    for sql in (
        "DELETE FROM reanalysis_jobs WHERE false",
        "UPDATE reanalysis_jobs SET comment_id=comment_id WHERE false",
        "UPDATE reanalysis_jobs SET content_version=content_version WHERE false",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            execute_as(API_URL, sql)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(WORKER_URL, "SELECT * FROM reanalysis_jobs WHERE false")


def test_api_and_worker_can_persist_operational_alerts():
    for role in (API_URL, WORKER_URL):
        execute_as(role, "SELECT * FROM admin_alerts WHERE false")
        execute_as(role, "INSERT INTO admin_alerts (id) SELECT '' WHERE false")
        execute_as(
            role,
            "UPDATE admin_alerts SET severity=severity, details=details, "
            "count=count, last_seen=last_seen, acknowledged_at=NULL, "
            "acknowledged_by=NULL WHERE false",
        )
    execute_as(API_URL, "UPDATE admin_alerts SET resolved_at=NULL WHERE false")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(WORKER_URL, "UPDATE admin_alerts SET resolved_at=NULL WHERE false")


def test_api_cannot_modify_decisions_or_run_ddl():
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(API_URL, "UPDATE decisions SET reason = reason WHERE false")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(API_URL, "DELETE FROM decisions WHERE false")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(API_URL, "ALTER TABLE comments ADD COLUMN privilege_probe integer")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(API_URL, "DROP TABLE comments")


def test_api_can_verify_email_but_cannot_promote_roles():
    execute_as(API_URL, "UPDATE users SET email_verified = email_verified WHERE false")
    execute_as(API_URL, "UPDATE account_tokens SET used_at = NULL WHERE false")
    execute_as(
        API_URL,
        "UPDATE account_emails SET status = status, attempts = attempts, lease = NULL WHERE false",
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(API_URL, "UPDATE users SET role = 'admin' WHERE false")


def test_account_moderation_grants_keep_evidence_and_decisions_append_only():
    execute_as(
        API_URL,
        "UPDATE users SET posting_banned_until = 0, posting_ban_reason = '', posting_ban_id = NULL, moderation_version = moderation_version WHERE false",
    )
    for table in ("spam_alerts", "spam_evidence", "account_actions", "account_appeals"):
        execute_as(API_URL, f"SELECT * FROM {table} LIMIT 0")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            execute_as(WORKER_URL, f"SELECT * FROM {table} LIMIT 0")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            execute_as(API_URL, f"DELETE FROM {table} WHERE false")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(API_URL, "UPDATE account_actions SET reason = 'rewritten' WHERE false")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute_as(API_URL, "UPDATE account_actions SET target_action_id = NULL WHERE false")


def test_ban_and_lift_work_with_actual_restricted_api_role():
    from sqlalchemy import create_engine, delete
    from sqlalchemy.orm import Session

    from backend.abuse import Sanction, sanction
    from backend.models import AccountAction, Audit, User

    owner_engine = create_engine(OWNER_URL)
    api_engine = create_engine(API_URL)
    marker = uuid.uuid4().hex
    ids = []
    try:
        with Session(owner_engine) as db:
            actor = User(
                name="Role mod",
                email=f"mod-{marker}@example.test",
                role="moderator",
                password_hash="unused",
            )
            target = User(
                name="Role author",
                email=f"author-{marker}@example.test",
                role="author",
                password_hash="unused",
            )
            db.add_all([actor, target])
            db.commit()
            ids = [actor.id, target.id]
        with Session(api_engine) as db:
            actor = db.get(User, ids[0])
            banned = sanction(
                ids[1],
                Sanction(
                    action="BAN", hours=1, reason="Restricted role regression.", expected_version=0
                ),
                actor,
                db,
            )
            assert banned["restriction"]["banned"]
            lifted = sanction(
                ids[1],
                Sanction(
                    action="LIFT", reason="Lift the synthetic restriction.", expected_version=1
                ),
                actor,
                db,
            )
            assert not lifted["restriction"]["banned"]
            assert (
                db.get(AccountAction, lifted["action"]["id"]).target_action_id
                == banned["action"]["id"]
            )
    finally:
        if ids:
            with Session(owner_engine) as db:
                db.execute(delete(Audit).where(Audit.actor_id == ids[0]))
                db.execute(delete(AccountAction).where(AccountAction.user_id == ids[1]))
                db.execute(delete(User).where(User.id.in_(ids)))
                db.commit()
        api_engine.dispose()
        owner_engine.dispose()


def test_owner_can_run_migrations_and_ddl():
    environment = os.environ.copy()
    base_url = OWNER_URL.replace("postgresql+psycopg://", "postgresql://")
    environment["DATABASE_URL"] = base_url.replace("postgresql://", "postgresql+psycopg://", 1)
    environment["WORKER_DATABASE_URL"] = ""
    subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "config/alembic.ini", "upgrade", "head"],
        cwd=ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    execute_as(OWNER_URL, "CREATE TABLE public.role_owner_probe (id integer)")
    execute_as(OWNER_URL, "DROP TABLE public.role_owner_probe")


def test_api_can_manage_social_actions_without_granting_worker_access():
    for table in ("comment_saves", "comment_reposts"):
        execute_as(
            API_URL,
            f"INSERT INTO {table} (id,comment_id,user_id,created) SELECT '', '', '', 0 WHERE false",
        )
        execute_as(API_URL, f"DELETE FROM {table} WHERE false")
