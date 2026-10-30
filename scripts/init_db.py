import os
from alembic.config import Config
from alembic import command
from backend.config import settings
from backend.seed import seed

command.upgrade(Config('alembic.ini'),'head')
if settings.database_url.startswith('postgresql') and os.getenv('WORKER_DB_PASSWORD'):
    import psycopg
    from psycopg import sql
    url=settings.database_url.replace('postgresql+psycopg://','postgresql://')
    with psycopg.connect(url,autocommit=True) as connection:
        if not connection.execute("SELECT 1 FROM pg_roles WHERE rolname='safespace_worker'").fetchone():connection.execute('CREATE ROLE safespace_worker LOGIN')
        connection.execute(sql.SQL('ALTER ROLE safespace_worker PASSWORD {}').format(sql.Literal(os.environ['WORKER_DB_PASSWORD'])))
        connection.execute('GRANT CONNECT ON DATABASE safespace TO safespace_worker')
        connection.execute('GRANT USAGE ON SCHEMA public TO safespace_worker')
        connection.execute('GRANT SELECT ON review_cases, brief_jobs TO safespace_worker')
        connection.execute('GRANT UPDATE ON brief_jobs TO safespace_worker')
seed()
