"""Add comment_likes table."""
from alembic import op
from backend.db import Base
from backend import models

revision = '002'
down_revision = '001'
branch_labels = None
depends_on = None

def upgrade():
    Base.metadata.create_all(op.get_bind())

def downgrade():
    op.drop_table('comment_likes')

