"""Engine and session setup: SQLite on your computer, Postgres when hosted (D-87).

Money-moving work runs inside `write_session`, which takes one database-wide write lock up
front, so a read followed by a movement cannot race. SQLite takes it with BEGIN IMMEDIATE;
Postgres with a transaction-level advisory lock, released at commit or rollback.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session

BUSY_TIMEOUT_MS = 10_000
WRITE_LOCK = 7_319_001  # any fixed number; every writer takes the same one
LOCK_TIMEOUT_MS = 30_000
CONNECT_TIMEOUT_S = 15


def database(database_url: str) -> URL:
    """Hosts hand out postgres:// or postgresql://; both mean the psycopg driver here."""
    url = make_url(database_url)
    if url.drivername in ("postgres", "postgresql"):
        url = url.set(drivername="postgresql+psycopg")
    return url


def make_engine(database_url: str) -> Engine:
    url = database(database_url)
    if url.get_backend_name() == "sqlite":
        if url.database and url.database != ":memory:":
            Path(url.database).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url)
        _configure_sqlite(engine)
        return engine
    # A hosted database closes idle connections, and a pooler cannot keep prepared statements.
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=300,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_S, "prepare_threshold": None},
    )


def _configure_sqlite(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def on_connect(dbapi_connection, _record):
        # Stop pysqlite issuing its own BEGIN, so that ours (below) is the only one.
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        cursor.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    @event.listens_for(engine, "begin")
    def on_begin(connection):
        mode = connection.get_execution_options().get("sqlite_begin", "DEFERRED")
        connection.exec_driver_sql(f"BEGIN {mode}")


@contextmanager
def read_session(engine: Engine) -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as session:
        yield session


@contextmanager
def write_session(engine: Engine) -> Iterator[Session]:
    """One transaction holding the write lock; commits on success, rolls back on error."""
    locked = engine.execution_options(sqlite_begin="IMMEDIATE")
    with Session(locked, expire_on_commit=False) as session, session.begin():
        # Open the transaction now, so the lock is held before the first read.
        session.connection()
        if engine.dialect.name == "postgresql":
            session.execute(text(f"SET LOCAL lock_timeout = {LOCK_TIMEOUT_MS}"))
            session.execute(text(f"SELECT pg_advisory_xact_lock({WRITE_LOCK})"))
        yield session
