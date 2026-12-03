"""Shared dependencies: staff identity stub and reviewer guard."""
from __future__ import annotations

from fastapi import Depends, Header, HTTPException

# S2-IAM stub: fixed fictional reviewers, no real identity provider is contacted.
STAFF_TOKENS = {
    "staff-lead-token": {"staff_id": "staff-0001", "name": "Reviewer One", "roles": ["producer", "reviewer"]},
    "staff-observer-token": {"staff_id": "staff-0002", "name": "Reviewer Two", "roles": ["observer"]},
}


def current_staff(x_staff_token: str | None = Header(default=None, alias="X-Staff-Token")) -> dict:
    staff = STAFF_TOKENS.get(x_staff_token or "")
    if staff is None:
        raise HTTPException(
            status_code=401, detail={"code": "UNAUTHENTICATED", "message": "staff token missing or unknown"}
        )
    return staff


def require_reviewer(staff: dict = Depends(current_staff)) -> dict:
    if "reviewer" not in staff.get("roles", []):
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "reviewer role required"})
    return staff
