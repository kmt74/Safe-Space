"""Account spam evidence, temporary posting restrictions and appeals."""

import sqlalchemy as sa
from alembic import op

revision = "008_spam"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade():
    existing_columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}

    def add_column(column):
        if column.name not in existing_columns:
            op.add_column("users", column)

    def create_table(name, *columns):
        if name not in sa.inspect(op.get_bind()).get_table_names():
            op.create_table(name, *columns)

    def create_index(name, table, columns):
        if name not in {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}:
            op.create_index(name, table, columns)

    add_column(sa.Column("moderation_version", sa.Integer(), nullable=False, server_default="0"))
    add_column(sa.Column("posting_banned_until", sa.Float(), nullable=False, server_default="0"))
    add_column(sa.Column("posting_ban_reason", sa.Text(), nullable=False, server_default=""))
    add_column(sa.Column("posting_ban_id", sa.String(36), nullable=True))
    create_table(
        "spam_alerts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("active_user_id", sa.String(36), sa.ForeignKey("users.id"), unique=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(200), nullable=False),
        sa.Column("rejected_count", sa.Integer(), nullable=False),
        sa.Column("created", sa.Float(), nullable=False),
        sa.Column("updated", sa.Float(), nullable=False),
    )
    for column in ("user_id", "status", "updated"):
        create_index("ix_spam_alerts_" + column, "spam_alerts", [column])
    create_table(
        "spam_evidence",
        sa.Column("comment_id", sa.String(36), sa.ForeignKey("comments.id"), primary_key=True),
        sa.Column("alert_id", sa.String(36), sa.ForeignKey("spam_alerts.id"), nullable=False),
        sa.Column("signals", sa.JSON(), nullable=False),
    )
    create_index("ix_spam_evidence_alert_id", "spam_evidence", ["alert_id"])
    create_table(
        "account_actions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("alert_id", sa.String(36), sa.ForeignKey("spam_alerts.id")),
        sa.Column("target_action_id", sa.String(36), sa.ForeignKey("account_actions.id")),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created", sa.Float(), nullable=False),
        sa.Column("expires", sa.Float()),
        sa.Column("ended_at", sa.Float()),
        sa.Column("overturned", sa.Boolean(), nullable=False),
    )
    for column in ("user_id", "created"):
        create_index("ix_account_actions_" + column, "account_actions", [column])
    create_table(
        "account_appeals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "action_id",
            sa.String(36),
            sa.ForeignKey("account_actions.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("outcome", sa.String(20)),
        sa.Column("resolution_reason", sa.Text()),
        sa.Column("created", sa.Float(), nullable=False),
        sa.Column("resolved", sa.Float()),
    )


def downgrade():
    for name in ("account_appeals", "account_actions", "spam_evidence", "spam_alerts"):
        op.drop_table(name)
    for column in (
        "posting_ban_id",
        "posting_ban_reason",
        "posting_banned_until",
        "moderation_version",
    ):
        op.drop_column("users", column)
