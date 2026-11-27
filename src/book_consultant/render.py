"""Renderer dei blocchi in Markdown, con frontmatter e indice opzionali.

Il Markdown è il formato interno di scambio: da qui passano l'anteprima e
Pandoc per DOCX/PDF/EPUB/HTML. I diagrammi restano sorgente Mermaid finché il
motore di rendering non è disponibile; le figure senza asset non diventano
mai immagini rotte.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date as date_type
from typing import Any

from .editor import EditorState, OutlineEntry
from .models import Block
from .repo import ValidationError


@dataclass(frozen=True)
class RenderOptions:
    include_frontmatter: bool = True
    include_toc: bool = True
    asset_prefix: str = "assets"
    date: str | None = None


def render_document(
    state: EditorState, options: RenderOptions | None = None
) -> str:
    """Renderizza il documento aperto, sezione per sezione."""
    if not state.is_open or state.project is None or state.document is None:
        raise ValidationError("Nessun documento aperto")
    options = options or RenderOptions()
    entries = state.outline()
    blocks = {
        entry.section.id: state.repos.blocks.list_for_section(entry.section.id)
        for entry in entries
    }
    lines: list[str] = []
    if options.include_frontmatter:
        lines.extend(_frontmatter(state, options.date))
        lines.append("")
    if options.include_toc and entries:
        lines.extend(_toc(entries))
        lines.append("")
    for entry in entries:
        level = min(6, entry.depth + 1)
        title = entry.section.title.strip() or "Senza titolo"
        lines.append(f"{'#' * level} {title}")
        lines.append("")
        for block in blocks.get(entry.section.id, []):
            rendered = render_block(
                state, block, asset_prefix=options.asset_prefix
            )
            if rendered:
                lines.append(rendered)
                lines.append("")
    return "\n".join(lines).strip() + "\n"


def render_block(
    state: EditorState, block: Block, *, asset_prefix: str = "assets"
) -> str:
    text = block.text.strip("\n")
    if block.type == "paragraph":
        return text.strip()
    if block.type == "heading":
        return f"### {text.strip()}" if text.strip() else ""
    if block.type == "quote":
        body = "\n".join(f"> {line}" if line else ">" for line in text.splitlines())
        return body if text else ""
    if block.type == "list":
        return _render_list(text)
    if block.type == "code":
        language = str(block.attrs.get("language") or "")
        return f"```{language}\n{text}\n```" if text else ""
    if block.type == "table":
        if not text:
            return ""
        caption = str(block.attrs.get("caption") or "").strip()
        return f"{text}\n\n*{caption}*" if caption else text
    if block.type == "diagram":
        title = str(block.attrs.get("title") or "").strip()
        caption = str(block.attrs.get("caption") or "").strip()
        source = text.strip()
        rendered_path = str(block.attrs.get("rendered_path") or "").strip()
        parts: list[str] = []
        if title:
            parts.append(f"**{title}**")
        if rendered_path:
            reference = f"{asset_prefix.rstrip('/')}/{rendered_path.lstrip('/')}"
            parts.append(f"![{title or 'Diagramma'}]({reference})")
        elif source:
            parts.append(f"```mermaid\n{source}\n```")
        if caption:
            parts.append(f"*{caption}*")
        return "\n\n".join(parts)
    if block.type == "image":
        return _render_image(state, block, asset_prefix=asset_prefix)
    return text


def _render_list(text: str) -> str:
    lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            lines.append("")
        elif stripped.startswith(("- ", "* ", "+ ")) or _numbered(stripped):
            lines.append(line.rstrip())
        else:
            lines.append(f"- {stripped}")
    return "\n".join(lines).strip() if text else ""


def _numbered(line: str) -> bool:
    head, _, _ = line.partition(" ")
    return head.endswith(".") and head[:-1].isdigit()


def _render_image(
    state: EditorState, block: Block, *, asset_prefix: str
) -> str:
    attrs = block.attrs
    alt = str(attrs.get("alt") or block.text or "Figura").strip()
    caption = str(attrs.get("caption") or "").strip()
    path = _asset_path(state, attrs)
    if path:
        reference = f"{asset_prefix.rstrip('/')}/{path.lstrip('/')}"
        rendered = f"![{alt}]({reference})"
    else:
        rendered = f"> [Figura: {alt}]"
    return f"{rendered}\n\n*{caption}*" if caption else rendered


def _asset_path(state: EditorState, attrs: dict[str, Any]) -> str:
    for key in ("rel_path", "path", "asset_path"):
        value = attrs.get(key)
        if isinstance(value, str) and value:
            return value
    asset_id = attrs.get("asset_id")
    if isinstance(asset_id, str) and asset_id:
        asset = state.repos.assets.get(asset_id)
        if asset is not None:
            return asset.rel_path
    return ""


def _frontmatter(state: EditorState, day: str | None) -> list[str]:
    assert state.project is not None
    assert state.document is not None
    stamp = day or date_type.today().isoformat()
    return [
        "---",
        f"title: {_yaml(state.document.title)}",
        f"author: {_yaml(state.project.author)}",
        f"project: {_yaml(state.project.name)}",
        'generator: "Book Consultant"',
        f"date: {_yaml(stamp)}",
        "lang: it",
        "---",
    ]


def _yaml(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _toc(entries: list[OutlineEntry]) -> list[str]:
    lines = ["## Indice", ""]
    for entry in entries:
        indent = "  " * min(entry.depth, 6)
        title = entry.section.title.strip() or "Senza titolo"
        lines.append(f"{indent}- {title}")
    return lines


def render_warnings(state: EditorState) -> tuple[str, ...]:
    """Avvisi da mostrare prima e dopo l'export."""
    if state.document is None:
        return ()
    blocks = state.repos.blocks.list_for_document(state.document.id)
    warnings: list[str] = []
    if any(
        block.type == "diagram"
        and block.text.strip()
        and not str(block.attrs.get("rendered_path") or "").strip()
        for block in blocks
    ):
        warnings.append(
            "I diagrammi senza immagine restano sorgente Mermaid: saranno "
            "esportati come codice, non come figura."
        )
    if any(
        block.type == "image"
        and not _asset_path(state, block.attrs)
        for block in blocks
    ):
        warnings.append(
            "Alcune figure sono solo richieste e non hanno un file: "
            "nell'export compaiono come segnaposto."
        )
    return tuple(warnings)


__all__ = [
    "RenderOptions",
    "render_block",
    "render_document",
    "render_warnings",
]
