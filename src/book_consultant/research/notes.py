"""Note di ricerca: citazioni verificabili e Markdown pronto per Sorgenti."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .safety import UnsafeURLError, validate_url

MAX_TITLE = 300
MAX_ABSTRACT = 4000
MAX_KEY_POINTS = 12
MAX_CITATIONS = 20
MAX_EXCERPT = 600


class NoteError(ValueError):
    """Nota di ricerca non valida."""


@dataclass(frozen=True)
class Citation:
    title: str
    url: str = ""
    source_id: str = ""
    page: int | None = None
    excerpt: str = ""
    accessed_at: str = ""

    def as_metadata(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "url": self.url,
            "source_id": self.source_id,
            "page": self.page,
            "excerpt": self.excerpt,
            "accessed_at": self.accessed_at,
        }

    def label(self) -> str:
        name = self.title.strip() or self.url or self.source_id
        parts = [name]
        if self.page is not None:
            parts.append(f"pag. {self.page}")
        elif self.url:
            parts.append(self.url)
        elif self.source_id:
            parts.append(self.source_id)
        return " — ".join(dict.fromkeys(parts))

    def validate(self, *, check_dns: bool = False) -> None:
        title = self.title.strip()
        if len(title) > MAX_TITLE:
            raise NoteError("Titolo della citazione troppo lungo")
        if len(self.excerpt) > MAX_EXCERPT:
            raise NoteError("Estratto della citazione troppo lungo")
        if self.page is not None and self.page < 1:
            raise NoteError("La pagina della citazione deve essere positiva")
        if not self.url and not self.source_id:
            raise NoteError(
                "Ogni citazione deve indicare un URL oppure una fonte del progetto"
            )
        if self.url:
            try:
                validate_url(self.url) if check_dns else _validate_url_shape(
                    self.url
                )
            except UnsafeURLError as exc:
                raise NoteError(str(exc)) from exc


@dataclass(frozen=True)
class ResearchNote:
    title: str
    abstract: str
    key_points: tuple[str, ...] = ()
    citations: tuple[Citation, ...] = ()
    query: str = ""
    model: str = ""
    created_at: str = field(default="")

    def validate(self, *, check_dns: bool = False) -> None:
        title = self.title.strip()
        abstract = self.abstract.strip()
        if not title:
            raise NoteError("La nota deve avere un titolo")
        if len(title) > MAX_TITLE:
            raise NoteError("Titolo della nota troppo lungo")
        if not abstract:
            raise NoteError("La nota deve avere un abstract")
        if len(abstract) > MAX_ABSTRACT:
            raise NoteError("Abstract troppo lungo")
        if len(self.key_points) > MAX_KEY_POINTS:
            raise NoteError("Troppi punti chiave")
        if not self.citations:
            raise NoteError("La nota deve citare almeno una fonte")
        if len(self.citations) > MAX_CITATIONS:
            raise NoteError("Troppe citazioni")
        for citation in self.citations:
            citation.validate(check_dns=check_dns)

    def markdown(self) -> str:
        lines = [f"# {self.title.strip()}", "", self.abstract.strip()]
        if self.key_points:
            lines.extend(["", "## Punti chiave", ""])
            lines.extend(f"- {point.strip()}" for point in self.key_points)
        lines.extend(["", "## Citazioni", ""])
        for index, citation in enumerate(self.citations, 1):
            name = citation.title.strip() or citation.url or citation.source_id
            entry = f"{index}. {name}"
            if citation.url:
                entry = f"{index}. [{name}]({citation.url})"
            if citation.page is not None:
                entry += f" — pag. {citation.page}"
            if citation.excerpt:
                entry += f": «{citation.excerpt.strip()}»"
            lines.append(entry)
        if self.query:
            lines.extend(["", f"Query: {self.query}"])
        return "\n".join(lines).strip() + "\n"

    def metadata(self) -> dict[str, Any]:
        return {
            "abstract": self.abstract.strip(),
            "key_points": [point.strip() for point in self.key_points],
            "citations": [citation.as_metadata() for citation in self.citations],
            "query": self.query,
            "model": self.model,
            "created_at": self.created_at,
        }


def note_from_action(args: dict[str, Any], *, model: str = "") -> ResearchNote:
    """Costruisce la nota dagli argomenti di ``research.note``."""
    raw_points = args.get("key_points") or []
    points = tuple(
        str(item).strip() for item in raw_points if str(item).strip()
    )
    citations: list[Citation] = []
    for item in args.get("citations") or []:
        if not isinstance(item, dict):
            continue
        page = item.get("page")
        citations.append(
            Citation(
                title=str(item.get("title") or "").strip(),
                url=str(item.get("url") or "").strip(),
                source_id=str(item.get("source_id") or "").strip(),
                page=int(page) if isinstance(page, int) else None,
                excerpt=str(item.get("excerpt") or "").strip(),
                accessed_at=str(item.get("accessed_at") or "").strip(),
            )
        )
    return ResearchNote(
        title=str(args.get("title") or "").strip(),
        abstract=str(args.get("abstract") or "").strip(),
        key_points=points,
        citations=tuple(citations),
        query=str(args.get("query") or "").strip(),
        model=model,
    )


def _validate_url_shape(url: str) -> None:
    """Controllo locale dell'URL: niente rete durante la proposta."""
    text = url.strip()
    if not text or any(char in text for char in " \t\r\n"):
        raise UnsafeURLError("URL non valido")
    lowered = text.lower()
    if not (lowered.startswith("http://") or lowered.startswith("https://")):
        raise UnsafeURLError("Solo URL http e https sono ammessi")
    host = lowered.split("://", 1)[1].split("/", 1)[0]
    if not host or "@" in host:
        raise UnsafeURLError("URL non valido")


__all__ = [
    "Citation",
    "MAX_CITATIONS",
    "NoteError",
    "ResearchNote",
    "note_from_action",
]
