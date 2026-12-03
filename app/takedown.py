"""Licence revocation -> automatic unpublish, feed removal and pending_takedown."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AuditLog, Distribution, Episode, FeedItem, utcnow

TARGETS = ("feed", "wechat", "miniapp")


def ensure_distributions(session: Session, episode: Episode) -> list[Distribution]:
    existing = {row.target: row for row in session.scalars(select(Distribution).where(Distribution.episode_id == episode.id))}
    rows: list[Distribution] = []
    for target in TARGETS:
        row = existing.get(target)
        if row is None:
            row = Distribution(episode_id=episode.id, target=target, status="published")
            session.add(row)
        rows.append(row)
    session.flush()
    return rows


def apply_takedown(session: Session, episode: Episode, reason: str, actor: str) -> dict:
    now = utcnow()
    feed_item = session.scalar(select(FeedItem).where(FeedItem.episode_id == episode.id))
    if feed_item is not None:
        feed_item.status = "removed"
    episode.status = "unpublished"
    distributions = ensure_distributions(session, episode)
    for row in distributions:
        row.status = "pending_takedown"
        row.reason = reason
        row.updated_at = now
    session.add(
        AuditLog(
            entity_type="episode",
            entity_id=str(episode.id),
            action="auto_takedown",
            actor=actor,
            payload={"reason": reason, "feed_item_removed": feed_item is not None},
        )
    )
    session.flush()
    return {
        "episode_id": str(episode.id),
        "episode_status": episode.status,
        "feed_item_status": feed_item.status if feed_item is not None else None,
        "distributions": [{"target": row.target, "status": row.status} for row in distributions],
        "taken_down_at": now.isoformat(),
    }
