"""Shared helpers for the end-to-end chain and the negative cases."""
from __future__ import annotations

import hashlib
import os
from datetime import datetime, timedelta, timezone

STAFF = {"X-Staff-Token": "staff-lead-token"}


def expected_storage_backend() -> str:
    return os.environ.get("EXPECT_STORAGE_BACKEND", "local")


def s3_head_object(key: str) -> dict:
    """Talk to the object store directly, so the bucket is verified outside the service under test."""
    import boto3
    from botocore.config import Config

    client = boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT_URL"],
        region_name=os.environ.get("S3_REGION", "us-east-1"),
        aws_access_key_id=os.environ.get("S3_ACCESS_KEY"),
        aws_secret_access_key=os.environ.get("S3_SECRET_KEY"),
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
    bucket = os.environ.get("S3_BUCKET", "podcast-media")
    head = client.head_object(Bucket=bucket, Key=key)
    return {
        "bucket": bucket,
        "content_length": head["ContentLength"],
        "content_type": head.get("ContentType"),
        "etag": head["ETag"].strip('"'),
        "listed": key in _list_keys(client, bucket),
    }


def _list_keys(client, bucket: str) -> list[str]:
    return [row["Key"] for row in client.list_objects_v2(Bucket=bucket).get("Contents", [])]


def create_program(client, seed: dict, slug: str | None = None) -> dict:
    body = dict(seed["program"])
    if slug:
        body["slug"] = slug
    response = client.post("/api/v1/podcasts/programs", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def create_episode(client, program_id: str, seed: dict, episode_no: int | None = None,
                   title: str | None = None) -> dict:
    body = {
        "title": title or seed["episode"]["title"],
        "summary": seed["episode"]["summary"],
        "season_no": seed["episode"]["season_no"],
        "episode_no": episode_no or seed["episode"]["episode_no"],
    }
    response = client.post(f"/api/v1/podcasts/programs/{program_id}/episodes", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def add_chapters(client, episode_id: str, seed: dict) -> dict:
    response = client.post(
        f"/api/v1/podcasts/episodes/{episode_id}/chapters", json={"chapters": seed["chapters"]}
    )
    assert response.status_code == 201, response.text
    return response.json()


def audio_bytes(seed: dict) -> bytes:
    size = int(seed["audio"]["size_bytes"])
    header = b"\xff\xfb\x90\x64" + b"\x00" * 12
    body = hashlib.sha256(b"fictional-audio-fixture").digest() * (size // 32 + 1)
    return (header + body)[:size]


def upload_audio(client, episode_id: str, seed: dict) -> dict:
    response = client.post(
        f"/api/v1/podcasts/episodes/{episode_id}/audio",
        files={"file": (seed["audio"]["filename"], audio_bytes(seed), seed["audio"]["content_type"])},
        data={"duration_sec": str(seed["audio"]["duration_sec"])},
    )
    assert response.status_code == 201, response.text
    return response.json()


def bind_guests(client, episode_id: str, seed: dict) -> list[dict]:
    response = client.post(
        f"/api/v1/podcasts/episodes/{episode_id}/guests",
        json={"guests": [{k: g[k] for k in ("display_name", "org_name", "role")} for g in seed["guests"]]},
    )
    assert response.status_code == 201, response.text
    return response.json()["bindings"]


def record_license_document(client, license_id: str, signed_date: str = "2026-11-01") -> dict:
    response = client.patch(
        f"/api/v1/podcasts/licenses/{license_id}",
        json={"document_type": "likeness-release", "signed_date": signed_date,
              "file_ref": "media/licenses/fictional-release-scan.pdf"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def confirm_license(client, token: str):
    return client.post("/api/v1/podcasts/licenses/confirm", json={"token": token})


def submit_and_confirm(client, episode_id: str) -> dict:
    submitted = client.post(f"/api/v1/podcasts/episodes/{episode_id}/submit-review", headers=STAFF)
    assert submitted.status_code == 200, submitted.text
    approved = client.post(f"/api/v1/podcasts/episodes/{episode_id}/staff-approve", headers=STAFF)
    assert approved.status_code == 200, approved.text
    return approved.json()


def build_listen_events(seed: dict) -> list[dict]:
    day = datetime.fromisoformat(seed["listen"]["day"] + "T00:00:00+00:00")
    listeners = int(seed["listen"]["listener_count"])
    completing = int(seed["listen"]["completing_listeners"])
    events: list[dict] = []
    for index in range(listeners):
        listener_id = f"listener-{index + 1:03d}"
        started = day + timedelta(minutes=index)
        events.append(
            {
                "listener_id": listener_id,
                "event_type": "play",
                "position_sec": 0,
                "listened_sec": 0,
                "occurred_at": started.isoformat(),
            }
        )
        for step, position in enumerate((120, 240, 360), start=1):
            events.append(
                {
                    "listener_id": listener_id,
                    "event_type": "progress",
                    "position_sec": position,
                    "listened_sec": 120,
                    "occurred_at": (started + timedelta(seconds=60 * step)).isoformat(),
                }
            )
        if index < completing:
            events.append(
                {
                    "listener_id": listener_id,
                    "event_type": "complete",
                    "position_sec": 600,
                    "listened_sec": 120,
                    "occurred_at": (started + timedelta(seconds=300)).isoformat(),
                }
            )
        else:
            events.append(
                {
                    "listener_id": listener_id,
                    "event_type": "pause",
                    "position_sec": 360,
                    "listened_sec": 0,
                    "occurred_at": (started + timedelta(seconds=300)).isoformat(),
                }
            )
    assert len(events) == listeners * int(seed["listen"]["events_per_listener"])
    return events


def expected_metrics(events: list[dict]) -> dict:
    """Independent oracle computed from the raw payload, not from the service."""
    plays = sum(1 for event in events if event["event_type"] == "play")
    unique = {event["listener_id"] for event in events}
    total = sum(event["listened_sec"] for event in events)
    completers = {event["listener_id"] for event in events if event["event_type"] == "complete"}
    return {
        "plays": plays,
        "unique_listeners": len(unique),
        "total_listened_sec": total,
        "completes": len(completers),
        "completion_rate": round(len(completers) / len(unique) * 100, 2),
        "avg_listened_sec": round(total / len(unique), 2),
    }
