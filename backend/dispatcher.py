import logging
import time

from sqlalchemy import or_, select, update

from .config import settings
from .db import Session
from .models import BriefJob, Comment, Outbox
from .services import analyze
from .telemetry import emit

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("dispatcher")


def tick():
    now = time.time()
    lease_seconds = settings.brief_time_limits()["lease"]
    with Session() as db:
        expired = list(
            db.scalars(
                select(BriefJob).where(
                    BriefJob.status == "RUNNING",
                    BriefJob.updated < now - lease_seconds,
                )
            )
        )
        for job in expired:
            db.execute(
                update(BriefJob)
                .where(
                    BriefJob.id == job.id,
                    BriefJob.status == "RUNNING",
                    BriefJob.updated < now - lease_seconds,
                )
                .values(
                    status="RETRY" if job.attempts < settings.job_max_attempts else "FAILED",
                    error="WORKER_LEASE_EXPIRED",
                    lease=None,
                    updated=now,
                )
            )
        db.commit()
        ids = list(
            db.scalars(
                select(Outbox.job_id)
                .join(BriefJob, Outbox.job_id == BriefJob.id)
                .where(BriefJob.status.in_(["QUEUED", "RETRY"]), Outbox.last_sent < now - 10)
                .limit(20)
            )
        )
        pending = list(
            db.scalars(
                select(Comment.id)
                .where(
                    Comment.status == "PENDING_ANALYSIS",
                    Comment.analysis_next_attempt <= now,
                    or_(
                        Comment.analysis_next_attempt > 0,
                        Comment.analysis_attempts > 0,
                        Comment.created < now - 30,
                    ),
                )
                .order_by(Comment.analysis_next_attempt, Comment.created, Comment.id)
                .limit(10)
            )
        )
    for cid in pending:
        analyze(cid)
    if pending:
        emit("dispatcher_batch", selected=len(pending))
    for job_id in ids:
        if settings.job_mode == "celery":
            from .tasks import celery

            celery.send_task("generate_brief", args=[job_id], task_id=job_id, retry=False)
        else:
            from .jobs import process_job

            process_job(job_id)
        # If publish succeeded but this commit fails, replay is safe due to job CAS.
        with Session() as db:
            db.execute(update(Outbox).where(Outbox.job_id == job_id).values(last_sent=time.time()))
            db.commit()
    # Recovery checks use a small batch after new content and brief dispatch.
    from .reanalysis import tick as reanalysis_tick

    reanalysis_tick()


if __name__ == "__main__":
    while True:
        try:
            tick()
        except Exception:
            log.exception("Dispatch/recovery failed; retrying on next tick")
        time.sleep(settings.dispatcher_interval_seconds)
