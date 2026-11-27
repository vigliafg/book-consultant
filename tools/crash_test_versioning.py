"""Crash test del versioning: il processo figlio muore prima del flush.

Il figlio apre il database, mette in memoria una modifica e chiama `os._exit`
senza toccare SQLite. Il padre riapre il database e verifica che l'ultimo
testo durevole sia intatto, poi dimostra che un nuovo flush lo aggiorna.

Uso: python tools/crash_test_versioning.py
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from book_consultant.db import open_database
from book_consultant.repo import Repositories
from book_consultant.versioning import VersioningService


def _seed(db_path: str) -> tuple[str, str, str]:
    conn = open_database(db_path)
    try:
        repos = Repositories.from_connection(conn)
        project = repos.projects.create("Crash test")
        document = repos.documents.create(project.id, "Bozza")
        section = repos.sections.create(document.id, "Capitolo")
        block = repos.blocks.create(
            document.id, section.id, "paragraph", "testo durevole"
        )
    finally:
        conn.close()
    return document.id, block.id, project.id


def _run_child(db_path: str, document_id: str, block_id: str) -> None:
    conn = open_database(db_path)
    service = VersioningService(conn)
    service.stage_text(document_id, block_id, "testo perso nel crash")
    os._exit(73)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--db")
    parser.add_argument("--document")
    parser.add_argument("--block")
    args = parser.parse_args()

    if args.child:
        if not (args.db and args.document and args.block):
            parser.error("--child richiede --db, --document e --block")
        _run_child(args.db, args.document, args.block)
        return 0

    workdir = tempfile.mkdtemp(prefix="book-consultant-crash-")
    db_path = str(Path(workdir) / "crash.db")
    document_id, block_id, _ = _seed(db_path)

    child = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "--child",
            "--db",
            db_path,
            "--document",
            document_id,
            "--block",
            block_id,
        ],
        check=False,
    )
    print(f"figlio terminato con codice {child.returncode} (atteso 73)")

    conn = open_database(db_path)
    try:
        repos = Repositories.from_connection(conn)
        durable = repos.blocks.require(block_id).text
        print(f"testo dopo il crash: {durable!r}")
        if durable != "testo durevole":
            print("FALLITO: il crash ha corrotto il testo durevole")
            return 1

        service = VersioningService(conn)
        service.stage_text(document_id, block_id, "testo recuperato")
        service.flush(document_id)
        recovered = repos.blocks.require(block_id).text
        print(f"testo dopo il recupero: {recovered!r}")
        if recovered != "testo recuperato":
            print("FALLITO: il flush di recupero non ha scritto")
            return 1

        revisions = repos.revisions.count(document_id)
        print(f"revisioni create: {revisions}")
        if revisions != 1:
            print("FALLITO: attesa una revisione autosave")
            return 1
    finally:
        conn.close()

    print("OK: al massimo la finestra di debounce va persa")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
