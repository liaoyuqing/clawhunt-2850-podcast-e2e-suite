"""Full happy-path chain: production -> publish -> feed -> push -> analytics -> takedown.

The tests are intentionally ordered; each one continues the state built by the
previous step, exactly like the manual integration walkthrough the order asks for.
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

import pytest

from .helpers import (
    STAFF,
    add_chapters,
    bind_guests,
    build_listen_events,
    confirm_license,
    create_episode,
    create_program,
    expected_metrics,
    expected_storage_backend,
    record_license_document,
    s3_head_object,
    submit_and_confirm,
    upload_audio,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_01_create_program_and_episode(client, seed, state):
    program = create_program(client, seed)
    state["program_id"] = program["id"]
    state["slug"] = program["slug"]
    assert program["slug"] == seed["program"]["slug"]

    episode = create_episode(client, program["id"], seed)
    state["episode_id"] = episode["id"]
    assert episode["status"] == "draft"

    subscriber = client.post(
        "/api/v1/podcasts/stub/wechat/subscribers",
        json={
            "program_id": program["id"],
            "openid": seed["subscriber"]["openid"],
            "nickname": seed["subscriber"]["nickname"],
        },
    )
    assert subscriber.status_code == 201, subscriber.text
    assert subscriber.json()["created"] is True
    print(f"[STEP 1] program={program['id']} episode={episode['id']} status=draft subscriber=created")


def test_02_add_chapters(client, seed, state):
    result = add_chapters(client, state["episode_id"], seed)
    chapters = result["chapters"]
    assert [row["position"] for row in chapters] == [0, 1, 2]
    assert [row["start_sec"] for row in chapters] == [0, 180, 420]
    assert result["coverage_end_sec"] == 600
    print(f"[STEP 2] chapters={len(chapters)} coverage_end_sec={result['coverage_end_sec']}")


def test_03_upload_audio_to_object_store(client, seed, state):
    asset = upload_audio(client, state["episode_id"], seed)
    state["asset_id"] = asset["id"]
    assert asset["size_bytes"] == seed["audio"]["size_bytes"]
    assert len(asset["sha256"]) == 64
    assert asset["duration_sec"] == seed["audio"]["duration_sec"]

    fetched = client.get(f"/api/v1/podcasts/episodes/{state['episode_id']}/audio")
    assert fetched.status_code == 200, fetched.text
    detail = fetched.json()
    assert detail["object_exists"] is True

    backend = detail["storage_backend"]["backend"]
    assert backend == expected_storage_backend(), f"expected {expected_storage_backend()} storage, got {backend}"
    object_evidence = ""
    if backend == "s3":
        head = s3_head_object(asset["storage_key"])
        assert head["content_length"] == seed["audio"]["size_bytes"]
        assert head["content_type"] == seed["audio"]["content_type"]
        assert head["listed"] is True
        object_evidence = (
            f" bucket={head['bucket']} head_object=OK listed=OK"
            f" content_length={head['content_length']} content_type={head['content_type']}"
        )
    print(
        f"[STEP 3] storage={backend} storage_key={asset['storage_key']}"
        f" size={asset['size_bytes']} sha256={asset['sha256'][:12]}...{object_evidence}"
    )


def test_04_bind_two_guests_and_record_licences(client, seed, state):
    bindings = bind_guests(client, state["episode_id"], seed)
    assert len(bindings) == 2
    state["bindings"] = bindings
    for binding in bindings:
        assert binding["license"]["status"] == "pending"
        assert binding["confirm_token"]
        recorded = record_license_document(client, binding["license"]["id"])
        assert recorded["file_ref"].endswith(".pdf")
        binding["license"] = recorded
    print(f"[STEP 4] guests={[b['guest']['display_name'] for b in bindings]} licences=recorded")


def test_05_import_three_red_flags_and_handle_each(client, seed, state):
    imported = client.post(
        f"/api/v1/podcasts/episodes/{state['episode_id']}/flags/import",
        json={"flags": seed["flags"]},
        headers=STAFF,
    )
    assert imported.status_code == 201, imported.text
    body = imported.json()
    assert body["imported"] == 3
    assert all(flag["status"] == "open" for flag in body["flags"])
    assert all(flag["severity"] == "red" for flag in body["flags"])

    actions = [("resolve", "剪掉该段口播"), ("waive", "已取得补充授权并留档"), ("resolve", "替换为脱敏表述")]
    for flag, (action, note) in zip(body["flags"], actions):
        handled = client.patch(
            f"/api/v1/podcasts/flags/{flag['id']}",
            json={"action": action, "note": note},
            headers=STAFF,
        )
        assert handled.status_code == 200, handled.text
        assert handled.json()["status"] == ("resolved" if action == "resolve" else "waived")
        assert handled.json()["handled_by"] == "staff-0001"

    listing = client.get(f"/api/v1/podcasts/episodes/{state['episode_id']}/flags").json()
    assert listing["open_count"] == 0
    assert listing["resolved_count"] == 2
    assert listing["waived_count"] == 1
    print(f"[STEP 5] flags_imported=3 open={listing['open_count']} resolved={listing['resolved_count']} waived={listing['waived_count']}")


def test_06_submit_for_staff_review_and_confirm(client, seed, state):
    pending = client.post(f"/api/v1/podcasts/episodes/{state['episode_id']}/submit-review", headers=STAFF)
    assert pending.status_code == 200, pending.text
    assert pending.json()["episode"]["status"] == "pending_staff"
    state["submitted_at"] = pending.json()["episode"]["submitted_at"]

    approved = submit_and_confirm(client, state["episode_id"])
    assert approved["episode"]["status"] == "staff_confirmed"
    assert approved["episode"]["staff_confirmed_by"] == "staff-0001"
    print(f"[STEP 6] status=staff_confirmed by={approved['episode']['staff_confirmed_by']}")


def test_07_both_guests_confirm_with_tokens(client, seed, state):
    confirmed = []
    for binding in state["bindings"]:
        response = confirm_license(client, binding["confirm_token"])
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "confirmed"
        assert payload["already_confirmed"] is False
        confirmed.append(payload["license_id"])

    licenses = client.get(f"/api/v1/podcasts/episodes/{state['episode_id']}/licenses").json()
    assert len(licenses["licenses"]) == 2
    assert {row["status"] for row in licenses["licenses"]} == {"confirmed"}
    assert licenses["open_flags"] == 0
    state["license_ids"] = confirmed
    print(f"[STEP 7] licences_confirmed={len(confirmed)} open_flags={licenses['open_flags']}")


def test_08_publish_episode(client, seed, state):
    response = client.post(f"/api/v1/podcasts/episodes/{state['episode_id']}/publish", headers=STAFF)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["episode"]["status"] == "published"
    assert payload["feed_item"]["status"] == "active"
    assert payload["feed_item"]["guid"]
    assert len(payload["push_messages"]) == 1
    assert {row["status"] for row in payload["distributions"]} == {"published"}
    assert len(payload["distributions"]) == 3
    state["guid"] = payload["feed_item"]["guid"]
    print(f"[STEP 8] status=published guid={state['guid']} pushes={len(payload['push_messages'])} distributions=3")


def test_09_feed_contains_item_and_validator_passes(client, seed, state, runtime):
    response = client.get(f"/feed/{state['slug']}.xml")
    assert response.status_code == 200, response.text
    assert "rss" in response.headers["content-type"]
    body = response.text
    assert state["guid"] in body
    assert seed["episode"]["title"] in body

    feed_path = runtime / "feed-published.xml"
    feed_path.write_text(body, encoding="utf-8")
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "validate_feed.py"),
            str(feed_path),
            "--expect-guid",
            state["guid"],
            "--expect-count",
            "1",
        ],
        capture_output=True,
        text=True,
    )
    print(completed.stdout.strip())
    assert completed.returncode == 0, completed.stdout + completed.stderr
    print("[STEP 9] feed item present, validate_feed.py exit=0")


def test_10_subscriber_receives_one_wechat_push(client, seed, state):
    # The subscriber was registered before publish; re-registering the same openid must
    # be idempotent and must not produce a second push.
    subscribers = client.post(
        "/api/v1/podcasts/stub/wechat/subscribers",
        json={
            "program_id": state["program_id"],
            "openid": seed["subscriber"]["openid"],
            "nickname": seed["subscriber"]["nickname"],
        },
    )
    assert subscribers.status_code == 201, subscribers.text
    assert subscribers.json()["created"] is False

    messages = client.get("/api/v1/podcasts/stub/wechat/messages").json()
    published = [row for row in messages["messages"] if row["payload"].get("episode_id") == state["episode_id"]]
    assert len(published) == 1
    assert published[0]["template_id"] == "tmpl-podcast-new-episode"
    assert published[0]["status"] == "accepted"
    assert published[0]["payload"]["title"] == seed["episode"]["title"]
    print(f"[STEP 10] wechat_stub_messages={len(published)} openid={published[0]['openid']}")


def test_11_ingest_200_listen_events_idempotently(client, seed, state):
    events = build_listen_events(seed)
    assert len(events) == 200
    state["events"] = events

    first = client.post(
        f"/api/v1/podcasts/episodes/{state['episode_id']}/listen-events",
        json={"events": events},
        headers={"Idempotency-Key": "batch-2026-11-20-001"},
    )
    assert first.status_code == 202, first.text
    assert first.json()["inserted"] == 200
    assert first.json()["duplicates"] == 0

    replay = client.post(
        f"/api/v1/podcasts/episodes/{state['episode_id']}/listen-events",
        json={"events": events},
        headers={"Idempotency-Key": "batch-2026-11-20-001"},
    )
    assert replay.status_code == 202
    assert replay.json()["replayed"] is True
    assert replay.json()["inserted"] == 0

    duplicate = client.post(
        f"/api/v1/podcasts/episodes/{state['episode_id']}/listen-events",
        json={"events": events},
        headers={"Idempotency-Key": "batch-2026-11-20-002"},
    )
    assert duplicate.status_code == 202
    assert duplicate.json()["inserted"] == 0
    assert duplicate.json()["duplicates"] == 200
    print(f"[STEP 11] inserted=200 replay_inserted=0 duplicate_rows=200")


def test_12_daily_rollup_feeds_dashboard(client, seed, state):
    day = seed["listen"]["day"]
    rollup = client.post(
        "/api/v1/podcasts/metrics/rollup", json={"date": day, "program_id": state["program_id"]}
    )
    assert rollup.status_code == 200, rollup.text
    body = rollup.json()
    assert body["episode_count"] == 1

    expected = expected_metrics(state["events"])
    metric = body["episodes"][0]
    assert metric["plays"] == expected["plays"] == 40
    assert metric["unique_listeners"] == expected["unique_listeners"] == 40
    assert metric["total_listened_sec"] == expected["total_listened_sec"] == 15600
    assert metric["completes"] == expected["completes"] == 10
    assert metric["completion_rate"] == expected["completion_rate"] == 25.0
    assert metric["avg_listened_sec"] == expected["avg_listened_sec"] == 390.0

    dashboard = client.get(
        "/api/v1/podcasts/dashboard", params={"program_id": state["program_id"], "date": day}
    )
    assert dashboard.status_code == 200, dashboard.text
    view = dashboard.json()
    assert view["plays"] == 40
    assert view["unique_listeners"] == 40
    assert view["total_listened_sec"] == 15600
    assert view["completes"] == 10
    assert view["completion_rate"] == 25.0
    assert view["episodes_published"] == 1
    assert view["episodes_measured"] == 1
    print(f"[STEP 12] rollup plays=40 unique=40 seconds=15600 completes=10 rate=25.0 dashboard_ok")


def test_13_revoke_licence_takes_episode_down(client, seed, state):
    license_id = state["license_ids"][0]
    revoked = client.post(
        f"/api/v1/podcasts/licenses/{license_id}/revoke",
        json={"reason": "嘉宾书面撤回肖像授权（虚构场景）"},
        headers=STAFF,
    )
    assert revoked.status_code == 200, revoked.text
    payload = revoked.json()
    assert payload["license"]["status"] == "revoked"
    takedown = payload["takedown"]
    assert takedown["episode_status"] == "unpublished"
    assert takedown["feed_item_status"] == "removed"
    assert {row["target"]: row["status"] for row in takedown["distributions"]} == {
        "feed": "pending_takedown",
        "wechat": "pending_takedown",
        "miniapp": "pending_takedown",
    }

    episode = client.get(f"/api/v1/podcasts/episodes/{state['episode_id']}").json()
    assert episode["status"] == "unpublished"

    feed = client.get(f"/feed/{state['slug']}.xml")
    assert feed.status_code == 200
    assert state["guid"] not in feed.text
    assert "<item>" not in feed.text

    distributions = client.get(f"/api/v1/podcasts/episodes/{state['episode_id']}/distributions").json()
    assert {row["status"] for row in distributions["distributions"]} == {"pending_takedown"}
    assert all("revoked" in (row["reason"] or "") for row in distributions["distributions"])

    blocked = client.post(f"/api/v1/podcasts/episodes/{state['episode_id']}/publish", headers=STAFF)
    assert blocked.status_code == 422
    assert "LICENSE_REVOKED" in {reason["code"] for reason in blocked.json()["detail"]["reasons"]}
    print("[STEP 13] licence revoked -> episode unpublished, feed item removed, distributions pending_takedown")
