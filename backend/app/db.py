"""Database engine and session. SQLite locally/tests, Postgres (Supabase) when DATABASE_URL says so.

Schema is created with `init_db()` for the MVP; Alembic migrations are the next step (docs/checklist.md).
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    kwargs: dict = {"future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        # BEGIN IMMEDIATE takes the write lock up front, so two concurrent credit
        # reservations serialize instead of both reading the same balance.
        @event.listens_for(eng, "connect")
        def _sqlite_connect(dbapi_conn, _rec):  # pragma: no cover - driver hook
            dbapi_conn.isolation_level = None

        @event.listens_for(eng, "begin")
        def _sqlite_begin(conn):  # pragma: no cover - driver hook
            conn.exec_driver_sql("BEGIN IMMEDIATE")

    return eng


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


def init_db(eng=None) -> None:
    from .models import orm  # noqa: F401  (register tables)

    Base.metadata.create_all(eng or engine)


@contextmanager
def session_scope(factory=None) -> Iterator[Session]:
    s = (factory or SessionLocal)()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def get_session() -> Iterator[Session]:
    """FastAPI dependency."""
    with session_scope() as s:
        yield s
