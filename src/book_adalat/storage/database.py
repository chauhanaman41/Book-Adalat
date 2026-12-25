from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker


def configure_sqlite_connection(dbapi_connection: Any) -> None:
    """Enforce WAL, foreign keys, and 5s busy timeout on every SQLite connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.execute("PRAGMA busy_timeout = 5000")
        cursor.execute("PRAGMA journal_mode = WAL")
        cursor.execute("PRAGMA synchronous = NORMAL")
    finally:
        cursor.close()


def create_sqlite_engine(sqlite_url: str) -> Engine:
    connect_args: dict[str, Any] = {}
    if sqlite_url.startswith("sqlite:"):
        connect_args = {"check_same_thread": False, "timeout": 5.0}
    engine = create_engine(
        sqlite_url,
        connect_args=connect_args,
        future=True,
        pool_pre_ping=True,
    )
    if sqlite_url.startswith("sqlite:"):

        @event.listens_for(engine, "connect")
        def _on_connect(dbapi_conn: Any, _connection_record: Any) -> None:
            configure_sqlite_connection(dbapi_conn)

    return engine


class Database:
    def __init__(self, sqlite_url: str) -> None:
        self.engine = create_sqlite_engine(sqlite_url)
        self._session_factory = sessionmaker(
            bind=self.engine,
            class_=Session,
            expire_on_commit=False,
            autoflush=False,
        )

    @contextmanager
    def session(self) -> Iterator[Session]:
        sess = self._session_factory()
        try:
            yield sess
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()

    @contextmanager
    def write_transaction(self) -> Iterator[Session]:
        """Short write transaction with SQLite BEGIN IMMEDIATE semantics to serialize writers cleanly."""
        sess = self._session_factory()
        try:
            sess.connection().exec_driver_sql("BEGIN IMMEDIATE")
            yield sess
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()

    def dispose(self) -> None:
        self.engine.dispose()
