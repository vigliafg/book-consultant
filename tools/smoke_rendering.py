"""Smoke del rendering: diagrammi con dot/mmdc e figure con Nano Banana.

Uso:
    python tools/smoke_rendering.py            # diagrammi + export, nessun costo
    python tools/smoke_rendering.py --images   # genera e modifica una figura (a pagamento)

Lavora su un database temporaneo in /tmp/opencode e non stampa mai la chiave.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import tempfile
from pathlib import Path

from book_consultant.config import app_paths
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.exporters import ExportOptions, export_document
from book_consultant.rendering.images import (
    ImageGenerator,
    reference_data_url,
    store_image,
)
from book_consultant.rendering.mermaid import render_document_diagrams

FLOWCHART = """flowchart LR
  A[Autore] --> B[Editor]
  B -->|rivede| C[Libro]
  B -->|corregge| A
"""

PROMPT = (
    "Fotografia editoriale di una scrivania di legno con libri aperti e una "
    "tazza, luce naturale, senza testo"
)


def _project() -> tuple[object, object, object, Path]:
    root = Path(tempfile.mkdtemp(prefix="bc-rendering-", dir="/tmp/opencode"))
    paths = app_paths(root)
    paths.ensure()
    conn = open_database(paths.database)
    state = EditorState.create(conn, "Smoke rendering")
    section = state.tree()[0].section
    state.repos.blocks.create(
        state.document.id,
        section.id,
        "diagram",
        FLOWCHART,
        {"title": "Flusso", "caption": "Dal manoscritto al libro"},
    )
    figure = state.repos.blocks.create(
        state.document.id,
        section.id,
        "image",
        "Una scrivania con libri",
        {
            "prompt": PROMPT,
            "alt": "Scrivania con libri",
            "caption": "La scrivania",
            "aspect_ratio": "4:3",
            "status": "requested",
        },
    )
    return conn, state, paths, figure


def diagrams(state, paths) -> None:
    report = render_document_diagrams(state, paths.assets)
    print(
        f"1. Diagrammi: {report.rendered} renderizzati, "
        f"{report.sources} come sorgente, avvisi {len(report.warnings)}"
    )
    for block in state.repos.blocks.list_for_document(state.document.id):
        if block.type != "diagram":
            continue
        attrs = block.attrs
        print(
            f"   - {attrs.get('title') or block.id}: "
            f"{attrs.get('render_engine') or 'sorgente'} · "
            f"{attrs.get('rendered_path') or 'nessuna immagine'}"
        )
        rendered = attrs.get("rendered_path")
        if rendered:
            file = paths.assets / rendered
            print(f"     file: {file.stat().st_size} B")
    for fmt in ("md", "docx", "pdf", "html"):
        result = export_document(
            state, paths, paths.exports / f"libro.{fmt}", ExportOptions(format=fmt)
        )
        print(
            f"2. Export {fmt}: {result.bytes_written} B · "
            f"avvisi {len(result.warnings)}"
        )
    print(f"   export in: {paths.exports}")


async def images(state, paths, figure) -> None:
    generator = ImageGenerator()
    if not generator.has_key:
        print("Chiave OpenRouter assente: salto le figure.")
        return
    image = await generator.agenerate(
        str(figure.attrs.get("prompt") or PROMPT), aspect_ratio="4:3"
    )
    asset = store_image(state, figure, image, paths)
    print(
        f"3. Figura generata: {image.mime} {image.width}x{image.height} · "
        f"{len(image.data)} B · costo {image.usage.get('cost')}"
    )
    updated = state.repos.blocks.require(figure.id)
    reference = reference_data_url(state, paths, asset.id)
    edited = await generator.agenerate(
        "Aggiungi una lampada da tavolo accanto ai libri, senza cambiare il "
        "resto della scena",
        aspect_ratio="4:3",
        references=[reference],
    )
    variant = state.repos.blocks.create(
        state.document.id,
        updated.section_id,
        "image",
        "Variante",
        {
            "prompt": "variante",
            "alt": "Variante",
            "caption": "",
            "aspect_ratio": "4:3",
            "status": "requested",
            "references": [asset.id],
        },
    )
    edited_asset = store_image(state, variant, edited, paths)
    print(
        f"4. Figura modificata con reference: {edited.mime} "
        f"{edited.width}x{edited.height} · {len(edited.data)} B · "
        f"costo {edited.usage.get('cost')}"
    )
    print(
        f"   asset: {asset.rel_path} ({asset.sha256[:16]}…) e "
        f"{edited_asset.rel_path} ({edited_asset.sha256[:16]}…)"
    )


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--images", action="store_true")
    args = parser.parse_args()
    conn, state, paths, figure = _project()
    try:
        diagrams(state, paths)
        if args.images:
            await images(state, paths, figure)
        print(f"Database temporaneo: {paths.database}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
