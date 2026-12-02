"""Roles, lowest first. A role allows what every role before it allows."""

from __future__ import annotations

ROLES = ("reader", "author", "reviewer", "approver", "admin")


def rank(role: str | None) -> int:
    """0 for no role, then 1 for reader up to 5 for admin."""
    return ROLES.index(role) + 1 if role in ROLES else 0


def highest(*roles: str | None) -> str | None:
    return max(roles, key=rank, default=None) if any(roles) else None
