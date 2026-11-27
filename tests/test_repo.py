from __future__ import annotations

import sqlite3

import pytest

from book_consultant.db import open_database
from book_consultant.repo import (
    NotFound,
    Repositories,
    ValidationError,
)


@pytest.fixture()
def repos(tmp_path):
    conn = open_database(tmp_path / "test.db")
    bundle = Repositories.from_connection(conn)
    yield bundle
    conn.close()


def _project_document(repos):
    project = repos.projects.create("Il mio libro", author="Autore")
    document = repos.documents.create(project.id, "Bozza")
    return project, document


# --- progetti ---------------------------------------------------------------


def test_create_and_get_project(repos):
    project = repos.projects.create("Saggio", author="Ada")
    assert project.name == "Saggio"
    assert project.author == "Ada"
    assert repos.projects.get(project.id) == project


def test_project_name_is_required(repos):
    with pytest.raises(ValidationError):
        repos.projects.create("   ")


def test_list_projects(repos):
    repos.projects.create("Primo")
    repos.projects.create("Secondo")
    assert {p.name for p in repos.projects.list()} == {"Primo", "Secondo"}


def test_update_project(repos):
    project = repos.projects.create("Vecchio", author="A")
    updated = repos.projects.update(
        project.id, name="Nuovo", settings={"language": "it"}
    )
    assert updated.name == "Nuovo"
    assert updated.settings == {"language": "it"}
    assert updated.author == "A"


def test_update_project_rejects_empty_name(repos):
    project = repos.projects.create("Valido")
    with pytest.raises(ValidationError):
        repos.projects.update(project.id, name=" ")


def test_delete_project(repos):
    project = repos.projects.create("Da eliminare")
    assert repos.projects.delete(project.id)
    assert repos.projects.get(project.id) is None
    assert not repos.projects.delete(project.id)


def test_require_missing_project(repos):
    with pytest.raises(NotFound):
        repos.projects.require("prj_missing")


# --- documenti --------------------------------------------------------------


def test_create_document(repos):
    project = repos.projects.create("Libro")
    document = repos.documents.create(project.id, "Bozza", {"lang": "it"})
    assert document.project_id == project.id
    assert document.rev_counter == 0
    assert document.metadata == {"lang": "it"}
    assert repos.documents.primary_for_project(project.id) == document


def test_document_title_required(repos):
    project = repos.projects.create("Libro")
    with pytest.raises(ValidationError):
        repos.documents.create(project.id, "  ")


def test_document_requires_existing_project(repos):
    with pytest.raises(sqlite3.IntegrityError):
        repos.documents.create("prj_missing", "Bozza")


def test_bump_revision(repos):
    _, document = _project_document(repos)
    assert repos.documents.bump_revision(document.id) == 1
    assert repos.documents.bump_revision(document.id) == 2


def test_update_document_title(repos):
    _, document = _project_document(repos)
    assert repos.documents.update_title(document.id, "Titolo").title == "Titolo"


def test_delete_document_cascades(repos):
    _, document = _project_document(repos)
    section = repos.sections.create(document.id, "Capitolo")
    repos.blocks.create(document.id, section.id, "paragraph", "testo")
    assert repos.documents.delete(document.id)
    assert repos.sections.get(section.id) is None
    assert repos.blocks.list_for_section(section.id) == []


# --- sezioni ----------------------------------------------------------------


def test_section_auto_order(repos):
    _, document = _project_document(repos)
    first = repos.sections.create(document.id, "Prima")
    second = repos.sections.create(document.id, "Seconda")
    assert (first.order_index, second.order_index) == (0, 1)


def test_section_children_are_ordered(repos):
    _, document = _project_document(repos)
    parent = repos.sections.create(document.id, "Parte")
    child_b = repos.sections.create(document.id, "B", parent_id=parent.id)
    child_a = repos.sections.create(document.id, "A", parent_id=parent.id)
    children = repos.sections.children(document.id, parent.id)
    assert [c.id for c in children] == [child_b.id, child_a.id]


def test_section_collapse_and_bookmark(repos):
    _, document = _project_document(repos)
    section = repos.sections.create(document.id, "Capitolo")
    assert repos.sections.set_collapsed(section.id, True).collapsed is True
    assert repos.sections.set_bookmarked(section.id, True).bookmarked is True


def test_section_move_between_parents(repos):
    _, document = _project_document(repos)
    chapter = repos.sections.create(document.id, "Capitolo")
    other = repos.sections.create(document.id, "Altro")
    moved = repos.sections.create(document.id, "Paragrafo", parent_id=chapter.id)
    moved = repos.sections.move(moved.id, other.id, 0)
    assert moved.parent_id == other.id
    assert moved.order_index == 0
    assert [s.id for s in repos.sections.children(document.id, chapter.id)] == []


def test_section_move_reorders_siblings(repos):
    _, document = _project_document(repos)
    a = repos.sections.create(document.id, "A")
    b = repos.sections.create(document.id, "B")
    c = repos.sections.create(document.id, "C")
    repos.sections.move(c.id, None, 0)
    assert [s.id for s in repos.sections.children(document.id)] == [c.id, a.id, b.id]


def test_section_move_rejects_other_document(repos):
    project = repos.projects.create("P")
    first = repos.documents.create(project.id, "Uno")
    second = repos.documents.create(project.id, "Due")
    section = repos.sections.create(first.id, "Sezione")
    parent = repos.sections.create(second.id, "Altra")
    with pytest.raises(ValidationError):
        repos.sections.move(section.id, parent.id, 0)


def test_section_cannot_be_its_own_parent(repos):
    _, document = _project_document(repos)
    section = repos.sections.create(document.id, "Sezione")
    with pytest.raises(ValidationError):
        repos.sections.move(section.id, section.id, 0)


def test_section_cannot_move_into_own_descendant(repos):
    _, document = _project_document(repos)
    parent = repos.sections.create(document.id, "Parte")
    child = repos.sections.create(document.id, "Capitolo", parent_id=parent.id)
    with pytest.raises(ValidationError):
        repos.sections.move(parent.id, child.id, 0)


def test_section_soft_delete_cascades(repos):
    _, document = _project_document(repos)
    parent = repos.sections.create(document.id, "Parte")
    child = repos.sections.create(document.id, "Capitolo", parent_id=parent.id)
    block = repos.blocks.create(document.id, child.id, "paragraph", "testo")
    repos.sections.soft_delete(parent.id)
    assert repos.sections.get(parent.id) is None
    assert repos.sections.get(child.id) is None
    assert repos.blocks.get(block.id) is None


def test_section_soft_delete_reorders_siblings(repos):
    _, document = _project_document(repos)
    a = repos.sections.create(document.id, "A")
    repos.sections.create(document.id, "B")
    repos.sections.create(document.id, "C")
    repos.sections.soft_delete(a.id)
    assert [s.order_index for s in repos.sections.children(document.id)] == [0, 1]


def test_section_cross_document_parent(repos):
    project = repos.projects.create("P")
    first = repos.documents.create(project.id, "Uno")
    second = repos.documents.create(project.id, "Due")
    parent = repos.sections.create(first.id, "Padre")
    with pytest.raises(ValidationError):
        repos.sections.create(second.id, "Figlia", parent_id=parent.id)


# --- blocchi ----------------------------------------------------------------


@pytest.mark.parametrize(
    "block_type",
    ["paragraph", "heading", "quote", "list", "table", "image", "diagram", "code"],
)
def test_block_types(repos, block_type):
    _, document = _project_document(repos)
    section = repos.sections.create(document.id, "Sezione")
    block = repos.blocks.create(document.id, section.id, block_type, "testo")
    assert block.type == block_type


def test_invalid_block_type(repos):
    _, document = _project_document(repos)
    section = repos.sections.create(document.id, "Sezione")
    with pytest.raises(ValidationError):
        repos.blocks.create(document.id, section.id, "video", "testo")


def test_block_order(repos):
    _, document = _project_document(repos)
    section = repos.sections.create(document.id, "Sezione")
    first = repos.blocks.create(document.id, section.id, "paragraph", "uno")
    second = repos.blocks.create(document.id, section.id, "paragraph", "due")
    assert [b.id for b in repos.blocks.list_for_section(section.id)] == [
        first.id,
        second.id,
    ]


def test_block_update_text_and_attrs(repos):
    _, document = _project_document(repos)
    section = repos.sections.create(document.id, "Sezione")
    block = repos.blocks.create(
        document.id, section.id, "image", "didascalia", {"asset": "a.png"}
    )
    assert repos.blocks.update_text(block.id, "nuova").text == "nuova"
    updated = repos.blocks.update_attrs(block.id, {"asset": "b.png"})
    assert updated.attrs == {"asset": "b.png"}


def test_block_update_combined(repos):
    _, document = _project_document(repos)
    section = repos.sections.create(document.id, "Sezione")
    block = repos.blocks.create(document.id, section.id, "paragraph", "prima")
    updated = repos.blocks.update(block.id, text="dopo")
    assert updated.text == "dopo"
    assert updated.attrs == {}


def test_block_move_between_sections(repos):
    _, document = _project_document(repos)
    first = repos.sections.create(document.id, "Uno")
    second = repos.sections.create(document.id, "Due")
    block = repos.blocks.create(document.id, second.id, "paragraph", "testo")
    moved = repos.blocks.move(block.id, first.id, 0)
    assert moved.section_id == first.id
    assert repos.blocks.list_for_section(second.id) == []


def test_block_move_reorders(repos):
    _, document = _project_document(repos)
    section = repos.sections.create(document.id, "Sezione")
    a = repos.blocks.create(document.id, section.id, "paragraph", "A")
    b = repos.blocks.create(document.id, section.id, "paragraph", "B")
    repos.blocks.move(b.id, section.id, 0)
    assert [block.id for block in repos.blocks.list_for_section(section.id)] == [
        b.id,
        a.id,
    ]


def test_block_soft_delete_reindexes(repos):
    _, document = _project_document(repos)
    section = repos.sections.create(document.id, "Sezione")
    first = repos.blocks.create(document.id, section.id, "paragraph", "A")
    repos.blocks.create(document.id, section.id, "paragraph", "B")
    repos.blocks.soft_delete(first.id)
    remaining = repos.blocks.list_for_section(section.id)
    assert len(remaining) == 1
    assert remaining[0].order_index == 0


def test_block_rejects_other_document_section(repos):
    project = repos.projects.create("P")
    first = repos.documents.create(project.id, "Uno")
    second = repos.documents.create(project.id, "Due")
    section = repos.sections.create(second.id, "Sezione")
    with pytest.raises(ValidationError):
        repos.blocks.create(first.id, section.id, "paragraph", "testo")
