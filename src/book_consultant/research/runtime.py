"""Esecuzione dei tool di lettura usati dal Ricercatore durante un turno.

I tool di scrittura restano proposte; questi tool leggono soltanto. La rete è
attiva solo se la ricerca è abilitata nelle impostazioni e se il fetcher è
stato costruito con le guardie SSRF. Le fonti locali funzionano sempre.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from ..analysis import render_report, run_checks
from ..brain import Brain
from ..repo import NotFound
from .fetch import FetchedPage, FetchError, WebFetcher
from .pdf_pages import extract_page, pages_from_text
from .safety import UnsafeURLError, normalize_url
from .search import ResearchSearch, SearchError, SearchResult

READ_TOOLS = frozenset(
    {
        "web.search",
        "web.fetch",
        "sources.search",
        "sources.read",
        "doc.analyze",
    }
)
WEB_TOOLS = frozenset({"web.search", "web.fetch"})

MAX_OUTPUT_CHARS = 6000
MAX_PAGES = 6
MAX_SOURCE_CHARS = 4000


@dataclass(frozen=True)
class ToolResult:
    tool: str
    text: str
    meta: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {"tool": self.tool, "text": self.text, "meta": self.meta}


class ResearchRuntime:
    def __init__(
        self,
        brain: Brain,
        project_id: str,
        *,
        searcher: ResearchSearch | None = None,
        fetcher: WebFetcher | None = None,
        enabled: bool = True,
        max_output_chars: int = MAX_OUTPUT_CHARS,
        max_pages: int = MAX_PAGES,
    ) -> None:
        self.brain = brain
        self.repos = brain.repos
        self.project_id = project_id
        self.searcher = searcher
        self.fetcher = fetcher
        self.enabled = enabled
        self.max_output_chars = max_output_chars
        self.max_pages = max_pages
        self._pages: dict[str, FetchedPage] = {}
        self._results: dict[str, list[SearchResult]] = {}

    # --- interfaccia ----------------------------------------------------

    async def execute(self, tool: str, args: dict[str, Any]) -> ToolResult:
        if tool == "web.search":
            return await self._web_search(args)
        if tool == "web.fetch":
            return await self._web_fetch(args)
        if tool == "sources.search":
            return self._sources_search(args)
        if tool == "sources.read":
            return self._sources_read(args)
        if tool == "doc.analyze":
            return self._doc_analyze(args)
        return ToolResult(tool, f"[errore] tool di lettura sconosciuto: {tool}", {})

    def pages(self) -> dict[str, FetchedPage]:
        return dict(self._pages)

    def pages_for(self, urls: list[str]) -> dict[str, FetchedPage]:
        found: dict[str, FetchedPage] = {}
        for url in urls:
            page = self._pages.get(normalize_url(url))
            if page is not None:
                found[normalize_url(url)] = page
        return found

    # --- web ------------------------------------------------------------

    async def _web_search(self, args: dict[str, Any]) -> ToolResult:
        if not self.enabled or self.searcher is None:
            return ToolResult(
                "web.search",
                "[errore] ricerca web disattivata nelle impostazioni",
                {"disabled": True},
            )
        queries = [
            str(item).strip()
            for item in (args.get("queries") or [])
            if str(item).strip()
        ]
        single = str(args.get("query") or "").strip()
        if single and single not in queries:
            queries.insert(0, single)
        if not queries:
            return ToolResult("web.search", "[errore] query mancante", {})
        limit = _clamp(args.get("max_results"), 1, 10, 5)
        try:
            results = await self.searcher.search_many(queries, limit=limit)
        except SearchError as exc:
            return ToolResult("web.search", f"[errore] {exc}", {})
        for query in queries[:3]:
            self._results[query] = results
        if not results:
            return ToolResult(
                "web.search",
                "Nessun risultato: dichiara il limite invece di inventare fonti.",
                {"count": 0, "queries": queries},
            )
        lines = [f"Risultati per: {', '.join(queries)}"]
        for index, result in enumerate(results, 1):
            lines.append(f"[{index}] {result.title}")
            lines.append(f"    {result.url}")
            if result.snippet:
                lines.append(f"    {result.snippet}")
        return ToolResult(
            "web.search",
            self._clip("\n".join(lines)),
            {
                "count": len(results),
                "queries": queries,
                "results": [result.as_dict() for result in results],
            },
        )

    async def _web_fetch(self, args: dict[str, Any]) -> ToolResult:
        if not self.enabled or self.fetcher is None:
            return ToolResult(
                "web.fetch",
                "[errore] ricerca web disattivata nelle impostazioni",
                {"disabled": True},
            )
        url = str(args.get("url") or "").strip()
        if not url:
            return ToolResult("web.fetch", "[errore] URL mancante", {})
        key = normalize_url(url)
        if key not in self._pages and len(self._pages) >= self.max_pages:
            return ToolResult(
                "web.fetch",
                "[errore] limite di pagine lette in questo turno raggiunto",
                {"limit": self.max_pages},
            )
        max_chars = _clamp(args.get("max_chars"), 500, 20000, 8000)
        try:
            page = await self.fetcher.fetch(url, max_chars=max_chars)
        except (FetchError, UnsafeURLError) as exc:
            return ToolResult("web.fetch", f"[errore] {exc}", {"url": url})
        self._pages[key] = page
        self._pages[normalize_url(page.url)] = page
        header = (
            f"Pagina: {page.title}\nURL: {page.url}\n"
            f"Letta: {page.fetched_at} · sha256 {page.sha256[:16]}"
        )
        body = f"{header}\n\n{page.text}"
        return ToolResult(
            "web.fetch",
            self._clip(body),
            {
                "url": page.url,
                "requested_url": page.requested_url,
                "title": page.title,
                "sha256": page.sha256,
                "fetched_at": page.fetched_at,
                "truncated": page.truncated,
            },
        )

    # --- fonti locali ---------------------------------------------------

    def _sources_search(self, args: dict[str, Any]) -> ToolResult:
        query = str(args.get("query") or "").strip()
        if not query:
            return ToolResult("sources.search", "[errore] query mancante", {})
        limit = _clamp(args.get("limit"), 1, 20, 8)
        hits = [
            hit
            for hit in self.brain.search(self.project_id, query, limit * 3)
            if hit["ref_kind"] == "source"
        ][:limit]
        if not hits:
            return ToolResult(
                "sources.search",
                "Nessuna fonte del progetto corrisponde alla query.",
                {"count": 0, "query": query},
            )
        lines = [f"Fonti del progetto per: {query}"]
        for hit in hits:
            snippet = " ".join(str(hit["snippet"]).split())
            lines.append(f"- {hit['title']} (source_id: {hit['ref_id']})")
            if snippet:
                lines.append(f"    {snippet}")
        return ToolResult(
            "sources.search",
            self._clip("\n".join(lines)),
            {"count": len(hits), "query": query},
        )

    def _sources_read(self, args: dict[str, Any]) -> ToolResult:
        source_id = str(args.get("source_id") or "").strip()
        if not source_id:
            return ToolResult("sources.read", "[errore] source_id mancante", {})
        try:
            source = self.repos.sources.require(source_id)
        except NotFound:
            return ToolResult(
                "sources.read", "[errore] fonte non trovata", {"source_id": source_id}
            )
        if source.project_id != self.project_id:
            return ToolResult(
                "sources.read",
                "[errore] la fonte appartiene a un altro progetto",
                {"source_id": source_id},
            )
        text = source.extracted_text or ""
        if not text.strip():
            return ToolResult(
                "sources.read",
                "La fonte non contiene testo estratto.",
                {"source_id": source_id},
            )
        page = args.get("page")
        header = f"Fonte: {source.title}\nTipo: {source.kind} · stato {source.status}"
        if isinstance(page, int):
            if page < 1:
                return ToolResult(
                    "sources.read",
                    "[errore] pagina non valida",
                    {"source_id": source_id},
                )
            body = extract_page(text, page)
            if body is None:
                pages = sorted(pages_from_text(text))
                available = ", ".join(str(item) for item in pages[:20]) or "nessuna"
                return ToolResult(
                    "sources.read",
                    f"[errore] pagina {page} assente; pagine disponibili: {available}",
                    {"source_id": source_id, "pages": pages},
                )
            header = f"{header}\nPagina: {page}"
        else:
            body = text
            pages = sorted(pages_from_text(text))
            if pages:
                header = (
                    f"{header}\nPagine disponibili: "
                    + ", ".join(str(item) for item in pages[:20])
                )
        max_chars = _clamp(args.get("max_chars"), 500, MAX_SOURCE_CHARS, 2500)
        clipped = body[:max_chars].rstrip()
        if len(body) > max_chars:
            clipped += "…"
        return ToolResult(
            "sources.read",
            self._clip(f"{header}\n\n{clipped}"),
            {"source_id": source_id, "page": page if isinstance(page, int) else None},
        )

    def _doc_analyze(self, args: dict[str, Any]) -> ToolResult:
        document = self.repos.documents.primary_for_project(self.project_id)
        if document is None:
            return ToolResult("doc.analyze", "[errore] il progetto non ha documenti", {})
        scope = str(args.get("scope") or "all")
        section_id = None
        if scope == "section":
            section_id = str(args.get("section_id") or "")
            if not section_id:
                return ToolResult(
                    "doc.analyze",
                    "[errore] scope=section richiede section_id",
                    {},
                )
        shim = SimpleNamespace(document=document, repos=self.repos)
        issues = run_checks(shim, section_id=section_id)
        report = render_report(
            issues,
            title="Controlli editoriali · " + document.title,
        )
        counts = {
            severity: sum(1 for issue in issues if issue.severity == severity)
            for severity in ("error", "warning", "info")
        }
        return ToolResult(
            "doc.analyze",
            self._clip(report),
            {
                "count": len(issues),
                "errors": counts["error"],
                "warnings": counts["warning"],
                "info": counts["info"],
                "issues": [issue.as_metadata() for issue in issues[:40]],
            },
        )

    def _clip(self, text: str) -> str:
        if len(text) <= self.max_output_chars:
            return text
        return text[: self.max_output_chars].rstrip() + "…"


def _clamp(value: Any, minimum: int, maximum: int, default: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        return default
    return max(minimum, min(maximum, value))


__all__ = [
    "MAX_OUTPUT_CHARS",
    "READ_TOOLS",
    "ResearchRuntime",
    "ToolResult",
    "WEB_TOOLS",
]
