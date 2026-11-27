from __future__ import annotations

import hashlib

import httpx
import pytest

from book_consultant.research.fetch import (
    FetchError,
    WebFetcher,
    html_to_text,
    parse_robots,
    robots_allows,
)
from book_consultant.research.notes import (
    Citation,
    NoteError,
    ResearchNote,
    note_from_action,
)
from book_consultant.research.search import (
    DuckDuckGoProvider,
    dedupe_results,
    parse_duckduckgo_html,
)

PUBLIC = ("93.184.216.34",)


def _resolver(host: str, port: int):
    return PUBLIC


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _html(body: str, *, mime: str = "text/html; charset=utf-8") -> httpx.Response:
    return httpx.Response(200, headers={"content-type": mime}, text=body)


# --- HTML → testo ---------------------------------------------------------


def test_html_to_text_keeps_readable_text_and_drops_scripts():
    html = """
    <html><head><title> Il   titolo </title>
    <style>body{color:red}</style>
    <script>alert('x')</script></head>
    <body onload="evil()">
      <h1>Introduzione</h1>
      <p>Ciao <b>mondo</b> &amp; amici.</p>
      <ul><li>Primo</li><li>Secondo</li></ul>
      <noscript>nascondi</noscript>
    </body></html>
    """
    title, text = html_to_text(html)

    assert title == "Il titolo"
    assert "Introduzione" in text
    assert "Ciao mondo & amici." in text
    assert "- Primo" in text
    assert "alert" not in text
    assert "color:red" not in text
    assert "nascondi" not in text
    assert "onload" not in text


def test_html_to_text_survives_malformed_markup():
    _title, text = html_to_text("<p>uno <div>due <span>tre")
    assert "uno" in text and "tre" in text


# --- robots.txt -----------------------------------------------------------


def test_robots_picks_specific_group_and_longest_rule():
    text = """
    User-agent: *
    Disallow: /private
    Allow: /private/pubblico

    User-agent: BookConsultant
    Disallow: /admin
    Allow: /admin/lettura
    """
    rules = parse_robots(text, "BookConsultant/0.1 (+assistente)")
    assert robots_allows("/pagina", rules)
    assert not robots_allows("/admin", rules)
    assert robots_allows("/admin/lettura", rules)
    assert robots_allows("/private", rules)


def test_robots_falls_back_to_wildcard():
    rules = parse_robots("User-agent: *\nDisallow: /\n", "AltroBot/1.0")
    assert not robots_allows("/qualsiasi", rules)


# --- fetch ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_fetch_extracts_title_text_and_hash():
    body = (
        "<html><head><title>Esempio</title></head>"
        "<body><h1>Salve</h1><p>Testo di prova.</p>"
        "<script>alert('no')</script></body></html>"
    )
    async with _client(lambda request: _html(body)) as client:
        fetcher = WebFetcher(client=client, resolver=_resolver, respect_robots=False)
        page = await fetcher.fetch("https://example.com/")

    assert page.title == "Esempio"
    assert "Testo di prova." in page.text
    assert "alert" not in page.text
    assert page.status == 200
    assert len(page.sha256) == 64
    assert page.sha256 == hashlib.sha256(body.encode()).hexdigest()
    assert page.url == "https://example.com/"


@pytest.mark.asyncio
async def test_fetch_follows_public_redirect_and_revalidates_private_one():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/start":
            return httpx.Response(301, headers={"location": "https://example.com/final"})
        return _html("<title>Fine</title><p>Arrivato.</p>")

    async with _client(handler) as client:
        fetcher = WebFetcher(client=client, resolver=_resolver, respect_robots=False)
        page = await fetcher.fetch("https://example.com/start")
        assert page.url == "https://example.com/final"
        assert "Arrivato." in page.text

    def private(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://127.0.0.1/secret"})

    async with _client(private) as client:
        fetcher = WebFetcher(client=client, resolver=_resolver, respect_robots=False)
        with pytest.raises(FetchError, match="non pubblico"):
            await fetcher.fetch("https://example.com/")


@pytest.mark.asyncio
async def test_fetch_rejects_errors_unsupported_types_and_truncates():
    def not_found(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    async with _client(not_found) as client:
        fetcher = WebFetcher(client=client, resolver=_resolver, respect_robots=False)
        with pytest.raises(FetchError, match="404"):
            await fetcher.fetch("https://example.com/")

    async with _client(lambda request: _html("%PDF-1.7", mime="application/pdf")) as client:
        fetcher = WebFetcher(client=client, resolver=_resolver, respect_robots=False)
        with pytest.raises(FetchError, match="non supportato"):
            await fetcher.fetch("https://example.com/doc.pdf")

    long_body = "x" * 5000
    async with _client(lambda request: _html(long_body, mime="text/plain")) as client:
        fetcher = WebFetcher(
            client=client,
            resolver=_resolver,
            respect_robots=False,
            max_bytes=100,
        )
        page = await fetcher.fetch("https://example.com/")
        assert page.truncated is True
        assert page.byte_size == 100


@pytest.mark.asyncio
async def test_fetch_respects_robots():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return _html("User-agent: *\nDisallow: /privato\n", mime="text/plain")
        return _html("<title>Pagina</title><p>contenuto</p>")

    async with _client(handler) as client:
        fetcher = WebFetcher(client=client, resolver=_resolver)
        with pytest.raises(FetchError, match="robots"):
            await fetcher.fetch("https://example.com/privato")
        page = await fetcher.fetch("https://example.com/pubblico")
        assert "contenuto" in page.text

    assert calls.count("/robots.txt") == 1


@pytest.mark.asyncio
async def test_missing_robots_allows_and_server_error_blocks():
    def missing(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return _html("<title>Ok</title><p>pagina</p>")

    async with _client(missing) as client:
        fetcher = WebFetcher(client=client, resolver=_resolver)
        page = await fetcher.fetch("https://example.com/")
        assert "pagina" in page.text

    def broken(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(503)
        return _html("<title>No</title><p>pagina</p>")

    async with _client(broken) as client:
        fetcher = WebFetcher(client=client, resolver=_resolver)
        with pytest.raises(FetchError, match="robots"):
            await fetcher.fetch("https://example.com/")


# --- search ---------------------------------------------------------------

DDG_HTML = (
    '<div class="result">'
    '<a class="result__a" href="//duckduckgo.com/l/?uddg='
    'https%3A%2F%2Fexample.com%2Funo">Primo <b>risultato</b></a>'
    '<a class="result__snippet">Estratto <b>del</b> primo.</a>'
    "</div>"
    '<div class="result">'
    '<a class="result__a" href="https://example.com/uno">Duplicato</a>'
    '<a class="result__snippet">Stesso URL.</a>'
    "</div>"
    '<div class="result">'
    '<a class="result__a" href="https://example.org/due">Secondo</a>'
    '<a class="result__snippet">Estratto due.</a>'
    "</div>"
    '<div class="result">'
    '<a class="result__a" href="javascript:alert(1)">Ostile</a>'
    '<a class="result__snippet">Scartare.</a>'
    "</div>"
)


def test_parse_and_dedupe_duckduckgo_results():
    results = parse_duckduckgo_html(DDG_HTML)
    assert len(results) == 3
    assert results[0].title == "Primo risultato"
    assert results[0].url == "https://example.com/uno"
    assert results[0].snippet == "Estratto del primo."

    unique = dedupe_results(results)
    assert [result.url for result in unique] == [
        "https://example.com/uno",
        "https://example.org/due",
    ]
    assert all(result.url.startswith("http") for result in unique)
    assert [result.rank for result in unique] == [1, 2]


@pytest.mark.asyncio
async def test_duckduckgo_provider_uses_html_endpoint():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return _html(DDG_HTML)

    async with _client(handler) as client:
        provider = DuckDuckGoProvider(client=client)
        results = await provider.search("libri", limit=2)

    assert seen and "q=libri" in seen[0].replace("%20", "+").replace("+", " ")
    assert results[0].url == "https://example.com/uno"
    assert len(results) <= 2


# --- note -----------------------------------------------------------------


def _note(**overrides) -> ResearchNote:
    citation = Citation(title="Fonte", url="https://example.com/doc", excerpt="Estratto")
    values = {
        "title": "Nota",
        "abstract": "Sintesi",
        "key_points": ("Punto uno",),
        "citations": (citation,),
    }
    values.update(overrides)
    return ResearchNote(**values)


def test_note_validation_and_markdown():
    note = _note()
    note.validate()
    markdown = note.markdown()

    assert markdown.startswith("# Nota")
    assert "[Fonte](https://example.com/doc)" in markdown
    assert "## Punti chiave" in markdown
    assert "Fonte" in [item["title"] for item in note.metadata()["citations"]]


@pytest.mark.parametrize(
    "citation",
    [
        Citation(title="Senza fonte"),
        Citation(title="Schema", url="javascript:alert(1)"),
        Citation(title="Pagina", source_id="source_1", page=0),
    ],
)
def test_invalid_citations_are_rejected(citation):
    with pytest.raises(NoteError):
        citation.validate()


def test_citation_title_is_optional_and_url_is_the_label():
    citation = Citation(title="", url="https://example.com/doc")
    citation.validate()
    note = _note(citations=(citation,))

    assert "[https://example.com/doc](https://example.com/doc)" in note.markdown()


def test_note_requires_citations_and_note_from_action_parses():
    with pytest.raises(NoteError):
        _note(citations=()).validate()

    note = note_from_action(
        {
            "title": "Nota",
            "abstract": "Sintesi",
            "key_points": ["uno", ""],
            "citations": [
                {
                    "title": "PDF",
                    "source_id": "source_1",
                    "page": 3,
                    "excerpt": "estratto",
                }
            ],
            "query": "tema",
        },
        model="fake/model",
    )
    assert note.key_points == ("uno",)
    assert note.citations[0].page == 3
    assert note.model == "fake/model"
