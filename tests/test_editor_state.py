from __future__ import annotations

from dataclasses import dataclass

import pytest

from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.repo import ValidationError


@dataclass
class Env:
    conn: object
    state: EditorState
    repos: object


@pytest.fixture()
def env(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    state = EditorState.create(conn, "Libro", "Ada")
    yield Env(conn=conn, state=state, repos=state.repos)
    conn.close()


def _blocks(state: EditorState) -> list:
    node = state.tree()[0]
    return state.blocks(node.section.id)


def test_create_seeds_project_document_section_block(env):
    state = env.state
    assert state.is_open
    assert state.project.name == "Libro"
    assert state.document.title == "Manoscritto"
    tree = state.tree()
    assert len(tree) == 1
    assert tree[0].section.title == "Capitolo 1"
    assert len(_blocks(state)) == 1
    # Il checkpoint iniziale indicizza anche il Second Brain.
    assert env.repos.revisions.count(state.document.id) == 1
    assert state.brain.index_count(state.project.id) == 1


def test_collapse_persists(env):
    node = env.state.tree()[0]
    assert env.state.toggle_section(node.section.id) is True

    reopened = EditorState(env.conn, project_id=env.state.project.id)
    assert reopened.tree()[0].section.collapsed is True

    assert reopened.toggle_section(node.section.id) is False
    assert EditorState(
        env.conn, project_id=env.state.project.id
    ).tree()[0].section.collapsed is False


def test_add_nested_section(env):
    parent = env.state.tree()[0].section
    child = env.state.add_section("Sezione figlia", parent.id)

    tree = env.state.tree()
    assert [node.section.id for node in tree] == [parent.id]
    assert [node.section.id for node in tree[0].children] == [child.id]
    assert tree[0].children[0].block_count == 0


def test_add_block_appends_and_updates_count(env):
    section = env.state.tree()[0].section
    block = env.state.add_block(section.id, "nuovo blocco")

    reopened = EditorState(env.conn, project_id=env.state.project.id)
    assert reopened.tree()[0].block_count == 2
    assert [item.id for item in _blocks(reopened)] == [
        _blocks(env.state)[0].id,
        block.id,
    ]


def test_text_is_staged_then_flushed_and_persisted(env):
    block = _blocks(env.state)[0]
    env.state.set_block_text(block.id, "Testo scritto")
    assert env.state.has_pending()

    env.state.flush()

    reopened = EditorState(env.conn, project_id=env.state.project.id)
    assert _blocks(reopened)[0].text == "Testo scritto"
    assert not env.state.has_pending()


def test_rename_section_persists(env):
    section = env.state.tree()[0].section
    env.state.rename_section(section.id, "Introduzione")
    reopened = EditorState(env.conn, project_id=env.state.project.id)
    assert reopened.tree()[0].section.title == "Introduzione"


def test_selection_toggle_and_order(env):
    section = env.state.tree()[0].section
    first = _blocks(env.state)[0]
    second = env.state.add_block(section.id, "secondo")

    assert env.state.toggle_block(first.id) is True
    assert env.state.toggle_block(second.id) is True
    assert [block.id for block in env.state.selected_blocks()] == [
        first.id,
        second.id,
    ]

    assert env.state.toggle_block(first.id) is False
    assert [block.id for block in env.state.selected_blocks()] == [second.id]
    assert env.state.toggle_block("blk_missing") is False

    env.state.select_only(first.id)
    assert [block.id for block in env.state.selected_blocks()] == [first.id]
    env.state.clear_selection()
    assert env.state.selected_blocks() == []


def test_set_block_text_rejects_other_document(env, tmp_path):
    other = EditorState.create(env.conn, "Altro libro")
    other_block = _blocks(other)[0]
    with pytest.raises(ValidationError):
        env.state.set_block_text(other_block.id, "testo")


def test_checkpoint_reindexes_brain(env):
    block = _blocks(env.state)[0]
    env.state.set_block_text(block.id, "Un argomento molto raro")
    env.state.checkpoint("prova")

    hits = env.state.brain.search(env.state.project.id, "argomento raro")
    assert hits
    assert env.repos.revisions.count(env.state.document.id) >= 2


def test_outline_is_flat_in_reading_order(env):
    state = env.state
    root = state.tree()[0].section
    state.rename_section(root.id, "Parte prima")
    child = state.add_section("Capitolo annidato", root.id)
    sibling = state.add_section("Parte seconda")

    outline = state.outline()
    assert [entry.section.id for entry in outline] == [
        root.id,
        child.id,
        sibling.id,
    ]
    assert [entry.depth for entry in outline] == [0, 1, 0]
    assert outline[1].block_count == 0


def test_collapse_all_and_expand_all(env):
    state = env.state
    root = state.tree()[0].section
    child = state.add_section("Figlia", root.id)
    state.add_section("Altra")

    assert state.collapse_all() >= 1
    assert all(node.section.collapsed for node in state.outline())
    # Una seconda chiamata non cambia nulla: nessuna riga aggiornata.
    assert state.collapse_all() == 0

    assert state.expand_all() >= 1
    assert not any(node.section.collapsed for node in state.outline())
    assert state.toggle_section(child.id) is True


def test_bookmarks_toggle_and_keep_outline_order(env):
    state = env.state
    root = state.tree()[0].section
    second = state.add_section("Seconda")

    assert state.bookmarks() == []
    assert state.toggle_bookmark(second.id) is True
    assert state.toggle_bookmark(root.id) is True
    assert [entry.section.id for entry in state.bookmarks()] == [
        root.id,
        second.id,
    ]
    assert state.toggle_bookmark(second.id) is False
    assert [entry.section.id for entry in state.bookmarks()] == [root.id]

    reopened = EditorState(env.conn, project_id=state.project.id)
    assert [entry.section.id for entry in reopened.bookmarks()] == [root.id]


def test_focus_section_expands_ancestors_and_collapses_rest(env):
    state = env.state
    root = state.tree()[0].section
    child = state.add_section("Figlia", root.id)
    grandchild = state.add_section("Nipote", child.id)
    other = state.add_section("Altra parte")
    state.collapse_all()

    assert state.focus_section(grandchild.id) is True

    by_id = {entry.section.id: entry.section for entry in state.outline()}
    assert by_id[grandchild.id].collapsed is False
    assert by_id[child.id].collapsed is False
    assert by_id[root.id].collapsed is False
    assert by_id[other.id].collapsed is True


def test_save_now_flushes_and_creates_checkpoint(env):
    state = env.state
    block = _blocks(state)[0]
    state.set_block_text(block.id, "Testo da salvare a mano")
    before = env.repos.revisions.count(state.document.id)

    revision = state.save_now()

    assert revision is not None
    assert revision.kind == "checkpoint"
    assert revision.summary == "Salvataggio manuale"
    assert env.repos.revisions.count(state.document.id) == before + 1
    assert not state.has_pending()
    assert _blocks(state)[0].text == "Testo da salvare a mano"


def test_save_now_without_project_returns_none(env, tmp_path):
    empty_conn = open_database(tmp_path / "vuoto.db")
    try:
        assert EditorState(empty_conn).save_now() is None
    finally:
        empty_conn.close()


def test_export_brain_writes_json(env, tmp_path):
    target = tmp_path / "brain.json"
    env.state.export_brain(target)
    assert '"schema": "book-consultant/brain"' in target.read_text(
        encoding="utf-8"
    )


def test_open_latest_without_projects(tmp_path):
    conn = open_database(tmp_path / "empty.db")
    try:
        state = EditorState(conn)
        assert state.is_open is False
        assert state.tree() == []
    finally:
        conn.close()
