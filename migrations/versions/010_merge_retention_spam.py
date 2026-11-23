"""Merge retention and spam histories, including databases with the earlier 008 collision."""

import time

import sqlalchemy as sa
from alembic import op

revision = "010"
down_revision = ("008", "009")
branch_labels = None
depends_on = None


def upgrade():
    # Some local installs recorded the original spam migration as 008. Alembic
    # now reserves that ID for retention, so repair its column if it was skipped.
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("comments")}
    if "deleted_at" not in columns:
        op.add_column("comments", sa.Column("deleted_at", sa.Float(), nullable=True))
    op.get_bind().execute(
        sa.text(
            "UPDATE comments SET deleted_at = :now WHERE status = 'DELETED' AND deleted_at IS NULL"
        ),
        {"now": time.time()},
    )


def downgrade():
    # No independent schema is owned by this merge point.
    pass
