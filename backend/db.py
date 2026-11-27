import time
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings
from .telemetry import emit, span


class Base(DeclarativeBase):
    pass


def make_engine(url):
    parsed = make_url(url)
    if parsed.get_backend_name() == "sqlite" and parsed.database not in (None, "", ":memory:"):
        Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"check_same_thread": False, "timeout": 30}
        if url.startswith("sqlite")
        else {},
    )

    @event.listens_for(engine, "before_cursor_execute")
    def start_query(connection, cursor, statement, parameters, context, executemany):
        context._ss_started = time.perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def finish_query(connection, cursor, statement, parameters, context, executemany):
        elapsed = (time.perf_counter() - context._ss_started) * 1000
        if elapsed >= settings.slow_query_ms:
            emit("db_query", elapsed_ms=round(elapsed, 2), outcome="slow")

    @event.listens_for(engine, "handle_error")
    def query_error(context):
        emit("db_query", outcome="error", error_type=type(context.original_exception).__name__)

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def configure(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA journal_mode=WAL")

    return engine


engine = make_engine(settings.database_url)
Session = sessionmaker(engine, expire_on_commit=False)


def get_db():
    with Session() as db:
        # Includes pool checkout, pre-ping and transaction start; not pure pool wait.
        with span("db_connect"):
            db.connection()
        yield db
