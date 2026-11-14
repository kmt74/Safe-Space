import os

from alembic import command
from alembic.config import Config
from sqlalchemy import select

from backend.auth import password_hash
from backend.config import settings
from backend.db import Session
from backend.models import User
from backend.seed import seed


EXPECTED_DATABASE_URL = (
    "postgresql+psycopg://safespace_test:pg-race-test-only"
    "@postgres:5432/safespace_pg_races"
)


def main():
    if settings.database_url != EXPECTED_DATABASE_URL:
        raise RuntimeError(
            "PostgreSQL race bootstrap refuses to run outside its isolated test database"
        )
    if settings.app_env == "production":
        raise RuntimeError("PostgreSQL race bootstrap must not run in production")

    command.upgrade(Config("alembic.ini"), "head")
    seed()

    accounts = [
        (
            os.getenv("SAFESPACE_TEST_MODERATOR_EMAIL", "moderator@integration.test"),
            os.getenv("SAFESPACE_TEST_MODERATOR_PASSWORD", "Integration-Test-Only42!"),
            "moderator",
            "PostgreSQL Race Test Moderator",
        ),
        (
            "moderator-2@integration.test",
            "Integration-Test-Only43!",
            "moderator",
            "PostgreSQL Race Test Moderator 2",
        ),
        (
            "admin@integration.test",
            "Integration-Test-Admin42!",
            "admin",
            "PostgreSQL Race Test Admin",
        ),
    ]
    with Session() as db:
        for email, password, role, name in accounts:
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                db.add(
                    User(
                        name=name,
                        email=email,
                        password_hash=password_hash(password),
                        role=role,
                    )
                )
            elif user.role != role:
                raise RuntimeError(
                    f"PostgreSQL race test account {email} has an unexpected role"
                )
        db.commit()


if __name__ == "__main__":
    main()
