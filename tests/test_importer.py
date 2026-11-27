from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from book_consultant.config import app_paths
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.importer import (
    ImportFailure,
    apply_import,
    kind_for,
    read_document,
)

FIXTURES = Path(__file__).parent / "fixtures" / "import"
PANDOC = shutil.which("pandoc")


def _sample(name: str) -> Path:
    return FIXTURES / name


def _section_titles(result) -> list[str]:
    titles: list[str] = []

    def walk(sections) -> None:
        for section in sections:
            titles.append(section.title)
            walk(section.children)

    walk(result.sections)
    return titles


def test_kind_by_extension():
    assert kind_for(Path("a.PDF")) == "pdf"
    assert kind_for(Path("b.docx")) == "docx"
    assert kind_for(Path("c.htm")) == "html"
    assert kind_for(Path("d.markdown")) == "markdown"
    with pytest.raises(ImportFailure):
        kind_for(Path("e.rtf"))


def test_read_markdown_builds_nested_sections():
    result = read_document(_sample("sample.md"))

    assert result.kind == "markdown"
    assert result.title == "Il mestiere di scrivere"
    assert result.needs_ocr is False
    assert len(result.sha256) == 64
    assert [section.title for section in result.sections] == [
        "Introduzione",
        "Struttura",
        "Metodo",
    ]
    structure = result.sections[1]
    assert [block.type for block in structure.blocks] == ["paragraph", "list"]
    assert structure.children[0].title == "Approfondimento"
    assert structure.children[0].blocks[0].type == "quote"
    assert result.sections[2].blocks[0].type == "code"
    assert 'print("una sezione alla volta")' in result.sections[2].blocks[0].text
    assert result.section_count == 4
    assert result.block_count == 5


def test_read_markdown_without_headings_has_one_section(tmp_path):
    path = tmp_path / "piano.md"
    path.write_text(
        "Solo un paragrafo.\n\nE un secondo paragrafo.\n", encoding="utf-8"
    )
    result = read_document(path)
    assert result.title == "piano"
    assert len(result.sections) == 1
    assert len(result.sections[0].blocks) == 2


def test_read_plain_text_splits_paragraphs():
    result = read_document(_sample("sample.txt"))
    assert result.kind == "text"
    assert len(result.sections) == 1
    assert len(result.sections[0].blocks) == 3


def test_read_html_uses_markitdown():
    result = read_document(_sample("sample.html"))
    assert result.kind == "html"
    assert result.title == "Guida rapida"
    titles = [section.title for section in result.sections]
    assert "Primi passi" in titles
    assert "Conclusioni" in titles


def test_read_rejects_missing_and_empty_files(tmp_path):
    with pytest.raises(ImportFailure):
        read_document(tmp_path / "assente.md")
    empty = tmp_path / "vuoto.md"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(ImportFailure):
        read_document(empty)


def test_read_rejects_unsupported_extension(tmp_path):
    path = tmp_path / "documento.rtf"
    path.write_text("testo", encoding="utf-8")
    with pytest.raises(ImportFailure):
        read_document(path)


def test_scanned_pdf_needs_ocr(tmp_path):
    from pypdf import PdfWriter

    path = tmp_path / "scansione.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.write(str(path))

    result = read_document(path)

    assert result.needs_ocr is True
    assert result.page_count == 1
    assert result.warnings


@pytest.mark.skipif(PANDOC is None, reason="pandoc non installato")
def test_read_pdf_with_headings(tmp_path):
    target = tmp_path / "libro.pdf"
    completed = subprocess.run(
        [
            PANDOC,
            str(_sample("sample.md")),
            "-o",
            str(target),
            "--pdf-engine=lualatex",
        ],
        capture_output=True,
        text=True,
        timeout=240,
    )
    if completed.returncode != 0:
        pytest.skip("lualatex non disponibile per generare il PDF")

    result = read_document(target)

    assert result.kind == "pdf"
    assert result.page_count >= 1
    assert result.needs_ocr is False
    assert result.section_count >= 2
    assert "struttura" in result.text.lower()
    titles = _section_titles(result)

    assert any("struttura" in title.lower() for title in titles)
    assert any("metodo" in title.lower() for title in titles)


@pytest.mark.skipif(PANDOC is None, reason="pandoc non installato")
def test_read_docx_preserves_headings(tmp_path):
    target = tmp_path / "libro.docx"
    completed = subprocess.run(
        [PANDOC, str(_sample("sample.md")), "-o", str(target)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr

    result = read_document(target)

    assert result.kind == "docx"
    titles = [section.title for section in result.sections]
    assert result.title == "Il mestiere di scrivere"
    assert "Struttura" in titles
    assert result.section_count >= 3


def test_apply_import_creates_project_source_and_checkpoint(tmp_path):
    paths = app_paths(tmp_path)
    conn = open_database(paths.database)
    try:
        state = EditorState.create(conn, "Progetto esistente")
        result = read_document(_sample("sample.md"))
        before = state.repos.revisions.count()

        applied = apply_import(state, result, paths, mode="new")

        assert applied.mode == "new"
        assert applied.section_count == result.section_count
        assert applied.block_count == result.block_count
        assert applied.revision_id is not None
        assert state.project.name == result.title
        assert state.document.id == applied.document_id
        assert state.repos.sections.count_for_document(applied.document_id) == 4
        assert state.repos.revisions.count() == before + 1

        source = state.repos.sources.require(applied.source_id)
        assert source.kind == "markdown"
        assert source.sha256 == result.sha256
        assert source.stored_path is not None
        stored = Path(source.stored_path)
        assert stored.is_file()
        assert stored.parent == paths.sources
        assert "struttura" in (source.extracted_text or "").lower()

        hits = state.brain.search(state.project.id, "struttura")
        assert hits
    finally:
        conn.close()


def test_apply_import_appends_to_open_project(tmp_path):
    paths = app_paths(tmp_path)
    conn = open_database(paths.database)
    try:
        state = EditorState.create(conn, "Libro")
        document_id = state.document.id
        before = state.repos.sections.count_for_document(document_id)
        result = read_document(_sample("sample.md"))

        applied = apply_import(state, result, paths, mode="append")

        assert applied.mode == "append"
        assert applied.document_id == document_id
        assert state.repos.sections.count_for_document(document_id) == (
            before + result.section_count
        )
        assert state.repos.sources.list_for_project(state.project.id)
        assert "Import: sample.md" in (
            state.repos.revisions.latest(document_id).summary
        )
    finally:
        conn.close()


def test_apply_import_requires_open_project_for_append(tmp_path):
    from book_consultant.repo import ValidationError

    paths = app_paths(tmp_path)
    conn = open_database(tmp_path / "vuoto.db")
    try:
        state = EditorState(conn)
        with pytest.raises(ValidationError):
            apply_import(
                state, read_document(_sample("sample.md")), paths, mode="append"
            )
    finally:
        conn.close()
