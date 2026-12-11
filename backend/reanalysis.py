"""Primary-only recovery checks for content published by the local fallback."""

import hashlib
import time

import httpx
from sqlalchemy import select, update

from . import guardrails, services
from .alerts import notify_admin
from .circuit import CircuitOpen, primary_circuit
from .config import settings
from .db import Session
from .guardrails import GuardUnavailable, ResourceBusy
from .models import Comment, Decision, Policy, ReanalysisJob, ReviewCase, uid
from .releases import fingerprint
from .schemas import LABELS, MLResponse
from .services import OPEN, active_policy, audit, ensure_case, notify


def lease_seconds():
    return max(120, int(settings.ml_timeout_seconds) + 60)


def _primary(text, comment_id, version):
    config = services.release_config()
    if config["mode"] != "transformer":
        raise ValueError("PRIMARY_MODE_CHANGED")
    release_id = fingerprint(config)
    scope = release_id + ":" + hashlib.sha256(text.encode()).hexdigest()
    with (
        guardrails.lease("ml:global", settings.ml_max_concurrent, lease_seconds()),
        guardrails.lease("ml:input:" + scope, 1, lease_seconds()),
    ):
        ticket = primary_circuit.acquire()
        try:
            guardrails.take("ml:calls", settings.ml_calls_per_minute, 60)
            with httpx.Client(timeout=settings.ml_timeout_seconds) as client:
                response = client.post(
                    settings.ml_url + "/predict",
                    json={"comment_id": comment_id, "content_version": version, "text": text},
                    headers={"Authorization": "Bearer " + settings.ml_service_token},
                )
            response.raise_for_status()
            data = MLResponse.model_validate(response.json())
            if (
                data.content_version != version
                or data.mode != "transformer"
                or data.model_version != config["model_version"]
                or data.threshold_version != config["threshold_version"]
                or data.release_id != release_id
            ):
                raise ValueError("MODEL_THRESHOLD_VERSION_MISMATCH")
        except (ResourceBusy, GuardUnavailable):
            primary_circuit.cancel(ticket)
            raise
        except Exception:
            primary_circuit.complete(
                ticket, False, settings.ml_circuit_failures, settings.ml_circuit_cooldown_seconds
            )
            raise
        primary_circuit.complete(
            ticket, True, settings.ml_circuit_failures, settings.ml_circuit_cooldown_seconds
        )
    return data, config


def _retry(job_id, token, error, *, defer=False, delay=None):
    failed = False
    attempts = 0
    comment_id = None
    with Session() as db:
        job = db.scalar(
            select(ReanalysisJob)
            .where(
                ReanalysisJob.id == job_id,
                ReanalysisJob.status == "RUNNING",
                ReanalysisJob.lease == token,
            )
            .with_for_update()
        )
        if not job:
            return
        # A CAS also serializes concurrent completions on SQLite.
        owned = db.execute(
            update(ReanalysisJob)
            .where(
                ReanalysisJob.id == job_id,
                ReanalysisJob.status == "RUNNING",
                ReanalysisJob.lease == token,
            )
            .values(updated=time.time())
        ).rowcount
        if not owned:
            return
        if defer:
            job.attempts = max(0, job.attempts - 1)
        attempts = job.attempts
        comment_id = job.comment_id
        failed = not defer and attempts >= settings.ml_reanalysis_max_attempts
        job.status = "FAILED" if failed else "RETRY"
        job.error = error
        job.lease = None
        job.next_attempt = (
            0
            if failed
            else time.time()
            + (
                delay
                if delay is not None
                else min(3600, settings.ml_reanalysis_retry_seconds * 2 ** max(0, attempts - 1))
            )
        )
        audit(
            db,
            None,
            "REANALYSIS_" + job.status,
            job.comment_id,
            job_id=job.id,
            error=error,
            attempts=attempts,
        )
        db.commit()
    if failed:
        notify_admin(
            "ML_REANALYSIS_FAILED:" + job_id,
            "WARNING",
            "Chấm lại ML chưa hoàn tất",
            "Một bình luận đã đăng bằng mô hình dự phòng chưa được ML chính chấm lại.",
            "Kiểm tra ML rồi chọn Thử chấm lại ML để xử lý tiếp.",
            {"job_id": job_id, "comment_id": comment_id, "error": error, "attempts": attempts},
        )


def _finish(job_id, token, data, config, duration_ms):
    if fingerprint(services.release_config()) != fingerprint(config):
        raise ValueError("MODEL_THRESHOLD_VERSION_MISMATCH")
    with Session() as db:
        job = db.get(ReanalysisJob, job_id)
        if not job:
            return
        # Keep the same case -> comment lock order as human decisions and deletion.
        case = db.scalar(
            select(ReviewCase).where(ReviewCase.comment_id == job.comment_id).with_for_update()
        )
        initial_case_id = case.id if case else None
        db.execute(
            update(Comment).where(Comment.id == job.comment_id).values(status=Comment.status)
        )
        owned = db.execute(
            update(ReanalysisJob)
            .where(
                ReanalysisJob.id == job_id,
                ReanalysisJob.status == "RUNNING",
                ReanalysisJob.lease == token,
            )
            .values(updated=time.time())
        ).rowcount
        if not owned:
            db.rollback()
            return
        db.expire_all()
        job = db.get(ReanalysisJob, job_id)
        c = db.get(Comment, job.comment_id)
        if not c or c.status == "DELETED" or c.content_version != job.content_version:
            job.status, job.error, job.lease = "SKIPPED", "CONTENT_CHANGED_OR_DELETED", None
            audit(db, None, "REANALYSIS_SKIPPED", job.comment_id, job_id=job.id)
            db.commit()
            return
        case = db.scalar(select(ReviewCase).where(ReviewCase.comment_id == c.id))
        # A report may have created a case while we waited for the comment lock.
        # Reacquire in case -> comment order before touching that new case.
        if case and not initial_case_id:
            db.rollback()
            return _finish(job_id, token, data, config, duration_ms)
        human_decision = case and db.scalar(select(Decision.id).where(Decision.case_id == case.id))
        applied = (
            not human_decision
            and c.status in ("PUBLISHED", "HELD")
            and (not case or case.status in OPEN)
        )
        policy = db.get(Policy, case.policy_version) if case else active_policy(db)
        hit = [label for label in LABELS if data.scores[label] >= config["thresholds"][label]]
        if applied:
            if not policy:
                raise ValueError("POLICY_UNAVAILABLE")
            covered = {label for clause in policy.clauses for label in clause.get("labels", [])}
            if not set(hit).issubset(covered):
                raise ValueError("POLICY_LABEL_COVERAGE_MISSING")
            if hit and c.status == "PUBLISHED":
                c.status = "HELD"
                notify(db, c, "Bình luận được tạm giữ sau khi ML chính chấm lại để kiểm duyệt.")
            if case and case.status in OPEN:
                # New evidence invalidates old briefs without resetting report ownership.
                case.version += 1
                case.context_version = uid()
                if hit:
                    case.reason = (case.reason + "; ML_REANALYSIS: " + ", ".join(hit))[:200]
                    case.priority = max(
                        case.priority,
                        3
                        if any(
                            label in hit for label in ("threat", "severe_toxic", "identity_hate")
                        )
                        else 2,
                    )
            elif hit and not case:
                case = ensure_case(
                    db,
                    c,
                    "ML_REANALYSIS: " + ", ".join(hit),
                    3
                    if any(label in hit for label in ("threat", "severe_toxic", "identity_hate"))
                    else 2,
                )
        job.result = {
            "scores": data.scores,
            "model_version": data.model_version,
            "threshold_version": data.threshold_version,
            "thresholds": config["thresholds"],
            "release_id": fingerprint(config),
            "content_version": job.content_version,
            "policy_version": policy.id if policy else None,
            "duration_ms": duration_ms,
            "mode": data.mode,
            "error": None,
            "fallback_used": False,
            "applied": bool(applied),
        }
        job.status, job.error, job.lease = "DONE", None, None
        job.next_attempt = 0
        audit(
            db,
            None,
            "REANALYSIS_DONE",
            c.id,
            job_id=job.id,
            status=c.status,
            matched_labels=hit,
            applied=bool(applied),
            release_id=data.release_id,
        )
        db.commit()


def process(job_id):
    if not settings.ml_reanalysis_enabled or settings.ml_mode != "transformer":
        return
    token = uid()
    started = time.perf_counter()
    with Session() as db:
        owned = db.execute(
            update(ReanalysisJob)
            .where(
                ReanalysisJob.id == job_id,
                ReanalysisJob.status.in_(["QUEUED", "RETRY"]),
                ReanalysisJob.next_attempt <= time.time(),
            )
            .values(
                status="RUNNING",
                lease=token,
                updated=time.time(),
                attempts=ReanalysisJob.attempts + 1,
            )
        ).rowcount
        if not owned:
            db.rollback()
            return
        job = db.get(ReanalysisJob, job_id)
        c = db.get(Comment, job.comment_id)
        if not c or c.status == "DELETED" or c.content_version != job.content_version:
            job.status, job.error, job.lease = "SKIPPED", "CONTENT_CHANGED_OR_DELETED", None
            audit(db, None, "REANALYSIS_SKIPPED", job.comment_id, job_id=job.id)
            db.commit()
            return
        text, comment_id, version = c.text, c.id, c.content_version
        db.commit()
    try:
        data, config = _primary(text, comment_id, version)
        _finish(job_id, token, data, config, round((time.perf_counter() - started) * 1000, 2))
    except CircuitOpen:
        _retry(
            job_id,
            token,
            "ML_CIRCUIT_OPEN",
            defer=True,
            delay=max(1, primary_circuit.snapshot()["retry_after_seconds"]),
        )
    except (ResourceBusy, GuardUnavailable) as exc:
        _retry(
            job_id,
            token,
            "ML_CAPACITY_UNAVAILABLE",
            defer=True,
            delay=exc.retry_after if isinstance(exc, ResourceBusy) else 5,
        )
    except Exception as exc:
        # Persist a safe code, never transport details, credentials or comment text.
        error = (
            str(exc)
            if str(exc)
            in {
                "PRIMARY_MODE_CHANGED",
                "MODEL_THRESHOLD_VERSION_MISMATCH",
                "POLICY_UNAVAILABLE",
                "POLICY_LABEL_COVERAGE_MISSING",
            }
            else "ML_OR_MODEL_UNAVAILABLE"
        )
        _retry(job_id, token, error)


def tick():
    if not settings.ml_reanalysis_enabled or settings.ml_mode != "transformer":
        return
    now = time.time()
    with Session() as db:
        expired = list(
            db.scalars(
                select(ReanalysisJob).where(
                    ReanalysisJob.status == "RUNNING", ReanalysisJob.updated < now - lease_seconds()
                )
            )
        )
    for job in expired:
        _retry(job.id, job.lease, "WORKER_LEASE_EXPIRED")
    with Session() as db:
        ids = list(
            db.scalars(
                select(ReanalysisJob.id)
                .where(
                    ReanalysisJob.status.in_(["QUEUED", "RETRY"]), ReanalysisJob.next_attempt <= now
                )
                .order_by(ReanalysisJob.created, ReanalysisJob.id)
                .limit(settings.ml_reanalysis_batch_size)
            )
        )
    for job_id in ids:
        process(job_id)
