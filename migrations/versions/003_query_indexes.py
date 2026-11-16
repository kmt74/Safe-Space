"""Add indexes for owner, queue, history and audit pagination without rewriting prior revisions."""

from alembic import op

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None

INDEXES = [
    ("ix_comments_author_created", "comments", ["author_id", "created", "id"]),
    ("ix_cases_queue", "review_cases", ["status", "priority", "created", "id"]),
    ("ix_briefs_case_created", "brief_jobs", ["case_id", "created", "id"]),
    ("ix_notifications_owner_created", "notifications", ["user_id", "created", "id"]),
    ("ix_audit_actor_created", "audit", ["actor_id", "created", "id"]),
    ("ix_decisions_actor_created", "decisions", ["actor_id", "created", "id"]),
]


def upgrade():
    for name, table, columns in INDEXES:
        op.create_index(name, table, columns)


def downgrade():
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table)
