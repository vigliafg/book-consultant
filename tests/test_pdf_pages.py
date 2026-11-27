from __future__ import annotations

from book_consultant.research.pdf_pages import (
    extract_page,
    page_of_offset,
    pages_from_text,
)

TEXT = """[Pagina 1]
Introduzione al tema.

[Pagina 2]
Secondo capitolo con i dettagli.

[Pagina 3]
Conclusioni.
"""


def test_pages_are_read_from_markers():
    pages = pages_from_text(TEXT)

    assert sorted(pages) == [1, 2, 3]
    assert pages[1] == "Introduzione al tema."
    assert "dettagli" in pages[2]


def test_extract_page_and_missing_page():
    assert extract_page(TEXT, 2) == "Secondo capitolo con i dettagli."
    assert extract_page(TEXT, 9) is None
    assert extract_page(TEXT, 0) is None


def test_text_without_markers_has_no_pages():
    assert pages_from_text("Solo testo senza pagine.") == {}
    assert extract_page("Solo testo.", 1) is None


def test_page_of_offset():
    offset = TEXT.index("Conclusioni")
    assert page_of_offset(TEXT, offset) == 3
    assert page_of_offset(TEXT, 0) == 1
    assert page_of_offset("senza marcatori", 3) is None
