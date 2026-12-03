"""Daily listen-event rollup and dashboard aggregation."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import case, distinct, func, select
from sqlalchemy.orm import Session

from .models import DailyMetric, Episode, ListenEvent, utcnow


def _day_bounds(metric_date: date) -> tuple[datetime, datetime]:
    start = datetime.combine(metric_date, time.min, tzinfo=timezone.utc)
    return start, start + timedelta(days=1)


def rollup_day(session: Session, program_id, metric_date: date) -> list[DailyMetric]:
    start, end = _day_bounds(metric_date)
    plays = func.sum(case((ListenEvent.event_type == "play", 1), else_=0))
    completes = func.count(distinct(case((ListenEvent.event_type == "complete", ListenEvent.listener_id))))
    stmt = (
        select(
            ListenEvent.episode_id,
            plays.label("plays"),
            func.count(distinct(ListenEvent.listener_id)).label("unique_listeners"),
            func.sum(ListenEvent.listened_sec).label("total_listened_sec"),
            completes.label("completes"),
        )
        .where(ListenEvent.occurred_at >= start, ListenEvent.occurred_at < end)
        .group_by(ListenEvent.episode_id)
    )
    rows = session.execute(stmt).all()
    touched: list[DailyMetric] = []
    for row in rows:
        episode = session.get(Episode, row.episode_id)
        if episode is None or (program_id is not None and episode.program_id != program_id):
            continue
        unique = int(row.unique_listeners or 0)
        metric = session.scalar(
            select(DailyMetric).where(
                DailyMetric.episode_id == row.episode_id, DailyMetric.metric_date == metric_date
            )
        )
        if metric is None:
            metric = DailyMetric(program_id=episode.program_id, episode_id=episode.id, metric_date=metric_date)
            session.add(metric)
        metric.plays = int(row.plays or 0)
        metric.unique_listeners = unique
        metric.total_listened_sec = int(row.total_listened_sec or 0)
        metric.completes = int(row.completes or 0)
        metric.completion_rate = round((metric.completes / unique) * 100, 2) if unique else 0.0
        metric.avg_listened_sec = round(metric.total_listened_sec / unique, 2) if unique else 0.0
        metric.updated_at = utcnow()
        touched.append(metric)
    session.flush()
    return touched


def dashboard(session: Session, program_id, metric_date: date) -> dict:
    rows = session.scalars(
        select(DailyMetric).where(
            DailyMetric.program_id == program_id, DailyMetric.metric_date == metric_date
        )
    ).all()
    published = session.scalar(
        select(func.count())
        .select_from(Episode)
        .where(Episode.program_id == program_id, Episode.status == "published")
    )
    total_plays = sum(row.plays for row in rows)
    unique = sum(row.unique_listeners for row in rows)
    total_seconds = sum(row.total_listened_sec for row in rows)
    completes = sum(row.completes for row in rows)
    return {
        "program_id": str(program_id),
        "date": metric_date.isoformat(),
        "episodes_published": int(published or 0),
        "episodes_measured": len(rows),
        "plays": total_plays,
        "unique_listeners": unique,
        "total_listened_sec": total_seconds,
        "completes": completes,
        "completion_rate": round((completes / unique) * 100, 2) if unique else 0.0,
        "avg_listened_sec": round(total_seconds / unique, 2) if unique else 0.0,
        "episodes": [
            {
                "episode_id": str(row.episode_id),
                "plays": row.plays,
                "unique_listeners": row.unique_listeners,
                "total_listened_sec": row.total_listened_sec,
                "completes": row.completes,
                "completion_rate": row.completion_rate,
            }
            for row in rows
        ],
    }
