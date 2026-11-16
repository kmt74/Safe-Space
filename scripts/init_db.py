import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic import command
from alembic.config import Config

from backend.config import settings
from backend.seed import seed

ROOT = Path(__file__).resolve().parents[1]

command.upgrade(Config(str(ROOT / "config/alembic.ini")), "head")
if settings.database_url.startswith("postgresql"):
    import psycopg

    url = settings.database_url.replace("postgresql+psycopg://", "postgresql://")
    grants = (ROOT / "deploy/postgres/roles.sql").read_text(encoding="utf-8")
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(grants, prepare=False)
seed()
