"""Merge retention, search, and spam histories without revision-ID collisions."""

import time

import sqlalchemy as sa
from alembic import op

revision = "010"
down_revision = ("009", "009_spam")
branch_labels = None
depends_on = None


def upgrade():
    # A historical spam branch used revision 009 before the search branch was
    # merged. Ensure every legacy route ends with the retention/search schema.
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("comments")}
    if "deleted_at" not in columns:
        op.add_column("comments", sa.Column("deleted_at", sa.Float(), nullable=True))
    op.get_bind().execute(
        sa.text(
            "UPDATE comments SET deleted_at = :now WHERE status = 'DELETED' AND deleted_at IS NULL"
        ),
        {"now": time.time()},
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        op.execute(
            "CREATE INDEX IF NOT EXISTS comments_text_trgm_idx "
            "ON comments USING GIN (text gin_trgm_ops)"
        )


def downgrade():
    # No independent schema is owned by this merge point.
    pass
