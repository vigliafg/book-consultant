"""Fetch web con protezioni SSRF, limiti e conversione in testo.

Regole: solo http/https su porte 80/443, ogni redirect rivalidato, niente
credenziali, limite di byte e di tempo, content type esplicito, robots.txt
rispettato. L'HTML non viene mai eseguito né mostrato: si estrae solo testo.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

from ..db.schema import now_iso
from .safety import UnsafeURLError, normalize_url, validate_url

REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
ALLOWED_MIME = frozenset(
    {
        "text/html",
        "application/xhtml+xml",
        "text/plain",
        "text/markdown",
        "application/xml",
        "text/xml",
    }
)
USER_AGENT = (
    "BookConsultant/0.1 (+assistente editoriale; contatto: locale)"
)

_SKIP_TAGS = frozenset(
    {"script", "style", "noscript", "template", "svg", "iframe", "object"}
)
_BLOCK_TAGS = frozenset(
    {
        "p",
        "div",
        "section",
        "article",
        "header",
        "footer",
        "main",
        "aside",
        "nav",
        "table",
        "tr",
        "blockquote",
        "pre",
        "figure",
        "figcaption",
        "form",
        "ul",
        "ol",
        "dl",
        "dt",
        "dd",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
    }
)
_MAX_TEXT_CHARS = 400_000


class FetchError(Exception):
    """Fetch non riuscito, con messaggio già pronto per l'utente."""


@dataclass(frozen=True)
class FetchedPage:
    url: str
    requested_url: str
    title: str
    text: str
    mime: str
    status: int
    byte_size: int
    sha256: str
    fetched_at: str
    truncated: bool = False

    def as_metadata(self) -> dict[str, object]:
        return {
            "url": self.url,
            "title": self.title,
            "mime": self.mime,
            "status": self.status,
            "byte_size": self.byte_size,
            "sha256": self.sha256,
            "fetched_at": self.fetched_at,
            "truncated": self.truncated,
        }


# --- HTML → testo ---------------------------------------------------------


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._title_open = False
        self._skip_depth = 0
        self._chunks: list[str] = []
        self._list_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "title":
            self._title_open = True
        elif tag == "br":
            self._chunks.append("\n")
        elif tag == "li":
            self._chunks.append("\n- ")
        elif tag in {"ul", "ol"}:
            self._list_depth += 1
        elif tag in {"td", "th"}:
            self._chunks.append(" | ")
        elif tag in _BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            if self._skip_depth:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag == "title":
            self._title_open = False
        elif tag in {"ul", "ol"}:
            if self._list_depth:
                self._list_depth -= 1
            self._chunks.append("\n")
        elif tag in _BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._title_open:
            self.title += data
        else:
            self._chunks.append(data)

    def text(self) -> str:
        raw = "".join(self._chunks)
        lines: list[str] = []
        for line in raw.replace("\r", "\n").split("\n"):
            compact = re.sub(r"[ \t\f\v]+", " ", line).strip(" ")
            compact = compact.strip()
            if compact:
                lines.append(compact)
            elif lines and lines[-1] != "":
                lines.append("")
        while lines and lines[-1] == "":
            lines.pop()
        text = "\n".join(lines)
        return text[:_MAX_TEXT_CHARS]


def html_to_text(html: str) -> tuple[str, str]:
    """Titolo e testo leggibile da HTML, senza script, stili o attributi."""
    parser = _TextExtractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # HTML malformato: si tiene ciò che è stato letto
        pass
    title = " ".join(parser.title.split())
    return title, parser.text()


# --- robots.txt -----------------------------------------------------------


@dataclass(frozen=True)
class _Rule:
    allow: bool
    path: str


def parse_robots(text: str, user_agent: str) -> tuple[_Rule, ...]:
    """Regole del gruppo più specifico per lo user agent; ``*`` come fallback."""
    ua = user_agent.lower()
    groups: list[tuple[list[str], list[_Rule]]] = []
    agents: list[str] = []
    rules: list[_Rule] = []
    collecting_agents = False
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        field, value = line.split(":", 1)
        field = field.strip().lower()
        value = value.strip()
        if field == "user-agent":
            if not collecting_agents:
                if agents or rules:
                    groups.append((agents, rules))
                agents, rules = [], []
                collecting_agents = True
            agents.append(value.lower())
        elif field in {"allow", "disallow"} and agents:
            collecting_agents = False
            if value:
                rules.append(_Rule(allow=field == "allow", path=value))
    if agents or rules:
        groups.append((agents, rules))
    best: tuple[int, list[_Rule]] | None = None
    for group_agents, group_rules in groups:
        for agent in group_agents:
            if agent == "*":
                score = 0
            elif agent and agent in ua:
                score = len(agent)
            else:
                continue
            if best is None or score > best[0]:
                best = (score, group_rules)
    return tuple(best[1]) if best else ()


def robots_allows(path: str, rules: Iterable[_Rule]) -> bool:
    """True se il percorso è ammesso: vince la regola più lunga."""
    target = path or "/"
    chosen: _Rule | None = None
    for rule in rules:
        if not target.startswith(rule.path):
            continue
        if chosen is None or len(rule.path) > len(chosen.path) or (
            len(rule.path) == len(chosen.path) and rule.allow
        ):
            chosen = rule
    return chosen is None or chosen.allow


# --- fetcher --------------------------------------------------------------


@dataclass(frozen=True)
class _Raw:
    status: int
    mime: str
    body: bytes = b""
    charset: str = "utf-8"
    location: str | None = None
    truncated: bool = False


class WebFetcher:
    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        resolver=None,
        timeout: float = 10.0,
        max_bytes: int = 2_000_000,
        max_redirects: int = 3,
        max_chars: int = 20_000,
        respect_robots: bool = True,
        user_agent: str = USER_AGENT,
    ) -> None:
        self.client = client
        self.resolver = resolver
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.max_redirects = max_redirects
        self.max_chars = max_chars
        self.respect_robots = respect_robots
        self.user_agent = user_agent
        self._robots: dict[str, tuple[_Rule, ...] | None] = {}

    async def fetch(self, url: str, *, max_chars: int | None = None) -> FetchedPage:
        requested = url.strip()
        current = requested
        for _hop in range(self.max_redirects + 1):
            try:
                validated = validate_url(current, resolver=self.resolver)
            except UnsafeURLError as exc:
                raise FetchError(str(exc)) from exc
            if self.respect_robots and not await self._robots_allows(validated):
                raise FetchError(
                    "Il sito vieta la lettura automatica (robots.txt)"
                )
            raw = await self._send(validated)
            if raw.status in REDIRECT_STATUSES:
                location = (raw.location or "").strip()
                if not location:
                    raise FetchError("Redirect senza destinazione")
                current = httpx.URL(str(validated.url)).join(location).__str__()
                continue
            if raw.status >= 400:
                raise FetchError(f"Il server ha risposto {raw.status}")
            if raw.mime not in ALLOWED_MIME:
                raise FetchError(
                    f"Tipo di contenuto non supportato: {raw.mime or 'sconosciuto'}"
                )
            body = raw.body
            if not body:
                raise FetchError("La pagina è vuota")
            text = body.decode(raw.charset, errors="replace")
            if raw.mime in {"text/html", "application/xhtml+xml"}:
                title, extracted = html_to_text(text)
            else:
                title, extracted = "", text.strip()
            limit = max_chars or self.max_chars
            truncated = raw.truncated or len(extracted) > limit
            if len(extracted) > limit:
                extracted = extracted[:limit].rstrip() + "…"
            if not title:
                title = validated.host
            return FetchedPage(
                url=str(validated.url),
                requested_url=normalize_url(requested),
                title=title,
                text=extracted,
                mime=raw.mime,
                status=raw.status,
                byte_size=len(body),
                sha256=hashlib.sha256(body).hexdigest(),
                fetched_at=now_iso(),
                truncated=truncated,
            )
        raise FetchError("Troppi redirect")

    async def _robots_allows(self, validated) -> bool:
        origin = f"{validated.scheme}://{validated.host}"
        if validated.port not in {80, 443}:
            origin = f"{origin}:{validated.port}"
        if origin not in self._robots:
            self._robots[origin] = await self._load_robots(f"{origin}/robots.txt")
        rules = self._robots[origin]
        if rules is None:
            return False
        path = urlsplit(validated.url).path or "/"
        return robots_allows(path, rules)

    async def _load_robots(self, url: str) -> tuple[_Rule, ...] | None:
        try:
            validated = validate_url(url, resolver=self.resolver)
        except UnsafeURLError:
            return ()
        try:
            raw = await self._send(validated)
        except FetchError:
            return ()
        if raw.status == 404 or 400 <= raw.status < 500:
            return ()
        if raw.status >= 500:
            return None
        if raw.status >= 400:
            return ()
        text = raw.body.decode(raw.charset, errors="replace")
        return parse_robots(text, self.user_agent)

    async def _send(self, validated) -> _Raw:
        client = self.client
        if client is not None:
            return await self._read(client, validated)
        async with httpx.AsyncClient() as owned:
            return await self._read(owned, validated)

    async def _read(self, client: httpx.AsyncClient, validated) -> _Raw:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1",
        }
        try:
            async with client.stream(
                "GET",
                validated.url,
                headers=headers,
                timeout=self.timeout,
                follow_redirects=False,
            ) as response:
                status = response.status_code
                content_type = response.headers.get("content-type", "")
                mime, charset = _split_content_type(content_type)
                if status in REDIRECT_STATUSES:
                    return _Raw(
                        status=status,
                        mime=mime,
                        location=response.headers.get("location", ""),
                    )
                if status >= 400:
                    return _Raw(status=status, mime=mime)
                chunks: list[bytes] = []
                size = 0
                truncated = False
                async for chunk in response.aiter_bytes():
                    remaining = self.max_bytes - size
                    if remaining <= 0:
                        truncated = True
                        break
                    if len(chunk) > remaining:
                        chunks.append(chunk[:remaining])
                        size += remaining
                        truncated = True
                        break
                    chunks.append(chunk)
                    size += len(chunk)
                return _Raw(
                    status=status,
                    mime=mime,
                    body=b"".join(chunks),
                    charset=charset,
                    truncated=truncated,
                )
        except httpx.HTTPError as exc:
            raise FetchError("Errore di rete durante il fetch") from exc
        except TimeoutError as exc:
            raise FetchError("Il sito non ha risposto in tempo") from exc
        except ValueError as exc:
            raise FetchError("URL non valido") from exc


def _split_content_type(value: str) -> tuple[str, str]:
    parts = [part.strip() for part in (value or "").split(";") if part.strip()]
    mime = parts[0].lower() if parts else ""
    charset = "utf-8"
    for part in parts[1:]:
        if part.lower().startswith("charset="):
            charset = part.split("=", 1)[1].strip().strip('"') or "utf-8"
    return mime, charset


__all__ = [
    "FetchError",
    "FetchedPage",
    "USER_AGENT",
    "WebFetcher",
    "html_to_text",
    "parse_robots",
    "robots_allows",
]
