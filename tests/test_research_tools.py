from __future__ import annotations

import json

import pytest

from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.llm import apply_proposal
from book_consultant.llm.tools import (
    PERMISSIONS,
    TOOLS,
    ToolError,
    can_use,
    check_permissions,
    validate_action,
)
from book_consultant.research.fetch import FetchedPage
from book_consultant.research.runtime import ResearchRuntime
from book_consultant.research.search import SearchResult

PDF_TEXT = """[Pagina 1]
Introduzione al tema del libro.

[Pagina 2]
Secondo capitolo con i dettagli.
"""


class FakeSearcher:
    def __init__(self, results: list[SearchResult] | None = None, *, error=None) -> None:
        self.results = results or [
            SearchResult(
                title="Pagina uno",
                url="https://example.com/uno",
                snippet="Estratto uno",
                rank=1,
            ),
            SearchResult(
                title="Pagina due",
                url="https://example.org/due",
                snippet="Estratto due",
                rank=2,
            ),
        ]
        self.error = error
        self.queries: list[list[str]] = []

    async def search(self, query: str, *, limit: int = 5):
        self.queries.append([query])
        return self.results[:limit]

    async def search_many(self, queries, *, limit: int = 5):
        self.queries.append(list(queries))
        if self.error is not None:
            raise self.error
        return self.results[:limit]


class FakeFetcher:
    def __init__(self, *, text: str = "Testo della pagina web.") -> None:
        self.text = text
        self.calls: list[str] = []

    async def fetch(self, url: str, *, max_chars: int | None = None) -> FetchedPage:
        self.calls.append(url)
        body = self.text
        if max_chars is not None:
            body = body[:max_chars]
        return FetchedPage(
            url=url,
            requested_url=url,
            title="Pagina web",
            text=body,
            mime="text/html",
            status=200,
            byte_size=len(body),
            sha256="a" * 64,
            fetched_at="2026-11-27T10:00:00Z",
        )


def _fixture(tmp_path):
    conn = open_database(tmp_path / "research.db")
    state = EditorState.create(conn, "Libro")
    source = state.repos.sources.create(
        state.project.id,
        "pdf",
        "Manuale",
        mime="application/pdf",
        extracted_text=PDF_TEXT,
        metadata={"pages": 2},
    )
    state.brain.index_source(source.id)
    return conn, state, source


def _message(state: EditorState, action: dict, *, pages: dict | None = None):
    document = state.document
    assert document is not None
    proposal = {
        "actions": [action],
        "target": {"kind": "research_note", "id": "Nota", "document_id": document.id},
        "base_revision_id": None,
        "stale": False,
        "reason": "",
        "status": "pending",
    }
    session = state.repos.sessions.create(state.project.id, "Test", agent="ricercatore")
    return state.repos.sessions.append(
        session.id,
        "assistant",
        "Nota pronta",
        agent="ricercatore",
        meta={
            "proposal": proposal,
            "agent": "ricercatore",
            "model": "fake/model",
            "research_pages": pages or {},
        },
    )


def _action(**overrides) -> dict[str, str]:
    args = {
        "title": "Nota di ricerca",
        "abstract": "Sintesi verificata delle fonti.",
        "key_points": ["Primo punto"],
        "citations": [
            {
                "title": "Pagina uno",
                "url": "https://example.com/uno",
                "excerpt": "Estratto uno",
            }
        ],
        "query": "tema",
    }
    args.update(overrides)
    return {"tool": "research.note", "args_json": json.dumps(args)}


# --- registry -------------------------------------------------------------


def test_research_tools_are_validated_and_permissioned():
    assert set(TOOLS["research.note"].required) == {"title", "abstract", "citations"}
    validate_action("web.search", {"query": "libri antichi"})
    validate_action("web.fetch", {"url": "https://example.com/"})
    validate_action("sources.read", {"source_id": "source_1", "page": 2})

    with pytest.raises(ToolError):
        validate_action("web.search", {})
    with pytest.raises(ToolError):
        validate_action("research.note", json.loads(_action()["args_json"]) | {"citations": []})
    with pytest.raises(ToolError):
        validate_action(
            "research.note",
            json.loads(_action()["args_json"])
            | {"citations": [{"title": "x", "url": "javascript:alert(1)"}]},
        )

    assert can_use("ricercatore", "web.search")
    assert can_use("ricercatore", "research.note")
    assert not can_use("assistente", "web.fetch")
    assert not can_use("editore", "research.note")
    assert check_permissions("ricercatore", ["web.fetch", "research.note"]) == []
    assert PERMISSIONS["ricercatore"] >= {"web.search", "web.fetch", "sources.read"}


# --- runtime --------------------------------------------------------------


@pytest.mark.asyncio
async def test_runtime_reads_local_sources_with_pages(tmp_path):
    conn, state, source = _fixture(tmp_path)
    try:
        runtime = ResearchRuntime(state.brain, state.project.id, enabled=False)

        hit = await runtime.execute("sources.search", {"query": "dettagli"})
        assert source.id in hit.text
        assert hit.meta["count"] == 1

        page = await runtime.execute(
            "sources.read", {"source_id": source.id, "page": 2}
        )
        assert "Secondo capitolo" in page.text
        assert page.meta["page"] == 2

        missing = await runtime.execute(
            "sources.read", {"source_id": source.id, "page": 9}
        )
        assert "pagina 9 assente" in missing.text

        web = await runtime.execute("web.search", {"query": "libri"})
        assert "disattivata" in web.text
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_runtime_searches_and_fetches_with_cache(tmp_path):
    conn, state, _source = _fixture(tmp_path)
    try:
        searcher = FakeSearcher()
        fetcher = FakeFetcher()
        runtime = ResearchRuntime(
            state.brain,
            state.project.id,
            searcher=searcher,
            fetcher=fetcher,
        )

        found = await runtime.execute("web.search", {"queries": ["uno", "due"]})
        assert "[1] Pagina uno" in found.text
        assert found.meta["count"] == 2
        assert searcher.queries == [["uno", "due"]]

        page = await runtime.execute(
            "web.fetch", {"url": "https://example.com/uno"}
        )
        assert "Testo della pagina web." in page.text
        assert page.meta["sha256"] == "a" * 64
        assert fetcher.calls == ["https://example.com/uno"]
        assert "https://example.com/uno" in runtime.pages_for(
            ["https://example.com/uno"]
        )

        error = await runtime.execute("web.fetch", {"url": ""})
        assert "URL mancante" in error.text
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_runtime_returns_search_errors_as_text(tmp_path):
    conn, state, _source = _fixture(tmp_path)
    try:
        from book_consultant.research.search import SearchError

        runtime = ResearchRuntime(
            state.brain,
            state.project.id,
            searcher=FakeSearcher(error=SearchError("provider giù")),
            fetcher=FakeFetcher(),
        )
        result = await runtime.execute("web.search", {"query": "tema"})
        assert "provider giù" in result.text
    finally:
        conn.close()


# --- applicazione della nota ---------------------------------------------


def test_research_note_creates_sources_with_citations(tmp_path):
    conn, state, _source = _fixture(tmp_path)
    try:
        pages = {
            "https://example.com/uno": {
                "url": "https://example.com/uno",
                "title": "Pagina uno",
                "mime": "text/html",
                "sha256": "b" * 64,
                "fetched_at": "2026-11-27T10:00:00Z",
                "text": "Contenuto archiviato della pagina.",
            }
        }
        message = _message(state, _action(), pages=pages)
        before_revisions = state.repos.revisions.count(state.document.id)

        result = apply_proposal(state, message.id)

        assert result.changed is True
        assert result.revision is None
        assert state.repos.revisions.count(state.document.id) == before_revisions
        assert len(result.changed_source_ids) == 2

        sources = state.repos.sources.list_for_project(state.project.id)
        note = next(source for source in sources if source.kind == "research")
        web = next(source for source in sources if source.kind == "web")
        assert note.title == "Nota di ricerca"
        assert "## Citazioni" in note.extracted_text
        assert note.metadata["model"] == "fake/model"
        assert web.sha256 == "b" * 64
        assert web.extracted_text == "Contenuto archiviato della pagina."
        assert web.metadata["url"] == "https://example.com/uno"

        citation = note.metadata["citations"][0]
        assert citation["source_id"] == web.id
        assert citation["accessed_at"] == "2026-11-27T10:00:00Z"

        hits = state.brain.search(state.project.id, "Sintesi verificata")
        assert any(hit["ref_id"] == note.id for hit in hits)
    finally:
        conn.close()


def test_research_note_cites_local_source_page(tmp_path):
    conn, state, source = _fixture(tmp_path)
    try:
        action = _action(
            citations=[
                {
                    "title": "Manuale",
                    "source_id": source.id,
                    "page": 2,
                }
            ]
        )
        message = _message(state, action)

        apply_proposal(state, message.id)

        note = next(
            item
            for item in state.repos.sources.list_for_project(state.project.id)
            if item.kind == "research"
        )
        citation = note.metadata["citations"][0]
        assert citation["source_id"] == source.id
        assert "Secondo capitolo" in citation["excerpt"]
        assert "pag. 2" in note.extracted_text
    finally:
        conn.close()


def test_research_note_rejects_unknown_source(tmp_path):
    conn, state, _source = _fixture(tmp_path)
    try:
        action = _action(
            citations=[{"title": "Fantasma", "source_id": "source_missing"}]
        )
        message = _message(state, action)

        with pytest.raises(ToolError, match="Fonte sconosciuta"):
            apply_proposal(state, message.id)
        assert not [
            item
            for item in state.repos.sources.list_for_project(state.project.id)
            if item.kind == "research"
        ]
    finally:
        conn.close()


def test_research_note_rejects_a_url_never_read(tmp_path):
    conn, state, _source = _fixture(tmp_path)
    try:
        message = _message(state, _action())

        with pytest.raises(ToolError, match="non è stata letta"):
            apply_proposal(state, message.id)
        assert not [
            item
            for item in state.repos.sources.list_for_project(state.project.id)
            if item.kind in {"web", "research"}
        ]
    finally:
        conn.close()
