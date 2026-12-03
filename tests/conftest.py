"""Session fixtures: isolated database, real HTTP endpoint, fictional seed data."""
from __future__ import annotations

import json
import os
import pathlib
import socket
import sys
import threading

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _bind_host() -> str:
    return socket.gethostbyname(socket.gethostname())


@pytest.fixture(scope="session")
def runtime(tmp_path_factory):
    workdir = tmp_path_factory.mktemp("podcast-e2e")
    if not os.environ.get("DATABASE_URL"):
        os.environ["DATABASE_URL"] = f"sqlite+pysqlite:///{(workdir / 'e2e.db').as_posix()}"
        os.environ.setdefault("STORAGE_BACKEND", "local")
        os.environ["STORAGE_DIR"] = str(workdir / "storage")
    os.environ.setdefault("FEED_BASE_URL", "https://podcast.example.com")
    os.environ.setdefault("SCHEMA_MODE", "create_all")
    os.environ.setdefault("LICENSE_TOKEN_TTL_HOURS", "72")
    return workdir


@pytest.fixture(scope="session")
def schema(runtime):
    from app import models  # noqa: F401  (register mappers before DDL)
    from app.db import Base, build_engine, database_url
    from app.db import reset_engine

    mode = os.environ.get("SCHEMA_MODE", "create_all")
    url = database_url()
    pg_schema = os.environ.get("PG_SCHEMA") or None
    if mode == "alembic":
        import subprocess

        completed = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        print(completed.stdout)
        if completed.returncode != 0:
            print(completed.stderr)
            raise RuntimeError("alembic upgrade failed")
        engine = build_engine(url, pg_schema)
    else:
        engine = build_engine(url, pg_schema)
        Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    if pg_schema and url.startswith("postgresql"):
        with engine.connect() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{pg_schema}" CASCADE')
            connection.commit()
    engine.dispose()
    reset_engine()


@pytest.fixture(scope="session")
def client(runtime, schema):
    import httpx

    external = os.environ.get("API_BASE_URL")
    if external:
        with httpx.Client(base_url=external, timeout=30.0, follow_redirects=True) as http_client:
            yield http_client
        return

    import uvicorn

    from app.main import app

    config = uvicorn.Config(app, host=_bind_host(), port=0, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        thread.join(0.05)
    if not server.started:
        raise RuntimeError("in-process API server did not start")
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        with httpx.Client(base_url=f"http://{_bind_host()}:{port}", timeout=30.0) as http_client:
            yield http_client
    finally:
        server.should_exit = True
        thread.join(10)


@pytest.fixture(scope="session")
def seed() -> dict:
    return json.loads((ROOT / "tests" / "data" / "seed.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def state() -> dict:
    return {}
