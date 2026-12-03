"""Stubs for S2-IAM, S3-MINI and the WeChat template-message gateway."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Program, StubWechatMessage, Subscriber
from ..schemas import SubscriberIn
from .deps import STAFF_TOKENS

router = APIRouter(prefix="/api/v1/podcasts/stub", tags=["stubs"])


@router.get("/iam/staff")
def list_staff():
    return {
        "provider": "S2-IAM stub",
        "note": "fictional reviewers only; no identity provider is contacted",
        "staff": [
            {"token": token, **profile} for token, profile in STAFF_TOKENS.items()
        ],
    }


@router.post("/wechat/subscribers", status_code=201)
def create_subscriber(payload: SubscriberIn, db: Session = Depends(get_db)):
    if db.get(Program, payload.program_id) is None:
        raise HTTPException(status_code=404, detail={"code": "PROGRAM_NOT_FOUND"})
    existing = db.scalar(
        select(Subscriber).where(
            Subscriber.program_id == payload.program_id, Subscriber.external_id == payload.openid
        )
    )
    if existing is not None:
        return {"subscriber_id": str(existing.id), "created": False}
    row = Subscriber(
        program_id=payload.program_id,
        channel="wechat",
        external_id=payload.openid,
        nickname=payload.nickname,
        status="active",
        created_by="mini-app-stub",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"subscriber_id": str(row.id), "created": True}


@router.get("/wechat/messages")
def list_wechat_messages(episode_id: uuid.UUID | None = None, db: Session = Depends(get_db)):
    stmt = select(StubWechatMessage).order_by(StubWechatMessage.created_at)
    rows = db.scalars(stmt).all()
    if episode_id is not None:
        rows = [row for row in rows if str(row.payload.get("episode_id", "")) == str(episode_id)]
    return {
        "provider": "WeChat template-message stub",
        "count": len(rows),
        "messages": [
            {
                "id": str(row.id),
                "openid": row.openid,
                "template_id": row.template_id,
                "status": row.status,
                "payload": row.payload,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ],
    }
