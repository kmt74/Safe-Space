"""Durable primary reanalysis, including existing fallback publications."""

import time
import uuid

import sqlalchemy as sa
from alembic import op

revision = "013"
down_revision = "012"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "reanalysis_jobs" not in tables:
        op.create_table(
            "reanalysis_jobs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("comment_id", sa.String(36), sa.ForeignKey("comments.id"), nullable=False),
            sa.Column("content_version", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False),
            sa.Column("next_attempt", sa.Float(), nullable=False),
            sa.Column("lease", sa.String(36), nullable=True),
            sa.Column("result", sa.JSON(), nullable=True),
            sa.Column("error", sa.String(120), nullable=True),
            sa.Column("created", sa.Float(), nullable=False),
            sa.Column("updated", sa.Float(), nullable=False),
            sa.UniqueConstraint("comment_id", "content_version"),
        )
        op.create_index(
            "ix_reanalysis_due", "reanalysis_jobs", ["status", "next_attempt", "created"]
        )
    # Very old partial schemas may have no inference/audit data to recover.
    required = {
        "comments": {"id", "status", "content_version"},
        "predictions": {"comment_id", "mode", "content_version"},
        "audit": {"object_id", "event", "details"},
    }
    if any(
        name not in tables
        or not columns.issubset({c["name"] for c in sa.inspect(bind).get_columns(name)})
        for name, columns in required.items()
    ):
        return
    metadata = sa.MetaData()
    comments, predictions, audits, jobs = (
        sa.Table(name, metadata, autoload_with=bind)
        for name in ("comments", "predictions", "audit", "reanalysis_jobs")
    )
    candidates = (
        sa.select(comments.c.id, comments.c.content_version)
        .join(predictions, predictions.c.comment_id == comments.c.id)
        .where(
            comments.c.status == "PUBLISHED",
            predictions.c.mode == "baseline",
            predictions.c.content_version == comments.c.content_version,
            sa.exists(
                sa.select(1).where(
                    audits.c.object_id == comments.c.id,
                    audits.c.event == "COMMENT_ROUTED",
                    audits.c.details["fallback_used"].as_boolean() == sa.true(),
                )
            ),
            ~sa.exists(
                sa.select(1).where(
                    jobs.c.comment_id == comments.c.id,
                    jobs.c.content_version == comments.c.content_version,
                )
            ),
        )
    )
    now = time.time()
    for row in bind.execute(candidates).mappings():
        bind.execute(
            jobs.insert().values(
                id=str(uuid.uuid4()),
                comment_id=row["id"],
                content_version=row["content_version"],
                status="QUEUED",
                attempts=0,
                next_attempt=0,
                created=now,
                updated=now,
            )
        )


def downgrade():
    op.drop_table("reanalysis_jobs")
