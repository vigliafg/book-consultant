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
