"""SQLAlchemy engine/session helpers shared by the API, Alembic and the test suite."""
from __future__ import annotations

import os

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def database_url() -> str:
    return os.environ.get("DATABASE_URL", "sqlite+pysqlite:///./_local/podcast.db")


def build_engine(url: str | None = None, schema: str | None = None) -> Engine:
    url = url or database_url()
    connect_args: dict = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    elif url.startswith("postgresql"):
        options = ["-c timezone=UTC"]
        if schema:
            options.insert(0, f"-csearch_path={schema}")
        connect_args["options"] = " ".join(options)
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True, future=True)


_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = build_engine(database_url(), os.environ.get("PG_SCHEMA") or None)
    return _engine


def reset_engine() -> None:
    """Drop the cached engine (used by tests that point the app at a fresh database)."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


def get_db():
    factory = sessionmaker(bind=get_engine(), expire_on_commit=False, class_=Session)
    session = factory()
    try:
        yield session
    finally:
        session.close()
