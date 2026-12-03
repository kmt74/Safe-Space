"""Persist in-app operational alerts for administrators."""

import sqlalchemy as sa
from alembic import op

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade():
    if "admin_alerts" not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            "admin_alerts",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("key", sa.String(120), nullable=False),
            sa.Column("severity", sa.String(20), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("hint", sa.Text(), nullable=True),
            sa.Column("details", sa.JSON(), nullable=False),
            sa.Column("count", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created", sa.Float(), nullable=False),
            sa.Column("last_seen", sa.Float(), nullable=False),
            sa.Column("acknowledged_at", sa.Float(), nullable=True),
            sa.Column("acknowledged_by", sa.String(36), nullable=True),
            sa.Column("resolved_at", sa.Float(), nullable=True),
        )
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "admin_alerts" in tables:
        cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("admin_alerts")}
        for name, column in (
            ("key", "key"),
            ("severity", "severity"),
            ("created", "created"),
            ("resolved_at", "resolved_at"),
        ):
            index = f"ix_admin_alerts_{name}"
            existing = {i["name"] for i in sa.inspect(op.get_bind()).get_indexes("admin_alerts")}
            if column in cols and index not in existing:
                op.create_index(index, "admin_alerts", [column])


def downgrade():
    if "admin_alerts" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("admin_alerts")
