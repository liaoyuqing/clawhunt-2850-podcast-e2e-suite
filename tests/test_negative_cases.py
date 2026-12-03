"""Negative cases: publish gate and expired confirmation token."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .helpers import (
    STAFF,
    add_chapters,
    bind_guests,
    confirm_license,
    create_episode,
    create_program,
    record_license_document,
    submit_and_confirm,
    upload_audio,
)


def _prepare(client, seed, program_id, episode_no, confirm_count, flag_count):
    episode = create_episode(client, program_id, seed, episode_no=episode_no)
    add_chapters(client, episode["id"], seed)
    upload_audio(client, episode["id"], seed)
    bindings = bind_guests(client, episode["id"], seed)
    for binding in bindings:
        record_license_document(client, binding["license"]["id"])
    for binding in bindings[:confirm_count]:
        response = confirm_license(client, binding["confirm_token"])
        assert response.status_code == 200, response.text
    if flag_count:
        created = client.post(
            f"/api/v1/podcasts/episodes/{episode['id']}/flags/import",
            json={"flags": seed["flags"][:flag_count]},
            headers=STAFF,
        )
        assert created.status_code == 201, created.text
    submit_and_confirm(client, episode["id"])
    return episode, bindings


def test_publish_requires_every_guest_licence(client, seed):
    program = create_program(client, seed, slug="gate-missing-licence")
    episode, bindings = _prepare(client, seed, program["id"], 21, confirm_count=1, flag_count=0)

    response = client.post(f"/api/v1/podcasts/episodes/{episode['id']}/publish", headers=STAFF)
    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "PUBLISH_BLOCKED"
    codes = [reason["code"] for reason in detail["reasons"]]
    assert "LICENSE_NOT_CONFIRMED" in codes
    pending_guest = bindings[1]["guest"]["id"]
    assert pending_guest in [reason.get("guest_id") for reason in detail["reasons"]]
    assert client.get(f"/api/v1/podcasts/episodes/{episode['id']}").json()["status"] == "staff_confirmed"
    print(f"[NEG 1] publish blocked codes={codes} pending_guest={pending_guest}")


def test_publish_requires_open_flags_cleared(client, seed):
    program = create_program(client, seed, slug="gate-open-flags")
    episode, _ = _prepare(client, seed, program["id"], 22, confirm_count=2, flag_count=1)

    response = client.post(f"/api/v1/podcasts/episodes/{episode['id']}/publish", headers=STAFF)
    assert response.status_code == 422, response.text
    reasons = response.json()["detail"]["reasons"]
    open_reason = [reason for reason in reasons if reason["code"] == "OPEN_FLAGS_REMAIN"]
    assert open_reason and open_reason[0]["open_count"] == 1

    flags = client.get(f"/api/v1/podcasts/episodes/{episode['id']}/flags").json()
    handled = client.patch(
        f"/api/v1/podcasts/flags/{flags['flags'][0]['id']}",
        json={"action": "resolve", "note": "重新剪辑后上传"},
        headers=STAFF,
    )
    assert handled.status_code == 200

    published = client.post(f"/api/v1/podcasts/episodes/{episode['id']}/publish", headers=STAFF)
    assert published.status_code == 200, published.text
    assert published.json()["episode"]["status"] == "published"
    print("[NEG 2] open flag blocks publish; after resolving the same episode publishes")


def test_expired_confirmation_token_returns_410(client, seed):
    from app.security import mint_token

    program = create_program(client, seed, slug="gate-expired-token")
    episode = create_episode(client, program["id"], seed, episode_no=23)
    bindings = bind_guests(client, episode["id"], seed)
    license_id = bindings[0]["license"]["id"]
    expired = mint_token(license_id, datetime.now(timezone.utc) - timedelta(minutes=5))

    response = confirm_license(client, expired)
    assert response.status_code == 410, response.text
    assert response.json()["detail"]["code"] == "TOKEN_EXPIRED"

    still_pending = client.get(f"/api/v1/podcasts/episodes/{episode['id']}/licenses").json()
    assert {row["status"] for row in still_pending["licenses"]} == {"pending"}

    control = confirm_license(client, bindings[0]["confirm_token"])
    assert control.status_code == 200, control.text
    print("[NEG 3] expired token -> 410 TOKEN_EXPIRED; valid token still confirms")


def test_staff_endpoints_reject_missing_identity(client, seed):
    program = create_program(client, seed, slug="gate-anonymous")
    episode = create_episode(client, program["id"], seed, episode_no=24)
    response = client.post(f"/api/v1/podcasts/episodes/{episode['id']}/submit-review")
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "UNAUTHENTICATED"

    observer = client.post(
        f"/api/v1/podcasts/episodes/{episode['id']}/submit-review",
        headers={"X-Staff-Token": "staff-observer-token"},
    )
    assert observer.status_code == 403
    print("[NEG 4] anonymous 401, non-reviewer role 403")
