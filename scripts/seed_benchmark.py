"""Seed a synthetic pilot-sized dataset into the isolated PostgreSQL benchmark DB only."""

import argparse
import json
import time
import uuid

from sqlalchemy import func, select

from backend.config import settings
from backend.db import Session
from backend.models import Audit, Comment, Decision, Policy, Prediction, ReviewCase, User
from backend.schemas import LABELS

EXPECTED_DATABASE_URL = (
    "postgresql+psycopg://safespace_test:pg-race-test-only@postgres:5432/safespace_pg_races"
)
MARKER = "task9-benchmark-"


def seed(comments_count):
    if settings.database_url != EXPECTED_DATABASE_URL or settings.app_env == "production":
        raise RuntimeError("Benchmark seeding refuses to run outside its isolated PostgreSQL DB")
    if not 1 <= comments_count <= 100_000:
        raise ValueError("comments must be between 1 and 100000")

    with Session() as db:
        existing = db.scalar(
            select(func.count())
            .select_from(Comment)
            .where(Comment.idempotency_key.like(MARKER + "%"))
        )
        if existing:
            raise RuntimeError("Benchmark marker already exists; use a fresh isolated DB")

        author = db.scalar(select(User).where(User.email == "moderator@integration.test"))
        policy = db.scalar(select(Policy).order_by(Policy.id.desc()).limit(1))
        if not author or not policy:
            raise RuntimeError("Benchmark bootstrap account or policy is missing")

        now = time.time()
        scores = {label: 0.01 for label in LABELS}
        thresholds = {label: 0.5 for label in LABELS}
        comments, predictions, cases, decisions, audits = [], [], [], [], []
        for index in range(comments_count):
            comment_id = str(uuid.uuid4())
            case_id = str(uuid.uuid4())
            created = now - (comments_count - index) * 60
            has_case = index % 5 == 0
            status = "HELD" if has_case else "PUBLISHED"
            comments.append(
                Comment(
                    id=comment_id,
                    author_id=author.id,
                    parent_id=None,
                    text=f"Synthetic benchmark record group {index % 50:02d} with respectful discussion.",
                    status=status,
                    content_version=1,
                    idempotency_key=f"{MARKER}{index}",
                    created=created,
                    deleted_at=None,
                    analysis_attempts=1,
                    analysis_next_attempt=0,
                )
            )
            predictions.append(
                Prediction(
                    id=str(uuid.uuid4()),
                    comment_id=comment_id,
                    scores=scores,
                    model_version="synthetic-benchmark",
                    threshold_version="synthetic-benchmark",
                    thresholds=thresholds,
                    policy_version=policy.id,
                    content_version=1,
                    duration_ms=5,
                    error=None,
                    mode="synthetic",
                )
            )
            audits.append(
                Audit(
                    id=str(uuid.uuid4()),
                    actor_id=None,
                    event="COMMENT_ROUTED",
                    object_id=comment_id,
                    details={"synthetic": True, "fallback_used": False},
                    created=created,
                )
            )
            if has_case:
                closed = index % 10 == 0
                cases.append(
                    ReviewCase(
                        id=case_id,
                        comment_id=comment_id,
                        status="CLOSED" if closed else "OPEN",
                        kind="review",
                        reason="Synthetic benchmark case",
                        priority=1 + index % 3,
                        version=1,
                        context_version=str(uuid.uuid4()),
                        policy_version=policy.id,
                        assigned_to=None,
                        created=created,
                    )
                )
                if closed:
                    decisions.append(
                        Decision(
                            id=str(uuid.uuid4()),
                            case_id=case_id,
                            actor_id=author.id,
                            action="HIDE",
                            reason="Synthetic benchmark decision",
                            versions={"synthetic": True},
                            created=created + 30,
                        )
                    )

        db.add_all(comments + predictions + cases + audits)
        db.flush()
        db.add_all(decisions)
        db.commit()

    return {
        "comments": comments_count,
        "predictions": comments_count,
        "review_cases": len(cases),
        "decisions": len(decisions),
        "audit": len(audits),
        "marker": MARKER,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comments", type=int, default=5000)
    args = parser.parse_args()
    print(json.dumps(seed(args.comments), sort_keys=True))


if __name__ == "__main__":
    main()
