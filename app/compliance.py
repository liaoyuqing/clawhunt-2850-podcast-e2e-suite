"""Publish gate: every precondition returns a machine-readable reason code."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import AudioAsset, ComplianceFlag, Guest, License


def evaluate_publish_gate(session: Session, episode) -> list[dict]:
    reasons: list[dict] = []
    if episode.status != "staff_confirmed":
        reasons.append(
            {
                "code": "EPISODE_NOT_STAFF_CONFIRMED",
                "message": "episode must be staff confirmed before publish",
                "current_status": episode.status,
            }
        )
    asset = session.scalar(select(AudioAsset).where(AudioAsset.episode_id == episode.id))
    if asset is None:
        reasons.append({"code": "AUDIO_MISSING", "message": "audio asset has not been uploaded"})

    guests = session.scalars(select(Guest).where(Guest.episode_id == episode.id)).all()
    if len(guests) < 2:
        reasons.append(
            {
                "code": "GUESTS_INCOMPLETE",
                "message": "two guests with signed licences are required for this format",
                "guest_count": len(guests),
            }
        )
    licenses = session.scalars(select(License).where(License.episode_id == episode.id)).all()
    by_guest = {license_row.guest_id: license_row for license_row in licenses}
    for guest in guests:
        license_row = by_guest.get(guest.id)
        if license_row is None:
            reasons.append({"code": "LICENSE_MISSING", "guest_id": str(guest.id), "guest": guest.display_name})
        elif license_row.status == "revoked":
            reasons.append({"code": "LICENSE_REVOKED", "guest_id": str(guest.id), "guest": guest.display_name})
        elif license_row.status != "confirmed":
            reasons.append(
                {
                    "code": "LICENSE_NOT_CONFIRMED",
                    "guest_id": str(guest.id),
                    "guest": guest.display_name,
                    "license_status": license_row.status,
                }
            )

    open_flags = session.scalar(
        select(func.count())
        .select_from(ComplianceFlag)
        .where(ComplianceFlag.episode_id == episode.id, ComplianceFlag.status == "open")
    )
    if open_flags:
        reasons.append(
            {
                "code": "OPEN_FLAGS_REMAIN",
                "message": "red flags must be resolved or waived before publish",
                "open_count": int(open_flags),
            }
        )
    return reasons
