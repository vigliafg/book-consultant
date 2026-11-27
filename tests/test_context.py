from __future__ import annotations

import pytest

from book_consultant.brain import block_hash
from book_consultant.context import EditorContext, TextRange
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.repo import Conflict, ValidationError

# --- TextRange --------------------------------------------------------------


def test_text_range_normalizes_and_clamps():
    assert TextRange.from_offsets(12, 4) == TextRange(4, 12)
    assert TextRange.from_offsets(-3, 5) == TextRange(0, 5)
    assert TextRange(4, 4).is_collapsed
    assert TextRange(4, 9).length == 5


def test_text_range_rejects_invalid_offsets():
    with pytest.raises(ValueError):
        TextRange(-1, 2)
    with pytest.raises(ValueError):
        TextRange(5, 2)


# --- EditorContext ----------------------------------------------------------


def test_focus_and_blur_keep_block_and_selection():
    context = EditorContext(document_id="doc_1")
    context.focus_block("blk_1", caret=7, selection=TextRange(2, 7))

    assert context.focused is True
    assert context.active_block_id == "blk_1"
    assert context.caret == 7
    assert context.text_selection == TextRange(2, 7)

    context.blur()

    assert context.focused is False
    assert context.active_block_id == "blk_1"
    assert context.text_selection == TextRange(2, 7)


def test_collapsed_selection_is_not_stored():
    context = EditorContext()
    context.focus_block("blk_1", caret=5, selection=TextRange(5, 5))
    assert context.text_selection is None


def test_block_toggle_keeps_order():
    context = EditorContext()
    assert context.toggle_block("a") is True
    assert context.toggle_block("b") is True
    assert context.blocks == ("a", "b")
    assert context.toggle_block("a") is False
    assert context.blocks == ("b",)
    context.replace_blocks(["c", "b", "c"])
    assert context.blocks == ("c", "b")


def test_sections_single_toggle_and_range():
    context = EditorContext()
    context.select_section("s1")
    assert context.sections == ("s1",)
    assert context.section_anchor == "s1"

    assert context.toggle_section("s2") is True
    assert context.sections == ("s1", "s2")

    context.select_section("s1")
    context.extend_sections(["s1", "s2", "s3", "s4"], "s3")
    assert context.sections == ("s1", "s2", "s3")
    assert context.section_anchor == "s1"

    assert context.toggle_section("s1") is False
    assert context.sections == ("s2", "s3")
    assert context.section_anchor == "s3"


def test_extend_without_anchor_selects_single():
    context = EditorContext()
    context.extend_sections(["s1", "s2"], "s2")
    assert context.sections == ("s2",)


def test_describe_priority_blocks_then_sections_then_caret():
    context = EditorContext()
    blocks = {"b1": 1, "b2": 2}
    sections = {"s1": 1, "s2": 2}
    titles = {"s1": "Introduzione", "s2": "Metodo"}

    context.focus_block("b2", caret=7, selection=TextRange(3, 9))
    assert context.describe(
        block_positions=blocks,
        section_positions=sections,
        section_titles=titles,
    ) == "blocco 2 · selezione 3–9"

    context.text_selection = None
    assert context.describe(block_positions=blocks) == "blocco 2 · cursore 7"

    context.select_section("s2")
    assert context.describe(
        block_positions=blocks,
        section_positions=sections,
        section_titles=titles,
    ) == "sezione 2 · Metodo"

    context.toggle_block("b2")
    assert context.describe(
        block_positions=blocks,
        section_positions=sections,
        section_titles=titles,
    ) == "blocco 2 · cursore 7"

    context.toggle_block("b2")
    assert context.describe(
        block_positions=blocks,
        section_positions=sections,
        section_titles=titles,
    ) == "sezione 2 · Metodo"

    context.toggle_section("s1")
    assert context.describe(section_positions=sections) == "2 sezioni selezionate"

    context.clear()
    assert context.describe() == ""


def test_clear_forgets_everything_but_keeps_document():
    context = EditorContext(document_id="doc_1")
    context.focus_block("b1", caret=3)
    context.toggle_block("b1")
    context.select_section("s1")
    context.clear()
    assert context.document_id == "doc_1"
    assert context.active_block_id is None
    assert context.blocks == ()
    assert context.sections == ()


# --- integrazione con EditorState ------------------------------------------


@pytest.fixture()
def state(tmp_path):
    conn = open_database(tmp_path / "context.db")
    editor = EditorState.create(conn, "Libro", "Ada")
    yield editor
    conn.close()


def _document_with_nested_block(state):
    root = state.tree()[0].section
    child = state.add_section("Approfondimento", root.id)
    block = state.add_block(child.id, "Testo del blocco annidato")
    return root, child, block


def test_chip_uses_reading_order_and_positions(state):
    root, child, block = _document_with_nested_block(state)

    state.toggle_block(block.id)
    assert state.context_chip() == "blocco 2"

    state.clear_selection()
    state.focus_block(block.id, caret=6)
    assert state.context_chip() == "blocco 2 · cursore 6"

    state.select_section(child.id)
    assert state.context_chip() == "sezione 2 · Approfondimento"

    state.select_section(root.id)
    state.select_section(child.id, toggle=True)
    assert state.context_chip() == "2 sezioni selezionate"


def test_context_payload_contains_target_text_and_revision(state):
    root, child, block = _document_with_nested_block(state)
    state.focus_block(block.id, caret=3, selection=TextRange(3, 9))
    state.toggle_block(block.id)
    state.select_section(child.id)

    payload = state.context_payload()

    assert payload["document_id"] == state.document.id
    assert payload["revision_id"] == state.repos.revisions.latest(
        state.document.id
    ).id
    assert payload["chip"]
    assert payload["active_block"]["id"] == block.id
    assert payload["active_block"]["index"] == 2
    assert payload["active_block"]["hash"] == block_hash(block)
    assert payload["text_selection"] == {
        "block_id": block.id,
        "start": 3,
        "end": 9,
        "text": "to del",
    }
    assert [item["id"] for item in payload["blocks"]] == [block.id]
    assert [item["id"] for item in payload["sections"]] == [child.id]
    assert payload["sections"][0]["index"] == 2
    assert payload["sections"][0]["word_count"] == 4
    assert [item["id"] for item in payload["outline"]] == [root.id, child.id]


def test_focus_block_rejects_other_document(state, tmp_path):
    other = EditorState.create(state.conn, "Altro libro")
    other_block = other.blocks(other.tree()[0].section.id)[0]

    with pytest.raises(ValidationError):
        state.focus_block(other_block.id)


def test_update_caret_is_light(state):
    block = state.blocks(state.tree()[0].section.id)[0]
    state.update_caret(block.id, caret=12)
    assert state.context.active_block_id == block.id
    assert state.context.caret == 12
    assert state.context.focused is False


def test_select_section_rejects_other_document(state):
    other = EditorState.create(state.conn, "Altro libro")
    other_section = other.tree()[0].section
    with pytest.raises(ValidationError):
        state.select_section(other_section.id)


def test_check_target_hash_and_revision(state):
    block = state.blocks(state.tree()[0].section.id)[0]
    latest = state.repos.revisions.latest(state.document.id)

    assert state.check_target(
        block.id, expected_hash=block_hash(block), base_revision_id=latest.id
    ).id == block.id

    state.set_block_text(block.id, "Testo cambiato")
    state.save_now()
    changed = state.repos.blocks.require(block.id)

    with pytest.raises(Conflict):
        state.check_target(block.id, expected_hash=block_hash(block))
    with pytest.raises(Conflict):
        state.check_target(block.id, base_revision_id=latest.id)

    assert state.check_target(block.id, expected_hash=block_hash(changed)).id == block.id


def test_open_resets_context(state):
    block = state.blocks(state.tree()[0].section.id)[0]
    state.focus_block(block.id, caret=4)
    state.toggle_block(block.id)
    state.select_section(state.tree()[0].section.id)

    state.open(state.project.id)

    assert state.context.active_block_id is None
    assert state.selection == set()
    assert state.context.sections == ()
