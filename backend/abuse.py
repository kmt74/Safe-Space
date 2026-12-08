"""Account-level spam evidence and human decisions; model flags are not convictions."""

import time
import unicodedata
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.orm import aliased

from .accounts import lock_user
from .auth import current_user, moderator
from .config import settings
from .db import get_db
from .guardrails import GuardUnavailable, ResourceBusy, take
from .models import (
    AccountAction,
    AccountAppeal,
    Audit,
    Comment,
    Decision,
    Prediction,
    ReviewCase,
    SpamAlert,
    SpamEvidence,
    User,
)
from .responses import (
    AccountAppealResponse,
    AccountModerationResponse,
    BannedAccountsResponse,
    CaseResponse,
    CommentDetail,
    ModerationUserHistory,
    PendingAppealItem,
    SanctionResponse,
    SpamAlertDetail,
    SpamAlertResponse,
    SpamSummaryResponse,
)
from .schemas import Reason

router = APIRouter(prefix="/api", tags=["account-moderation"])


def event(db, actor, name, obj, **details):
    db.add(Audit(actor_id=actor, event=name, object_id=obj, details=details))


def restriction(user):
    return {
        "banned": user.posting_banned_until > time.time(),
        "until": user.posting_banned_until,
        "reason": user.posting_ban_reason,
        "action_id": user.posting_ban_id,
        "version": user.moderation_version,
    }


def active_alert(db, user_id):
    return db.scalar(select(SpamAlert).where(SpamAlert.active_user_id == user_id))


def boundary(db, user_id):
    closed = db.scalar(
        select(func.max(SpamAlert.updated)).where(
            SpamAlert.user_id == user_id, SpamAlert.status == "CLOSED"
        )
    )
    return max(time.time() - settings.spam_window_seconds, closed or 0)


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def attach(db, alert, comment, signals):
    count = db.scalar(
        select(func.count()).select_from(SpamEvidence).where(SpamEvidence.alert_id == alert.id)
    )
    # Bound the evidence sample, never admission or model routing for this account.
    if count < settings.spam_evidence_limit and not db.get(SpamEvidence, comment.id):
        db.add(SpamEvidence(comment_id=comment.id, alert_id=alert.id, signals=signals))
    alert.updated = time.time()


def start_alert(db, user_id, reason, comments, signals):
    alert = active_alert(db, user_id)
    if not alert:
        alert = SpamAlert(user_id=user_id, active_user_id=user_id, reason=reason)
        db.add(alert)
        db.flush()
        event(db, None, "SPAM_ALERT_OPENED", alert.id, user_id=user_id, signals=signals)
    for comment in comments[: settings.spam_evidence_limit]:
        attach(db, alert, comment, signals)
    return alert


def reject(db, alert, retry, message, reason):
    from .telemetry import emit

    emit("submission_admission", outcome="rejected", reason=reason)
    if alert:
        alert.rejected_count += 1
        alert.updated = time.time()
        db.commit()  # Aggregate rejected attempts, without storing new comments/jobs.
    raise HTTPException(429, message, headers={"Retry-After": str(max(1, int(retry)))})


def admit_submission(db, user, text):
    user = lock_user(db, user.id)  # Also serializes sanctions against new submissions.
    if user.posting_banned_until > time.time():
        until = datetime.fromtimestamp(user.posting_banned_until, UTC).isoformat()
        raise HTTPException(
            403,
            f"Bạn bị tạm ngưng đăng bài và phản hồi đến {until}. Lý do: "
            f"{user.posting_ban_reason}. Bạn vẫn có thể đọc và khiếu nại tại Hoạt động.",
        )
    alert = active_alert(db, user.id)
    # SQLite's user write already owns its writer lock. PostgreSQL needs a shared
    # transaction gate so different accounts cannot overfill the pending queue together.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(select(func.pg_advisory_xact_lock(0x535341444D4954)))
    total_pending = db.scalar(
        select(func.count()).select_from(Comment).where(Comment.status == "PENDING_ANALYSIS")
    )
    if total_pending >= settings.pending_global_limit:
        reject(
            db,
            alert,
            30,
            "Hàng chờ phân tích đã đầy. Vui lòng gửi lại sau.",
            "pending_global_limit",
        )
    pending = db.scalar(
        select(func.count())
        .select_from(Comment)
        .where(Comment.author_id == user.id, Comment.status == "PENDING_ANALYSIS")
    )
    if pending >= settings.pending_per_user:
        reject(
            db,
            alert,
            30,
            "Bạn có nhiều nội dung đang chờ phân tích. Vui lòng thử lại sau.",
            "pending_account_limit",
        )
    try:
        reason = "submission_account_minute_limit"
        take("submit:minute:" + user.id, settings.submission_per_minute, 60)
        reason = "submission_account_long_limit"
        take("submit:long:" + user.id, settings.submission_per_ten_minutes, 600)
        reason = "submission_global_limit"
        take("submit:global", settings.submission_global_per_minute, 60)
    except ResourceBusy as exc:
        reject(
            db,
            alert,
            exc.retry_after,
            "Bạn đã gửi quá nhanh hoặc hệ thống đang đầy. Vui lòng thử lại sau.",
            reason,
        )
    except GuardUnavailable:
        raise HTTPException(503, "Bộ giới hạn tài nguyên đang gián đoạn. Vui lòng thử lại.")
    if alert or not settings.spam_enabled:
        return alert
    recent = list(
        db.scalars(
            select(Comment)
            .where(Comment.author_id == user.id, Comment.created > boundary(db, user.id))
            .order_by(Comment.created.desc())
            .limit(100)
        )
    )
    submitted_text = normalized(text)
    duplicates = [c for c in recent if normalized(c.text) == submitted_text]
    burst = [c for c in recent if c.created > time.time() - 60]
    if len(duplicates) + 1 >= settings.spam_duplicate_threshold:
        return start_alert(
            db,
            user.id,
            "Nội dung lặp lại liên tục",
            duplicates[: settings.spam_evidence_limit - 1],
            ["duplicate"],
        )
    if len(burst) + 1 >= settings.spam_burst_threshold:
        return start_alert(
            db,
            user.id,
            "Gửi nhiều nội dung trong thời gian ngắn",
            burst[: settings.spam_evidence_limit - 1],
            ["burst"],
        )
    return None


def observe_analysis(db, comment, scores):
    if not settings.spam_enabled or not scores or comment.status != "HELD":
        return
    lock_user(db, comment.author_id)
    alert = active_alert(db, comment.author_id)
    if alert:
        attach(db, alert, comment, ["model_flag"])
        return
    db.flush()
    recent = db.execute(
        select(Comment, Prediction)
        .join(Prediction, Prediction.comment_id == Comment.id)
        .where(
            Comment.author_id == comment.author_id,
            Comment.created > boundary(db, comment.author_id),
            Comment.status.in_(["HELD", "UNDER_REVIEW", "NEEDS_MORE_REVIEW"]),
        )
        .order_by(Comment.created.desc())
        .limit(100)
    ).all()
    flagged = [
        c
        for c, p in recent
        if p.scores
        and not p.error
        and any(p.scores.get(label, 0) >= threshold for label, threshold in p.thresholds.items())
    ]
    if len(flagged) >= settings.spam_toxic_threshold:
        start_alert(
            db,
            comment.author_id,
            "Nhiều nội dung bị model gắn cờ trong thời gian ngắn",
            flagged,
            ["repeated_model_flags"],
        )


def action_view(db, action):
    actor = db.get(User, action.actor_id)
    appeal = db.scalar(select(AccountAppeal).where(AccountAppeal.action_id == action.id))
    return {
        **{
            k: getattr(action, k)
            for k in (
                "id",
                "action",
                "reason",
                "created",
                "expires",
                "ended_at",
                "overturned",
                "alert_id",
                "target_action_id",
            )
        },
        "actor": actor.name if actor else "Moderator",
        "appeal": appeal_view(appeal) if appeal else None,
    }


def appeal_view(appeal):
    return {
        k: getattr(appeal, k)
        for k in (
            "id",
            "action_id",
            "reason",
            "outcome",
            "resolution_reason",
            "created",
            "resolved",
        )
    }


def alert_view(db, alert):
    user = db.get(User, alert.user_id)
    count = db.scalar(
        select(func.count()).select_from(SpamEvidence).where(SpamEvidence.alert_id == alert.id)
    )
    return {
        **{
            k: getattr(alert, k)
            for k in ("id", "user_id", "status", "reason", "rejected_count", "created", "updated")
        },
        "user_name": user.name,
        "evidence_count": count,
        "restriction": restriction(user),
    }


@router.get("/account/moderation", response_model=AccountModerationResponse)
def own_history(offset: int = Query(0, ge=0), u=Depends(current_user), db=Depends(get_db)):
    actions = list(
        db.scalars(
            select(AccountAction)
            .where(AccountAction.user_id == u.id)
            .order_by(AccountAction.created.desc(), AccountAction.id)
            .offset(offset)
            .limit(20)
        )
    )
    return {"restriction": restriction(u), "actions": [action_view(db, a) for a in actions]}


@router.post(
    "/account/moderation/{action_id}/appeal", status_code=201, response_model=AccountAppealResponse
)
def appeal_action(action_id: str, data: Reason, u=Depends(current_user), db=Depends(get_db)):
    lock_user(db, u.id)
    action = db.get(AccountAction, action_id)
    if not action or action.user_id != u.id or action.action not in ("BAN", "WARN"):
        raise HTTPException(404, "Không tìm thấy quyết định có thể khiếu nại.")
    if action.overturned:
        raise HTTPException(409, "Quyết định đã được hủy.")
    existing = db.scalar(select(AccountAppeal).where(AccountAppeal.action_id == action.id))
    if existing:
        raise HTTPException(409, "Bạn đã gửi khiếu nại cho quyết định này.")
    appeal = AccountAppeal(action_id=action.id, reason=data.reason)
    db.add(appeal)
    db.flush()
    event(db, u.id, "ACCOUNT_APPEAL_CREATED", appeal.id, action_id=action.id)
    db.commit()
    return appeal_view(appeal)


@router.get("/moderation/spam-summary", response_model=SpamSummaryResponse)
def spam_summary(u=Depends(moderator), db=Depends(get_db)):
    return {
        "open_alerts": db.scalar(
            select(func.count()).select_from(SpamAlert).where(SpamAlert.status == "OPEN")
        ),
        "pending_appeals": db.scalar(
            select(func.count()).select_from(AccountAppeal).where(AccountAppeal.outcome.is_(None))
        ),
    }


@router.get("/moderation/spam-alerts", response_model=list[SpamAlertResponse])
def alerts(
    status: Literal["OPEN", "CLOSED"] = "OPEN",
    offset: int = Query(0, ge=0),
    u=Depends(moderator),
    db=Depends(get_db),
):
    rows = db.scalars(
        select(SpamAlert)
        .where(SpamAlert.status == status)
        .order_by(SpamAlert.updated.desc(), SpamAlert.id)
        .offset(offset)
        .limit(20)
    )
    return [alert_view(db, a) for a in rows]


@router.get("/moderation/bans", response_model=BannedAccountsResponse)
def active_bans(
    q: str = Query("", max_length=200),
    offset: int = Query(0, ge=0),
    u=Depends(moderator),
    db=Depends(get_db),
):
    now = time.time()
    filters = [User.posting_banned_until > now]
    if q.strip():
        filters.append(User.name.icontains(q.strip(), autoescape=True))
    actor = aliased(User)
    rows = db.execute(
        select(User, AccountAction, actor.name)
        .outerjoin(AccountAction, AccountAction.id == User.posting_ban_id)
        .outerjoin(actor, actor.id == AccountAction.actor_id)
        .where(*filters)
        .order_by(User.posting_banned_until, User.id)
        .offset(offset)
        .limit(20)
    ).all()
    return {
        "items": [
            {
                "user": {"id": user.id, "name": user.name, "role": user.role},
                "restriction": restriction(user),
                "created": action.created if action else None,
                "actor": actor_name or "Moderator",
                "can_manage": user.id != u.id
                and (user.role not in ("admin", "moderator") or u.role == "admin"),
            }
            for user, action, actor_name in rows
        ],
        "total": db.scalar(select(func.count()).select_from(User).where(*filters)),
        "server_time": now,
    }


@router.get("/moderation/spam-alerts/{alert_id}", response_model=SpamAlertDetail)
def alert_detail(alert_id: str, u=Depends(moderator), db=Depends(get_db)):
    from .services import comment_view

    alert = db.get(SpamAlert, alert_id)
    if not alert:
        raise HTTPException(404, "Không tìm thấy cảnh báo.")
    evidence = db.execute(
        select(SpamEvidence, Comment)
        .join(Comment, Comment.id == SpamEvidence.comment_id)
        .where(SpamEvidence.alert_id == alert.id)
        .order_by(Comment.created, Comment.id)
        .limit(100)
    ).all()
    return {
        **alert_view(db, alert),
        "evidence": [
            {"signals": e.signals, "comment": comment_view(db, c, True)} for e, c in evidence
        ],
    }


@router.get("/moderation/users/{user_id}", response_model=ModerationUserHistory)
def user_history(
    user_id: str, offset: int = Query(0, ge=0), u=Depends(moderator), db=Depends(get_db)
):
    from .services import comment_view

    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Không tìm thấy tài khoản.")
    actions = list(
        db.scalars(
            select(AccountAction)
            .where(AccountAction.user_id == user.id)
            .order_by(AccountAction.created.desc(), AccountAction.id)
            .offset(offset)
            .limit(20)
        )
    )
    decisions = db.execute(
        select(Decision, Comment)
        .join(ReviewCase, ReviewCase.id == Decision.case_id)
        .join(Comment, Comment.id == ReviewCase.comment_id)
        .where(Comment.author_id == user.id)
        .order_by(Decision.created.desc(), Decision.id)
        .offset(offset)
        .limit(20)
    ).all()
    return {
        "user": {"id": user.id, "name": user.name, "role": user.role},
        "restriction": restriction(user),
        "active_alert_id": (alert.id if (alert := active_alert(db, user.id)) else None),
        "actions": [action_view(db, a) for a in actions],
        "pending_appeals": [
            action_view(db, a)
            for a in db.scalars(
                select(AccountAction)
                .join(AccountAppeal, AccountAppeal.action_id == AccountAction.id)
                .where(AccountAction.user_id == user.id, AccountAppeal.outcome.is_(None))
                .order_by(AccountAppeal.created, AccountAppeal.id)
                .limit(20)
            )
        ],
        "content_decisions": [
            {
                "action": d.action,
                "reason": d.reason,
                "created": d.created,
                "case_id": d.case_id,
                "comment": comment_view(db, c, True),
            }
            for d, c in decisions
        ],
    }


@router.get("/moderation/comments/{comment_id}", response_model=CommentDetail)
def moderation_comment(comment_id: str, u=Depends(moderator), db=Depends(get_db)):
    from .services import comment_view

    comment = db.get(Comment, comment_id)
    if not comment:
        raise HTTPException(404, "Không tìm thấy nội dung.")
    return comment_view(db, comment, True)


class Sanction(Reason):
    action: Literal["DISMISS", "WARN", "BAN", "LIFT"]
    hours: Literal[1, 3, 6, 24] | None = None
    alert_id: str | None = Field(default=None, max_length=36)
    expected_version: int = Field(ge=0)

    @model_validator(mode="after")
    def valid_duration(self):
        if (self.action == "BAN") != (self.hours is not None):
            raise ValueError("Chỉ quyết định cấm mới cần thời hạn 1, 3, 6 hoặc 24 giờ.")
        return self


@router.post(
    "/moderation/users/{user_id}/actions", status_code=201, response_model=SanctionResponse
)
def sanction(user_id: str, data: Sanction, u=Depends(moderator), db=Depends(get_db)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Không tìm thấy tài khoản.")
    user = lock_user(db, user.id)
    if user.moderation_version != data.expected_version:
        raise HTTPException(409, "Hồ sơ đã thay đổi. Hãy tải lại trước khi quyết định.")
    if user.id == u.id or (user.role in ("admin", "moderator") and u.role != "admin"):
        raise HTTPException(403, "Bạn không có quyền xử lý tài khoản này.")
    alert = db.get(SpamAlert, data.alert_id) if data.alert_id else None
    if data.alert_id and (not alert or alert.user_id != user.id or alert.status != "OPEN"):
        raise HTTPException(409, "Cảnh báo đã đóng hoặc không thuộc tài khoản này.")
    if data.action == "DISMISS" and not alert:
        raise HTTPException(422, "Cần chọn cảnh báo đang mở để đóng.")
    now = time.time()
    active = user.posting_banned_until > now
    if data.action == "LIFT" and not active:
        raise HTTPException(409, "Tài khoản không có lệnh cấm đang hiệu lực.")
    if data.action == "BAN" and active:
        raise HTTPException(
            409, "Tài khoản đang bị cấm. Gỡ lệnh hiện tại trước khi áp dụng lệnh mới."
        )
    original = db.get(AccountAction, user.posting_ban_id) if data.action == "LIFT" else None
    action = AccountAction(
        user_id=user.id,
        actor_id=u.id,
        action=data.action,
        reason=data.reason,
        alert_id=alert.id if alert else None,
        expires=now + data.hours * 3600 if data.hours else None,
        # The audit link is immutable to ss_api after INSERT.
        target_action_id=original.id if original else None,
    )
    db.add(action)
    db.flush()
    if data.action == "BAN":
        user.posting_banned_until = action.expires
        user.posting_ban_reason = action.reason
        user.posting_ban_id = action.id
    elif data.action == "LIFT":
        if original:
            original.ended_at = now
        user.posting_banned_until, user.posting_ban_reason, user.posting_ban_id = 0, "", None
    if alert and data.action != "LIFT":
        alert.status, alert.active_user_id, alert.updated = "CLOSED", None, now
    user.moderation_version += 1
    event(
        db,
        u.id,
        "ACCOUNT_" + data.action,
        action.id,
        user_id=user.id,
        reason=data.reason,
        expires=action.expires,
        alert_id=data.alert_id,
    )
    db.commit()
    return {"action": action_view(db, action), "restriction": restriction(user)}


@router.post(
    "/moderation/spam-alerts/{alert_id}/evidence/{comment_id}/review", response_model=CaseResponse
)
def review_evidence(alert_id: str, comment_id: str, u=Depends(moderator), db=Depends(get_db)):
    from .services import case_view, ensure_case

    evidence = db.get(SpamEvidence, comment_id)
    if not evidence or evidence.alert_id != alert_id:
        raise HTTPException(404, "Không tìm thấy bằng chứng.")
    comment = db.get(Comment, comment_id)
    lock_user(db, comment.author_id)
    db.refresh(comment)
    if comment.status == "DELETED":
        raise HTTPException(410, "Nội dung đã được xóa.")
    case = db.scalar(select(ReviewCase).where(ReviewCase.comment_id == comment.id))
    if not case:
        changed = db.execute(
            update(Comment)
            .where(Comment.id == comment.id, Comment.status == "SPAM_HELD")
            .values(status="HELD")
        ).rowcount
        if not changed:
            db.refresh(comment)
            if comment.status == "DELETED":
                raise HTTPException(410, "Nội dung đã được xóa.")
            raise HTTPException(409, "Nội dung này không cần tạo ca kiểm duyệt spam.")
        db.refresh(comment)
        case = ensure_case(db, comment, "SPAM: cần moderator đọc nội dung và ngữ cảnh", 2)
    db.commit()
    return case_view(db, case)


@router.get("/moderation/account-appeals", response_model=list[PendingAppealItem])
def pending_appeals(offset: int = Query(0, ge=0), u=Depends(moderator), db=Depends(get_db)):
    rows = db.execute(
        select(AccountAppeal, AccountAction, User)
        .join(AccountAction, AccountAction.id == AccountAppeal.action_id)
        .join(User, User.id == AccountAction.user_id)
        .where(AccountAppeal.outcome.is_(None))
        .order_by(AccountAppeal.created, AccountAppeal.id)
        .offset(offset)
        .limit(20)
    ).all()
    return [
        {
            **appeal_view(a),
            "user_id": user.id,
            "user_name": user.name,
            "decision": action_view(db, action),
        }
        for a, action, user in rows
    ]


class ResolveAppeal(Reason):
    outcome: Literal["UPHELD", "OVERTURNED"]
    expected_version: int = Field(ge=0)


@router.post(
    "/moderation/account-appeals/{appeal_id}/resolve", response_model=AccountAppealResponse
)
def resolve_appeal(appeal_id: str, data: ResolveAppeal, u=Depends(moderator), db=Depends(get_db)):
    appeal = db.get(AccountAppeal, appeal_id)
    if not appeal:
        raise HTTPException(404, "Không tìm thấy khiếu nại.")
    original = db.get(AccountAction, appeal.action_id)
    user = lock_user(db, original.user_id)
    db.refresh(appeal)
    if appeal.outcome or user.moderation_version != data.expected_version:
        raise HTTPException(409, "Khiếu nại hoặc hồ sơ đã thay đổi. Hãy tải lại.")
    if user.id == u.id or (user.role in ("admin", "moderator") and u.role != "admin"):
        raise HTTPException(403, "Bạn không có quyền xử lý tài khoản này.")
    appeal.outcome, appeal.resolution_reason, appeal.resolved = (
        data.outcome,
        data.reason,
        time.time(),
    )
    if data.outcome == "OVERTURNED":
        original.overturned = True
        original.ended_at = time.time()
        if user.posting_ban_id == original.id:
            user.posting_banned_until, user.posting_ban_reason, user.posting_ban_id = 0, "", None
    user.moderation_version += 1
    action = AccountAction(
        user_id=user.id,
        actor_id=u.id,
        action="APPEAL_" + data.outcome,
        target_action_id=original.id,
        reason=data.reason,
    )
    db.add(action)
    event(db, u.id, "ACCOUNT_APPEAL_RESOLVED", appeal.id, outcome=data.outcome, reason=data.reason)
    db.commit()
    return appeal_view(appeal)
