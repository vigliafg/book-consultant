"""Ricerca web: guardie SSRF, fetch, provider di ricerca, note e citazioni.

Il pacchetto non dipende da Flet. La rete esiste solo in ``fetch`` e
``search``; guardie, parsing, note e citazioni sono funzioni pure e si testano
senza connessione.
"""

from __future__ import annotations

from .fetch import FetchedPage, FetchError, WebFetcher, html_to_text
from .notes import Citation, ResearchNote, note_from_action
from .pdf_pages import extract_page, pages_from_text
from .runtime import READ_TOOLS, ResearchRuntime, ToolResult
from .safety import UnsafeURLError, normalize_url, validate_url
from .search import (
    DuckDuckGoProvider,
    ResearchSearch,
    SearchError,
    SearchResult,
    dedupe_results,
    parse_duckduckgo_html,
)

__all__ = [
    "READ_TOOLS",
    "Citation",
    "DuckDuckGoProvider",
    "FetchedPage",
    "FetchError",
    "ResearchNote",
    "ResearchRuntime",
    "ResearchSearch",
    "SearchError",
    "SearchResult",
    "ToolResult",
    "UnsafeURLError",
    "WebFetcher",
    "dedupe_results",
    "extract_page",
    "html_to_text",
    "normalize_url",
    "note_from_action",
    "pages_from_text",
    "parse_duckduckgo_html",
    "validate_url",
]
