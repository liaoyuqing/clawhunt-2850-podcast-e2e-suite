#!/usr/bin/env python3
"""Validate the podcast RSS feed produced by the module under test.

Usage:
    python tools/validate_feed.py feed.xml [--expect-guid GUID] [--expect-count N]

Exit code 0 means every check passed; 1 means at least one check failed.
Only the Python standard library is used so the validator runs anywhere.
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


def validate(xml_text: str, expect_guid: str | None = None, expect_count: int | None = None) -> dict:
    checks: list[tuple[str, bool, str]] = []
    errors: list[str] = []

    def check(name: str, condition: bool, detail: str = "") -> None:
        checks.append((name, bool(condition), detail))
        if not condition:
            errors.append(name if not detail else f"{name}: {detail}")

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return {"ok": False, "checks": [], "errors": [f"xml_parse: {exc}"], "item_count": 0}

    check("root_is_rss", root.tag == "rss", root.tag)
    check("rss_version_2", root.get("version") == "2.0", root.get("version") or "")
    channel = root.find("channel")
    check("channel_present", channel is not None)
    if channel is None:
        return {"ok": False, "checks": checks, "errors": errors, "item_count": 0}

    for field in ("title", "link", "description", "language"):
        node = channel.find(field)
        check(f"channel_{field}", node is not None and bool((node.text or "").strip()))
    author = channel.find(ITUNES + "author")
    check("channel_itunes_author", author is not None and bool((author.text or "").strip()))

    items = channel.findall("item")
    check("item_count_match", expect_count is None or len(items) == expect_count, f"expected={expect_count} actual={len(items)}")
    check("items_present", len(items) > 0 or (expect_count == 0))

    guids = set()
    for index, item in enumerate(items):
        prefix = f"item[{index}]"
        title = item.find("title")
        check(f"{prefix}.title", title is not None and bool((title.text or "").strip()))
        guid = item.find("guid")
        guid_text = (guid.text or "").strip() if guid is not None else ""
        check(f"{prefix}.guid", bool(guid_text))
        check(f"{prefix}.guid_unique", guid_text not in guids, guid_text)
        guids.add(guid_text)
        pub_date = item.find("pubDate")
        parsed_ok = False
        if pub_date is not None and pub_date.text:
            try:
                parsedate_to_datetime(pub_date.text)
                parsed_ok = True
            except (TypeError, ValueError):
                parsed_ok = False
        check(f"{prefix}.pubDate_rfc2822", parsed_ok, (pub_date.text if pub_date is not None else "") or "")
        enclosure = item.find("enclosure")
        check(f"{prefix}.enclosure", enclosure is not None)
        if enclosure is not None:
            check(f"{prefix}.enclosure_url", bool(enclosure.get("url")), enclosure.get("url") or "")
            length = enclosure.get("length") or ""
            check(f"{prefix}.enclosure_length_int", length.isdigit() and int(length) > 0, length)
            check(
                f"{prefix}.enclosure_type_audio",
                (enclosure.get("type") or "").startswith("audio/"),
                enclosure.get("type") or "",
            )

    if expect_guid:
        check("expected_guid_present", expect_guid in guids, expect_guid)

    return {"ok": not errors, "checks": checks, "errors": errors, "item_count": len(items), "guids": sorted(guids)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="validate a podcast RSS feed")
    parser.add_argument("path")
    parser.add_argument("--expect-guid", default=None)
    parser.add_argument("--expect-count", type=int, default=None)
    args = parser.parse_args(argv)

    with open(args.path, encoding="utf-8") as handle:
        xml_text = handle.read()

    report = validate(xml_text, args.expect_guid, args.expect_count)
    for name, passed, detail in report["checks"]:
        print(f"check {name} = {'PASS' if passed else 'FAIL'}{(' (' + detail + ')') if detail else ''}")
    print(f"items={report['item_count']} checks={len(report['checks'])} errors={len(report['errors'])}")
    for error in report["errors"]:
        print(f"ERROR {error}")
    print("RESULT: " + ("PASS" if report["ok"] else "FAIL"))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
