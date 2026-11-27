from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from book_consultant.brain import Brain, block_hash
from book_consultant.db import open_database
from book_consultant.repo import Repositories, ValidationError


@dataclass
class Env:
    conn: object
    repos: Repositories
    project: object
    document: object
    part: object
    chapter: object
    block: object
    brain: Brain


@pytest.fixture()
def env(tmp_path):
    conn = open_database(tmp_path / "brain.db")
    repos = Repositories.from_connection(conn)
    project = repos.projects.create("Libro", author="Ada")
    document = repos.documents.create(project.id, "Bozza")
    part = repos.sections.create(document.id, "Parte prima")
    chapter = repos.sections.create(document.id, "Capitolo", part.id)
    block = repos.blocks.create(
        document.id,
        chapter.id,
        "paragraph",
        "Il versioning live salva il testo ogni pochi istanti.",
    )
    repos.blocks.create(
        document.id, chapter.id, "paragraph", "Una nota su SQLite e sulle transazioni."
    )
    brain = Brain(conn)
    yield Env(
        conn, repos, project, document, part, chapter, block, brain
    )
    conn.close()


# --- outline ----------------------------------------------------------------


def test_outline_builds_tree_with_counts(env):
    outline = env.brain.outline(env.document.id)

    assert len(outline) == 1
    root = outline[0]
    assert root["id"] == env.part.id
    assert root["has_children"] is True
    assert root["block_count"] == 0
    assert len(root["children"]) == 1
    assert root["children"][0]["id"] == env.chapter.id
    assert root["children"][0]["block_count"] == 2


def test_outline_respects_depth(env):
    shallow = env.brain.outline(env.document.id, depth=1)
    assert shallow[0]["children"] == []
    assert shallow[0]["has_children"] is True

    deep = env.brain.outline(env.document.id, depth=3)
    assert deep[0]["children"][0]["children"] == []


def test_outline_orders_siblings(env):
    second = env.repos.sections.create(env.document.id, "Seconda parte")
    titles = [node["title"] for node in env.brain.outline(env.document.id)]
    assert titles == ["Parte prima", "Seconda parte"]
    assert second.order_index == 1


# --- sezione e blocchi ------------------------------------------------------


def test_section_includes_path_and_blocks(env):
    section = env.brain.section(env.chapter.id)

    assert section["path"] == ["Parte prima", "Capitolo"]
    assert section["block_count"] == 2
    assert section["characters"] > 0
    assert section["blocks"][0]["hash"]


def test_blocks_preserve_requested_order_and_skip_missing(env):
    second = env.repos.blocks.list_for_section(env.chapter.id)[1]
    selected = env.brain.blocks([second.id, "blk_missing", env.block.id])
    assert [item["id"] for item in selected] == [second.id, env.block.id]


def test_block_hash_is_stable_and_sensitive(env):
    block = env.repos.blocks.require(env.block.id)
    assert block_hash(block) == block_hash(block)

    updated = env.repos.blocks.update_text(env.block.id, "testo diverso")
    assert block_hash(updated) != block_hash(block)


# --- indice e ricerca -------------------------------------------------------


def test_search_finds_section_text_with_snippet(env):
    env.brain.reindex_project(env.project.id)

    hits = env.brain.search(env.project.id, "versioning")

    assert len(hits) == 1
    assert hits[0]["ref_kind"] == "section"
    assert hits[0]["ref_id"] == env.chapter.id
    assert "«versioning»" in hits[0]["snippet"]


def test_search_is_scoped_to_project(env):
    other = env.repos.projects.create("Altro")
    other_doc = env.repos.documents.create(other.id, "Altro documento")
    other_section = env.repos.sections.create(other_doc.id, "Altro capitolo")
    env.repos.blocks.create(
        other_doc.id, other_section.id, "paragraph", "versioning anche qui"
    )
    env.brain.reindex_project(env.project.id)
    env.brain.reindex_project(other.id)

    hits = env.brain.search(env.project.id, "versioning")
    assert {hit["ref_id"] for hit in hits} == {env.chapter.id}


def test_search_sanitizes_punctuation(env):
    env.brain.reindex_project(env.project.id)
    hits = env.brain.search(env.project.id, "versioning!!! (live) -- testo")
    assert hits


def test_search_without_tokens_returns_empty(env):
    env.brain.reindex_project(env.project.id)
    assert env.brain.search(env.project.id, "!!! ???") == []


def test_reindex_reflects_edits(env):
    env.brain.reindex_project(env.project.id)
    env.repos.blocks.update_text(env.block.id, "Adesso parliamo di biscotti.")
    env.brain.reindex_project(env.project.id)

    assert env.brain.search(env.project.id, "versioning") == []
    assert env.brain.search(env.project.id, "biscotti")


def test_reindex_removes_deleted_sections(env):
    env.brain.reindex_project(env.project.id)
    assert env.brain.index_count(env.project.id) == 2

    env.repos.sections.soft_delete(env.chapter.id)
    env.brain.reindex_project(env.project.id)

    assert env.brain.search(env.project.id, "versioning") == []
    assert env.brain.index_count(env.project.id) == 1


def test_sources_are_indexed_and_found(env):
    source = env.repos.sources.create(
        env.project.id,
        "file",
        "Appunti sui database",
        extracted_text="SQLite usa un journal WAL per la concorrenza.",
    )
    env.brain.reindex_project(env.project.id)

    hits = env.brain.search(env.project.id, "WAL")
    assert len(hits) == 1
    assert hits[0]["ref_kind"] == "source"
    assert hits[0]["ref_id"] == source.id


# --- dump e mirror ----------------------------------------------------------


def test_snapshot_json_is_valid_and_complete(env):
    env.repos.assets.create(
        env.project.id,
        "image",
        "abc123",
        "assets/abc123.png",
        caption="Una figura",
    )
    env.repos.sources.create(
        env.project.id,
        "file",
        "Fonte",
        extracted_text="testo della fonte " * 200,
    )

    snapshot = env.brain.snapshot_json(env.project.id)
    encoded = json.dumps(snapshot, ensure_ascii=False)
    assert json.loads(encoded) == snapshot

    assert snapshot["schema"] == "book-consultant/brain"
    assert snapshot["project"]["name"] == "Libro"
    assert snapshot["documents"][0]["title"] == "Bozza"
    assert snapshot["documents"][0]["counts"]["sections"] == 2
    assert snapshot["documents"][0]["sections"][0]["children"][0]["blocks"]
    assert snapshot["assets"][0]["caption"] == "Una figura"
    assert len(snapshot["sources"][0]["text"]) == 1000


def test_snapshot_can_include_full_source_text(env):
    body = "testo integrale " * 200
    env.repos.sources.create(
        env.project.id, "web", "Pagina", extracted_text=body
    )
    snapshot = env.brain.snapshot_json(env.project.id, include_source_text=True)
    assert snapshot["sources"][0]["text"] == body


def test_write_json_is_atomic_and_reloadable(env, tmp_path):
    target = tmp_path / "mirror" / "brain.json"
    written = env.brain.write_json(env.project.id, target)

    assert written == target
    assert json.loads(target.read_text(encoding="utf-8"))["project"]["id"] == (
        env.project.id
    )
    assert not list(target.parent.glob("*.tmp"))


# --- contesto ---------------------------------------------------------------


def test_context_includes_outline_and_selected_section(env):
    context = env.brain.build_context(
        env.project.id, section_id=env.chapter.id, block_ids=[env.block.id]
    )
    assert context["outline"][0]["id"] == env.part.id
    assert context["section"]["id"] == env.chapter.id
    assert context["blocks"][0]["id"] == env.block.id
    assert context["budget"]["trimmed"] is False


def test_context_trims_sources_to_budget(env):
    for index in range(5):
        env.repos.sources.create(
            env.project.id,
            "file",
            f"Fonte {index}",
            extracted_text="contenuto " * 400,
        )
    context = env.brain.build_context(env.project.id, token_budget=200)
    assert context["budget"]["estimated"] <= 200
    assert context["budget"]["trimmed"] is True
    assert len(context["sources"]) < 5


def test_context_uses_search_hits_for_sources(env):
    env.repos.sources.create(
        env.project.id,
        "file",
        "Manuale SQLite",
        extracted_text="Il journal WAL migliora la concorrenza.",
    )
    env.brain.reindex_project(env.project.id)

    context = env.brain.build_context(env.project.id, query="WAL")
    assert context["sources"][0]["title"] == "Manuale SQLite"
    assert "WAL" in context["sources"][0]["excerpt"]


def test_context_includes_session_summaries(env):
    env.conn.execute(
        "INSERT INTO sessions (id, project_id, title, started_at, summary, last_agent)"
        " VALUES ('ses_1', ?, 'Sessione', '2026-11-27T10:00:00+00:00',"
        " 'Abbiamo deciso la struttura in tre parti.', 'integratore')",
        (env.project.id,),
    )
    context = env.brain.build_context(env.project.id)
    assert context["sessions"][0]["summary"].startswith("Abbiamo deciso")


def test_context_requires_a_document(env):
    empty = env.repos.projects.create("Vuoto")
    with pytest.raises(ValidationError):
        env.brain.build_context(empty.id)
