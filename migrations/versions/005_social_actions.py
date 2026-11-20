"""Persist private saved posts and public reposts."""

from alembic import op

from backend.models import CommentRepost, CommentSave

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade():
    for model in (CommentSave, CommentRepost):
        model.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    op.drop_table("comment_reposts")
    op.drop_table("comment_saves")
