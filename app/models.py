"""ORM models for the founder-podcast module.

Every business table carries id / org_id / site_id / created_at / created_by /
updated_at / deleted_at as required by the platform conventions. Money is not
used in this module; durations are integer seconds.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[str] = mapped_column(String(64), default="org-demo", nullable=False)
    site_id: Mapped[str] = mapped_column(String(64), default="site-demo", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="system", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Program(TimestampMixin, Base):
    __tablename__ = "podcast_programs"

    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="zh-CN", nullable=False)
    author: Mapped[str] = mapped_column(String(120), default="Founder Studio", nullable=False)

    episodes: Mapped[list["Episode"]] = relationship(back_populates="program")


class Episode(TimestampMixin, Base):
    __tablename__ = "podcast_episodes"

    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_programs.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    season_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    episode_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)
    guid: Mapped[str | None] = mapped_column(String(200), unique=True, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    staff_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    staff_confirmed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    program: Mapped[Program] = relationship(back_populates="episodes")
    chapters: Mapped[list["Chapter"]] = relationship(back_populates="episode", cascade="all, delete-orphan")


class Chapter(TimestampMixin, Base):
    __tablename__ = "podcast_chapters"

    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_episodes.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    start_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    end_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    episode: Mapped[Episode] = relationship(back_populates="chapters")


class AudioAsset(TimestampMixin, Base):
    __tablename__ = "podcast_audio_assets"

    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_episodes.id"), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    filename: Mapped[str] = mapped_column(String(200), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    duration_sec: Mapped[int] = mapped_column(Integer, nullable=False)


class Guest(TimestampMixin, Base):
    __tablename__ = "podcast_guests"

    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_episodes.id"), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    org_name: Mapped[str] = mapped_column(String(160), nullable=False)
    role: Mapped[str] = mapped_column(String(64), default="guest", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class License(TimestampMixin, Base):
    __tablename__ = "podcast_licenses"

    guest_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_guests.id"), nullable=False)
    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_episodes.id"), nullable=False)
    document_type: Mapped[str] = mapped_column(String(64), default="likeness-release", nullable=False)
    signed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    file_ref: Mapped[str | None] = mapped_column(String(300), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)


class ComplianceFlag(TimestampMixin, Base):
    __tablename__ = "podcast_compliance_flags"

    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_episodes.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="red", nullable=False)
    detail: Mapped[str] = mapped_column(Text, default="", nullable=False)
    timestamp_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="open", nullable=False)
    handled_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    handled_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FeedItem(TimestampMixin, Base):
    __tablename__ = "podcast_feed_items"

    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_programs.id"), nullable=False)
    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_episodes.id"), nullable=False)
    guid: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    enclosure_url: Mapped[str] = mapped_column(String(400), nullable=False)
    enclosure_length: Mapped[int] = mapped_column(Integer, nullable=False)
    enclosure_type: Mapped[str] = mapped_column(String(100), default="audio/mpeg", nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)


class Subscriber(TimestampMixin, Base):
    __tablename__ = "podcast_subscribers"
    __table_args__ = (UniqueConstraint("program_id", "external_id", name="uq_subscriber_program_external"),)

    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_programs.id"), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), default="wechat", nullable=False)
    external_id: Mapped[str] = mapped_column(String(120), nullable=False)
    nickname: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)


class PushMessage(TimestampMixin, Base):
    __tablename__ = "podcast_push_messages"

    subscriber_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_subscribers.id"), nullable=False)
    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_episodes.id"), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), default="wechat", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="sent", nullable=False)
    provider_message_id: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class ListenEvent(TimestampMixin, Base):
    __tablename__ = "podcast_listen_events"
    __table_args__ = (
        UniqueConstraint(
            "episode_id", "listener_id", "event_type", "occurred_at",
            name="uq_listen_event_natural_key",
        ),
    )

    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_episodes.id"), nullable=False)
    listener_id: Mapped[str] = mapped_column(String(80), nullable=False)
    event_type: Mapped[str] = mapped_column(String(24), nullable=False)
    position_sec: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    listened_sec: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DailyMetric(TimestampMixin, Base):
    __tablename__ = "podcast_daily_metrics"
    __table_args__ = (UniqueConstraint("episode_id", "metric_date", name="uq_daily_metric_episode_date"),)

    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_programs.id"), nullable=False)
    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_episodes.id"), nullable=False)
    metric_date: Mapped[date] = mapped_column(Date, nullable=False)
    plays: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unique_listeners: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_listened_sec: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    avg_listened_sec: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)


class Distribution(TimestampMixin, Base):
    __tablename__ = "podcast_distributions"
    __table_args__ = (UniqueConstraint("episode_id", "target", name="uq_distribution_episode_target"),)

    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("podcast_episodes.id"), nullable=False)
    target: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="published", nullable=False)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)


class AuditLog(TimestampMixin, Base):
    __tablename__ = "podcast_audit_logs"

    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(64), default="system", nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class StubWechatMessage(TimestampMixin, Base):
    """Persisted record of the WeChat template-message stub (no real network calls)."""

    __tablename__ = "podcast_stub_wechat_messages"

    openid: Mapped[str] = mapped_column(String(120), nullable=False)
    template_id: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="accepted", nullable=False)
