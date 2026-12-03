"""Staff review, publish gate, feed item creation and distribution records."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..compliance import evaluate_publish_gate
from ..db import get_db
from ..models import AuditLog, AudioAsset, Distribution, Episode, FeedItem, Program, utcnow
from ..push import dispatch_publish_pushes
from ..serializers import distribution_dict, episode_dict, feed_item_dict
from ..takedown import ensure_distributions
from .deps import require_reviewer

router = APIRouter(prefix="/api/v1/podcasts", tags=["podcast-publish"])


def _episode_or_404(db: Session, episode_id: uuid.UUID) -> Episode:
    episode = db.get(Episode, episode_id)
    if episode is None or episode.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "EPISODE_NOT_FOUND"})
    return episode


@router.post("/episodes/{episode_id}/submit-review")
def submit_for_staff_review(
    episode_id: uuid.UUID,
    db: Session = Depends(get_db),
    staff: dict = Depends(require_reviewer),
):
    episode = _episode_or_404(db, episode_id)
    if episode.status == "pending_staff":
        return {"episode": episode_dict(episode), "already_submitted": True}
    if episode.status != "draft":
        raise HTTPException(status_code=409, detail={"code": "EPISODE_NOT_DRAFT", "status": episode.status})
    episode.status = "pending_staff"
    episode.submitted_at = utcnow()
    db.add(
        AuditLog(
            entity_type="episode",
            entity_id=str(episode.id),
            action="submitted_for_staff_review",
            actor=staff["staff_id"],
            payload={},
        )
    )
    db.commit()
    db.refresh(episode)
    return {"episode": episode_dict(episode), "already_submitted": False}


@router.post("/episodes/{episode_id}/staff-approve")
def staff_approve(
    episode_id: uuid.UUID,
    db: Session = Depends(get_db),
    staff: dict = Depends(require_reviewer),
):
    episode = _episode_or_404(db, episode_id)
    if episode.status == "staff_confirmed":
        return {"episode": episode_dict(episode), "already_confirmed": True}
    if episode.status != "pending_staff":
        raise HTTPException(status_code=409, detail={"code": "EPISODE_NOT_PENDING_STAFF", "status": episode.status})
    episode.status = "staff_confirmed"
    episode.staff_confirmed_at = utcnow()
    episode.staff_confirmed_by = staff["staff_id"]
    db.add(
        AuditLog(
            entity_type="episode",
            entity_id=str(episode.id),
            action="staff_confirmed",
            actor=staff["staff_id"],
            payload={"staff_name": staff["name"]},
        )
    )
    db.commit()
    db.refresh(episode)
    return {"episode": episode_dict(episode), "already_confirmed": False}


@router.post("/episodes/{episode_id}/publish")
def publish_episode(
    episode_id: uuid.UUID,
    db: Session = Depends(get_db),
    staff: dict = Depends(require_reviewer),
):
    episode = _episode_or_404(db, episode_id)
    program = db.get(Program, episode.program_id)
    reasons = evaluate_publish_gate(db, episode)
    if reasons:
        raise HTTPException(status_code=422, detail={"code": "PUBLISH_BLOCKED", "reasons": reasons})
    if episode.status == "published":
        existing = db.scalar(select(FeedItem).where(FeedItem.episode_id == episode.id))
        return {
            "episode": episode_dict(episode),
            "feed_item": feed_item_dict(existing) if existing else None,
            "already_published": True,
        }

    now = utcnow()
    guid = f"{program.slug}-s{episode.season_no:02d}e{episode.episode_no:02d}-{episode.id.hex[:8]}"
    episode.status = "published"
    episode.published_at = now
    episode.guid = guid
    asset_lookup = db.scalar(select(AudioAsset).where(AudioAsset.episode_id == episode.id))
    from ..config import settings

    enclosure_url = f"{settings.feed_base_url}/media/{asset_lookup.storage_key}"
    feed_item = FeedItem(
        program_id=program.id,
        episode_id=episode.id,
        guid=guid,
        title=episode.title,
        description=episode.summary,
        enclosure_url=enclosure_url,
        enclosure_length=asset_lookup.size_bytes,
        enclosure_type=asset_lookup.content_type,
        published_at=now,
        status="active",
        created_by=staff["staff_id"],
    )
    db.add(feed_item)
    distributions = ensure_distributions(db, episode)
    for row in distributions:
        row.status = "published"
        row.reason = None
        row.updated_at = now
    pushes = dispatch_publish_pushes(db, episode, program, settings.feed_base_url)
    db.add(
        AuditLog(
            entity_type="episode",
            entity_id=str(episode.id),
            action="published",
            actor=staff["staff_id"],
            payload={"guid": guid, "pushes": len(pushes)},
        )
    )
    db.commit()
    db.refresh(episode)
    db.refresh(feed_item)
    return {
        "episode": episode_dict(episode),
        "feed_item": feed_item_dict(feed_item),
        "distributions": [distribution_dict(row) for row in distributions],
        "push_messages": pushes,
        "already_published": False,
    }


@router.get("/episodes/{episode_id}/distributions")
def list_distributions(episode_id: uuid.UUID, db: Session = Depends(get_db)):
    _episode_or_404(db, episode_id)
    rows = db.scalars(select(Distribution).where(Distribution.episode_id == episode_id).order_by(Distribution.target)).all()
    return {"episode_id": str(episode_id), "distributions": [distribution_dict(row) for row in rows]}
