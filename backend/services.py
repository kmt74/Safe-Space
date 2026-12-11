import hashlib
import time
from collections import defaultdict
from pathlib import Path

import httpx
from fastapi import HTTPException
from sqlalchemy import func, select, update

from . import guardrails
from .brief_config import generation_config
from .circuit import CircuitOpen, primary_circuit
from .config import settings
from .db import Session
from .fallback import fallback_enabled, fallback_prediction
from .guardrails import GuardUnavailable, ResourceBusy
from .models import (
    Appeal,
    Audit,
    BriefJob,
    Comment,
    CommentLike,
    CommentRepost,
    CommentSave,
    Decision,
    Notification,
    Outbox,
    Policy,
    Prediction,
    ReanalysisJob,
    Report,
    ReviewCase,
    SpamAlert,
    User,
    uid,
)
from .releases import fingerprint, load_release
from .rules import observe_rules
from .schemas import LABELS, MLResponse

OPEN = ("OPEN", "UNDER_REVIEW", "NEEDS_MORE_REVIEW", "APPEALED")


def active_policy(db):
    return db.scalar(select(Policy).order_by(Policy.id.desc()).limit(1))


def audit(db, actor, event, obj, **details):
    db.add(Audit(actor_id=actor, event=event, object_id=obj, details=details))


def notify(db, c, message):
    db.add(Notification(user_id=c.author_id, comment_id=c.id, message=message))


def release_config():
    return load_release(settings.ml_mode, str(Path(settings.model_dir).resolve()))


def ensure_case(db, c, reason, priority=1, kind="review"):
    case = db.scalar(select(ReviewCase).where(ReviewCase.comment_id == c.id))
    policy = active_policy(db)
    if not case:
        case = ReviewCase(
            comment_id=c.id,
            reason=reason,
            priority=priority,
            kind=kind,
            policy_version=policy.id if policy else None,
        )
        db.add(case)
        db.flush()
    else:
        case.version += 1
        case.context_version = uid()
        case.status = "APPEALED" if kind == "appeal" else "OPEN"
        case.kind = kind
        case.reason = reason
        case.priority = max(priority, case.priority)
        case.assigned_to = None
        case.policy_version = policy.id if policy else None
    return case


def analyze(comment_id):
    from .telemetry import context, span

    with context(comment_id=comment_id), span("analysis"):
        _admit_analysis(comment_id)


def _admit_analysis(comment_id):
    from .telemetry import emit

    with Session() as db:
        c = db.get(Comment, comment_id)
        if not c or c.status != "PENDING_ANALYSIS" or c.analysis_next_attempt > time.time():
            return
        # Exact input only: normalization is a spam signal, never a cached toxicity verdict.
        try:
            release = fingerprint(release_config())
        except (OSError, ValueError, KeyError):
            release = (
                "unavailable:" + comment_id
            )  # Existing fallback/error routing owns this failure.
        scope = release + ":" + hashlib.sha256(c.text.encode()).hexdigest()
        version = c.content_version
        created, retry_due = c.created, c.analysis_next_attempt
    lease_started = time.perf_counter()
    try:
        with (
            guardrails.lease(
                "ml:global",
                settings.ml_max_concurrent,
                max(120, int(settings.ml_timeout_seconds * 2) + 30),
            ),
            guardrails.lease("ml:input:" + scope, 1),
        ):
            emit(
                "ml_lease",
                elapsed_ms=round((time.perf_counter() - lease_started) * 1000, 2),
                outcome="acquired",
                queue_age_ms=round((time.time() - created) * 1000, 2),
                retry_overdue_ms=round(max(0, time.time() - retry_due) * 1000, 2)
                if retry_due
                else 0,
            )
            _analyze(comment_id, scope)
    except (ResourceBusy, GuardUnavailable) as exc:
        # Capacity problems stay pending and do not flood the moderator queue.
        reason = exc.reason if isinstance(exc, ResourceBusy) else "guard_unavailable"
        delay = (
            settings.ml_capacity_retry_seconds
            if reason == "lease_busy"
            else exc.retry_after + 1
            if isinstance(exc, ResourceBusy)
            else 5
        )
        next_attempt = time.time() + delay
        with Session() as db:
            db.execute(
                update(Comment)
                .where(
                    Comment.id == comment_id,
                    Comment.content_version == version,
                    Comment.status == "PENDING_ANALYSIS",
                )
                .values(analysis_next_attempt=next_attempt)
            )
            db.commit()
        emit(
            "analysis_retry",
            outcome="deferred",
            reason=reason,
            retry_due_at=next_attempt,
            retry_in_seconds=delay,
            queue_age_ms=round((time.time() - created) * 1000, 2),
        )


def _analyze(comment_id, cache_scope):
    from .telemetry import emit, span

    started = time.perf_counter()
    with Session() as db:
        c = db.get(Comment, comment_id)
        if not c or c.status != "PENDING_ANALYSIS":
            return
        text, version = c.text, c.content_version
        if c.analysis_next_attempt > time.time():
            return
        retry_attempt = c.analysis_attempts
    observation = observe_rules(text) if settings.ml_rules_shadow_enabled else None
    scores = None
    error = None
    model = "unavailable"
    mode = settings.ml_mode
    config = {}
    unsupported = False
    fallback_allowed = True
    fallback_reason = None
    transient = False
    ticket = None
    try:
        config = release_config()
        cached = guardrails.cache_get(cache_scope)
        if fallback_enabled() and not cached:
            ticket = primary_circuit.acquire()
        for attempt in range(1 if ticket and ticket[1] else 2):
            try:
                if cached:
                    data = MLResponse.model_validate({**cached, "content_version": version})
                else:
                    try:
                        with span("ml_budget"):
                            guardrails.take("ml:calls", settings.ml_calls_per_minute, 60)
                    except ResourceBusy:
                        emit("ml_budget", outcome="rejected", reason="ml_budget_exhausted")
                        raise
                    with (
                        span("ml_http"),
                        httpx.Client(timeout=settings.ml_timeout_seconds) as client,
                    ):
                        r = client.post(
                            settings.ml_url + "/predict",
                            json={
                                "comment_id": comment_id,
                                "content_version": version,
                                "text": text,
                            },
                            headers={"Authorization": "Bearer " + settings.ml_service_token},
                        )
                    if r.status_code == 422:
                        unsupported = True
                        raise ValueError("ML_INPUT_UNSUPPORTED")
                    if 400 <= r.status_code < 500 and r.status_code != 429:
                        fallback_allowed = False
                    r.raise_for_status()
                    data = MLResponse.model_validate(r.json())
                    emit("ml_inference", elapsed_ms=data.inference_ms, outcome="ok")
                if (
                    data.content_version != version
                    or data.mode != settings.ml_mode
                    or data.model_version != config["model_version"]
                    or data.threshold_version != config["threshold_version"]
                    or data.release_id != fingerprint(config)
                ):
                    raise ValueError("MODEL_THRESHOLD_VERSION_MISMATCH")
                scores = data.scores
                model = data.model_version
                mode = data.mode
                if not cached:
                    guardrails.cache_put(cache_scope, data.model_dump())
                break
            except (httpx.HTTPError, ValueError, KeyError):
                scores = None
                if attempt or unsupported or not fallback_allowed or (ticket and ticket[1]):
                    raise
        if ticket:
            primary_circuit.complete(
                ticket, True, settings.ml_circuit_failures, settings.ml_circuit_cooldown_seconds
            )
    except (ResourceBusy, GuardUnavailable):
        if ticket:
            primary_circuit.cancel(ticket)
        raise
    except Exception as exc:
        transient = isinstance(exc, (CircuitOpen, httpx.TransportError)) or (
            isinstance(exc, httpx.HTTPStatusError)
            and (exc.response.status_code == 429 or exc.response.status_code >= 500)
        )
        if ticket:
            primary_circuit.complete(
                ticket,
                not transient,
                settings.ml_circuit_failures,
                settings.ml_circuit_cooldown_seconds,
            )
        if unsupported:
            error = "ML_INPUT_UNSUPPORTED"
        elif isinstance(exc, CircuitOpen):
            error = "ML_CIRCUIT_OPEN"
        elif str(exc) == "MODEL_THRESHOLD_VERSION_MISMATCH":
            error = "MODEL_THRESHOLD_VERSION_MISMATCH"
        else:
            error = "ML_OR_MODEL_UNAVAILABLE"
        if fallback_enabled() and fallback_allowed and not unsupported:
            try:
                scores, config = fallback_prediction(text)
                model = config["model_version"]
                mode = "baseline"
                fallback_reason, error = error, None
            except (ResourceBusy, GuardUnavailable):
                raise
            except Exception:
                # Neither model is usable: defer transient failures before manual review.
                scores = None
    with Session() as db:
        # Compare-and-set serializes recovery/request races, without holding a transaction over HTTP.
        locked = db.execute(
            update(Comment)
            .where(
                Comment.id == comment_id,
                Comment.status == "PENDING_ANALYSIS",
                Comment.content_version == version,
                Comment.analysis_attempts == retry_attempt,
            )
            .values(status="ANALYZING", analysis_attempts=retry_attempt + 1)
        ).rowcount
        if not locked:
            db.rollback()
            return
        c = db.get(Comment, comment_id)
        policy = active_policy(db)
        if not policy:
            error = "POLICY_UNAVAILABLE"
        hit = [label for label in LABELS if scores and scores[label] >= config["thresholds"][label]]
        matched_clauses = (
            [clause["id"] for clause in policy.clauses if set(clause.get("labels", [])) & set(hit)]
            if policy
            else []
        )
        covered = (
            {label for clause in policy.clauses for label in clause.get("labels", [])}
            if policy
            else set()
        )
        if policy and hit and not set(hit).issubset(covered):
            error = "POLICY_LABEL_COVERAGE_MISSING"
        if (
            scores is None
            and transient
            and fallback_enabled()
            and settings.ml_analysis_retry_enabled
            and error in ("ML_OR_MODEL_UNAVAILABLE", "ML_CIRCUIT_OPEN")
            and retry_attempt < settings.ml_analysis_max_retries
        ):
            attempts = retry_attempt + 1
            next_attempt = time.time() + settings.ml_analysis_retry_seconds * (2 ** (attempts - 1))
            c.analysis_next_attempt = next_attempt
            if retry_attempt == 0:
                notify(
                    db,
                    c,
                    "Hệ thống đang thử phân tích lại nội dung. Nội dung chưa hiển thị công khai.",
                )
            c.status = "PENDING_ANALYSIS"
            audit(
                db,
                None,
                "ANALYSIS_DEFERRED",
                c.id,
                attempt=attempts,
                next_attempt=next_attempt,
                error=error,
                rules_shadow=observation,
            )
            db.commit()
            return
        c.analysis_next_attempt = 0
        if error:
            c.status = "UNANALYZED"
            ensure_case(db, c, error, 3)
        elif hit:
            c.status = "HELD"
            ensure_case(
                db,
                c,
                "ML: " + ", ".join(hit),
                3 if any(x in hit for x in ["threat", "severe_toxic", "identity_hate"]) else 2,
            )
        else:
            c.status = "PUBLISHED"
        if c.status == "PUBLISHED" and fallback_reason is not None:
            # Durable recovery work is committed atomically with the fallback verdict.
            db.add(ReanalysisJob(comment_id=c.id, content_version=version))
        db.add(
            Prediction(
                comment_id=c.id,
                scores=scores,
                model_version=model,
                threshold_version=config.get("threshold_version", "unavailable"),
                thresholds=config.get("thresholds", {}),
                policy_version=policy.id if policy else None,
                content_version=version,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
                error=error,
                mode=mode,
            )
        )
        from .abuse import observe_analysis

        observe_analysis(db, c, scores)
        audit(
            db,
            None,
            "COMMENT_ROUTED",
            c.id,
            status=c.status,
            model=model,
            policy=policy.id if policy else None,
            error=error,
            matched_clauses=matched_clauses,
            fallback_used=fallback_reason is not None,
            primary_error=fallback_reason,
            rules_shadow=observation,
            analysis_attempts=retry_attempt + 1,
            prediction_cache_hit=bool(cached) if not error and fallback_reason is None else False,
        )
        notify(
            db,
            c,
            "Bình luận đã được đăng."
            if c.status == "PUBLISHED"
            else "Bình luận đang chờ người kiểm duyệt xem xét.",
        )
        db.commit()
        emit(
            "routing",
            outcome=c.status,
            routing_ms=round((time.time() - c.created) * 1000, 2),
            analysis_ms=round((time.perf_counter() - started) * 1000, 2),
            prediction_cache_hit=bool(cached),
            fallback_used=fallback_reason is not None,
        )


def review_prediction(db, c):
    """Use primary recovery evidence for review, retaining the original prediction."""
    job = db.scalar(
        select(ReanalysisJob).where(
            ReanalysisJob.comment_id == c.id,
            ReanalysisJob.content_version == c.content_version,
            ReanalysisJob.status == "DONE",
        )
    )
    if job and job.result and job.result.get("applied"):
        return {**job.result, "reanalysis_job_id": job.id}
    prediction = db.scalar(select(Prediction).where(Prediction.comment_id == c.id))
    if not prediction:
        return None
    return {
        key: getattr(prediction, key)
        for key in (
            "scores",
            "model_version",
            "threshold_version",
            "policy_version",
            "content_version",
            "duration_ms",
            "error",
            "mode",
            "thresholds",
        )
    }


def make_job(db, case, retry=False):
    existing = db.scalar(
        select(BriefJob).where(
            BriefJob.case_id == case.id, BriefJob.context_version == case.context_version
        )
    )
    if existing:
        if retry and existing.status == "FAILED":
            # Explicit retry may upgrade legacy unpinned jobs; never silently change a queued job.
            if not existing.snapshot.get("metadata", {}).get("generation"):
                config = generation_config()
                existing.snapshot = {
                    **existing.snapshot,
                    "metadata": {**existing.snapshot.get("metadata", {}), "generation": config},
                }
                existing.provider = config["provider"]
                existing.model = config["model"]
            existing.status = "QUEUED"
            existing.attempts = 0
            existing.error = None
            existing.updated = time.time()
            outbox = db.scalar(select(Outbox).where(Outbox.job_id == existing.id))
            outbox.last_sent = 0
        return existing
    c = db.get(Comment, case.comment_id)
    p = db.get(Policy, case.policy_version) if case.policy_version else None
    if not p:
        raise HTTPException(503, "Policy không có sẵn. Vẫn có thể review thủ công.")
    prediction = review_prediction(db, c)
    config = generation_config()
    snapshot = {
        "text": c.text,
        "scores": prediction.get("scores") if prediction else None,
        "policy": {"version": p.id, "clauses": p.clauses},
        "metadata": {
            "content_version": c.content_version,
            "model_version": prediction.get("model_version") if prediction else None,
            "threshold_version": prediction.get("threshold_version") if prediction else None,
            "reanalysis_job_id": prediction.get("reanalysis_job_id") if prediction else None,
            "case_reason": case.reason,
            "generation": config,
        },
        "review_context": {
            "kind": case.kind,
            "reports_are_unverified": True,
            "reports": [
                {"reason": r.reason}
                for r in db.scalars(
                    select(Report)
                    .where(Report.comment_id == c.id)
                    .order_by(Report.created.desc(), Report.id)
                    .limit(20)
                )
            ],
        },
    }
    if case.kind == "appeal":
        appeal = db.scalar(
            select(Appeal)
            .where(Appeal.case_id == case.id, Appeal.outcome.is_(None))
            .order_by(Appeal.created.desc())
            .limit(1)
        )
        decision = db.get(Decision, appeal.decision_id) if appeal else None
        snapshot["review_context"]["appeal"] = (
            {
                "reason": appeal.reason,
                "claim_is_unverified": True,
                "decision": {
                    "id": decision.id,
                    "action": decision.action,
                    "reason": decision.reason,
                    "versions": decision.versions,
                }
                if decision
                else None,
            }
            if appeal
            else None
        )
    job = BriefJob(
        case_id=case.id,
        context_version=case.context_version,
        snapshot=snapshot,
        provider=config["provider"],
        model=config["model"],
    )
    db.add(job)
    db.flush()
    db.add(Outbox(job_id=job.id))
    return job


def case_lock(db, case_id, expected):
    changed = db.execute(
        update(ReviewCase)
        .where(
            ReviewCase.id == case_id, ReviewCase.version == expected, ReviewCase.status.in_(OPEN)
        )
        .values(version=ReviewCase.version + 1)
    ).rowcount
    if not changed:
        db.rollback()
        raise HTTPException(409, "Case đã thay đổi hoặc đã đóng. Hãy tải lại trước khi quyết định.")
    db.expire_all()
    return db.get(ReviewCase, case_id)


def public_comments():
    """Exclude unpublished content and every descendant of an unpublished ancestor."""
    blocked = select(Comment.id).where(Comment.status != "PUBLISHED").cte(recursive=True)
    blocked = blocked.union_all(select(Comment.id).join(blocked, Comment.parent_id == blocked.c.id))
    return Comment.id.not_in(select(blocked.c.id))


def public_comment(db, comment_id):
    c = db.scalar(select(Comment).where(Comment.id == comment_id, public_comments()))
    if not c:
        raise HTTPException(404, "Không tìm thấy bài viết hoặc phản hồi.")
    return c


def comments_view(db, comments, full=False, user_id=None, case_lookup=None):
    if not comments:
        return []
    comment_ids = [c.id for c in comments]
    reply_counts = dict(
        db.execute(
            select(Comment.parent_id, func.count(Comment.id))
            .where(Comment.parent_id.in_(comment_ids), public_comments())
            .group_by(Comment.parent_id)
        ).all()
    )
    like_counts = dict(
        db.execute(
            select(CommentLike.comment_id, func.count(CommentLike.id))
            .where(CommentLike.comment_id.in_(comment_ids))
            .group_by(CommentLike.comment_id)
        ).all()
    )
    my_likes = set()
    if user_id:
        my_likes = set(
            db.scalars(
                select(CommentLike.comment_id).where(
                    CommentLike.comment_id.in_(comment_ids), CommentLike.user_id == user_id
                )
            ).all()
        )
    saved_ids, reposted_ids = set(), set()
    if user_id:
        saved_ids = set(
            db.scalars(
                select(CommentSave.comment_id).where(
                    CommentSave.comment_id.in_(comment_ids), CommentSave.user_id == user_id
                )
            )
        )
        reposted_ids = set(
            db.scalars(
                select(CommentRepost.comment_id).where(
                    CommentRepost.comment_id.in_(comment_ids), CommentRepost.user_id == user_id
                )
            )
        )
    repost_counts = dict(
        db.execute(
            select(CommentRepost.comment_id, func.count(CommentRepost.id))
            .where(CommentRepost.comment_id.in_(comment_ids))
            .group_by(CommentRepost.comment_id)
        ).all()
    )
    author_ids = list(set(c.author_id for c in comments))
    authors = {u.id: u.name for u in db.scalars(select(User).where(User.id.in_(author_ids))).all()}
    predictions = {}
    reanalyses = {}
    routed_audits = {}
    cases_by_comment = case_lookup or {}
    decisions_by_case = defaultdict(list)
    if full:
        reanalyses = {
            (job.comment_id, job.content_version): job
            for job in db.scalars(
                select(ReanalysisJob).where(ReanalysisJob.comment_id.in_(comment_ids))
            )
        }
        predictions = {
            prediction.comment_id: prediction
            for prediction in db.scalars(
                select(Prediction).where(Prediction.comment_id.in_(comment_ids))
            )
        }
        if case_lookup is None:
            cases_by_comment = {
                case.comment_id: case
                for case in db.scalars(
                    select(ReviewCase).where(ReviewCase.comment_id.in_(comment_ids))
                )
            }
        latest_audit = (
            select(
                Audit.id.label("audit_id"),
                func.row_number()
                .over(
                    partition_by=Audit.object_id,
                    order_by=(Audit.created.desc(), Audit.id.desc()),
                )
                .label("position"),
            )
            .where(Audit.object_id.in_(comment_ids), Audit.event == "COMMENT_ROUTED")
            .subquery()
        )
        routed_audits = {
            entry.object_id: entry
            for entry in db.scalars(
                select(Audit)
                .join(latest_audit, Audit.id == latest_audit.c.audit_id)
                .where(latest_audit.c.position == 1)
            )
        }
        case_ids = [case.id for case in cases_by_comment.values()]
        if case_ids:
            for decision in db.scalars(
                select(Decision)
                .where(Decision.case_id.in_(case_ids))
                .order_by(Decision.created, Decision.id)
            ):
                decisions_by_case[decision.case_id].append(decision)
    results = []
    for c in comments:
        res = {
            "id": c.id,
            "parent_id": c.parent_id,
            "replies_count": reply_counts.get(c.id, 0),
            "text": c.text,
            "status": c.status,
            "author": authors.get(c.author_id, "Ẩn danh"),
            "author_id": c.author_id,
            "created": c.created,
            "likes_count": like_counts.get(c.id, 0),
            "liked_by_me": c.id in my_likes,
            "saved_by_me": c.id in saved_ids,
            "reposted_by_me": c.id in reposted_ids,
            "reposts_count": repost_counts.get(c.id, 0),
        }
        if full:
            job = reanalyses.get((c.id, c.content_version))
            res["reanalysis"] = (
                {
                    key: getattr(job, key)
                    for key in ("id", "status", "attempts", "next_attempt", "error", "result")
                }
                if job
                else None
            )
            pred = predictions.get(c.id)
            if not pred:
                res["prediction"] = None
            else:
                routed_audit = routed_audits.get(c.id)
                res["prediction"] = {
                    k: getattr(pred, k)
                    for k in [
                        "scores",
                        "model_version",
                        "threshold_version",
                        "policy_version",
                        "duration_ms",
                        "error",
                        "mode",
                        "thresholds",
                    ]
                }
                res["prediction"]["fallback_used"] = (
                    bool((routed_audit.details or {}).get("fallback_used"))
                    if routed_audit
                    else None
                )
            case = cases_by_comment.get(c.id)
            res["case_id"] = case.id if case else None
            res["decisions"] = (
                [
                    {
                        "id": d.id,
                        "action": d.action,
                        "reason": d.reason,
                        "created": d.created,
                        "versions": d.versions,
                    }
                    for d in decisions_by_case.get(case.id, [])
                ]
                if case
                else []
            )
        results.append(res)
    return results


def comment_view(db, c, full=False, user_id=None):
    if not c:
        return None
    return comments_view(db, [c], full=full, user_id=user_id)[0]


def brief_view(job, case):
    result = {
        k: getattr(job, k)
        for k in [
            "id",
            "context_version",
            "status",
            "provider",
            "model",
            "result",
            "error",
            "attempts",
            "duration_ms",
            "created",
        ]
    }
    result["prompt_version"] = (
        job.snapshot.get("metadata", {})
        .get("generation", {})
        .get("prompt_version", "legacy-unpinned")
    )
    result["is_current"] = job.context_version == case.context_version and case.status != "CLOSED"
    if not result["is_current"]:
        result["status"] = "STALE"
    return result


def cases_view(db, cases):
    cases = list(cases)
    if not cases:
        return []

    case_ids = [case.id for case in cases]
    comment_ids = [case.comment_id for case in cases]
    cases_by_id = {case.id: case for case in cases}
    cases_by_comment = {case.comment_id: case for case in cases}
    comments = list(db.scalars(select(Comment).where(Comment.id.in_(comment_ids))))
    comments_by_id = {comment.id: comment for comment in comments}
    comment_views = {
        view["id"]: view
        for view in comments_view(db, comments, full=True, case_lookup=cases_by_comment)
    }
    jobs_by_case = {}
    for job in db.scalars(select(BriefJob).where(BriefJob.case_id.in_(case_ids))):
        case = cases_by_id.get(job.case_id)
        if case and case.context_version == job.context_version:
            jobs_by_case[job.case_id] = job

    policy_ids = {case.policy_version for case in cases if case.policy_version}
    policies = (
        {
            policy.id: policy
            for policy in db.scalars(select(Policy).where(Policy.id.in_(policy_ids)))
        }
        if policy_ids
        else {}
    )

    appeals_by_case = defaultdict(list)
    for appeal in db.scalars(
        select(Appeal)
        .where(Appeal.case_id.in_(case_ids))
        .order_by(Appeal.case_id, Appeal.created, Appeal.id)
    ):
        appeals_by_case[appeal.case_id].append(appeal)

    reports_by_comment = defaultdict(list)
    for report in db.scalars(
        select(Report).where(Report.comment_id.in_(comment_ids)).order_by(Report.created, Report.id)
    ):
        reports_by_comment[report.comment_id].append(report)

    author_ids = {comment.author_id for comment in comments}
    alerts_by_author = (
        {
            alert.active_user_id: alert
            for alert in db.scalars(
                select(SpamAlert).where(SpamAlert.active_user_id.in_(author_ids))
            )
        }
        if author_ids
        else {}
    )

    results = []
    for case in cases:
        comment = comments_by_id.get(case.comment_id)
        job = jobs_by_case.get(case.id)
        policy = policies.get(case.policy_version)
        result = {
            key: getattr(case, key)
            for key in [
                "id",
                "status",
                "kind",
                "reason",
                "priority",
                "version",
                "context_version",
                "policy_version",
                "assigned_to",
                "created",
            ]
        }
        result["comment"] = comment_views.get(case.comment_id)
        alert = alerts_by_author.get(comment.author_id) if comment else None
        result["spam_alert"] = (
            {"id": alert.id, "user_id": alert.user_id, "reason": alert.reason} if alert else None
        )
        result["brief"] = None if not job else brief_view(job, case)
        result["policy"] = {"version": policy.id, "clauses": policy.clauses} if policy else None
        result["brief_unavailable_reason"] = (
            "CASE_CLOSED"
            if case.status == "CLOSED"
            else ("POLICY_UNAVAILABLE" if not policy else ("NOT_REQUESTED" if not job else None))
        )
        result["appeals"] = [
            {
                "id": appeal.id,
                "reason": appeal.reason,
                "outcome": appeal.outcome,
                "created": appeal.created,
            }
            for appeal in appeals_by_case.get(case.id, [])
        ]
        result["reports"] = (
            [
                {"reason": report.reason, "created": report.created}
                for report in reports_by_comment.get(comment.id, [])
            ]
            if comment
            else []
        )
        results.append(result)
    return results


def case_view(db, case):
    return cases_view(db, [case])[0]
