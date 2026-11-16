"""Add verified accounts, single-use tokens, durable email jobs and session devices."""

import time
import uuid

import sqlalchemy as sa
from alembic import op

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    # Revision 001 historically imports live Base metadata, so on fresh installs
    # these objects may already exist. Historical upgrades still add every field.
    users = {c["name"] for c in sa.inspect(connection).get_columns("users")}
    if "email_verified" not in users:
        op.add_column(
            "users",
            sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.true()),
        )
    sessions = {c["name"] for c in sa.inspect(connection).get_columns("sessions")}
    for column in [
        sa.Column("id", sa.String(36)),
        sa.Column("created", sa.Float()),
        sa.Column("device", sa.String(200)),
    ]:
        if column.name not in sessions:
            op.add_column("sessions", column)
    for row in connection.execute(
        sa.text("SELECT token_hash, expires FROM sessions WHERE id IS NULL")
    ).mappings():
        connection.execute(
            sa.text(
                "UPDATE sessions SET id=:id, created=:created, device=:device WHERE token_hash=:token"
            ),
            {
                "id": str(uuid.uuid4()),
                "created": min(time.time(), row["expires"] - 86400),
                "device": "",
                "token": row["token_hash"],
            },
        )
    if "id" not in sessions:
        op.create_index("ix_sessions_public_id", "sessions", ["id"], unique=True)
    from backend.models import AccountEmail, AccountToken

    AccountToken.__table__.create(connection, checkfirst=True)
    AccountEmail.__table__.create(connection, checkfirst=True)


def downgrade():
    op.drop_table("account_emails")
    op.drop_table("account_tokens")
    # Account metadata is retained to avoid erasing verification/session history.
    # Old app code tolerates these extra columns; do not downgrade a live DB.
