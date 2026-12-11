import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.exceptions import ResponseValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from langdetect import DetectorFactory, LangDetectException, detect_langs
from sqlalchemy import and_, func, literal, or_, select, text, union_all, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .abuse import admit_submission, attach
from .abuse import router as abuse_router
from .accounts import lock_user
from .accounts import router as accounts_router
from .alerts import fallback_not_configured as alert_fallback_not_configured
from .auth import admin, current_user, current_user_optional, moderator
from .circuit import primary_circuit
from .config import settings
from .db import engine, get_db
from .fallback import fallback_status, verify_runtime
from .models import (
    AdminAlert,
    Appeal,
    Audit,
    BriefJob,
    Comment,
    CommentLike,
    CommentRepost,
    Decision,
    Notification,
    Policy,
    Prediction,
    ReanalysisJob,
    Report,
    ReviewCase,
    User,
    uid,
)
from .responses import (
    ActivePolicyResponse,
    AdminAlertResponse,
    AdminAlertSummaryResponse,
    AuditItem,
    BriefResponse,
    BriefStatusResponse,
    CaseResponse,
    CommentDetail,
    CommentResponse,
    DecisionHistoryItem,
    FeedItem,
    HealthResponse,
    LikeResponse,
    NotificationResponse,
    OkResponse,
    OperationsResponse,
    PersonalFeedItem,
    PolicyResponse,
    ReportResponse,
    StatsResponse,
)
from .schemas import Decide, PolicyInput, Reason, Submit
from .services import (
    OPEN,
    active_policy,
    analyze,
    audit,
    brief_view,
    case_lock,
    case_view,
    cases_view,
    comment_view,
    comments_view,
    ensure_case,
    make_job,
    notify,
    public_comment,
    public_comments,
    release_config,
    review_prediction,
)
from .social import router as social_router
from .telemetry import emit, request_context, span

DetectorFactory.seed = 0
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app):
    if settings.app_env == "production" and (
        not settings.cookie_secure
        or settings.demo_seed
        or settings.ml_mode == "demo"
        or settings.llm_provider == "demo"
        or len(settings.ml_service_token) < 32
    ):
        raise RuntimeError(
            "Production requires secure cookies, no demo seed/AI modes, and a strong ML_SERVICE_TOKEN."
        )
    if settings.rate_limit_backend not in ("memory", "redis"):
        raise RuntimeError("RATE_LIMIT_BACKEND must be memory or redis")
    if settings.app_env == "production" and (
        settings.rate_limit_backend != "redis"
        or any(not o.strip().startswith("https://") for o in settings.allowed_origins.split(","))
    ):
        raise RuntimeError("Production requires HTTPS origins and the shared Redis rate limiter.")
    primary_circuit.reset()
    verify_runtime(release_config)  # Warm both paths; bundles are pinned until restart.
    from .brief_config import generation_config
    from .llm_config import fallback_selection

    generation = generation_config()
    if generation["provider"] != "demo" and not fallback_selection(
        settings, generation, require_key=False
    ):
        alert_fallback_not_configured()
    yield


app = FastAPI(title="SafeSpace API", version="1.0.0", lifespan=lifespan)
app.include_router(accounts_router)
app.include_router(social_router)
app.include_router(abuse_router)
origins = [s.strip() for s in settings.allowed_origins.split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "Idempotency-Key"],
)
limits = defaultdict(deque)


@app.middleware("http")
async def security(request, call_next):
    with request_context() as request_id:
        started = time.perf_counter()
        try:
            response = await secured_request(request, call_next)
        except Exception as exc:
            emit(
                "request",
                method=request.method,
                route=getattr(request.scope.get("route"), "path", "unmatched"),
                elapsed_ms=round((time.perf_counter() - started) * 1000, 2),
                outcome="error",
                error_type=type(exc).__name__,
            )
            raise
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        emit(
            "request",
            method=request.method,
            route=getattr(request.scope.get("route"), "path", "unmatched"),
            status=response.status_code,
            elapsed_ms=round((time.perf_counter() - started) * 1000, 2),
        )
        return response


async def secured_request(request, call_next):
    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        origin = request.headers.get("origin")
        if origin and origin not in origins:
            return JSONResponse({"detail": "Origin không được phép."}, status_code=403)
        # A missing Origin is allowed for CLI clients; modern browser cookie requests carry it.
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Cross-site request blocked"}, status_code=403)
        cap = (
            settings.auth_ip_per_minute
            if "/auth/" in request.url.path
            else settings.write_ip_per_minute
        )
        if settings.rate_limit_backend == "redis":
            from .rate_limit import allowed

            try:
                accepted = await allowed(
                    settings.redis_url, request.client.host, request.url.path, cap
                )
            except Exception:
                emit("limiter", outcome="unavailable", reason="guard_unavailable")
                return JSONResponse(
                    {"detail": "Dịch vụ giới hạn truy cập đang gián đoạn. Hãy thử lại."},
                    status_code=503,
                )
        else:
            key = (request.client.host, request.url.path)
            now = time.monotonic()
            q = limits[key]
            while q and q[0] < now - 60:
                q.popleft()
            accepted = len(q) < cap
            if accepted:
                q.append(now)
        if not accepted:
            emit("limiter", outcome="rejected", reason="ip_limit")
            return JSONResponse(
                {"detail": "Thử lại sau một phút."}, status_code=429, headers={"Retry-After": "60"}
            )
    return await call_next(request)


@app.exception_handler(SQLAlchemyError)
async def database_error(request, exc):
    log.exception("Database request failed", exc_info=exc)
    return JSONResponse(
        {
            "detail": "Không thể lưu hoặc đọc dữ liệu. Vui lòng thử lại; hệ thống chưa xác nhận thao tác thành công."
        },
        status_code=503,
    )


@app.exception_handler(ResponseValidationError)
async def invalid_api_response(request, exc):
    route = getattr(request.scope.get("route"), "path", "unknown route")
    log.error(
        "JSON response validation failed for %s %s (%d errors)",
        request.method,
        route,
        len(exc.errors()),
    )
    return JSONResponse({"detail": "Phản hồi của máy chủ không hợp lệ."}, status_code=500)


@app.get("/api/health", response_model=HealthResponse)
def health(db=Depends(get_db)):
    db.execute(select(1))
    return {
        "status": "ok",
        "ml_mode": settings.ml_mode,
        "ml_fallback": fallback_status(),
        "ml_circuit": primary_circuit.snapshot(),
        "llm_provider": settings.llm_provider,
        "job_mode": settings.job_mode,
        "registration_enabled": settings.registration_enabled,
    }


@app.get("/api/comments", response_model=list[FeedItem])
def feed(
    offset: int = Query(0, ge=0),
    q: str = Query("", max_length=200),
    u=Depends(current_user_optional),
    db=Depends(get_db),
):
    original = select(
        Comment.id.label("comment_id"),
        Comment.id.label("activity_id"),
        Comment.created.label("activity_created"),
        literal(None).label("reposter_id"),
    ).where(public_comments(), Comment.parent_id.is_(None))
    shared = (
        select(
            Comment.id.label("comment_id"),
            CommentRepost.id.label("activity_id"),
            CommentRepost.created.label("activity_created"),
            CommentRepost.user_id.label("reposter_id"),
        )
        .join(CommentRepost, CommentRepost.comment_id == Comment.id)
        .where(public_comments())
    )
    if q.strip():
        original = original.where(Comment.text.icontains(q.strip(), autoescape=True))
        shared = shared.where(Comment.text.icontains(q.strip(), autoescape=True))
    timeline = union_all(original, shared).subquery()
    ranked = select(
        timeline,
        func.row_number()
        .over(
            partition_by=timeline.c.comment_id,
            order_by=(timeline.c.activity_created.desc(), timeline.c.activity_id),
        )
        .label("position"),
    ).subquery()
    activities = (
        db.execute(
            select(ranked)
            .where(ranked.c.position == 1)
            .order_by(ranked.c.activity_created.desc(), ranked.c.comment_id)
            .offset(offset)
            .limit(50)
        )
        .mappings()
        .all()
    )
    ids = {row["comment_id"] for row in activities}
    comments = list(db.scalars(select(Comment).where(Comment.id.in_(ids)))) if ids else []
    views = {view["id"]: view for view in comments_view(db, comments, user_id=u.id if u else None)}
    reposter_ids = {row["reposter_id"] for row in activities if row["reposter_id"]}
    names = (
        dict(db.execute(select(User.id, User.name).where(User.id.in_(reposter_ids))).all())
        if reposter_ids
        else {}
    )
    return [
        {
            **views[row["comment_id"]],
            "feed_key": row["comment_id"],
            "reposted_by": names.get(row["reposter_id"]),
            "reposted_at": row["activity_created"] if row["reposter_id"] else None,
        }
        for row in activities
    ]


@app.get(
    "/api/comments/mine", response_model=list[PersonalFeedItem], response_model_exclude_unset=True
)
def mine(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    status: str | None = None,
    q: str = Query("", max_length=200),
    include_reposts: bool = False,
    u=Depends(current_user),
    db=Depends(get_db),
):
    query = (
        select(Comment, CommentRepost)
        .outerjoin(
            CommentRepost,
            and_(CommentRepost.comment_id == Comment.id, CommentRepost.user_id == u.id),
        )
        .where(
            or_(
                and_(Comment.author_id == u.id, Comment.status != "DELETED"),
                and_(CommentRepost.id.is_not(None), public_comments())
                if include_reposts
                else False,
            )
        )
    )
    if status:
        query = query.where(Comment.status == status)
    if q:
        query = query.where(Comment.text.icontains(q, autoescape=True))
    order = (
        func.coalesce(CommentRepost.created, Comment.created)
        if include_reposts
        else Comment.created
    )
    rows = db.execute(query.order_by(order.desc(), Comment.id).offset(offset).limit(limit)).all()
    comments = [comment for comment, _ in rows]
    views = comments_view(db, comments, user_id=u.id)
    authored_comments = [comment for comment in comments if comment.author_id == u.id]
    full_views = {
        view["id"]: view for view in comments_view(db, authored_comments, full=True, user_id=u.id)
    }
    return [
        {
            **(full_views[comment.id] if comment.author_id == u.id else view),
            "feed_key": comment.id,
            "reposted_by": u.name if include_reposts and repost else None,
            "reposted_at": repost.created if include_reposts and repost else None,
        }
        for view, (comment, repost) in zip(views, rows)
    ]


@app.get("/api/comments/favorites", response_model=list[CommentResponse])
def favorites(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    u=Depends(current_user),
    db=Depends(get_db),
):
    comments = list(
        db.scalars(
            select(Comment)
            .join(CommentLike, Comment.id == CommentLike.comment_id)
            .where(CommentLike.user_id == u.id, public_comments())
            .order_by(CommentLike.created.desc(), CommentLike.id)
            .offset(offset)
            .limit(limit)
        )
    )
    return comments_view(db, comments, full=False, user_id=u.id)


@app.get("/api/comments/{comment_id}", response_model=CommentDetail)
def own_comment(comment_id: str, u=Depends(current_user), db=Depends(get_db)):
    c = db.get(Comment, comment_id)
    if not c or c.author_id != u.id or c.status == "DELETED":
        raise HTTPException(404, "Không tìm thấy bình luận của bạn.")
    return comment_view(db, c, True, user_id=u.id)


@app.post("/api/comments/{comment_id}/like", response_model=LikeResponse)
def toggle_like(comment_id: str, u=Depends(current_user), db=Depends(get_db)):
    public_comment(db, comment_id)
    existing = db.scalar(
        select(CommentLike).where(CommentLike.comment_id == comment_id, CommentLike.user_id == u.id)
    )
    if existing:
        db.delete(existing)
        db.commit()
        liked = False
    else:
        db.add(CommentLike(comment_id=comment_id, user_id=u.id))
        try:
            db.commit()
            liked = True
        except IntegrityError:
            db.rollback()
            liked = True
    likes_count = (
        db.scalar(select(func.count(CommentLike.id)).where(CommentLike.comment_id == comment_id))
        or 0
    )
    return {"ok": True, "liked": liked, "likes_count": likes_count}


@app.post("/api/comments", status_code=201, response_model=CommentDetail)
def submit(
    data: Submit,
    idempotency_key: str = Header(min_length=8, max_length=100),
    u=Depends(current_user),
    db=Depends(get_db),
):
    text = data.text.strip()
    if not text or len(text) > settings.max_comment_chars:
        raise HTTPException(422, f"Bình luận cần 1–{settings.max_comment_chars} ký tự.")
    with span("submission_user_lock"):
        lock_user(db, u.id)
    c = db.scalar(
        select(Comment).where(Comment.author_id == u.id, Comment.idempotency_key == idempotency_key)
    )
    if c:
        if c.status == "DELETED":
            raise HTTPException(410, "Nội dung này đã được bạn xóa.")
        if c.text != text or c.parent_id != data.parent_id:
            raise HTTPException(409, "Idempotency key đã dùng cho nội dung khác.")
        return comment_view(db, c, True, user_id=u.id)
    if data.parent_id:
        public_comment(db, data.parent_id)
    with span("submission_admission"):
        spam_alert = admit_submission(db, u, text)
    letters = [x for x in text if x.isalpha()]
    if letters and sum(ord(x) > 127 for x in letters) / len(letters) > 0.15:
        raise HTTPException(422, "Phiên bản này chỉ hỗ trợ bình luận tiếng Anh.")
    if len(text.split()) >= 8:
        try:
            language = detect_langs(text)[0]
            if language.lang != "en" and language.prob > 0.9:
                raise HTTPException(422, "Chỉ hỗ trợ tiếng Anh; hãy kiểm tra nội dung.")
        except LangDetectException:
            pass
    c = Comment(
        author_id=u.id, text=text, parent_id=data.parent_id, idempotency_key=idempotency_key
    )
    db.add(c)
    try:
        db.flush()
        if spam_alert:
            attach(db, spam_alert, c, ["active_spam_alert"])
        audit(db, u.id, "COMMENT_SUBMITTED", c.id, content_version=1)
        with span("submission_commit", comment_id=c.id):
            db.commit()
    except IntegrityError:
        db.rollback()
        c = db.scalar(
            select(Comment).where(
                Comment.author_id == u.id, Comment.idempotency_key == idempotency_key
            )
        )
        if c:
            if c.status == "DELETED":
                raise HTTPException(410, "Nội dung này đã được bạn xóa.")
            if c.text == text and c.parent_id == data.parent_id:
                return comment_view(db, c, True, user_id=u.id)
            raise HTTPException(409, "Idempotency key đã dùng cho nội dung khác.")
        raise
    analyze(c.id)
    db.expire_all()
    c = db.get(Comment, c.id)
    return comment_view(db, c, True, user_id=u.id)


@app.post(
    "/api/comments/{comment_id}/report",
    response_model=ReportResponse,
    response_model_exclude_unset=True,
)
def report(comment_id: str, data: Reason, u=Depends(current_user), db=Depends(get_db)):
    c = db.get(Comment, comment_id)
    if not c:
        raise HTTPException(404, "Không tìm thấy bình luận.")
    if c.author_id == u.id:
        raise HTTPException(400, "Không thể report bình luận của chính mình.")
    if db.scalar(select(Report).where(Report.comment_id == c.id, Report.user_id == u.id)):
        return {"ok": True, "duplicate": True}
    changed = db.execute(
        update(Comment)
        .where(Comment.id == c.id, Comment.status == "PUBLISHED")
        .values(status="HELD")
    ).rowcount
    if not changed:
        db.rollback()
        raise HTTPException(409, "Bình luận không còn được hiển thị.")
    db.add(Report(comment_id=c.id, user_id=u.id, reason=data.reason))
    ensure_case(db, c, "USER_REPORT", 2)
    audit(db, u.id, "COMMENT_REPORTED", c.id, reason=data.reason)
    notify(db, c, "Bình luận được tạm giữ sau report để kiểm duyệt.")
    db.commit()
    return {"ok": True}


@app.post("/api/comments/{comment_id}/reanalysis/retry", response_model=OkResponse)
def retry_reanalysis(comment_id: str, u=Depends(moderator), db=Depends(get_db)):
    c = db.get(Comment, comment_id)
    if not c or c.status == "DELETED":
        raise HTTPException(404, "Không tìm thấy nội dung.")
    changed = db.execute(
        update(ReanalysisJob)
        .where(
            ReanalysisJob.comment_id == c.id,
            ReanalysisJob.content_version == c.content_version,
            ReanalysisJob.status == "FAILED",
        )
        .values(
            status="RETRY", attempts=0, next_attempt=0, error=None, lease=None, updated=time.time()
        )
    ).rowcount
    if not changed:
        raise HTTPException(409, "Chỉ thử lại tác vụ chấm ML đã thất bại.")
    job_id = db.scalar(
        select(ReanalysisJob.id).where(
            ReanalysisJob.comment_id == c.id, ReanalysisJob.content_version == c.content_version
        )
    )
    db.execute(
        update(AdminAlert)
        .where(
            AdminAlert.key == "ML_REANALYSIS_FAILED:" + job_id,
            AdminAlert.resolved_at.is_(None),
        )
        .values(resolved_at=time.time())
    )
    audit(db, u.id, "REANALYSIS_MANUAL_RETRY", c.id)
    db.commit()
    return {"ok": True}


@app.post("/api/comments/{comment_id}/appeal", response_model=OkResponse)
def appeal(comment_id: str, data: Reason, u=Depends(current_user), db=Depends(get_db)):
    c = db.get(Comment, comment_id)
    if not c or c.author_id != u.id:
        raise HTTPException(404, "Không tìm thấy bình luận của bạn.")
    case = db.scalar(select(ReviewCase).where(ReviewCase.comment_id == c.id))
    if not case or c.status != "HIDDEN" or case.status != "CLOSED":
        raise HTTPException(409, "Chỉ khiếu nại bình luận đã bị ẩn và không còn ca đang mở.")
    d = db.scalar(
        select(Decision)
        .where(Decision.case_id == case.id)
        .order_by(Decision.created.desc())
        .limit(1)
    )
    if not d or d.action not in ("HIDE", "UPHELD"):
        raise HTTPException(409, "Không có quyết định ẩn hợp lệ.")
    changed = db.execute(
        update(ReviewCase)
        .where(
            ReviewCase.id == case.id,
            ReviewCase.version == case.version,
            ReviewCase.status == "CLOSED",
        )
        .values(version=ReviewCase.version + 1, status="APPEALED")
    ).rowcount
    if not changed:
        db.rollback()
        raise HTTPException(409, "Case đã thay đổi.")
    case.kind = "appeal"
    case.context_version = uid()
    case.reason = "AUTHOR_APPEAL"
    case.priority = 3
    case.assigned_to = None
    pol = active_policy(db)
    case.policy_version = pol.id if pol else None
    c.status = "APPEALED"
    db.add(Appeal(case_id=case.id, decision_id=d.id, author_id=u.id, reason=data.reason))
    audit(db, u.id, "APPEAL_SUBMITTED", c.id, reason=data.reason, decision_id=d.id)
    db.commit()
    return {"ok": True}


@app.get("/api/cases", response_model=list[CaseResponse])
def cases(
    status: Literal[
        "open", "closed", "OPEN", "UNDER_REVIEW", "NEEDS_MORE_REVIEW", "APPEALED"
    ] = "open",
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    priority: int | None = Query(None, ge=1, le=3),
    sort: Literal["priority", "newest", "oldest"] = "priority",
    q: str = Query("", max_length=200),
    u=Depends(moderator),
    db=Depends(get_db),
):
    query = select(ReviewCase)
    query = (
        query.where(ReviewCase.status == "CLOSED")
        if status == "closed"
        else query.where(ReviewCase.status.in_(OPEN))
        if status == "open"
        else query.where(ReviewCase.status == status)
    )
    if priority:
        query = query.where(ReviewCase.priority == priority)
    if q:
        query = query.join(Comment).where(
            Comment.text.icontains(q, autoescape=True)
            | ReviewCase.reason.icontains(q, autoescape=True)
        )
    ordering = {
        "priority": (ReviewCase.priority.desc(), ReviewCase.created, ReviewCase.id),
        "newest": (ReviewCase.created.desc(), ReviewCase.id),
        "oldest": (ReviewCase.created, ReviewCase.id),
    }[sort]
    rows = list(db.scalars(query.order_by(*ordering).offset(offset).limit(limit)))
    return cases_view(db, rows)


@app.get("/api/cases/{case_id}", response_model=CaseResponse)
def get_case(case_id: str, u=Depends(moderator), db=Depends(get_db)):
    c = db.get(ReviewCase, case_id)
    if not c:
        raise HTTPException(404, "Case không tồn tại.")
    return case_view(db, c)


@app.get("/api/cases/{case_id}/briefs", response_model=list[BriefResponse])
def brief_history(
    case_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    u=Depends(moderator),
    db=Depends(get_db),
):
    case = db.get(ReviewCase, case_id)
    if not case:
        raise HTTPException(404, "Case không tồn tại.")
    jobs = db.scalars(
        select(BriefJob)
        .where(BriefJob.case_id == case_id)
        .order_by(BriefJob.created.desc(), BriefJob.id)
        .offset(offset)
        .limit(limit)
    )
    return [brief_view(job, case) for job in jobs]


@app.get("/api/decisions", response_model=list[DecisionHistoryItem])
def decisions(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    actor_id: str | None = None,
    action: str | None = None,
    policy_version: int | None = None,
    q: str = Query("", max_length=200),
    u=Depends(moderator),
    db=Depends(get_db),
):
    query = select(Decision)
    if actor_id:
        query = query.where(Decision.actor_id == actor_id)
    if action:
        query = query.where(Decision.action == action)
    if policy_version is not None:
        query = query.where(Decision.versions["policy_version"].as_integer() == policy_version)
    if q:
        query = query.where(Decision.reason.icontains(q, autoescape=True))
    return [
        {
            k: getattr(d, k)
            for k in ("id", "case_id", "actor_id", "action", "reason", "versions", "created")
        }
        for d in db.scalars(
            query.order_by(Decision.created.desc(), Decision.id).offset(offset).limit(limit)
        )
    ]


@app.post("/api/cases/{case_id}/open", response_model=CaseResponse)
def open_case(case_id: str, u=Depends(moderator), db=Depends(get_db)):
    case = db.get(ReviewCase, case_id)
    if not case:
        raise HTTPException(404, "Case không tồn tại.")
    if case.status == "CLOSED":
        return case_view(db, case)
    case = case_lock(db, case.id, case.version)
    case.status = "UNDER_REVIEW"
    case.assigned_to = u.id
    c = db.get(Comment, case.comment_id)
    c.status = "UNDER_REVIEW"
    p = active_policy(db)
    if p and case.policy_version != p.id:
        case.policy_version = p.id
        case.context_version = uid()
    previous = db.scalar(
        select(BriefJob).where(
            BriefJob.case_id == case.id, BriefJob.context_version == case.context_version
        )
    )
    if previous and not previous.snapshot.get("metadata", {}).get("generation"):
        case.context_version = (
            uid()
        )  # Legacy briefs remain history; new work gets a pinned contract.
    if p:
        make_job(db, case)
    audit(db, u.id, "CASE_OPENED", case.id, version=case.version)
    db.commit()
    return case_view(db, case)


@app.post("/api/cases/{case_id}/brief", response_model=BriefStatusResponse)
def retry_brief(case_id: str, u=Depends(moderator), db=Depends(get_db)):
    case = db.get(ReviewCase, case_id)
    if not case or case.status not in OPEN:
        raise HTTPException(409, "Case đã đóng hoặc không tồn tại.")
    # Lock case against a concurrent decision while making a new job.
    case = case_lock(db, case.id, case.version)
    previous = db.scalar(
        select(BriefJob).where(
            BriefJob.case_id == case.id, BriefJob.context_version == case.context_version
        )
    )
    if previous and (
        not previous.snapshot.get("metadata", {}).get("generation")
        or (
            previous.status == "FAILED"
            and previous.error in ("PROMPT_VERSION_UNSUPPORTED", "LLM_NOT_CONFIGURED")
        )
    ):
        case.context_version = uid()  # Retain the old failure and request a new, versioned brief.
    job = make_job(db, case, retry=True)
    db.commit()
    return {"id": job.id, "status": job.status}


@app.post("/api/cases/{case_id}/decision", response_model=CaseResponse)
def decide(case_id: str, data: Decide, u=Depends(moderator), db=Depends(get_db)):
    case = case_lock(db, case_id, data.expected_version)
    allowed = (
        ["UPHELD", "OVERTURNED", "REQUEST_MORE_REVIEW"]
        if case.kind == "appeal"
        else ["APPROVE", "HIDE", "REQUEST_MORE_REVIEW"]
    )
    if data.action not in allowed:
        raise HTTPException(422, "Hành động không phù hợp với loại case.")
    c = db.get(Comment, case.comment_id)
    pred = review_prediction(db, c)
    versions = {
        "content_version": c.content_version,
        "case_version": case.version,
        "context_version": case.context_version,
        "policy_version": case.policy_version,
        "model_version": pred.get("model_version") if pred else None,
        "threshold_version": pred.get("threshold_version") if pred else None,
    }
    if pred and pred.get("reanalysis_job_id"):
        versions["reanalysis_job_id"] = pred["reanalysis_job_id"]
    db.add(
        Decision(
            case_id=case.id,
            actor_id=u.id,
            action=data.action,
            reason=data.reason,
            versions=versions,
        )
    )
    c.status = {
        "APPROVE": "PUBLISHED",
        "HIDE": "HIDDEN",
        "REQUEST_MORE_REVIEW": "NEEDS_MORE_REVIEW",
        "UPHELD": "HIDDEN",
        "OVERTURNED": "PUBLISHED",
    }[data.action]
    case.status = "NEEDS_MORE_REVIEW" if data.action == "REQUEST_MORE_REVIEW" else "CLOSED"
    case.context_version = uid()
    case.assigned_to = None
    if data.action in ("UPHELD", "OVERTURNED"):
        a = db.scalar(select(Appeal).where(Appeal.case_id == case.id, Appeal.outcome.is_(None)))
        if a:
            a.outcome = data.action
    audit(db, u.id, "MODERATOR_DECISION", c.id, action=data.action, reason=data.reason, **versions)
    notify(db, c, f"{data.action}: {data.reason}")
    db.commit()
    return case_view(db, case)


@app.post("/api/comments/{comment_id}/moderate", response_model=CaseResponse)
def hide_from_post(comment_id: str, data: Reason, u=Depends(moderator), db=Depends(get_db)):
    # Match the case -> comment lock order used by decisions and owner deletion.
    db.scalar(select(ReviewCase).where(ReviewCase.comment_id == comment_id).with_for_update())
    c = db.get(Comment, comment_id)
    if not c:
        raise HTTPException(404, "Không tìm thấy nội dung.")
    if c.author_id == u.id:
        raise HTTPException(403, "Hãy dùng thao tác xóa cho nội dung của chính bạn.")
    changed = db.execute(
        update(Comment)
        .where(Comment.id == c.id, Comment.status == "PUBLISHED")
        .values(status="HELD")
    ).rowcount
    if not changed:
        db.rollback()
        raise HTTPException(409, "Nội dung đã thay đổi hoặc không còn hiển thị. Hãy tải lại.")
    case = ensure_case(db, c, "MODERATOR_DIRECT", 2)
    db.flush()
    # No ML inference or LLM job is required for a human moderation decision.
    return decide(
        case.id, Decide(action="HIDE", reason=data.reason, expected_version=case.version), u, db
    )


@app.get("/api/policy", response_model=ActivePolicyResponse)
def policy(db=Depends(get_db)):
    p = active_policy(db)
    if not p:
        raise HTTPException(503, "Policy chưa có.")
    return {"version": p.id, "name": p.name, "clauses": p.clauses, "created": p.created}


@app.post("/api/policy", response_model=PolicyResponse)
def save_policy(data: PolicyInput, u=Depends(admin), db=Depends(get_db)):
    p = active_policy(db)
    if not p or p.id != data.expected_version:
        raise HTTPException(409, "Policy đã thay đổi. Hãy tải lại.")
    # Serializes policy editors on PostgreSQL, while SQLite's write lock covers local mode.
    db.execute(update(Policy).where(Policy.id == p.id).values(name=p.name))
    if active_policy(db).id != data.expected_version:
        raise HTTPException(409, "Policy đã thay đổi.")
    new = Policy(name=data.name, clauses=[c.model_dump() for c in data.clauses])
    db.add(new)
    db.flush()
    db.execute(
        update(ReviewCase)
        .where(ReviewCase.status.in_(OPEN))
        .values(policy_version=new.id, version=ReviewCase.version + 1, context_version=uid())
    )
    audit(db, u.id, "POLICY_CREATED", str(new.id), previous=p.id)
    db.commit()
    return {"version": new.id, "name": new.name, "clauses": new.clauses}


@app.get("/api/notifications", response_model=list[NotificationResponse])
def notifications(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    unread: bool = False,
    u=Depends(current_user),
    db=Depends(get_db),
):
    query = (
        select(Notification)
        .join(Comment, Comment.id == Notification.comment_id)
        .where(Notification.user_id == u.id, Comment.status != "DELETED")
    )
    if unread:
        query = query.where(Notification.read == 0)
    return [
        {
            "id": n.id,
            "message": n.message,
            "comment_id": n.comment_id,
            "read": n.read,
            "created": n.created,
        }
        for n in db.scalars(
            query.order_by(Notification.created.desc(), Notification.id).offset(offset).limit(limit)
        )
    ]


@app.post("/api/notifications/read", response_model=OkResponse)
def read_notifications(u=Depends(current_user), db=Depends(get_db)):
    db.execute(update(Notification).where(Notification.user_id == u.id).values(read=1))
    db.commit()
    return {"ok": True}


def _admin_alert_view(alert):
    return {
        "id": alert.id,
        "key": alert.key,
        "severity": alert.severity,
        "title": alert.title,
        "message": alert.message,
        "hint": alert.hint,
        "details": alert.details or {},
        "count": alert.count,
        "created": alert.created,
        "last_seen": alert.last_seen,
        "acknowledged_at": alert.acknowledged_at,
        "resolved_at": alert.resolved_at,
    }


@app.get("/api/admin/alerts/summary", response_model=AdminAlertSummaryResponse)
def admin_alert_summary(u=Depends(admin), db=Depends(get_db)):
    rows = list(
        db.scalars(
            select(AdminAlert)
            .where(AdminAlert.resolved_at.is_(None))
            .order_by(AdminAlert.last_seen.desc())
            .limit(50)
        )
    )
    return {
        "alerts": [_admin_alert_view(row) for row in rows],
        "unacknowledged": sum(row.acknowledged_at is None for row in rows),
        "critical": sum(row.severity == "CRITICAL" and row.acknowledged_at is None for row in rows),
        "server_time": time.time(),
    }


@app.get("/api/admin/alerts", response_model=list[AdminAlertResponse])
def admin_alert_history(
    severity: str | None = Query(None),
    resolved: bool = False,
    limit: int = Query(50, ge=1, le=100),
    u=Depends(admin),
    db=Depends(get_db),
):
    query = select(AdminAlert).where(
        AdminAlert.resolved_at.is_not(None) if resolved else AdminAlert.resolved_at.is_(None)
    )
    if severity in ("INFO", "WARNING", "CRITICAL"):
        query = query.where(AdminAlert.severity == severity)
    return [
        _admin_alert_view(row)
        for row in db.scalars(query.order_by(AdminAlert.last_seen.desc()).limit(limit))
    ]


@app.post("/api/admin/alerts/{alert_id}/ack", response_model=OkResponse)
def acknowledge_admin_alert(alert_id: str, u=Depends(admin), db=Depends(get_db)):
    alert = db.get(AdminAlert, alert_id)
    if not alert:
        raise HTTPException(404, "Không tìm thấy cảnh báo.")
    if alert.acknowledged_at is None:
        alert.acknowledged_at, alert.acknowledged_by = time.time(), u.id
        db.commit()
    return {"ok": True}


@app.post("/api/admin/alerts/ack-all", response_model=OkResponse)
def acknowledge_admin_alerts(u=Depends(admin), db=Depends(get_db)):
    db.execute(
        update(AdminAlert)
        .where(
            AdminAlert.resolved_at.is_(None),
            AdminAlert.severity.in_(["WARNING", "INFO"]),
            AdminAlert.acknowledged_at.is_(None),
        )
        .values(acknowledged_at=time.time(), acknowledged_by=u.id)
    )
    db.commit()
    return {"ok": True}


@app.get("/api/audit", response_model=list[AuditItem])
def audit_log(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    actor_id: str | None = None,
    event: str | None = None,
    object_id: str | None = None,
    q: str = Query("", max_length=200),
    u=Depends(admin),
    db=Depends(get_db),
):
    query = select(Audit)
    if actor_id:
        query = query.where(Audit.actor_id == actor_id)
    if event:
        query = query.where(Audit.event == event)
    if object_id:
        query = query.where(Audit.object_id == object_id)
    if q:
        query = query.where(Audit.details["reason"].as_string().icontains(q, autoescape=True))
    return [
        {
            "id": a.id,
            "event": a.event,
            "actor_id": a.actor_id,
            "object_id": a.object_id,
            "details": a.details,
            "created": a.created,
        }
        for a in db.scalars(
            query.order_by(Audit.created.desc(), Audit.id).offset(offset).limit(limit)
        )
    ]


@app.get("/api/stats", response_model=StatsResponse)
def stats(u=Depends(moderator), db=Depends(get_db)):
    counts = dict(
        db.execute(
            select(Comment.status, func.count())
            .where(Comment.status != "DELETED")
            .group_by(Comment.status)
        ).all()
    )
    timings = list(db.scalars(select(Prediction.duration_ms).order_by(Prediction.id).limit(10000)))
    timings.sort()
    return {
        "counts": counts,
        "total": sum(counts.values()),
        "open_cases": db.scalar(
            select(func.count()).select_from(ReviewCase).where(ReviewCase.status.in_(OPEN))
        ),
        "p95_ms": round(timings[min(len(timings) - 1, int(len(timings) * 0.95))], 1)
        if timings
        else None,
        "ml_mode": settings.ml_mode,
        "llm_provider": settings.llm_provider,
        "job_mode": settings.job_mode,
    }


@app.get("/api/ops", response_model=OperationsResponse)
def operations(u=Depends(admin), db=Depends(get_db)):
    now = time.time()
    connection = db.connection()
    revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    database_metrics = {
        "engine": engine.dialect.name,
        "revision": revision,
        "size_bytes": None,
        "wal_bytes": None,
        "wal_bytes_generated": None,
        "wal_buffers_full": None,
        "active_connections": None,
        "deadlocks": None,
    }
    if engine.dialect.name == "postgresql":
        database_metrics["size_bytes"] = int(
            connection.execute(text("SELECT pg_database_size(current_database())")).scalar_one()
        )
        database_metrics["active_connections"] = int(
            connection.execute(
                text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")
            ).scalar_one()
        )
        database_metrics["deadlocks"] = int(
            connection.execute(
                text("SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()")
            ).scalar_one()
        )
        wal = connection.execute(text("SELECT wal_bytes, wal_buffers_full FROM pg_stat_wal")).one()
        database_metrics["wal_bytes_generated"] = int(wal.wal_bytes)
        database_metrics["wal_buffers_full"] = int(wal.wal_buffers_full)
    elif engine.dialect.name == "sqlite":
        page_count = connection.exec_driver_sql("PRAGMA page_count").scalar_one()
        page_size = connection.exec_driver_sql("PRAGMA page_size").scalar_one()
        database_metrics["size_bytes"] = int(page_count * page_size)
        database_file = engine.url.database
        if database_file and database_file != ":memory:":
            wal_file = Path(f"{database_file}-wal")
            database_metrics["wal_bytes"] = wal_file.stat().st_size if wal_file.exists() else 0
    jobs = dict(db.execute(select(BriefJob.status, func.count()).group_by(BriefJob.status)).all())
    oldest = db.scalar(
        select(func.min(BriefJob.created)).where(
            BriefJob.status.in_(["QUEUED", "RETRY", "RUNNING"])
        )
    )
    return {
        "database": database_metrics,
        "jobs": jobs,
        "oldest_active_job_seconds": round(now - oldest, 1) if oldest else None,
        "pending_analysis": db.scalar(
            select(func.count()).select_from(Comment).where(Comment.status == "PENDING_ANALYSIS")
        ),
        "deferred_analysis": db.scalar(
            select(func.count())
            .select_from(Comment)
            .where(Comment.status == "PENDING_ANALYSIS", Comment.analysis_next_attempt > 0)
        ),
        "ml_fallback": fallback_status(),
        "ml_circuit": primary_circuit.snapshot(),
        "reanalysis_jobs": dict(
            db.execute(
                select(ReanalysisJob.status, func.count()).group_by(ReanalysisJob.status)
            ).all()
        ),
        "expired_worker_leases": db.scalar(
            select(func.count())
            .select_from(BriefJob)
            .where(BriefJob.status == "RUNNING", BriefJob.updated < now - 120)
        ),
    }
