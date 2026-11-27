"""Sonda di import: misura `markitdown` e `pypdf` su documenti reali.

Non salva né stampa il contenuto dei documenti: solo metriche e un'anteprima
breve. I testi estratti restano in memoria durante l'esecuzione.

Uso:
    python -m spikes.import_probe file1.pdf file2.pdf file3.docx
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import time
from pathlib import Path
from typing import Any

logging.getLogger("pypdf").setLevel(logging.ERROR)


def _headings(markdown: str) -> list[str]:
    return re.findall(r"^#{1,6}\s+\S.*$", markdown, flags=re.MULTILINE)


def heading_candidates(text: str) -> list[str]:
    """Euristiche per l'import PDF: markitdown non emette heading strutturati."""
    candidates: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or len(line) > 90:
            continue
        letters = [c for c in line if c.isalpha()]
        if not letters:
            continue
        upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
        numbered = re.match(r"^(\d+(\.\d+)*|[IVXLC]+\.)\s+\S", line)
        if numbered or (upper_ratio > 0.8 and len(line.split()) >= 2):
            candidates.append(line[:90])
    return candidates


def probe_markitdown(path: Path) -> dict[str, Any]:
    from markitdown import MarkItDown

    converter = MarkItDown()
    t0 = time.perf_counter()
    result = converter.convert(str(path))
    elapsed_ms = (time.perf_counter() - t0) * 1000
    text = result.text_content or ""
    headings = _headings(text)
    return {
        "name": path.name,
        "suffix": path.suffix.lower(),
        "bytes": path.stat().st_size,
        "conversion_ms": round(elapsed_ms, 2),
        "chars": len(text),
        "words": len(text.split()),
        "headings": len(headings),
        "heading_samples": headings[:5],
        "markdown_tables": len(re.findall(r"^\|.+\|$", text, flags=re.MULTILINE)),
        "preview": text[:300].replace("\n", " "),
    }


def probe_pdf_pages(path: Path) -> dict[str, Any]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception as exc:  # pragma: no cover - dipende dal PDF
            pages.append("")
            pages[-1] = f"__ERROR__ {exc}"
    non_empty = [p for p in pages if p.strip() and not p.startswith("__ERROR__")]
    errors = [p for p in pages if p.startswith("__ERROR__")]
    total_chars = sum(len(p) for p in non_empty)
    return {
        "pages": len(pages),
        "non_empty_pages": len(non_empty),
        "empty_pages": len(pages) - len(non_empty),
        "error_pages": len(errors),
        "chars_per_page": round(total_chars / max(1, len(non_empty)), 1),
        "total_chars": total_chars,
        "needs_ocr": len(non_empty) < max(1, len(pages) // 2),
    }


def probe(path: Path) -> dict[str, Any]:
    result: dict[str, Any] = {"file": str(path)}
    result.update(probe_markitdown(path))
    if path.suffix.lower() == ".pdf":
        result["pdf"] = probe_pdf_pages(path)
        from pypdf import PdfReader

        text = "\n".join((page.extract_text() or "") for page in PdfReader(str(path)).pages)
        candidates = heading_candidates(text)
        result["pdf"]["heading_candidates"] = len(candidates)
        result["pdf"]["heading_samples"] = candidates[:5]
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    results = [probe(path) for path in args.files]
    report = {
        "files": results,
        "thresholds": {
            "acceptable_documents": sum(
                1 for r in results if r["words"] >= 200 and r["chars"] > 0
            ),
            "acceptable_at_least_2_of_3": sum(
                1 for r in results if r["words"] >= 200 and r["chars"] > 0
            )
            >= 2,
        },
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
