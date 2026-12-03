"""Programme / episode / audio / guest / licence / compliance-flag endpoints."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    AudioAsset,
    AuditLog,
    Chapter,
    ComplianceFlag,
    Episode,
    Guest,
    License,
    Program,
    utcnow,
)
from ..schemas import (
    ChaptersIn,
    EpisodeIn,
    FlagActionIn,
    FlagsIn,
    GuestsIn,
    LicenseDocIn,
    ProgramIn,
    RevokeIn,
    TokenIn,
)
from ..security import TokenExpired, TokenInvalid, mint_token, parse_token, token_fingerprint
from ..serializers import asset_dict, chapter_dict, episode_dict, flag_dict, guest_dict, license_dict, program_dict
from ..storage import get_storage
from ..takedown import apply_takedown
from .deps import require_reviewer

router = APIRouter(prefix="/api/v1/podcasts", tags=["podcast-content"])

MAX_AUDIO_BYTES = 20 * 1024 * 1024
ALLOWED_AUDIO_TYPES = {"audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/mp4"}


def _program_or_404(db: Session, program_id: uuid.UUID) -> Program:
    program = db.get(Program, program_id)
    if program is None or program.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "PROGRAM_NOT_FOUND"})
    return program


def _episode_or_404(db: Session, episode_id: uuid.UUID) -> Episode:
    episode = db.get(Episode, episode_id)
    if episode is None or episode.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "EPISODE_NOT_FOUND"})
    return episode


def _license_or_404(db: Session, license_id: uuid.UUID) -> License:
    row = db.get(License, license_id)
    if row is None or row.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "LICENSE_NOT_FOUND"})
    return row


@router.post("/programs", status_code=201)
def create_program(payload: ProgramIn, db: Session = Depends(get_db)):
    if db.scalar(select(Program).where(Program.slug == payload.slug)) is not None:
        raise HTTPException(status_code=409, detail={"code": "PROGRAM_SLUG_TAKEN", "slug": payload.slug})
    program = Program(
        slug=payload.slug,
        title=payload.title,
        description=payload.description,
        language=payload.language,
        author=payload.author,
        created_by="staff-0001",
    )
    db.add(program)
    db.commit()
    db.refresh(program)
    return program_dict(program)


@router.get("/programs/{program_id}")
def get_program(program_id: uuid.UUID, db: Session = Depends(get_db)):
    return program_dict(_program_or_404(db, program_id))


@router.post("/programs/{program_id}/episodes", status_code=201)
def create_episode(program_id: uuid.UUID, payload: EpisodeIn, db: Session = Depends(get_db)):
    _program_or_404(db, program_id)
    episode = Episode(
        program_id=program_id,
        title=payload.title,
        summary=payload.summary,
        season_no=payload.season_no,
        episode_no=payload.episode_no,
        status="draft",
        created_by="staff-0001",
    )
    db.add(episode)
    db.commit()
    db.refresh(episode)
    return episode_dict(episode)


@router.get("/episodes/{episode_id}")
def get_episode(episode_id: uuid.UUID, db: Session = Depends(get_db)):
    return episode_dict(_episode_or_404(db, episode_id))


@router.post("/episodes/{episode_id}/chapters", status_code=201)
def add_chapters(episode_id: uuid.UUID, payload: ChaptersIn, db: Session = Depends(get_db)):
    _episode_or_404(db, episode_id)
    ordered = sorted(payload.chapters, key=lambda row: row.start_sec)
    previous_end = 0
    for index, chapter in enumerate(ordered):
        if chapter.end_sec <= chapter.start_sec:
            raise HTTPException(status_code=422, detail={"code": "CHAPTER_RANGE_INVALID", "index": index})
        if chapter.start_sec != previous_end:
            raise HTTPException(
                status_code=422,
                detail={"code": "CHAPTER_GAP_OR_OVERLAP", "index": index, "expected_start_sec": previous_end},
            )
        previous_end = chapter.end_sec
        db.add(
            Chapter(
                episode_id=episode_id,
                title=chapter.title,
                start_sec=chapter.start_sec,
                end_sec=chapter.end_sec,
                position=index,
                created_by="staff-0001",
            )
        )
    db.commit()
    rows = db.scalars(select(Chapter).where(Chapter.episode_id == episode_id).order_by(Chapter.position)).all()
    return {"episode_id": str(episode_id), "chapters": [chapter_dict(row) for row in rows], "coverage_end_sec": previous_end}


@router.get("/episodes/{episode_id}/chapters")
def list_chapters(episode_id: uuid.UUID, db: Session = Depends(get_db)):
    _episode_or_404(db, episode_id)
    rows = db.scalars(select(Chapter).where(Chapter.episode_id == episode_id).order_by(Chapter.position)).all()
    return {"episode_id": str(episode_id), "chapters": [chapter_dict(row) for row in rows]}


@router.post("/episodes/{episode_id}/audio", status_code=201)
async def upload_audio(
    episode_id: uuid.UUID,
    file: UploadFile = File(...),
    duration_sec: int = Form(...),
    db: Session = Depends(get_db),
):
    episode = _episode_or_404(db, episode_id)
    content_type = (file.content_type or "application/octet-stream").lower()
    if content_type not in ALLOWED_AUDIO_TYPES:
        raise HTTPException(status_code=415, detail={"code": "AUDIO_TYPE_UNSUPPORTED", "content_type": content_type})
    data = await file.read()
    if not data:
        raise HTTPException(status_code=422, detail={"code": "AUDIO_EMPTY"})
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail={"code": "AUDIO_TOO_LARGE", "size_bytes": len(data)})
    if duration_sec <= 0:
        raise HTTPException(status_code=422, detail={"code": "AUDIO_DURATION_INVALID"})

    key = f"podcasts/{episode.program_id}/{episode.id}/master.{content_type.split('/')[-1].replace('mpeg', 'mp3')}"
    stored = get_storage().put(key, data, content_type)

    asset = db.scalar(select(AudioAsset).where(AudioAsset.episode_id == episode_id))
    if asset is None:
        asset = AudioAsset(episode_id=episode_id, created_by="staff-0001")
        db.add(asset)
    asset.storage_key = stored["key"]
    asset.filename = file.filename or "master.mp3"
    asset.content_type = content_type
    asset.size_bytes = stored["size"]
    asset.sha256 = stored["sha256"]
    asset.duration_sec = duration_sec
    asset.updated_at = utcnow()
    db.commit()
    db.refresh(asset)
    return asset_dict(asset)


@router.get("/episodes/{episode_id}/audio")
def get_audio(episode_id: uuid.UUID, db: Session = Depends(get_db)):
    _episode_or_404(db, episode_id)
    asset = db.scalar(select(AudioAsset).where(AudioAsset.episode_id == episode_id))
    if asset is None:
        raise HTTPException(status_code=404, detail={"code": "AUDIO_NOT_FOUND"})
    storage = get_storage()
    return {
        **asset_dict(asset),
        "object_exists": storage.exists(asset.storage_key),
        "storage_backend": storage.describe(),
    }


@router.post("/episodes/{episode_id}/guests", status_code=201)
def bind_guests(episode_id: uuid.UUID, payload: GuestsIn, db: Session = Depends(get_db)):
    _episode_or_404(db, episode_id)
    created: list[dict] = []
    for index, item in enumerate(payload.guests):
        guest = Guest(
            episode_id=episode_id,
            display_name=item.display_name,
            org_name=item.org_name,
            role=item.role,
            sort_order=index,
            created_by="staff-0001",
        )
        db.add(guest)
        db.flush()
        expires_at = datetime.now(timezone.utc) + timedelta(hours=int(os.environ.get("LICENSE_TOKEN_TTL_HOURS", "72")))
        license_row = License(
            guest_id=guest.id,
            episode_id=episode_id,
            status="pending",
            token_expires_at=expires_at,
            created_by="staff-0001",
        )
        db.add(license_row)
        db.flush()
        token = mint_token(str(license_row.id), expires_at)
        license_row.token_hash = token_fingerprint(token)
        created.append(
            {
                "guest": guest_dict(guest),
                "license": license_dict(license_row),
                "confirm_token": token,
            }
        )
    db.commit()
    return {"episode_id": str(episode_id), "bindings": created}


@router.get("/episodes/{episode_id}/licenses")
def list_licenses(episode_id: uuid.UUID, db: Session = Depends(get_db)):
    _episode_or_404(db, episode_id)
    rows = db.scalars(select(License).where(License.episode_id == episode_id)).all()
    open_flags = db.scalar(
        select(func.count())
        .select_from(ComplianceFlag)
        .where(ComplianceFlag.episode_id == episode_id, ComplianceFlag.status == "open")
    )
    return {
        "episode_id": str(episode_id),
        "licenses": [license_dict(row) for row in rows],
        "open_flags": int(open_flags or 0),
    }


@router.patch("/licenses/{license_id}")
def record_license_document(license_id: uuid.UUID, payload: LicenseDocIn, db: Session = Depends(get_db)):
    row = _license_or_404(db, license_id)
    if row.status == "revoked":
        raise HTTPException(status_code=409, detail={"code": "LICENSE_REVOKED"})
    row.document_type = payload.document_type
    row.signed_date = payload.signed_date
    row.file_ref = payload.file_ref
    row.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    return license_dict(row)


@router.post("/licenses/{license_id}/token")
def refresh_license_token(license_id: uuid.UUID, db: Session = Depends(get_db)):
    row = _license_or_404(db, license_id)
    if row.status == "revoked":
        raise HTTPException(status_code=409, detail={"code": "LICENSE_REVOKED"})
    expires_at = datetime.now(timezone.utc) + timedelta(hours=int(os.environ.get("LICENSE_TOKEN_TTL_HOURS", "72")))
    token = mint_token(str(row.id), expires_at)
    row.token_hash = token_fingerprint(token)
    row.token_expires_at = expires_at
    row.updated_at = utcnow()
    db.commit()
    return {"license_id": str(row.id), "confirm_token": token, "expires_at": expires_at.isoformat()}


@router.post("/licenses/confirm")
def confirm_license(payload: TokenIn, db: Session = Depends(get_db)):
    try:
        data = parse_token(payload.token)
    except TokenExpired:
        raise HTTPException(status_code=410, detail={"code": "TOKEN_EXPIRED", "message": "confirmation token expired"})
    except TokenInvalid:
        raise HTTPException(status_code=404, detail={"code": "TOKEN_INVALID"})

    row = db.scalar(select(License).where(License.token_hash == token_fingerprint(payload.token)))
    if row is None or str(row.id) != str(data.get("lid")):
        raise HTTPException(status_code=404, detail={"code": "TOKEN_UNKNOWN"})
    if row.status == "revoked":
        raise HTTPException(status_code=409, detail={"code": "LICENSE_REVOKED"})
    if row.status == "confirmed":
        return {"license_id": str(row.id), "guest_id": str(row.guest_id), "status": "confirmed", "already_confirmed": True}
    row.status = "confirmed"
    row.confirmed_at = utcnow()
    row.updated_at = utcnow()
    db.add(
        AuditLog(
            entity_type="license",
            entity_id=str(row.id),
            action="guest_confirmed",
            actor=f"guest:{row.guest_id}",
            payload={},
        )
    )
    db.commit()
    db.refresh(row)
    return {"license_id": str(row.id), "guest_id": str(row.guest_id), "status": "confirmed", "already_confirmed": False}


@router.post("/licenses/{license_id}/revoke")
def revoke_license(
    license_id: uuid.UUID,
    payload: RevokeIn,
    db: Session = Depends(get_db),
    staff: dict = Depends(require_reviewer),
):
    row = _license_or_404(db, license_id)
    if row.status == "revoked":
        raise HTTPException(status_code=409, detail={"code": "LICENSE_ALREADY_REVOKED"})
    row.status = "revoked"
    row.revoked_at = utcnow()
    row.revoke_reason = payload.reason
    row.updated_at = utcnow()
    db.add(
        AuditLog(
            entity_type="license",
            entity_id=str(row.id),
            action="revoked",
            actor=staff["staff_id"],
            payload={"reason": payload.reason},
        )
    )
    episode = db.get(Episode, row.episode_id)
    takedown = None
    if episode is not None and episode.status == "published":
        takedown = apply_takedown(db, episode, f"licence revoked: {payload.reason}", staff["staff_id"])
    db.commit()
    db.refresh(row)
    return {"license": license_dict(row), "takedown": takedown}


@router.post("/episodes/{episode_id}/flags/import", status_code=201)
def import_flags(
    episode_id: uuid.UUID,
    payload: FlagsIn,
    db: Session = Depends(get_db),
    staff: dict = Depends(require_reviewer),
):
    _episode_or_404(db, episode_id)
    rows = []
    for item in payload.flags:
        row = ComplianceFlag(
            episode_id=episode_id,
            code=item.code,
            category=item.category,
            severity=item.severity,
            detail=item.detail,
            timestamp_sec=item.timestamp_sec,
            status="open",
            created_by=staff["staff_id"],
        )
        db.add(row)
        rows.append(row)
    db.commit()
    for row in rows:
        db.refresh(row)
    return {"episode_id": str(episode_id), "imported": len(rows), "flags": [flag_dict(row) for row in rows]}


@router.get("/episodes/{episode_id}/flags")
def list_flags(episode_id: uuid.UUID, db: Session = Depends(get_db)):
    _episode_or_404(db, episode_id)
    rows = db.scalars(
        select(ComplianceFlag).where(ComplianceFlag.episode_id == episode_id).order_by(ComplianceFlag.created_at)
    ).all()
    return {
        "episode_id": str(episode_id),
        "flags": [flag_dict(row) for row in rows],
        "open_count": sum(1 for row in rows if row.status == "open"),
        "resolved_count": sum(1 for row in rows if row.status == "resolved"),
        "waived_count": sum(1 for row in rows if row.status == "waived"),
    }


@router.patch("/flags/{flag_id}")
def handle_flag(
    flag_id: uuid.UUID,
    payload: FlagActionIn,
    db: Session = Depends(get_db),
    staff: dict = Depends(require_reviewer),
):
    row = db.get(ComplianceFlag, flag_id)
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "FLAG_NOT_FOUND"})
    if row.status != "open":
        raise HTTPException(status_code=409, detail={"code": "FLAG_ALREADY_HANDLED", "status": row.status})
    row.status = "resolved" if payload.action == "resolve" else "waived"
    row.handled_by = staff["staff_id"]
    row.handled_note = payload.note
    row.handled_at = utcnow()
    row.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    return flag_dict(row)
