from __future__ import annotations

import pytest

from book_consultant.analysis import render_report, run_checks
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.llm.tools import (
    ToolError,
    can_use,
    validate_action,
)
from book_consultant.research.runtime import ResearchRuntime


def _fixture(tmp_path):
    conn = open_database(tmp_path / "checks.db")
    state = EditorState.create(conn, "Libro")
    document = state.document
    assert document is not None
    first = state.tree()[0].section
    state.repos.blocks.create(
        document.id,
        first.id,
        "paragraph",
        "TODO: questo questo testo da finire (senza chiusura",
    )
    empty = state.repos.sections.create(document.id, "Sezione vuota")
    state.repos.sections.create(document.id, first.title)
    figure = state.repos.blocks.create(
        document.id,
        first.id,
        "image",
        "",
        {"prompt": "una figura", "alt": "", "status": "requested"},
    )
    diagram = state.repos.blocks.create(
        document.id,
        empty.id,
        "diagram",
        "flowchart TD\n A --> B",
        {"caption": ""},
    )
    return conn, state, first, empty, figure, diagram


def test_run_checks_finds_structure_and_text_issues(tmp_path):
    conn, state, first, empty, figure, diagram = _fixture(tmp_path)
    try:
        issues = run_checks(state)
        codes = {issue.code for issue in issues}

        assert "duplicate_section_title" in codes
        assert "empty_section" in codes
        assert any(
            issue.code == "empty_section" and issue.section_id != empty.id
            for issue in issues
        )
        assert "todo_marker" in codes
        assert "repeated_word" in codes
        assert "unbalanced_parentheses" in codes
        assert "image_requested" in codes
        assert "image_without_alt" in codes
        assert "image_without_caption" in codes
        assert "diagram_without_title" in codes

        todo = next(issue for issue in issues if issue.code == "todo_marker")
        assert todo.section_id == first.id
        assert todo.block_id  # riferimento al blocco
        assert all(issue.severity in {"error", "warning", "info"} for issue in issues)
        assert any(issue.block_id == figure.id for issue in issues)
        assert any(issue.block_id == diagram.id for issue in issues)
    finally:
        conn.close()


def test_run_checks_filters_one_section_and_handles_missing(tmp_path):
    conn, state, first, empty, _figure, _diagram = _fixture(tmp_path)
    try:
        issues = run_checks(state, section_id=empty.id)
        assert issues
        assert {issue.section_id for issue in issues} == {empty.id}

        missing = run_checks(state, section_id="section_sconosciuta")
        assert missing[0].code == "unknown_section"
        assert missing[0].severity == "error"
    finally:
        conn.close()


def test_report_has_the_editor_shape(tmp_path):
    conn, state, *_rest = _fixture(tmp_path)
    try:
        report = render_report(run_checks(state))

        assert report.startswith("# Controlli editoriali")
        assert "## Sintesi" in report
        assert "## Problemi per sezione" in report
        assert "## Azioni proposte" in report
        assert "TODO" in report

        clean = render_report(())
        assert "Nessun problema rilevato" in clean
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_doc_analyze_runs_in_the_read_tool_runtime(tmp_path):
    conn, state, first, empty, _figure, _diagram = _fixture(tmp_path)
    try:
        runtime = ResearchRuntime(state.brain, state.project.id, enabled=False)

        result = await runtime.execute("doc.analyze", {})
        assert result.tool == "doc.analyze"
        assert "# Controlli editoriali" in result.text
        assert result.meta["count"] == result.meta["errors"] + result.meta[
            "warnings"
        ] + result.meta["info"]

        only = await runtime.execute(
            "doc.analyze", {"scope": "section", "section_id": first.id}
        )
        assert "Sezione vuota" not in only.text

        missing = await runtime.execute("doc.analyze", {"scope": "section"})
        assert "section_id" in missing.text

        unknown = await runtime.execute(
            "doc.analyze", {"scope": "section", "section_id": empty.id}
        )
        assert "Controlli editoriali" in unknown.text
    finally:
        conn.close()


def test_doc_analyze_permissions_and_validation():
    assert can_use("editore", "doc.analyze")
    assert can_use("assistente", "doc.analyze")
    assert not can_use("ricercatore", "doc.analyze")
    validate_action("doc.analyze", {})
    validate_action("doc.analyze", {"scope": "all"})
    with pytest.raises(ToolError):
        validate_action("doc.analyze", {"scope": "section"})
