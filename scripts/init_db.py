from pathlib import Path

from alembic import command
from alembic.config import Config

from backend.config import settings
from backend.seed import seed

command.upgrade(Config("config/alembic.ini"), "head")
if settings.database_url.startswith("postgresql"):
    import psycopg

    url = settings.database_url.replace("postgresql+psycopg://", "postgresql://")
    grants = Path("deploy/postgres/roles.sql").read_text(encoding="utf-8")
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(grants, prepare=False)
seed()
