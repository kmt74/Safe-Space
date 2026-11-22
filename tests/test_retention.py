import time

from sqlalchemy import select

from backend.db import Session
from backend.models import (
    AccountEmail,
    AccountToken,
    Appeal,
    Audit,
    BriefJob,
    Comment,
    Decision,
    LoginSession,
    Notification,
    Report,
    ReviewCase,
    User,
)
from backend.retention import REDACTED_TEXT, apply_retention


def test_retention_expires_auth_redacts_deleted_content_and_prunes_old_audit():
    now = time.time()
    with Session() as db:
        user = db.scalar(select(User).where(User.email == "author@test.local"))
        deleted = Comment(
            author_id=user.id,
            text="Sensitive deleted comment",
            status="DELETED",
            deleted_at=now - 31 * 86400,
            content_version=1,
            idempotency_key="retention-deleted-comment",
            created=now - 60 * 86400,
        )
        recent = Comment(
            author_id=user.id,
            text="Recently deleted comment",
            status="DELETED",
            deleted_at=now - 10 * 86400,
            content_version=1,
            idempotency_key="retention-recent-comment",
            created=now - 20 * 86400,
        )
        db.add_all([deleted, recent])
        db.flush()
        case = ReviewCase(
            comment_id=deleted.id,
            reason="Sensitive case note",
            status="CLOSED",
            created=now - 60 * 86400,
        )
        db.add(case)
        db.flush()
        report = Report(
            comment_id=deleted.id,
            user_id=user.id,
            reason="Sensitive report text",
            created=now - 60 * 86400,
        )
        decision = Decision(
            case_id=case.id,
            actor_id=user.id,
            action="HIDE",
            reason="Sensitive decision note",
            versions={},
            created=now - 60 * 86400,
        )
        db.add_all([report, decision])
        db.flush()
        appeal = Appeal(
            case_id=case.id,
            decision_id=decision.id,
            author_id=user.id,
            reason="Sensitive appeal text",
            created=now - 60 * 86400,
        )
        notification = Notification(
            user_id=user.id,
            comment_id=deleted.id,
            message="Sensitive moderation note",
            created=now - 60 * 86400,
        )
        job = BriefJob(
            case_id=case.id,
            context_version=case.context_version,
            snapshot={
                "text": deleted.text,
                "metadata": {"generation": {"prompt": "v1"}, "case_reason": "Sensitive"},
                "review_context": {
                    "reports": [{"reason": "Sensitive report text"}],
                    "appeal": {
                        "reason": "Sensitive appeal text",
                        "decision": {"reason": "Sensitive decision note"},
                    },
                },
            },
            result={"summary": "Quotes Sensitive deleted comment"},
            provider="demo",
            model="demo-v1",
            status="READY",
            created=now - 60 * 86400,
        )
        expired_session = LoginSession(
            token_hash="expired-session-hash",
            user_id=user.id,
            expires=now - 1,
            created=now - 86401,
        )
        active_session = LoginSession(
            token_hash="active-session-hash",
            user_id=user.id,
            expires=now + 86400,
            created=now,
        )
        expired_token = AccountToken(
            token_hash="expired-account-token-hash",
            user_id=user.id,
            purpose="reset",
            nonce="expired-nonce",
            created=now - 86400,
            expires=now - 1,
        )
        db.add_all([job, expired_session, active_session, expired_token, appeal, notification])
        db.flush()
        email = AccountEmail(token_hash=expired_token.token_hash, status="FAILED")
        old_audit = Audit(
            actor_id=user.id,
            event="OLD_EVENT",
            object_id=deleted.id,
            details={"event": "old"},
            created=now - 366 * 86400,
        )
        recent_audit = Audit(
            actor_id=user.id,
            event="RECENT_EVENT",
            object_id=deleted.id,
            details={"event": "recent", "reason": "Sensitive audit reason"},
            created=now - 364 * 86400,
        )
        db.add_all([email, old_audit, recent_audit])
        db.commit()

        counts = apply_retention(db, now=now)

        db.refresh(deleted)
        db.refresh(recent)
        db.refresh(job)
        assert counts == {
            "sessions": 1,
            "account_emails": 1,
            "account_tokens": 1,
            "comments_redacted": 1,
            "case_text_redacted": 1,
            "reports_redacted": 1,
            "appeals_redacted": 1,
            "decisions_redacted": 1,
            "notifications_redacted": 1,
            "briefs_redacted": 1,
            "audit_details_redacted": 1,
            "audit": 1,
        }
        assert deleted.text == REDACTED_TEXT
        assert recent.text == "Recently deleted comment"
        assert job.snapshot["text"] == REDACTED_TEXT
        assert job.snapshot["metadata"]["case_reason"] == REDACTED_TEXT
        assert job.snapshot["review_context"]["reports"][0]["reason"] == REDACTED_TEXT
        assert job.snapshot["review_context"]["appeal"]["reason"] == REDACTED_TEXT
        assert job.result is None and job.status == "REDACTED"
        assert db.get(ReviewCase, case.id).reason == REDACTED_TEXT
        assert db.get(Report, report.id).reason == REDACTED_TEXT
        assert db.get(Appeal, appeal.id).reason == REDACTED_TEXT
        assert db.get(Decision, decision.id).reason == REDACTED_TEXT
        assert db.get(Notification, notification.id).message == REDACTED_TEXT
        assert db.get(LoginSession, "expired-session-hash") is None
        assert db.get(LoginSession, "active-session-hash") is not None
        assert db.get(AccountToken, "expired-account-token-hash") is None
        assert db.scalar(select(AccountEmail)) is None
        assert db.scalar(select(Audit).where(Audit.event == "OLD_EVENT")) is None
        assert db.scalar(select(Audit).where(Audit.event == "RECENT_EVENT")) is not None
        recent = db.scalar(select(Audit).where(Audit.event == "RECENT_EVENT"))
        assert recent.details["reason"] == REDACTED_TEXT

        assert apply_retention(db, now=now) == {
            "sessions": 0,
            "account_emails": 0,
            "account_tokens": 0,
            "comments_redacted": 0,
            "case_text_redacted": 0,
            "reports_redacted": 0,
            "appeals_redacted": 0,
            "decisions_redacted": 0,
            "notifications_redacted": 0,
            "briefs_redacted": 0,
            "audit_details_redacted": 0,
            "audit": 0,
        }
