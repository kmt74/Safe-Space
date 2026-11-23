"""Track when a comment was deleted so retention uses the request date."""

import time

import sqlalchemy as sa
from alembic import op

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("comments")}
    if "deleted_at" not in columns:
        op.add_column("comments", sa.Column("deleted_at", sa.Float(), nullable=True))
    # Do not purge legacy soft-deleted comments immediately: start their retention window now.
    if "status" in columns:
        op.get_bind().execute(
            sa.text(
                "UPDATE comments SET deleted_at = :now "
                "WHERE status = 'DELETED' AND deleted_at IS NULL"
            ),
            {"now": time.time()},
        )


def downgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("comments")}
    if "deleted_at" in columns:
        op.drop_column("comments", "deleted_at")
