"""Benchmark del versioning su un documento sintetico di ~300 pagine.

Misura: snapshot in memoria, compressione zlib, scrittura revisione,
ripristino, dimensione del database. Uso: python tools/bench_versioning.py
"""

from __future__ import annotations

import statistics
import tempfile
import time
from pathlib import Path

from book_consultant.db import open_database
from book_consultant.repo import Repositories
from book_consultant.versioning import (
    VersioningService,
    database_size,
    decode_snapshot,
    encode_snapshot,
)

SECTIONS = 50
BLOCKS_PER_SECTION = 30
PARAGRAPH = (
    "Il versioning live conserva il testo durevole e una cronologia leggera. "
    "Ogni paragrafo resta in Markdown, senza HTML interno. "
)
TARGET_PAGES = 300


def _build(conn) -> tuple[str, str]:
    repos = Repositories.from_connection(conn)
    project = repos.projects.create("Benchmark")
    document = repos.documents.create(project.id, "Documento lungo")
    body = PARAGRAPH * 3
    for index in range(SECTIONS):
        section = repos.sections.create(document.id, f"Capitolo {index + 1}")
        for _ in range(BLOCKS_PER_SECTION):
            repos.blocks.create(document.id, section.id, "paragraph", body)
    return document.id, project.id


def _ms(seconds: float) -> str:
    return f"{seconds * 1000:.1f} ms"


def main() -> int:
    workdir = Path(tempfile.mkdtemp(prefix="book-consultant-bench-"))
    db_path = workdir / "bench.db"
    conn = open_database(db_path)
    try:
        started = time.perf_counter()
        document_id, _ = _build(conn)
        build = time.perf_counter() - started
        blocks = conn.execute(
            "SELECT COUNT(*) FROM blocks WHERE document_id = ? AND deleted = 0",
            (document_id,),
        ).fetchone()[0]
        characters = conn.execute(
            "SELECT COALESCE(SUM(length(text)), 0) FROM blocks WHERE document_id = ?",
            (document_id,),
        ).fetchone()[0]
        pages = characters / 1800

        service = VersioningService(conn)
        snapshot_times = []
        encode_times = []
        decode_times = []
        state = None
        blob = b""
        for _ in range(5):
            started = time.perf_counter()
            state = service.snapshot_state(document_id)
            snapshot_times.append(time.perf_counter() - started)
            started = time.perf_counter()
            blob = encode_snapshot(state)
            encode_times.append(time.perf_counter() - started)
            started = time.perf_counter()
            decode_snapshot(blob)
            decode_times.append(time.perf_counter() - started)

        started = time.perf_counter()
        revision = service.checkpoint(document_id, summary="benchmark")
        checkpoint = time.perf_counter() - started

        started = time.perf_counter()
        service.restore(document_id, revision.id)
        restore = time.perf_counter() - started

        size = database_size(conn)
        revision_bytes = conn.execute(
            "SELECT COALESCE(SUM(length(snapshot)), 0) FROM revisions"
        ).fetchone()[0]

        print(f"documento: {blocks} blocchi, {characters} caratteri (~{pages:.0f} pagine)")
        print(f"costruzione fixture: {build * 1000:.0f} ms")
        print(f"snapshot in memoria: {_ms(statistics.median(snapshot_times))}")
        print(f"compressione zlib: {_ms(statistics.median(encode_times))}")
        print(f"decompressione + parse: {_ms(statistics.median(decode_times))}")
        print(f"snapshot compresso: {len(blob) / 1024:.1f} KB")
        print(f"checkpoint (snapshot + commit): {_ms(checkpoint)}")
        print(f"restore completo: {_ms(restore)}")
        print(f"revisioni in DB: {service.repos.revisions.count(document_id)}")
        print(f"byte di revisioni: {revision_bytes / 1024:.1f} KB")
        print(f"database: {size / 1024 / 1024:.2f} MB")
        print(f"file: {db_path}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
