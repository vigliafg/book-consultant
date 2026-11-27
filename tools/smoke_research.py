"""Smoke reale della ricerca web: DuckDuckGo, fetch, nota con tre citazioni.

Uso:
    python tools/smoke_research.py          # solo rete, nessun LLM
    python tools/smoke_research.py --llm    # anche un turno reale del Ricercatore

Crea un database temporaneo sotto /tmp/opencode e non stampa mai la chiave.
La rete resta attiva solo qui: i test usano transport finti.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path

from book_consultant.config import app_paths, load_settings
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.llm import LLMGateway, Orchestrator, apply_proposal
from book_consultant.llm.client import ProviderConfig
from book_consultant.research import (
    DuckDuckGoProvider,
    ResearchRuntime,
    ResearchSearch,
    WebFetcher,
    note_from_action,
)

QUERY = "intelligenza artificiale editoria digitale"


def _runtime(state: EditorState) -> ResearchRuntime:
    return ResearchRuntime(
        state.brain,
        state.project.id,
        searcher=ResearchSearch([DuckDuckGoProvider()], max_results=5),
        fetcher=WebFetcher(),
    )


def _message(state: EditorState, action: dict, pages: dict) -> str:
    document = state.document
    assert document is not None
    proposal = {
        "actions": [action],
        "target": {
            "kind": "research_note",
            "id": "smoke",
            "document_id": document.id,
        },
        "base_revision_id": None,
        "stale": False,
        "reason": "",
        "status": "pending",
    }
    session = state.repos.sessions.create(
        state.project.id, "Smoke ricerca", agent="ricercatore"
    )
    message = state.repos.sessions.append(
        session.id,
        "assistant",
        "Nota pronta",
        agent="ricercatore",
        meta={
            "proposal": proposal,
            "agent": "ricercatore",
            "model": "smoke",
            "research_pages": pages,
        },
    )
    return message.id


async def deterministic(state: EditorState) -> dict | None:
    runtime = _runtime(state)
    print(f"1. Ricerca: {QUERY}")
    found = await runtime.execute("web.search", {"query": QUERY, "max_results": 5})
    results = found.meta.get("results") or []
    print(f"   risultati: {found.meta.get('count', 0)}")
    for item in results[:5]:
        print(f"   - {item['title'][:70]} · {item['url'][:80]}")

    pages: dict[str, dict] = {}
    citations: list[dict] = []
    for item in results:
        if len(citations) >= 3:
            break
        url = str(item["url"])
        outcome = await runtime.execute(
            "web.fetch", {"url": url, "max_chars": 6000}
        )
        if outcome.meta.get("sha256") is None:
            print(f"   ! fetch fallito: {url[:80]} ({outcome.text[:60]})")
            continue
        page = runtime.pages_for([url]).get(url)
        if page is None:
            continue
        pages[url] = {
            "url": page.url,
            "title": page.title,
            "mime": page.mime,
            "sha256": page.sha256,
            "fetched_at": page.fetched_at,
            "text": page.text[:8000],
        }
        citations.append(
            {
                "title": page.title,
                "url": page.url,
                "excerpt": " ".join(page.text.split())[:240],
                "accessed_at": page.fetched_at,
            }
        )
        print(
            f"   letto: {page.title[:50]} · {page.byte_size} B · "
            f"sha {page.sha256[:16]}… · {len(page.text)} caratteri"
        )
    if not citations:
        print("   Nessuna pagina letta: smoke interrotto.")
        return None

    note = note_from_action(
        {
            "title": "Smoke: editoria e intelligenza artificiale",
            "abstract": (
                "Tre pagine pubbliche lette con DuckDuckGo e archiviate come "
                "fonti citate."
            ),
            "key_points": [
                "La ricerca usa il provider senza chiave.",
                "Ogni citazione ha URL, data e hash.",
            ],
            "citations": citations,
            "query": QUERY,
        },
        model="smoke/duckduckgo",
    )
    action = {
        "tool": "research.note",
        "args_json": json.dumps(
            {
                "title": note.title,
                "abstract": note.abstract,
                "key_points": list(note.key_points),
                "citations": citations,
                "query": QUERY,
            },
            ensure_ascii=False,
        ),
    }
    message_id = _message(state, action, pages)
    result = apply_proposal(state, message_id)
    sources = state.repos.sources.list_for_project(state.project.id)
    created = [
        source for source in sources if source.id in result.changed_source_ids
    ]
    print(f"2. Nota applicata: {len(created)} fonti create")
    for source in created:
        kind = source.kind
        text = source.extracted_text or ""
        print(
            f"   - {kind}: {source.title[:60]} · {len(text)} caratteri · "
            f"stato {source.status}"
        )
    note_source = next(
        (source for source in created if source.kind == "research"), None
    )
    if note_source is None:
        print("   ! nota di ricerca assente")
        return None
    print(f"3. Markdown della nota: {len(note_source.extracted_text or '')} B")
    print(
        "   citazioni nella nota: "
        f"{len(note_source.metadata.get('citations') or [])}"
    )
    hits = state.brain.search(state.project.id, "editoria")
    print(f"4. Ricerca FTS sulla nota: {len(hits)} risultati")
    return {
        "results": len(results),
        "pages": len(pages),
        "sources": len(created),
        "note_id": note_source.id,
    }


async def with_llm(state: EditorState) -> None:
    settings = load_settings(app_paths())
    gateway = LLMGateway(ProviderConfig(model=settings.model))
    if not gateway.has_key:
        print("Chiave OpenRouter assente: salto il turno LLM.")
        return
    runtime = _runtime(state)
    orchestrator = Orchestrator(state.brain, gateway, research=runtime)
    session = orchestrator.start_session(
        state.project.id, "Smoke LLM", agent="ricercatore"
    )
    prompt = (
        f"Cerca sul web «{QUERY}», leggi tre pagine pubbliche e proponi una "
        "nota di ricerca con almeno tre citazioni (URL, estratto). Non "
        "modificare il documento."
    )
    print("5. Turno reale del Ricercatore…")
    turn = await orchestrator.send(
        session.id,
        prompt,
        agent="ricercatore",
        editor_context=state.context_payload(),
    )
    print(
        f"   protocollo ok: {turn.protocol_ok} · repair: {turn.repaired} · "
        f"tool: {[call['tool'] for call in turn.assistant_message.meta.get('tool_calls') or []]}"
    )
    if turn.proposal is None:
        print("   nessuna proposta di nota (solo testo).")
        return
    print(
        "   azioni proposte: "
        + ", ".join(action.tool for action in turn.proposal.actions)
    )
    result = apply_proposal(state, turn.assistant_message.id)
    print(
        f"   applicata: revisione {result.revision} · "
        f"fonti create {len(result.changed_source_ids)}"
    )


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm", action="store_true")
    args = parser.parse_args()
    root = Path(tempfile.mkdtemp(prefix="bc-research-", dir="/tmp/opencode"))
    paths = app_paths(root)
    paths.ensure()
    conn = open_database(paths.database)
    try:
        state = EditorState.create(conn, "Smoke ricerca")
        summary = await deterministic(state)
        if summary is None:
            return 1
        if args.llm:
            await with_llm(state)
        print(f"Database temporaneo: {paths.database}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
