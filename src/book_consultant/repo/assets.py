"""Repository degli asset (immagini, diagrammi, tabelle esportabili)."""

from __future__ import annotations

import sqlite3

from ..db.schema import now_iso
from ..models import Asset
from .errors import NotFound
from .ids import new_id


class AssetRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get(self, asset_id: str) -> Asset | None:
        row = self.conn.execute(
            "SELECT * FROM assets WHERE id = ?", (asset_id,)
        ).fetchone()
        return Asset.from_row(row) if row else None

    def require(self, asset_id: str) -> Asset:
        asset = self.get(asset_id)
        if asset is None:
            raise NotFound(f"Asset non trovato: {asset_id}")
        return asset

    def list_for_project(self, project_id: str) -> list[Asset]:
        rows = self.conn.execute(
            "SELECT * FROM assets WHERE project_id = ? ORDER BY created_at, id",
            (project_id,),
        ).fetchall()
        return [Asset.from_row(row) for row in rows]

    def create(
        self,
        project_id: str,
        kind: str,
        sha256: str,
        rel_path: str,
        *,
        mime: str = "",
        width: int | None = None,
        height: int | None = None,
        caption: str = "",
        alt: str = "",
        prompt: str = "",
        origin: str = "",
        asset_id: str | None = None,
    ) -> Asset:
        aid = asset_id or new_id("asset")
        with self.conn:
            self.conn.execute(
                "INSERT INTO assets"
                " (id, project_id, kind, sha256, rel_path, mime, width, height,"
                "  caption, alt, prompt, origin, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    aid,
                    project_id,
                    kind,
                    sha256,
                    rel_path,
                    mime,
                    width,
                    height,
                    caption,
                    alt,
                    prompt,
                    origin,
                    now_iso(),
                ),
            )
        return self.require(aid)
