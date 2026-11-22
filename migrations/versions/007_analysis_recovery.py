"""Persist bounded analysis retry state on the same row used for routing CAS."""

import sqlalchemy as sa
from alembic import op

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade():
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("comments")}
    for name, kind in [("analysis_attempts", sa.Integer()), ("analysis_next_attempt", sa.Float())]:
        if name not in columns:
            op.add_column("comments", sa.Column(name, kind, nullable=False, server_default="0"))


def downgrade():
    op.drop_column("comments", "analysis_next_attempt")
    op.drop_column("comments", "analysis_attempts")
