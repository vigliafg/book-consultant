from __future__ import annotations

import json
import sqlite3
import tempfile
import zlib

from spikes.snapshot_bench import (
    decode_snapshot,
    encode_snapshot,
    make_document,
    run,
)


def test_document_is_deterministic() -> None:
    assert make_document(pages=5) == make_document(pages=5)


def test_snapshot_roundtrip() -> None:
    document = make_document(pages=5)
    blob = encode_snapshot(document)
    assert decode_snapshot(blob) == document
    assert len(blob) < len(json.dumps(document, separators=(",", ":")).encode())


def test_snapshot_is_valid_zlib() -> None:
    blob = encode_snapshot(make_document(pages=3))
    assert zlib.decompress(blob)


def test_sqlite_blob_roundtrip() -> None:
    document = make_document(pages=3)
    blob = encode_snapshot(document)
    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        conn = sqlite3.connect(tmp.name)
        conn.execute("CREATE TABLE revisions (snapshot BLOB)")
        conn.execute("INSERT INTO revisions VALUES (?)", (blob,))
        conn.commit()
        stored = conn.execute("SELECT snapshot FROM revisions").fetchone()[0]
        conn.close()
    assert decode_snapshot(stored) == document


def test_300_page_benchmark_thresholds() -> None:
    result = run(pages=300, words_per_page=100)
    assert result["pages"] == 300
    assert result["thresholds"]["compressed_lt_1mb"] is True
    assert result["thresholds"]["restore_lt_500ms"] is True
