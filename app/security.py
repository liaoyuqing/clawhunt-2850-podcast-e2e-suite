"""Guest confirmation tokens (HMAC signed, expiry checked server side)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from datetime import datetime


class TokenInvalid(Exception):
    pass


class TokenExpired(Exception):
    pass


def _secret() -> bytes:
    return os.environ.get("LICENSE_TOKEN_SECRET", "local-dev-secret-not-for-production").encode()


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def mint_token(license_id: str, expires_at: datetime) -> str:
    payload = json.dumps({"lid": str(license_id), "exp": int(expires_at.timestamp())}, separators=(",", ":"))
    body = _b64e(payload.encode())
    signature = _b64e(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{signature}"


def token_fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def parse_token(token: str) -> dict:
    try:
        body, signature = token.split(".", 1)
    except ValueError as exc:
        raise TokenInvalid("malformed token") from exc
    expected = _b64e(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        raise TokenInvalid("signature mismatch")
    try:
        data = json.loads(_b64d(body))
    except Exception as exc:
        raise TokenInvalid("undecodable payload") from exc
    if int(data.get("exp", 0)) < int(time.time()):
        raise TokenExpired("token expired")
    return data
