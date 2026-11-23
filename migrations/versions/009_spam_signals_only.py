"""Resume normal analysis for content held solely by the old spam detector."""

import sqlalchemy as sa
from alembic import op

revision = "009_spam"
down_revision = "008_spam"
branch_labels = None
depends_on = None


def upgrade():
    op.get_bind().execute(
        sa.text(
            "UPDATE comments SET status = 'PENDING_ANALYSIS', analysis_next_attempt = 0 "
            "WHERE status = 'SPAM_HELD'"
        )
    )


def downgrade():
    # Completed model/moderator decisions cannot safely be turned back into spam holds.
    pass
