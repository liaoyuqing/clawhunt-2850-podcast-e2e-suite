"""Plain-dict serialisers so responses stay explicit and version-stable."""
from __future__ import annotations

from datetime import date, datetime


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def program_dict(row) -> dict:
    return {
        "id": str(row.id),
        "slug": row.slug,
        "title": row.title,
        "description": row.description,
        "language": row.language,
        "author": row.author,
        "org_id": row.org_id,
        "site_id": row.site_id,
        "created_at": iso(row.created_at),
    }


def chapter_dict(row) -> dict:
    return {
        "id": str(row.id),
        "episode_id": str(row.episode_id),
        "title": row.title,
        "start_sec": row.start_sec,
        "end_sec": row.end_sec,
        "position": row.position,
    }


def episode_dict(row) -> dict:
    return {
        "id": str(row.id),
        "program_id": str(row.program_id),
        "title": row.title,
        "summary": row.summary,
        "season_no": row.season_no,
        "episode_no": row.episode_no,
        "status": row.status,
        "guid": row.guid,
        "submitted_at": iso(row.submitted_at),
        "staff_confirmed_at": iso(row.staff_confirmed_at),
        "staff_confirmed_by": row.staff_confirmed_by,
        "published_at": iso(row.published_at),
    }


def asset_dict(row) -> dict:
    return {
        "id": str(row.id),
        "episode_id": str(row.episode_id),
        "storage_key": row.storage_key,
        "filename": row.filename,
        "content_type": row.content_type,
        "size_bytes": row.size_bytes,
        "sha256": row.sha256,
        "duration_sec": row.duration_sec,
    }


def guest_dict(row) -> dict:
    return {
        "id": str(row.id),
        "episode_id": str(row.episode_id),
        "display_name": row.display_name,
        "org_name": row.org_name,
        "role": row.role,
        "sort_order": row.sort_order,
    }


def license_dict(row) -> dict:
    return {
        "id": str(row.id),
        "guest_id": str(row.guest_id),
        "episode_id": str(row.episode_id),
        "document_type": row.document_type,
        "signed_date": row.signed_date.isoformat() if isinstance(row.signed_date, date) else None,
        "file_ref": row.file_ref,
        "status": row.status,
        "token_expires_at": iso(row.token_expires_at),
        "confirmed_at": iso(row.confirmed_at),
        "revoked_at": iso(row.revoked_at),
        "revoke_reason": row.revoke_reason,
    }


def flag_dict(row) -> dict:
    return {
        "id": str(row.id),
        "episode_id": str(row.episode_id),
        "code": row.code,
        "category": row.category,
        "severity": row.severity,
        "detail": row.detail,
        "timestamp_sec": row.timestamp_sec,
        "status": row.status,
        "handled_by": row.handled_by,
        "handled_note": row.handled_note,
        "handled_at": iso(row.handled_at),
    }


def feed_item_dict(row) -> dict:
    return {
        "id": str(row.id),
        "program_id": str(row.program_id),
        "episode_id": str(row.episode_id),
        "guid": row.guid,
        "title": row.title,
        "enclosure_url": row.enclosure_url,
        "enclosure_length": row.enclosure_length,
        "enclosure_type": row.enclosure_type,
        "published_at": iso(row.published_at),
        "status": row.status,
    }


def distribution_dict(row) -> dict:
    return {
        "id": str(row.id),
        "episode_id": str(row.episode_id),
        "target": row.target,
        "status": row.status,
        "reason": row.reason,
        "updated_at": iso(row.updated_at),
    }


def metric_dict(row) -> dict:
    return {
        "episode_id": str(row.episode_id),
        "date": row.metric_date.isoformat(),
        "plays": row.plays,
        "unique_listeners": row.unique_listeners,
        "total_listened_sec": row.total_listened_sec,
        "completes": row.completes,
        "completion_rate": row.completion_rate,
        "avg_listened_sec": row.avg_listened_sec,
    }


def push_dict(row) -> dict:
    return {
        "id": str(row.id),
        "subscriber_id": str(row.subscriber_id),
        "episode_id": str(row.episode_id),
        "channel": row.channel,
        "status": row.status,
        "provider_message_id": row.provider_message_id,
        "payload": row.payload,
    }
