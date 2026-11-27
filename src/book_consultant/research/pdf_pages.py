"""Pagine nei testi importati: i marcatori ``[Pagina n]`` già presenti.

L'import PDF scrive i marcatori nel testo estratto; qui si leggono per
attribuire una citazione alla pagina giusta senza cambiare i testi esistenti.
"""

from __future__ import annotations

import re

_PAGE_MARKER = re.compile(r"^\[Pagina (\d+)\]\s*$", re.MULTILINE)


def pages_from_text(text: str) -> dict[int, str]:
    """Mappa pagina → testo. Vuota se il documento non ha marcatori."""
    matches = list(_PAGE_MARKER.finditer(text or ""))
    if not matches:
        return {}
    pages: dict[int, str] = {}
    for index, match in enumerate(matches):
        number = int(match.group(1))
        start = match.end()
        end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(text)
        )
        body = text[start:end].strip()
        previous = pages.get(number)
        pages[number] = f"{previous}\n\n{body}" if previous else body
    return pages


def extract_page(text: str, page: int) -> str | None:
    """Testo della pagina richiesta, ``None`` se il marcatore non esiste."""
    if page < 1:
        return None
    return pages_from_text(text).get(page)


def page_of_offset(text: str, offset: int) -> int | None:
    """Pagina che contiene un offset di carattere, se i marcatori esistono."""
    matches = list(_PAGE_MARKER.finditer(text or ""))
    if not matches:
        return None
    current = int(matches[0].group(1))
    for match in matches:
        if match.start() > offset:
            break
        current = int(match.group(1))
    return current


__all__ = ["extract_page", "page_of_offset", "pages_from_text"]
