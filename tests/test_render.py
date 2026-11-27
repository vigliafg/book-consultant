from __future__ import annotations

from pathlib import Path

from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.render import RenderOptions, render_document, render_warnings

GOLDEN = Path(__file__).parent / "fixtures" / "export" / "golden.md"


def _state(tmp_path, name="render.db"):
    conn = open_database(tmp_path / name)
    state = EditorState.create(conn, "Libro di prova", author="Ada")
    document = state.document
    assert document is not None
    first = state.tree()[0].section
    state.repos.sections.update_title(first.id, "Introduzione")
    block = state.repos.blocks.list_for_section(first.id)[0]
    state.repos.blocks.update_text(block.id, "Testo introduttivo.")

    second = state.repos.sections.create(document.id, "Metodo")
    state.repos.blocks.create(document.id, second.id, "paragraph", "Primo passo.")
    state.repos.blocks.create(
        document.id,
        second.id,
        "list",
        "Raccogliere\nStrutturare\n1. Revisionare",
    )
    state.repos.blocks.create(
        document.id,
        second.id,
        "quote",
        "La struttura prima della prosa.",
    )
    state.repos.blocks.create(
        document.id,
        second.id,
        "code",
        "print('ciao')",
        attrs={"language": "python"},
    )

    third = state.repos.sections.create(
        document.id, "Dati", parent_id=second.id
    )
    state.repos.blocks.create(
        document.id,
        third.id,
        "table",
        "| Voce | Valore |\n| --- | --- |\n| Alfa | 1 |",
        attrs={"caption": "Misure"},
    )
    asset = state.repos.assets.create(
        state.project.id,
        "image",
        "abc",
        "img/figura.png",
        alt="Figura",
        caption="Didascalia",
    )
    state.repos.blocks.create(
        document.id,
        third.id,
        "image",
        "Figura",
        attrs={
            "asset_id": asset.id,
            "alt": "Figura",
            "caption": "Didascalia",
        },
    )
    state.repos.blocks.create(
        document.id,
        third.id,
        "diagram",
        "flowchart LR\nA --> B",
        attrs={"title": "Flusso", "caption": "Passaggi"},
    )
    return conn, state


def test_golden_markdown(tmp_path):
    conn, state = _state(tmp_path)
    try:
        rendered = render_document(
            state, RenderOptions(date="2026-11-27")
        )

        assert rendered == GOLDEN.read_text(encoding="utf-8")
    finally:
        conn.close()


def test_render_without_frontmatter_or_toc(tmp_path):
    conn, state = _state(tmp_path, "plain.db")
    try:
        rendered = render_document(
            state,
            RenderOptions(
                include_frontmatter=False,
                include_toc=False,
                date="2026-11-27",
            ),
        )

        assert rendered.startswith("# Introduzione")
        assert not rendered.startswith("---")
        assert "## Indice" not in rendered
        assert "*Misure*" in rendered
        assert "```mermaid" in rendered
    finally:
        conn.close()


def test_render_warnings_cover_diagrams_and_missing_images(tmp_path):
    conn, state = _state(tmp_path, "warnings.db")
    try:
        third = [
            entry.section
            for entry in state.outline()
            if entry.section.title == "Dati"
        ][0]
        state.repos.blocks.create(
            state.document.id,
            third.id,
            "image",
            "Solo richiesta",
            attrs={"alt": "Solo richiesta", "status": "requested"},
        )

        warnings = render_warnings(state)

        assert any("Mermaid" in item for item in warnings)
        assert any("figure" in item for item in warnings)
    finally:
        conn.close()


def test_render_empty_document_has_only_headings(tmp_path):
    conn = open_database(tmp_path / "empty.db")
    try:
        state = EditorState.create(conn, "Vuoto")
        block = state.repos.blocks.list_for_section(
            state.tree()[0].section.id
        )[0]
        state.repos.blocks.update_text(block.id, "")

        rendered = render_document(
            state,
            RenderOptions(
                include_frontmatter=False,
                include_toc=False,
            ),
        )

        assert rendered.strip() == "# Capitolo 1"
    finally:
        conn.close()
