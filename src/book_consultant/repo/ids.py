"""Identificatori delle entità."""

from __future__ import annotations

from uuid import uuid4

PREFIXES = {
    "project": "prj",
    "document": "doc",
    "section": "sec",
    "block": "blk",
    "revision": "rev",
    "asset": "ast",
    "source": "src",
    "session": "ses",
    "message": "msg",
}


def new_id(kind: str) -> str:
    prefix = PREFIXES.get(kind, kind[:3])
    return f"{prefix}_{uuid4().hex}"
