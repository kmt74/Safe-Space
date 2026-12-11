import time
import uuid

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def uid():
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(180), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(20), default="author")
    # Retained for schema compatibility with existing databases.
    # Registration and login no longer require email verification.
    email_verified: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    moderation_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    posting_banned_until: Mapped[float] = mapped_column(Float, default=0, server_default="0")
    posting_ban_reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    posting_ban_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    expires: Mapped[float] = mapped_column(Float)
    id: Mapped[str] = mapped_column(String(36), default=uid, unique=True)
    created: Mapped[float] = mapped_column(Float, default=time.time)
    device: Mapped[str] = mapped_column(String(200), default="")


class AccountToken(Base):
    __tablename__ = "account_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(20))
    nonce: Mapped[str] = mapped_column(String(64))
    created: Mapped[float] = mapped_column(Float, default=time.time)
    expires: Mapped[float] = mapped_column(Float)
    used_at: Mapped[float | None] = mapped_column(Float, nullable=True)


class AccountEmail(Base):
    __tablename__ = "account_emails"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    token_hash: Mapped[str] = mapped_column(ForeignKey("account_tokens.token_hash"), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt: Mapped[float] = mapped_column(Float, default=time.time)
    lease: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_until: Mapped[float] = mapped_column(Float, default=0)
    error: Mapped[str | None] = mapped_column(String(60), nullable=True)


class Policy(Base):
    __tablename__ = "policies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120))
    clauses: Mapped[list] = mapped_column(JSON)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class Comment(Base):
    __tablename__ = "comments"
    __table_args__ = (UniqueConstraint("author_id", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    parent_id: Mapped[str | None] = mapped_column(
        ForeignKey("comments.id", name="fk_comments_parent"), nullable=True, index=True
    )
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="PENDING_ANALYSIS", index=True)
    content_version: Mapped[int] = mapped_column(Integer, default=1)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    created: Mapped[float] = mapped_column(Float, default=time.time, index=True)
    deleted_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    analysis_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    analysis_next_attempt: Mapped[float] = mapped_column(Float, default=0, server_default="0")


class Prediction(Base):
    __tablename__ = "predictions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id"), unique=True)
    scores: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    model_version: Mapped[str] = mapped_column(String(120))
    threshold_version: Mapped[str] = mapped_column(String(120))
    thresholds: Mapped[dict] = mapped_column(JSON)
    policy_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_version: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[float] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    mode: Mapped[str] = mapped_column(String(40))


class ReanalysisJob(Base):
    __tablename__ = "reanalysis_jobs"
    __table_args__ = (
        UniqueConstraint("comment_id", "content_version"),
        Index("ix_reanalysis_due", "status", "next_attempt", "created"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id"))
    content_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="QUEUED")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt: Mapped[float] = mapped_column(Float, default=0)
    lease: Mapped[str | None] = mapped_column(String(36), nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created: Mapped[float] = mapped_column(Float, default=time.time)
    updated: Mapped[float] = mapped_column(Float, default=time.time)


class ReviewCase(Base):
    __tablename__ = "review_cases"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id"), unique=True)
    status: Mapped[str] = mapped_column(String(30), default="OPEN", index=True)
    kind: Mapped[str] = mapped_column(String(20), default="review")
    reason: Mapped[str] = mapped_column(String(200))
    priority: Mapped[int] = mapped_column(Integer, default=1)
    version: Mapped[int] = mapped_column(Integer, default=1)
    context_version: Mapped[str] = mapped_column(String(36), default=uid)
    policy_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    assigned_to: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class Decision(Base):
    __tablename__ = "decisions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("review_cases.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(Text)
    versions: Mapped[dict] = mapped_column(JSON)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class Appeal(Base):
    __tablename__ = "appeals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("review_cases.id"))
    decision_id: Mapped[str] = mapped_column(ForeignKey("decisions.id"), unique=True)
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("comment_id", "user_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class BriefJob(Base):
    __tablename__ = "brief_jobs"
    __table_args__ = (UniqueConstraint("case_id", "context_version"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("review_cases.id"))
    context_version: Mapped[str] = mapped_column(String(36))
    snapshot: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100), default="")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease: Mapped[str | None] = mapped_column(String(36), nullable=True)
    updated: Mapped[float] = mapped_column(Float, default=time.time)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class Outbox(Base):
    __tablename__ = "outbox"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    job_id: Mapped[str] = mapped_column(ForeignKey("brief_jobs.id"), unique=True)
    last_sent: Mapped[float] = mapped_column(Float, default=0)


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    event: Mapped[str] = mapped_column(String(60))
    object_id: Mapped[str] = mapped_column(String(36), index=True)
    details: Mapped[dict] = mapped_column(JSON)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id"))
    message: Mapped[str] = mapped_column(Text)
    read: Mapped[int] = mapped_column(Integer, default=0)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class AdminAlert(Base):
    __tablename__ = "admin_alerts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    key: Mapped[str] = mapped_column(String(120), index=True)
    severity: Mapped[str] = mapped_column(String(20), index=True)
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    hint: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    count: Mapped[int] = mapped_column(Integer, default=1)
    created: Mapped[float] = mapped_column(Float, default=time.time, index=True)
    last_seen: Mapped[float] = mapped_column(Float, default=time.time)
    acknowledged_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    acknowledged_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    resolved_at: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)


class SpamAlert(Base):
    __tablename__ = "spam_alerts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    # NULL after closure: one open alert per account, including concurrent requests.
    active_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="OPEN", index=True)
    reason: Mapped[str] = mapped_column(String(200))
    rejected_count: Mapped[int] = mapped_column(Integer, default=0)
    created: Mapped[float] = mapped_column(Float, default=time.time)
    updated: Mapped[float] = mapped_column(Float, default=time.time, index=True)


class SpamEvidence(Base):
    __tablename__ = "spam_evidence"
    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id"), primary_key=True)
    alert_id: Mapped[str] = mapped_column(ForeignKey("spam_alerts.id"), index=True)
    signals: Mapped[list] = mapped_column(JSON)


class AccountAction(Base):
    __tablename__ = "account_actions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    alert_id: Mapped[str | None] = mapped_column(ForeignKey("spam_alerts.id"), nullable=True)
    target_action_id: Mapped[str | None] = mapped_column(
        ForeignKey("account_actions.id"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(30))
    reason: Mapped[str] = mapped_column(Text)
    created: Mapped[float] = mapped_column(Float, default=time.time, index=True)
    expires: Mapped[float | None] = mapped_column(Float, nullable=True)
    ended_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    overturned: Mapped[bool] = mapped_column(Boolean, default=False)


class AccountAppeal(Base):
    __tablename__ = "account_appeals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    action_id: Mapped[str] = mapped_column(ForeignKey("account_actions.id"), unique=True)
    reason: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)
    resolution_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created: Mapped[float] = mapped_column(Float, default=time.time)
    resolved: Mapped[float | None] = mapped_column(Float, nullable=True)


class CommentLike(Base):
    __tablename__ = "comment_likes"
    __table_args__ = (UniqueConstraint("comment_id", "user_id", name="uq_comment_user_like"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class CommentSave(Base):
    __tablename__ = "comment_saves"
    __table_args__ = (UniqueConstraint("comment_id", "user_id", name="uq_saved_comment_user"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class CommentRepost(Base):
    __tablename__ = "comment_reposts"
    __table_args__ = (UniqueConstraint("comment_id", "user_id", name="uq_reposted_comment_user"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    created: Mapped[float] = mapped_column(Float, default=time.time)
