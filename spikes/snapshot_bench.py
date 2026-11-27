"""Benchmark di uno snapshot compresso per un documento di 300 pagine.

Misura:
- dimensione JSON raw e compressa con zlib;
- tempo di codifica e decodifica;
- round-trip su SQLite (BLOB) con WAL.

Uso:
    python -m spikes.snapshot_bench [--pages 300] [--words-per-page 300]
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import statistics
import tempfile
import time
import zlib
from typing import Any


def make_document(pages: int = 300, words_per_page: int = 300, seed: int = 42) -> dict[str, Any]:
    """Documento sintetico ma realistico: titoli, paragrafi, tabelle, immagini."""
    import random

    rng = random.Random(seed)
    vocab = (
        "capitolo sezione paragrafo autore libro testo struttura revisione editor "
        "ricerca fonte citazione immagine tabella diagramma capitolo nota indice "
        "documento progetto versione bozza parola frase periodo capitolo lettore "
        "contenuto capitolo storia argomento analisi sintesi dettaglio esempio"
    ).split()
    sections: list[dict[str, Any]] = []
    total_pages = 0
    section_index = 0
    while total_pages < pages:
        section_index += 1
        blocks: list[dict[str, Any]] = [
            {"type": "heading", "level": 2, "text": f"Capitolo {section_index}"}
        ]
        page_in_section = 0
        while page_in_section < 10 and total_pages < pages:
            paragraph_words = max(80, words_per_page // 3)
            text = " ".join(rng.choice(vocab) for _ in range(paragraph_words))
            blocks.append({"type": "paragraph", "text": text.capitalize() + "."})
            blocks.append(
                {
                    "type": "table",
                    "rows": [
                        ["Voce", "Valore"],
                        ["Parole", str(paragraph_words)],
                        ["Pagina", str(total_pages + 1)],
                    ],
                }
            )
            blocks.append(
                {
                    "type": "image",
                    "asset": f"assets/fig-{section_index}-{page_in_section}.png",
                    "caption": f"Figura {section_index}.{page_in_section}",
                }
            )
            page_in_section += 1
            total_pages += 1
        sections.append({"id": f"s{section_index}", "title": f"Capitolo {section_index}", "blocks": blocks})
    return {
        "schema_version": 1,
        "document": {"id": "doc-spike", "title": "Documento sintetico 300 pagine", "rev": 1},
        "sections": sections,
    }


def encode_snapshot(document: dict[str, Any], level: int = 6) -> bytes:
    raw = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return zlib.compress(raw, level)


def decode_snapshot(blob: bytes) -> dict[str, Any]:
    return json.loads(zlib.decompress(blob).decode("utf-8"))


def sqlite_roundtrip(blob: bytes) -> dict[str, float]:
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "spike.db")
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            "CREATE TABLE revisions (id INTEGER PRIMARY KEY, created_at TEXT, snapshot BLOB)"
        )
        conn.execute(
            "INSERT INTO revisions (created_at, snapshot) VALUES (?, ?)",
            ("2026-11-27T00:00:00Z", blob),
        )
        conn.commit()

        t0 = time.perf_counter()
        stored = conn.execute("SELECT snapshot FROM revisions WHERE id = 1").fetchone()[0]
        read_ms = (time.perf_counter() - t0) * 1000

        t0 = time.perf_counter()
        restored = decode_snapshot(stored)
        decode_ms = (time.perf_counter() - t0) * 1000
        conn.close()

    return {
        "read_ms": round(read_ms, 2),
        "decode_ms": round(decode_ms, 2),
        "sections": len(restored["sections"]),
    }


def run(pages: int = 300, words_per_page: int = 300) -> dict[str, Any]:
    t0 = time.perf_counter()
    document = make_document(pages=pages, words_per_page=words_per_page)
    build_ms = (time.perf_counter() - t0) * 1000

    raw = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    encode_times = []
    for _ in range(5):
        t0 = time.perf_counter()
        blob = encode_snapshot(document)
        encode_times.append((time.perf_counter() - t0) * 1000)

    decode_times = []
    for _ in range(5):
        t0 = time.perf_counter()
        restored = decode_snapshot(blob)
        decode_times.append((time.perf_counter() - t0) * 1000)

    assert restored == document
    sqlite_result = sqlite_roundtrip(blob)

    blocks = sum(len(s["blocks"]) for s in document["sections"])
    return {
        "pages": pages,
        "words_per_page": words_per_page,
        "sections": len(document["sections"]),
        "blocks": blocks,
        "raw_bytes": len(raw),
        "compressed_bytes": len(blob),
        "compression_ratio": round(len(raw) / len(blob), 2),
        "build_ms": round(build_ms, 2),
        "encode_ms_median": round(statistics.median(encode_times), 2),
        "decode_ms_median": round(statistics.median(decode_times), 2),
        **sqlite_result,
        "thresholds": {
            "compressed_lt_1mb": len(blob) < 1_000_000,
            "restore_lt_500ms": sqlite_result["decode_ms"] < 500,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=300)
    parser.add_argument("--words-per-page", type=int, default=300)
    args = parser.parse_args()
    result = run(args.pages, args.words_per_page)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
