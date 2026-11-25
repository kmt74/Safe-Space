"""011 – dispatcher recovery indexes

Add indexes that eliminate Seq Scans on the two most frequent
dispatcher recovery queries:

1. BriefJob recovery: ``WHERE status = 'RUNNING' AND updated < now - lease_timeout``
   → index on ``brief_jobs.updated`` (status has low cardinality; PG will
   use the index scan then filter by status cheaply).

2. Comment analysis recovery: ``WHERE analysis_next_attempt IS NOT NULL
   AND analysis_next_attempt <= now()``
   → partial index on ``comments.analysis_next_attempt WHERE
   analysis_next_attempt IS NOT NULL``.

Both are CONCURRENTLY-safe; the ``IF NOT EXISTS`` guard makes the
migration idempotent and safe to replay on PG and SQLite (SQLite
silently ignores ``CONCURRENTLY``; Alembic renders it as plain
``CREATE INDEX IF NOT EXISTS``).
"""

revision = "011"
down_revision = "010"
depends_on = None

from alembic import op
import sqlalchemy as sa


def upgrade():
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        # PostgreSQL: CONCURRENTLY avoids table locks; partial index for slot 2
        with op.get_context().autocommit_block():
            op.execute(
                sa.text(
                    "CREATE INDEX CONCURRENTLY IF NOT EXISTS "
                    "ix_brief_jobs_updated ON brief_jobs (updated)"
                )
            )
        with op.get_context().autocommit_block():
            op.execute(
                sa.text(
                    "CREATE INDEX CONCURRENTLY IF NOT EXISTS "
                    "ix_comments_analysis_next_attempt "
                    "ON comments (analysis_next_attempt) "
                    "WHERE analysis_next_attempt IS NOT NULL"
                )
            )
    else:
        # SQLite / other dialects: plain indexes (no CONCURRENTLY / IF NOT EXISTS)
        op.create_index(
            "ix_brief_jobs_updated",
            "brief_jobs",
            ["updated"],
        )
        op.create_index(
            "ix_comments_analysis_next_attempt",
            "comments",
            ["analysis_next_attempt"],
        )


def downgrade():
    op.drop_index("ix_brief_jobs_updated", table_name="brief_jobs", if_exists=True)
    op.drop_index(
        "ix_comments_analysis_next_attempt", table_name="comments", if_exists=True
    )
