from __future__ import annotations

import json

import pytest

from book_consultant.llm import (
    AGENTS,
    PERMISSIONS,
    TOOLS,
    ToolError,
    allowed_tools,
    can_use,
    check_permissions,
    tool_hints,
    validate_action,
    validate_agent,
)
from book_consultant.repo import ValidationError


def test_registry_contains_tools_with_strict_args():
    assert set(TOOLS) == {
        "editor.context",
        "proposal.rewrite",
        "proposal.insert",
        "proposal.delete",
        "proposal.section",
        "proposal.table",
        "proposal.diagram",
        "proposal.image",
        "proposal.outline",
        "web.search",
        "web.fetch",
        "sources.search",
        "sources.read",
        "research.note",
        "doc.analyze",
    }
    for spec in TOOLS.values():
        assert spec.args_schema["type"] == "object"
        assert spec.args_schema["additionalProperties"] is False
        assert spec.name in TOOLS


def test_permission_matrix_is_explicit():
    assert set(PERMISSIONS) == set(AGENTS)
    assert set(TOOLS) - set(allowed_tools("assistente")) == {
        "web.search",
        "web.fetch",
        "research.note",
    }
    assert allowed_tools("ricercatore") == (
        "editor.context",
        "web.search",
        "web.fetch",
        "sources.search",
        "sources.read",
        "research.note",
    )
    assert can_use("ricercatore", "web.search")
    assert can_use("ricercatore", "sources.read")
    assert not can_use("assistente", "web.search")
    assert not can_use("editore", "web.fetch")
    assert can_use("rifinitore", "proposal.rewrite")
    assert not can_use("rifinitore", "proposal.insert")
    assert can_use("integratore", "proposal.insert")
    assert can_use("integratore", "proposal.outline")
    assert not can_use("integratore", "proposal.rewrite")
    assert can_use("editore", "proposal.section")
    assert not can_use("editore", "proposal.delete")
    assert can_use("illustratore", "proposal.rewrite")
    assert can_use("illustratore", "proposal.table")
    assert can_use("illustratore", "proposal.diagram")
    assert can_use("illustratore", "proposal.image")
    assert not can_use("illustratore", "proposal.insert")
    assert not can_use("ricercatore", "proposal.table")


def test_unknown_agent_has_no_tools_and_is_rejected():
    assert allowed_tools("sconosciuto") == ()
    assert not can_use("sconosciuto", "editor.context")
    with pytest.raises(ValidationError, match="Agente sconosciuto"):
        validate_agent("sconosciuto")


def test_check_permissions_reports_unknown_and_denied():
    errors = check_permissions(
        "ricercatore", ["proposal.rewrite", "shell.run"]
    )

    assert len(errors) == 2
    assert "non può usare proposal.rewrite" in errors[0]
    assert "Tool sconosciuto: shell.run" in errors[1]


def test_validate_rewrite_args():
    validate_action(
        "proposal.rewrite",
        {"block_id": "blk_1", "text": "nuovo", "start": 0, "end": 2},
    )

    with pytest.raises(ToolError, match="block_id è obbligatorio"):
        validate_action("proposal.rewrite", {"text": "nuovo"})
    with pytest.raises(ToolError, match="campi non ammessi"):
        validate_action(
            "proposal.rewrite",
            {"block_id": "blk_1", "text": "x", "shell": "rm"},
        )
    with pytest.raises(ToolError, match="start deve essere un intero"):
        validate_action(
            "proposal.rewrite",
            {"block_id": "blk_1", "text": "x", "start": "0"},
        )


def test_validate_insert_and_section_args():
    validate_action(
        "proposal.insert",
        {"section_id": "sec_1", "text": "x", "type": "table"},
    )
    validate_action("proposal.section", {"title": "Nuova"})

    with pytest.raises(ToolError, match="non è tra i valori ammessi"):
        validate_action(
            "proposal.insert",
            {"section_id": "sec_1", "text": "x", "type": "video"},
        )
    with pytest.raises(ToolError, match="title è obbligatorio"):
        validate_action("proposal.section", {})


def test_validate_delete_and_context_args():
    validate_action("proposal.delete", {"block_id": "blk_1"})
    validate_action("editor.context", {"include": ["outline", "sources"]})

    with pytest.raises(ToolError, match="non è tra i valori ammessi"):
        validate_action("editor.context", {"include": ["segreto"]})


def test_unknown_tool_is_rejected():
    with pytest.raises(ToolError, match="Tool sconosciuto"):
        validate_action("shell.run", {})


def test_tool_hints_only_include_allowed_tools():
    hints = tool_hints("rifinitore")

    assert "proposal.rewrite" in hints
    assert "proposal.insert" not in hints
    assert "Non usare altri tool" in hints
    assert "proposal.rewrite" in tool_hints("assistente")


def test_example_action_serializes_args_as_string():
    from book_consultant.llm.tools import example_action

    action = example_action("proposal.rewrite", {"block_id": "blk_1"})
    assert isinstance(action["args_json"], str)
    assert json.loads(action["args_json"]) == {"block_id": "blk_1"}


def test_validate_table_args_and_row_width():
    validate_action(
        "proposal.table",
        {
            "section_id": "sec_1",
            "columns": ["Voce", "Valore"],
            "rows": [["A", "1"], ["B", "2"]],
            "caption": "Dati",
        },
    )

    with pytest.raises(ToolError, match="almeno 1 elementi"):
        validate_action(
            "proposal.table",
            {"section_id": "sec_1", "columns": [], "rows": [["A"]]},
        )
    with pytest.raises(ToolError, match="deve avere 2 celle"):
        validate_action(
            "proposal.table",
            {
                "section_id": "sec_1",
                "columns": ["A", "B"],
                "rows": [["solo una"]],
            },
        )
    with pytest.raises(ToolError, match="non possono convivere"):
        validate_action(
            "proposal.table",
            {
                "section_id": "sec_1",
                "after_block_id": "blk_1",
                "replace_block_id": "blk_2",
                "columns": ["A"],
                "rows": [["1"]],
            },
        )


def test_validate_diagram_and_image_args():
    validate_action(
        "proposal.diagram",
        {
            "section_id": "sec_1",
            "title": "Flusso",
            "source": "flowchart LR\nA --> B",
        },
    )
    validate_action(
        "proposal.image",
        {
            "section_id": "sec_1",
            "prompt": "Acquerello di una biblioteca",
            "alt": "Biblioteca",
            "aspect_ratio": "16:9",
        },
    )

    with pytest.raises(ToolError, match="source è obbligatorio"):
        validate_action(
            "proposal.diagram", {"section_id": "sec_1", "title": "X"}
        )
    with pytest.raises(ToolError, match="non è tra i valori ammessi"):
        validate_action(
            "proposal.image",
            {
                "section_id": "sec_1",
                "prompt": "X",
                "alt": "Y",
                "aspect_ratio": "2:1",
            },
        )


def test_validate_outline_args_rejects_duplicates_and_cycles():
    validate_action(
        "proposal.outline",
        {
            "sections": [
                {"title": "Parte I"},
                {"title": "Capitolo 1", "parent_id": "sec_1"},
                {
                    "title": "Capitolo 2",
                    "section_id": "sec_2",
                    "after_section_id": "sec_1",
                },
            ]
        },
    )

    with pytest.raises(ToolError, match="compare più volte"):
        validate_action(
            "proposal.outline",
            {
                "sections": [
                    {"title": "A", "section_id": "sec_1"},
                    {"title": "B", "section_id": "sec_1"},
                ]
            },
        )
    with pytest.raises(ToolError, match="dopo se stessa"):
        validate_action(
            "proposal.outline",
            {
                "sections": [
                    {
                        "title": "A",
                        "section_id": "sec_1",
                        "after_section_id": "sec_1",
                    }
                ]
            },
        )
    with pytest.raises(ToolError, match="figlia di se stessa"):
        validate_action(
            "proposal.outline",
            {
                "sections": [
                    {"title": "A", "section_id": "sec_1", "parent_id": "sec_1"}
                ]
            },
        )


def test_tool_hints_follow_the_agent_profile():
    illustratore = tool_hints("illustratore")
    assert "proposal.table" in illustratore
    assert "proposal.diagram" in illustratore
    assert "proposal.image" in illustratore
    assert "proposal.insert" not in illustratore

    ricercatore = tool_hints("ricercatore")
    assert "editor.context" in ricercatore
    assert "proposal.rewrite" not in ricercatore
