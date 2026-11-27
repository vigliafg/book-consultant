from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from book_consultant.config import app_paths
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.exporters import (
    ExportError,
    ExportOptions,
    Preflight,
    check_export_environment,
    default_export_path,
    export_document,
    normalize_figures,
)


class FakeRunner:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        if self.fail:
            return SimpleNamespace(returncode=1, stderr="  pandoc errore  ")
        target = Path(args[args.index("-o") + 1])
        target.write_bytes(b"contenuto esportato")
        return SimpleNamespace(returncode=0, stderr="")


def _state(tmp_path, name="export.db"):
    paths = app_paths(tmp_path / "home")
    paths.ensure()
    conn = open_database(tmp_path / name)
    state = EditorState.create(conn, "Il metodo!", author="Ada")
    block = state.repos.blocks.list_for_section(
        state.tree()[0].section.id
    )[0]
    state.repos.blocks.update_text(block.id, "Testo da esportare.")
    state.checkpoint("Prima dell'export")
    return conn, state, paths


def _preflight_all() -> Preflight:
    return Preflight(
        pandoc="/usr/bin/pandoc", pdf_engine="/usr/bin/lualatex"
    )


def test_preflight_reports_missing_tools():
    preflight = check_export_environment(which=lambda _name: None)

    assert preflight.available("md") is True
    assert preflight.available("docx") is False
    assert preflight.available("pdf") is False
    assert any("Pandoc" in item for item in preflight.messages)
    assert any("LaTeX" in item for item in preflight.messages)
    assert "Pandoc" in preflight.unavailable_message("docx")


def test_preflight_pdf_needs_latex_engine():
    preflight = check_export_environment(
        which=lambda name: "/usr/bin/pandoc" if name == "pandoc" else None
    )

    assert preflight.available("docx") is True
    assert preflight.available("pdf") is False
    assert "LaTeX" in preflight.unavailable_message("pdf")


def test_export_markdown_writes_file_and_checkpoint(tmp_path):
    conn, state, paths = _state(tmp_path)
    try:
        before = state.repos.revisions.count(state.document.id)
        destination = paths.exports / "libro"

        result = export_document(
            state,
            paths,
            destination,
            ExportOptions(format="md"),
            preflight=_preflight_all(),
        )

        assert result.path.suffix == ".md"
        assert result.path.read_text(encoding="utf-8").startswith("---")
        assert "Testo da esportare." in result.markdown
        assert result.bytes_written > 0
        assert result.revision is not None
        assert result.revision.kind == "checkpoint"
        assert state.repos.revisions.count(state.document.id) == before + 1
    finally:
        conn.close()


def test_markdown_export_copies_assets(tmp_path):
    conn, state, paths = _state(tmp_path, "assets.db")
    try:
        asset_file = paths.assets / "img" / "figura.png"
        asset_file.parent.mkdir(parents=True)
        asset_file.write_bytes(b"png")
        asset = state.repos.assets.create(
            state.project.id,
            "image",
            "abc",
            "img/figura.png",
            alt="Figura",
        )
        section = state.tree()[0].section
        state.repos.blocks.create(
            state.document.id,
            section.id,
            "image",
            "Figura",
            attrs={"asset_id": asset.id, "alt": "Figura"},
        )
        destination = paths.exports / "con-figure.md"

        result = export_document(
            state,
            paths,
            destination,
            ExportOptions(format="md"),
            preflight=_preflight_all(),
        )

        assert "![Figura](assets/img/figura.png)" in result.markdown
        assert (paths.exports / "assets" / "img" / "figura.png").exists()
    finally:
        conn.close()


def test_docx_export_invokes_pandoc_with_toc_and_assets(tmp_path):
    conn, state, paths = _state(tmp_path, "docx.db")
    try:
        runner = FakeRunner()
        destination = paths.exports / "libro.docx"

        result = export_document(
            state,
            paths,
            destination,
            ExportOptions(format="docx", include_toc=True),
            preflight=_preflight_all(),
            runner=runner,
        )

        args, kwargs = runner.calls[0]
        assert args[0] == "/usr/bin/pandoc"
        assert "--toc" in args
        assert "--resource-path" in args
        assert str(destination.resolve()) in args
        assert kwargs["check"] is False
        assert result.bytes_written == len(b"contenuto esportato")
        assert result.path == destination
    finally:
        conn.close()


def test_html_export_embeds_resources(tmp_path):
    conn, state, paths = _state(tmp_path, "html.db")
    try:
        runner = FakeRunner()

        export_document(
            state,
            paths,
            paths.exports / "libro.html",
            ExportOptions(format="html"),
            preflight=_preflight_all(),
            runner=runner,
        )

        assert "--embed-resources" in runner.calls[0][0]
    finally:
        conn.close()


def test_pdf_export_uses_the_detected_engine(tmp_path):
    conn, state, paths = _state(tmp_path, "pdf.db")
    try:
        runner = FakeRunner()

        export_document(
            state,
            paths,
            paths.exports / "libro.pdf",
            ExportOptions(format="pdf"),
            preflight=_preflight_all(),
            runner=runner,
        )

        args = runner.calls[0][0]
        assert "--pdf-engine" in args
        assert "/usr/bin/lualatex" in args
    finally:
        conn.close()


def test_docx_reference_document_is_passed(tmp_path):
    conn, state, paths = _state(tmp_path, "reference.db")
    try:
        runner = FakeRunner()
        reference = tmp_path / "reference.docx"
        reference.write_bytes(b"ref")

        export_document(
            state,
            paths,
            paths.exports / "libro.docx",
            ExportOptions(format="docx", reference_doc=reference),
            preflight=_preflight_all(),
            runner=runner,
        )

        args = runner.calls[0][0]
        assert "--reference-doc" in args
        assert str(reference) in args
    finally:
        conn.close()


def test_pandoc_failure_raises_clean_error(tmp_path):
    conn, state, paths = _state(tmp_path, "failure.db")
    try:
        with pytest.raises(ExportError, match="Dettaglio: pandoc errore"):
            export_document(
                state,
                paths,
                paths.exports / "libro.docx",
                ExportOptions(format="docx"),
                preflight=_preflight_all(),
                runner=FakeRunner(fail=True),
            )
        assert not (paths.exports / "libro.docx").exists()
    finally:
        conn.close()


def test_missing_pandoc_blocks_pandoc_formats_but_not_markdown(tmp_path):
    conn, state, paths = _state(tmp_path, "missing.db")
    try:
        preflight = check_export_environment(which=lambda _name: None)
        with pytest.raises(ExportError, match="Pandoc"):
            export_document(
                state,
                paths,
                paths.exports / "libro.docx",
                ExportOptions(format="docx"),
                preflight=preflight,
            )

        result = export_document(
            state,
            paths,
            paths.exports / "libro.md",
            ExportOptions(format="md"),
            preflight=preflight,
        )
        assert result.path.exists()
    finally:
        conn.close()


def test_default_export_path_slug(tmp_path):
    paths = app_paths(tmp_path / "home")
    paths.ensure()

    assert default_export_path(paths, "Il metodo!", "md").name == "il-metodo.md"
    assert default_export_path(paths, "", "docx").name == "documento.docx"


def test_export_inside_the_data_dir_does_not_copy_assets_into_itself(tmp_path):
    conn, state, paths = _state(tmp_path, "inside.db")
    try:
        (paths.assets / "figura.png").write_bytes(b"png")
        destination = paths.root / "dentro.md"

        result = export_document(
            state,
            paths,
            destination,
            ExportOptions(format="md"),
            preflight=_preflight_all(),
        )

        assert result.path == destination
        assert destination.exists()
    finally:
        conn.close()


def test_normalize_figures_moves_the_caption_into_the_alt_text():
    markdown = (
        "# Sezione\n\n"
        "![Ritratto](assets/figures/a.jpg)\n\n"
        "*Agostino nella biblioteca.*\n\n"
        "Testo dopo la figura."
    )

    normalized = normalize_figures(markdown)

    assert (
        "![Agostino nella biblioteca.](assets/figures/a.jpg)" in normalized
    )
    assert normalized.count("Agostino nella biblioteca") == 1
    assert "Testo dopo la figura." in normalized
    assert normalize_figures("nessuna figura") == "nessuna figura"
    assert normalize_figures("![t](a.png)") == "![t](a.png)"
