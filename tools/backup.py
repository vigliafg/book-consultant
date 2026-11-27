"""CLI di backup e ripristino: `python tools/backup.py ...`.

Uso:
    python tools/backup.py create [--out FILE.zip]
    python tools/backup.py inspect FILE.zip
    python tools/backup.py restore FILE.zip CARTELLA

Usa i percorsi di default (`BOOK_CONSULTANT_HOME` per cambiare radice) e non
stampa mai contenuti delle fonti o chiavi.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from book_consultant.backup import (
    BackupError,
    create_backup,
    inspect_backup,
    restore_backup,
)
from book_consultant.config import app_paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backup di Book Consultant")
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create", help="crea un archivio ZIP")
    create.add_argument("--out", type=Path, default=None)

    inspect = sub.add_parser("inspect", help="legge il manifest")
    inspect.add_argument("archive", type=Path)

    restore = sub.add_parser("restore", help="ripristina in una cartella vuota")
    restore.add_argument("archive", type=Path)
    restore.add_argument("destination", type=Path)

    args = parser.parse_args(argv)
    paths = app_paths()
    try:
        if args.command == "create":
            destination = args.out or (
                paths.exports
                / f"backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
            )
            result = create_backup(paths, destination)
            print(
                f"Backup creato: {result.path} "
                f"({result.bytes_written} B, {result.entries} file, "
                f"schema {result.schema_version})"
            )
        elif args.command == "inspect":
            manifest = inspect_backup(args.archive)
            print(
                f"Backup {manifest.get('created_at')} · "
                f"versione {manifest.get('app_version')} · "
                f"schema {manifest.get('schema_version')} · "
                f"{manifest.get('entries')} voci"
            )
        else:
            result = restore_backup(args.archive, args.destination)
            print(f"Ripristinato in: {result.root}")
            print(f"Database: {result.database}")
    except BackupError as exc:
        print(f"Errore: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
