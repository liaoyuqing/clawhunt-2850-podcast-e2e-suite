"""Request bodies for the podcast endpoints."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class ProgramIn(BaseModel):
    slug: str = Field(min_length=3, max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*$")
    title: str = Field(min_length=2, max_length=200)
    description: str = ""
    language: str = "zh-CN"
    author: str = "Founder Studio"


class EpisodeIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    summary: str = ""
    season_no: int = Field(default=1, ge=1)
    episode_no: int = Field(default=1, ge=1)


class ChapterIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    start_sec: int = Field(ge=0)
    end_sec: int = Field(gt=0)


class ChaptersIn(BaseModel):
    chapters: list[ChapterIn] = Field(min_length=1)


class GuestIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    org_name: str = Field(min_length=1, max_length=160)
    role: str = "guest"


class GuestsIn(BaseModel):
    guests: list[GuestIn] = Field(min_length=1, max_length=5)


class LicenseDocIn(BaseModel):
    document_type: str = "likeness-release"
    signed_date: date
    file_ref: str = Field(min_length=1, max_length=300)


class TokenIn(BaseModel):
    token: str = Field(min_length=8)


class RevokeIn(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


class FlagIn(BaseModel):
    code: str = Field(min_length=2, max_length=64)
    category: str = Field(min_length=2, max_length=64)
    detail: str = ""
    severity: Literal["red", "amber"] = "red"
    timestamp_sec: int | None = None


class FlagsIn(BaseModel):
    flags: list[FlagIn] = Field(min_length=1, max_length=50)


class FlagActionIn(BaseModel):
    action: Literal["resolve", "waive"]
    note: str = Field(default="", max_length=300)


class ListenEventIn(BaseModel):
    listener_id: str = Field(min_length=1, max_length=80)
    event_type: Literal["play", "progress", "pause", "complete"]
    position_sec: int = Field(default=0, ge=0)
    listened_sec: int = Field(default=0, ge=0)
    occurred_at: datetime


class ListenBatchIn(BaseModel):
    events: list[ListenEventIn] = Field(min_length=1, max_length=500)


class RollupIn(BaseModel):
    date: date
    program_id: uuid.UUID | None = None


class SubscriberIn(BaseModel):
    program_id: uuid.UUID
    openid: str = Field(min_length=3, max_length=120)
    nickname: str = ""
