"""Provider di ricerca web: DuckDuckGo senza chiave, interfaccia per altri.

Il default è l'endpoint HTML di DuckDuckGo, che non richiede chiavi. I
provider a chiave (Tavily, Brave, Serper) restano fuori da questa ondata: qui
c'è il contratto ``SearchProvider`` da implementare quando serviranno.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Protocol
from urllib.parse import parse_qs, urlsplit

import httpx

from .safety import normalize_url

DUCKDUCKGO_HTML = "https://html.duckduckgo.com/html/"
MAX_RESULTS = 10


class SearchError(Exception):
    """Ricerca non riuscita, con messaggio pronto per l'utente."""


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str = ""
    rank: int = 0
    provider: str = "duckduckgo"

    def as_dict(self) -> dict[str, object]:
        return {
            "title": self.title,
            "url": self.url,
            "snippet": self.snippet,
            "rank": self.rank,
            "provider": self.provider,
        }


class SearchProvider(Protocol):
    name: str

    async def search(self, query: str, *, limit: int = 5) -> list[SearchResult]:
        ...


class _DuckDuckGoParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[SearchResult] = []
        self._title_parts: list[str] | None = None
        self._href = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attributes = {key: value or "" for key, value in attrs}
        classes = attributes.get("class", "").split()
        if tag == "a" and "result__a" in classes and self._title_parts is None:
            self._title_parts = []
            self._href = attributes.get("href", "")

    def handle_endtag(self, tag: str) -> None:
        if self._title_parts is not None and tag.lower() == "a":
            self._finish_result()

    def handle_data(self, data: str) -> None:
        if self._title_parts is not None:
            self._title_parts.append(data)

    def _finish_result(self) -> None:
        assert self._title_parts is not None
        title = " ".join("".join(self._title_parts).split())
        href = self._href
        self._title_parts = None
        self._href = ""
        url = _unwrap_duckduckgo(href)
        if not title or not url:
            return
        self.results.append(
            SearchResult(title=title, url=url, snippet="", rank=len(self.results) + 1)
        )

    def attach_snippets(self, snippets: list[str]) -> None:
        for index, result in enumerate(self.results):
            snippet = snippets[index] if index < len(snippets) else ""
            self.results[index] = SearchResult(
                title=result.title,
                url=result.url,
                snippet=snippet,
                rank=result.rank,
                provider=result.provider,
            )


class _SnippetParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.snippets: list[str] = []
        self._parts: list[str] | None = None
        self._depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = {key: value or "" for key, value in attrs}.get("class", "").split()
        if "result__snippet" in classes and self._parts is None:
            self._parts = []
            self._depth = 1
        elif self._parts is not None:
            self._depth += 1

    def handle_endtag(self, tag: str) -> None:
        if self._parts is not None:
            self._depth -= 1
            if self._depth <= 0:
                self.snippets.append(" ".join("".join(self._parts).split()))
                self._parts = None

    def handle_data(self, data: str) -> None:
        if self._parts is not None:
            self._parts.append(data)


def parse_duckduckgo_html(html: str) -> list[SearchResult]:
    """Estrae titoli, URL e snippet dai risultati HTML di DuckDuckGo."""
    titles = _DuckDuckGoParser()
    titles.feed(html)
    titles.close()
    snippets = _SnippetParser()
    snippets.feed(html)
    snippets.close()
    titles.attach_snippets(snippets.snippets)
    return titles.results


def _unwrap_duckduckgo(href: str) -> str:
    if not href:
        return ""
    if href.startswith("//"):
        href = "https:" + href
    parts = urlsplit(href)
    if parts.netloc.endswith("duckduckgo.com") and parts.path.startswith("/l/"):
        target = parse_qs(parts.query).get("uddg")
        if target:
            return target[0]
    if parts.scheme in {"http", "https"}:
        return href
    return ""


def dedupe_results(
    results: Sequence[SearchResult], *, limit: int | None = None
) -> list[SearchResult]:
    """Rimuove duplicati per URL canonico, scartando indirizzi non http(s)."""
    seen: set[str] = set()
    unique: list[SearchResult] = []
    for result in results:
        parts = urlsplit(result.url)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            continue
        key = normalize_url(result.url)
        if key in seen:
            continue
        seen.add(key)
        unique.append(
            SearchResult(
                title=result.title,
                url=result.url,
                snippet=result.snippet,
                rank=len(unique) + 1,
                provider=result.provider,
            )
        )
        if limit is not None and len(unique) >= limit:
            break
    return unique


class DuckDuckGoProvider:
    name = "duckduckgo"

    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.client = client
        self.timeout = timeout

    async def search(self, query: str, *, limit: int = 5) -> list[SearchResult]:
        text = " ".join((query or "").split())
        if not text:
            return []
        headers = {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) BookConsultant/0.1",
            "Accept": "text/html",
        }
        try:
            if self.client is not None:
                response = await self.client.get(
                    DUCKDUCKGO_HTML,
                    params={"q": text},
                    headers=headers,
                    timeout=self.timeout,
                    follow_redirects=True,
                )
            else:
                async with httpx.AsyncClient() as client:
                    response = await client.get(
                        DUCKDUCKGO_HTML,
                        params={"q": text},
                        headers=headers,
                        timeout=self.timeout,
                        follow_redirects=True,
                    )
        except httpx.HTTPError as exc:
            raise SearchError("Ricerca web non raggiungibile") from exc
        if response.status_code >= 400:
            raise SearchError(
                f"Il provider di ricerca ha risposto {response.status_code}"
            )
        results = dedupe_results(
            parse_duckduckgo_html(response.text),
            limit=max(1, min(limit, MAX_RESULTS)),
        )
        return results


class ResearchSearch:
    """Combina più provider e più query, deduplicando i risultati."""

    def __init__(
        self,
        providers: Sequence[SearchProvider],
        *,
        max_results: int = 5,
    ) -> None:
        self.providers = tuple(providers)
        self.max_results = max(1, min(max_results, MAX_RESULTS))

    async def search(self, query: str, *, limit: int | None = None) -> list[SearchResult]:
        wanted = limit or self.max_results
        collected: list[SearchResult] = []
        errors: list[str] = []
        for provider in self.providers:
            try:
                collected.extend(
                    await provider.search(query, limit=wanted)
                )
            except SearchError as exc:
                errors.append(str(exc))
        results = dedupe_results(collected, limit=wanted)
        if not results and errors:
            raise SearchError("; ".join(dict.fromkeys(errors)))
        return results

    async def search_many(
        self, queries: Sequence[str], *, limit: int | None = None
    ) -> list[SearchResult]:
        wanted = limit or self.max_results
        collected: list[SearchResult] = []
        errors: list[str] = []
        for query in queries:
            if not query.strip():
                continue
            try:
                collected.extend(await self.search(query, limit=wanted))
            except SearchError as exc:
                errors.append(str(exc))
        results = dedupe_results(collected, limit=wanted)
        if not results and errors:
            raise SearchError("; ".join(dict.fromkeys(errors)))
        return results


__all__ = [
    "DUCKDUCKGO_HTML",
    "DuckDuckGoProvider",
    "MAX_RESULTS",
    "ResearchSearch",
    "SearchError",
    "SearchProvider",
    "SearchResult",
    "dedupe_results",
    "parse_duckduckgo_html",
]
