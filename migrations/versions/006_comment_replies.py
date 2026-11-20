"""Threaded replies share the existing moderation and reaction pipeline."""

import sqlalchemy as sa
from alembic import op

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade():
    # Initial migrations create current metadata on fresh databases.
    if "parent_id" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("comments")}:
        if op.get_bind().dialect.name == "sqlite":
            # Native nullable ADD COLUMN preserves all referencing moderation tables.
            op.execute(
                "ALTER TABLE comments ADD COLUMN parent_id VARCHAR(36) REFERENCES comments(id)"
            )
        else:
            op.add_column("comments", sa.Column("parent_id", sa.String(36), nullable=True))
            op.create_foreign_key(
                "fk_comments_parent", "comments", "comments", ["parent_id"], ["id"]
            )
        op.create_index("ix_comments_parent_id", "comments", ["parent_id"])


def downgrade():
    op.drop_index("ix_comments_parent_id", table_name="comments")
    if op.get_bind().dialect.name != "sqlite":
        op.drop_constraint("fk_comments_parent", "comments", type_="foreignkey")
    op.drop_column("comments", "parent_id")
