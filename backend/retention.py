"""Apply approved retention rules once; run as a scheduled, trusted DB maintenance job."""

import json
import logging
import time

from sqlalchemy import delete, select

from .db import Session
from .models import (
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
)

log = logging.getLogger("retention")
COMMENT_RETENTION_SECONDS = 30 * 24 * 60 * 60
AUDIT_RETENTION_SECONDS = 365 * 24 * 60 * 60
BATCH_SIZE = 500
REDACTED_TEXT = "[content removed after retention period]"


def _delete_in_batches(db, model, id_column, cutoff_column, cutoff, batch_size):
    total = 0
    while True:
        ids = list(
            db.scalars(
                select(id_column)
                .where(cutoff_column <= cutoff)
                .order_by(cutoff_column, id_column)
                .limit(batch_size)
            )
        )
        if not ids:
            return total
        result = db.execute(delete(model).where(id_column.in_(ids)))
        db.commit()
        total += result.rowcount or 0


def apply_retention(db, now=None, batch_size=BATCH_SIZE):
    """Purge expired auth records, redact old deleted content, and expire audit rows."""
    now = time.time() if now is None else now
    counts = {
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

    counts["sessions"] = _delete_in_batches(
        db, LoginSession, LoginSession.token_hash, LoginSession.expires, now, batch_size
    )

    while True:
        token_hashes = list(
            db.scalars(
                select(AccountToken.token_hash)
                .where(AccountToken.expires <= now)
                .order_by(AccountToken.expires, AccountToken.token_hash)
                .limit(batch_size)
            )
        )
        if not token_hashes:
            break
        email_result = db.execute(
            delete(AccountEmail).where(AccountEmail.token_hash.in_(token_hashes))
        )
        token_result = db.execute(
            delete(AccountToken).where(AccountToken.token_hash.in_(token_hashes))
        )
        db.commit()
        counts["account_emails"] += email_result.rowcount or 0
        counts["account_tokens"] += token_result.rowcount or 0

    comment_cutoff = now - COMMENT_RETENTION_SECONDS
    while True:
        ids = list(
            db.scalars(
                select(Comment.id)
                .where(
                    Comment.status == "DELETED",
                    Comment.deleted_at.is_not(None),
                    Comment.deleted_at <= comment_cutoff,
                    Comment.text != REDACTED_TEXT,
                )
                .order_by(Comment.deleted_at, Comment.id)
                .limit(batch_size)
            )
        )
        if not ids:
            break
        comments_redacted = 0
        briefs_redacted = 0
        case_text_redacted = 0
        reports_redacted = 0
        appeals_redacted = 0
        decisions_redacted = 0
        notifications_redacted = 0
        audit_details_redacted = 0
        for comment_id in ids:
            comment = db.get(Comment, comment_id)
            if not comment:
                continue
            comment.text = REDACTED_TEXT
            comments_redacted += 1
            case_ids = list(
                db.scalars(select(ReviewCase.id).where(ReviewCase.comment_id == comment_id))
            )
            cases = list(
                db.scalars(select(ReviewCase).where(ReviewCase.comment_id == comment_id))
            )
            for case in cases:
                case.reason = REDACTED_TEXT
                case_text_redacted += 1
            reports = list(db.scalars(select(Report).where(Report.comment_id == comment_id)))
            for report in reports:
                report.reason = REDACTED_TEXT
                reports_redacted += 1
            notifications = list(
                db.scalars(select(Notification).where(Notification.comment_id == comment_id))
            )
            for notification in notifications:
                notification.message = REDACTED_TEXT
                notifications_redacted += 1
            audits = list(db.scalars(select(Audit).where(Audit.object_id == comment_id)))
            for audit in audits:
                details = dict(audit.details or {})
                if "reason" in details:
                    details["reason"] = REDACTED_TEXT
                    audit.details = details
                    audit_details_redacted += 1
            if not case_ids:
                continue
            appeals = list(db.scalars(select(Appeal).where(Appeal.case_id.in_(case_ids))))
            for appeal in appeals:
                appeal.reason = REDACTED_TEXT
                appeals_redacted += 1
            decisions = list(db.scalars(select(Decision).where(Decision.case_id.in_(case_ids))))
            for decision in decisions:
                decision.reason = REDACTED_TEXT
                decisions_redacted += 1
            jobs = list(db.scalars(select(BriefJob).where(BriefJob.case_id.in_(case_ids))))
            for job in jobs:
                snapshot = dict(job.snapshot or {})
                snapshot["text"] = REDACTED_TEXT
                metadata = dict(snapshot.get("metadata") or {})
                if "case_reason" in metadata:
                    metadata["case_reason"] = REDACTED_TEXT
                snapshot["metadata"] = metadata
                context = dict(snapshot.get("review_context") or {})
                context["reports"] = [
                    {**report, "reason": REDACTED_TEXT}
                    for report in context.get("reports", [])
                ]
                appeal_context = context.get("appeal")
                if isinstance(appeal_context, dict):
                    appeal_context = {**appeal_context, "reason": REDACTED_TEXT}
                    decision_context = appeal_context.get("decision")
                    if isinstance(decision_context, dict):
                        appeal_context["decision"] = {
                            **decision_context,
                            "reason": REDACTED_TEXT,
                        }
                    context["appeal"] = appeal_context
                snapshot["review_context"] = context
                job.snapshot = snapshot
                # Brief results can quote the comment; keep the job/case history, not its text.
                job.result = None
                job.status = "REDACTED"
                job.error = None
                briefs_redacted += 1
        db.commit()
        counts["comments_redacted"] += comments_redacted
        counts["case_text_redacted"] += case_text_redacted
        counts["reports_redacted"] += reports_redacted
        counts["appeals_redacted"] += appeals_redacted
        counts["decisions_redacted"] += decisions_redacted
        counts["notifications_redacted"] += notifications_redacted
        counts["briefs_redacted"] += briefs_redacted
        counts["audit_details_redacted"] += audit_details_redacted

    counts["audit"] = _delete_in_batches(
        db,
        Audit,
        Audit.id,
        Audit.created,
        now - AUDIT_RETENTION_SECONDS,
        batch_size,
    )
    return counts


def main():
    logging.basicConfig(level=logging.INFO)
    with Session() as db:
        counts = apply_retention(db)
    # Counts only; never log content, account identifiers, or token hashes.
    log.info("Retention run complete: %s", json.dumps(counts, sort_keys=True))
    print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    main()
