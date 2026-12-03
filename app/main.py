"""FastAPI application for the founder-podcast module (test double of the real service)."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from sqlalchemy import select

from .config import settings
from .db import Base, get_engine
from .feed import build_rss
from .models import FeedItem, Program
from .storage import get_storage
from .api import analytics, content, publish, stubs


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.environ.get("SCHEMA_MODE", "create_all") == "create_all":
        Base.metadata.create_all(get_engine())
    if settings.storage_backend == "s3":
        get_storage().ensure_bucket()
    yield


app = FastAPI(
    title="Founder Podcast Module",
    version="1.0.0",
    description="Minimal service under test for the end-to-end integration suite.",
    lifespan=lifespan,
)

app.include_router(content.router)
app.include_router(publish.router)
app.include_router(analytics.router)
app.include_router(stubs.router)


@app.get("/healthz")
def healthz():
    return {
        "status": "ok",
        "storage": get_storage().describe(),
        "cache": __import__("app.cache", fromlist=["get_cache"]).get_cache().backend_info(),
        "service": "podcast-module",
    }


@app.get("/feed/{slug}.xml")
def program_feed(slug: str):
    from sqlalchemy.orm import Session

    engine = get_engine()
    with Session(engine) as session:
        program = session.scalar(select(Program).where(Program.slug == slug, Program.deleted_at.is_(None)))
        if program is None:
            raise HTTPException(status_code=404, detail={"code": "PROGRAM_NOT_FOUND"})
        items = session.scalars(
            select(FeedItem)
            .where(FeedItem.program_id == program.id, FeedItem.status == "active")
            .order_by(FeedItem.published_at.desc())
        ).all()
        body = build_rss(program, list(items), settings.feed_base_url, f"/feed/{slug}.xml")
    return Response(content=body, media_type="application/rss+xml; charset=utf-8")
