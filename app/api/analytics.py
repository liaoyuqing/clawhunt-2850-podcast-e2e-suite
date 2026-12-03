"""Listen-event ingestion, daily rollup and dashboard."""
from __future__ import annotations

import uuid
from collections import Counter
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..cache import get_cache
from ..db import get_db
from ..metrics import dashboard as build_dashboard
from ..metrics import rollup_day
from ..models import Episode, ListenEvent, Program
from ..schemas import ListenBatchIn, RollupIn
from ..serializers import metric_dict

router = APIRouter(prefix="/api/v1/podcasts", tags=["podcast-analytics"])


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _event_key(listener_id: str, event_type: str, occurred_at: datetime) -> str:
    return f"{listener_id}|{event_type}|{_naive_utc(occurred_at).isoformat(timespec='seconds')}"


@router.post("/episodes/{episode_id}/listen-events", status_code=202)
def ingest_listen_events(
    episode_id: uuid.UUID,
    payload: ListenBatchIn,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail={"code": "EPISODE_NOT_FOUND"})

    cache = get_cache()
    cache_key = f"podcast:listen-batch:{episode_id}:{idempotency_key}" if idempotency_key else None
    if cache_key:
        cached = cache.get(cache_key)
        if cached:
            return {
                "episode_id": cached.get("episode_id", str(episode_id)),
                "received": cached.get("received", len(payload.events)),
                "inserted": 0,
                "duplicates": cached.get("received", len(payload.events)),
                "by_event_type": {},
                "idempotency_key": idempotency_key,
                "replayed": True,
            }

    existing = {
        _event_key(row.listener_id, row.event_type, row.occurred_at)
        for row in db.scalars(select(ListenEvent).where(ListenEvent.episode_id == episode_id)).all()
    }
    inserted = 0
    duplicates = 0
    per_type: Counter = Counter()
    for event in payload.events:
        key = _event_key(event.listener_id, event.event_type, event.occurred_at)
        if key in existing:
            duplicates += 1
            continue
        existing.add(key)
        db.add(
            ListenEvent(
                episode_id=episode_id,
                listener_id=event.listener_id,
                event_type=event.event_type,
                position_sec=event.position_sec,
                listened_sec=event.listened_sec,
                occurred_at=_naive_utc(event.occurred_at),
                created_by="ingest-worker",
            )
        )
        inserted += 1
        per_type[event.event_type] += 1
    db.commit()

    result = {
        "episode_id": str(episode_id),
        "received": len(payload.events),
        "inserted": inserted,
        "duplicates": duplicates,
        "by_event_type": dict(sorted(per_type.items())),
        "idempotency_key": idempotency_key,
        "replayed": False,
    }
    if cache_key:
        cache.set(cache_key, result)
    return result


@router.post("/metrics/rollup")
def run_rollup(payload: RollupIn, db: Session = Depends(get_db)):
    if payload.program_id is not None and db.get(Program, payload.program_id) is None:
        raise HTTPException(status_code=404, detail={"code": "PROGRAM_NOT_FOUND"})
    rows = rollup_day(db, payload.program_id, payload.date)
    db.commit()
    for row in rows:
        db.refresh(row)
    return {
        "date": payload.date.isoformat(),
        "program_id": str(payload.program_id) if payload.program_id else None,
        "episodes": [metric_dict(row) for row in rows],
        "episode_count": len(rows),
    }


@router.get("/dashboard")
def get_dashboard(
    program_id: uuid.UUID,
    date_param: date | None = Query(default=None, alias="date"),
    db: Session = Depends(get_db),
):
    target = date_param or date.today()
    if db.get(Program, program_id) is None:
        raise HTTPException(status_code=404, detail={"code": "PROGRAM_NOT_FOUND"})
    return build_dashboard(db, program_id, target)
