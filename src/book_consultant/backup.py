"""Backup e manutenzione: archivio del progetto, integrità, spazio e VACUUM.

Il backup è un archivio ZIP con il database copiato in modo consistente
(API di backup di SQLite), le impostazioni, gli asset e le fonti. Non contiene
log, chiavi o file temporanei. Il ripristino non sovrascrive mai una cartella
esistente e rifiuta archivi con percorsi insicuri.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import APP_SLUG, APP_VERSION, AppPaths
from .db.schema import SCHEMA_VERSION, now_iso

BACKUP_APP = APP_SLUG
MANIFEST = "manifest.json"
DATABASE = "book-consultant.db"
ALLOWED_ROOTS = ("assets/", "sources/")
ALLOWED_FILES = {DATABASE, MANIFEST, "settings.json", "brain.json"}


class BackupError(ValueError):
    """Backup o ripristino non possibile, con messaggio per l'utente."""


@dataclass(frozen=True)
class DatabaseStats:
    database_bytes: int
    revision_count: int
    revision_bytes: int
    asset_bytes: int
    source_bytes: int
    project_count: int
    schema_version: int

    @property
    def total_bytes(self) -> int:
        return (
            self.database_bytes
            + self.asset_bytes
            + self.source_bytes
        )


@dataclass(frozen=True)
class BackupResult:
    path: Path
    bytes_written: int
    entries: int
    schema_version: int


@dataclass(frozen=True)
class RestoreResult:
    root: Path
    database: Path
    entries: int
    schema_version: int


def database_stats(paths: AppPaths, conn: sqlite3.Connection | None = None) -> DatabaseStats:
    own = conn is None
    connection = conn or _connect(paths.database)
    try:
        schema = int(
            connection.execute("PRAGMA user_version").fetchone()[0]
        )
        revisions = int(
            connection.execute("SELECT COUNT(*) FROM revisions").fetchone()[0]
        )
        revision_bytes = int(
            connection.execute(
                "SELECT COALESCE(SUM(LENGTH(snapshot)), 0) FROM revisions"
            ).fetchone()[0]
        )
        projects = int(
            connection.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        )
    finally:
        if own:
            connection.close()
    return DatabaseStats(
        database_bytes=_database_bytes(paths.database),
        revision_count=revisions,
        revision_bytes=revision_bytes,
        asset_bytes=_tree_bytes(paths.assets),
        source_bytes=_tree_bytes(paths.sources),
        project_count=projects,
        schema_version=schema,
    )


def check_integrity(conn: sqlite3.Connection) -> tuple[bool, str]:
    """Controllo rapido del database; ``False`` con il dettaglio se rotto."""
    try:
        row = conn.execute("PRAGMA quick_check").fetchone()
    except sqlite3.DatabaseError as exc:
        return False, str(exc)
    result = str(row[0]) if row else "nessun risultato"
    return result.lower() == "ok", result


def create_backup(paths: AppPaths, destination: Path) -> BackupResult:
    """Crea un archivio consistente del progetto; non tocca i dati."""
    if not Path(paths.database).exists():
        raise BackupError("Database non trovato: impossibile creare il backup")
    destination = Path(destination).expanduser()
    if destination.suffix.lower() != ".zip":
        destination = destination.with_suffix(".zip")
    destination.parent.mkdir(parents=True, exist_ok=True)
    schema = SCHEMA_VERSION
    entries = 0
    with tempfile.TemporaryDirectory(prefix="book-consultant-backup-") as temp:
        root = Path(temp)
        copy = root / DATABASE
        _copy_database(paths.database, copy)
        schema = _schema_of(copy)
        manifest = {
            "app": BACKUP_APP,
            "app_version": APP_VERSION,
            "schema_version": schema,
            "created_at": now_iso(),
            "database": DATABASE,
            "files": _backup_files(paths),
        }
        (root / MANIFEST).write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        with zipfile.ZipFile(
            temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as archive:
            archive.write(copy, DATABASE)
            archive.write(root / MANIFEST, MANIFEST)
            settings = paths.settings
            if settings.exists():
                archive.write(settings, "settings.json")
                entries += 1
            for source in _backup_roots(paths):
                for file in sorted(source.rglob("*")):
                    if not file.is_file():
                        continue
                    relative = file.relative_to(paths.root).as_posix()
                    archive.write(file, relative)
                    entries += 1
        temporary.replace(destination)
    return BackupResult(
        path=destination,
        bytes_written=destination.stat().st_size,
        entries=entries,
        schema_version=schema,
    )


def inspect_backup(archive_path: Path) -> dict[str, Any]:
    """Legge il manifest senza estrarre nulla."""
    path = Path(archive_path)
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            if MANIFEST not in names:
                raise BackupError("L'archivio non contiene un manifest")
            manifest = json.loads(archive.read(MANIFEST).decode("utf-8"))
    except (OSError, zipfile.BadZipFile) as exc:
        raise BackupError("Archivio di backup non valido") from exc
    if not isinstance(manifest, dict) or manifest.get("app") != BACKUP_APP:
        raise BackupError("L'archivio non è un backup di Book Consultant")
    manifest["entries"] = len(names)
    return manifest


def restore_backup(archive_path: Path, destination: Path) -> RestoreResult:
    """Ripristina in una cartella nuova o vuota, senza sovrascrivere nulla."""
    source = Path(archive_path)
    target = Path(destination).expanduser()
    manifest = inspect_backup(source)
    schema = int(manifest.get("schema_version") or 0)
    if schema > SCHEMA_VERSION:
        raise BackupError(
            "Il backup è di una versione più recente dell'applicazione"
        )
    if target.exists() and any(target.iterdir()):
        raise BackupError(
            "La cartella di destinazione non è vuota: scegline un'altra"
        )
    with zipfile.ZipFile(source) as archive:
        members = archive.infolist()
        for member in members:
            _check_member(member.filename)
        target.mkdir(parents=True, exist_ok=True)
        archive.extractall(target)
    database = target / DATABASE
    if not database.exists():
        shutil.rmtree(target, ignore_errors=True)
        raise BackupError("Il backup non contiene il database")
    ok, detail = _database_integrity(database)
    if not ok:
        shutil.rmtree(target, ignore_errors=True)
        raise BackupError(f"Database del backup non integro: {detail}")
    return RestoreResult(
        root=target,
        database=database,
        entries=len(members),
        schema_version=schema,
    )


def compact_database(
    paths: AppPaths, conn: sqlite3.Connection
) -> int:
    """Checkpoint WAL + VACUUM; restituisce la dimensione finale."""
    try:
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("VACUUM")
    except sqlite3.DatabaseError as exc:
        raise BackupError("Compattazione del database non riuscita") from exc
    return _database_bytes(paths.database)


def log_files(paths: AppPaths) -> list[Path]:
    folder = Path(paths.logs)
    return sorted(folder.glob("app.log*")) if folder.exists() else []


# --- helper ---------------------------------------------------------------


def _connect(database: Path) -> sqlite3.Connection:
    return sqlite3.connect(str(database))


def _copy_database(source: Path, target: Path) -> None:
    origin = _connect(source)
    try:
        copy = _connect(target)
        try:
            origin.backup(copy)
        finally:
            copy.close()
    except sqlite3.DatabaseError as exc:
        raise BackupError("Copia del database non riuscita") from exc
    finally:
        origin.close()


def _schema_of(database: Path) -> int:
    conn = _connect(database)
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()


def _database_integrity(database: Path) -> tuple[bool, str]:
    conn = _connect(database)
    try:
        return check_integrity(conn)
    finally:
        conn.close()


def _database_bytes(database: Path) -> int:
    total = 0
    for suffix in ("", "-wal", "-shm"):
        path = Path(str(database) + suffix)
        if path.exists():
            total += path.stat().st_size
    return total


def _tree_bytes(folder: Path) -> int:
    if not folder.exists():
        return 0
    return sum(
        file.stat().st_size for file in folder.rglob("*") if file.is_file()
    )


def _backup_files(paths: AppPaths) -> int:
    return sum(1 for _ in _iter_backup_files(paths))


def _iter_backup_files(paths: AppPaths) -> Iterable[Path]:
    for root in _backup_roots(paths):
        for file in root.rglob("*"):
            if file.is_file():
                yield file


def _backup_roots(paths: AppPaths) -> tuple[Path, ...]:
    return tuple(
        root for root in (paths.assets, paths.sources) if root.exists()
    )


def _check_member(name: str) -> None:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or normalized.startswith("../"):
        raise BackupError("Archivio non sicuro: percorso assoluto o relativo")
    parts = normalized.split("/")
    if ".." in parts:
        raise BackupError("Archivio non sicuro: percorso con '..'")
    if normalized in ALLOWED_FILES:
        return
    if any(normalized.startswith(root) for root in ALLOWED_ROOTS):
        return
    raise BackupError(f"Archivio non sicuro: voce inattesa {normalized}")


__all__ = [
    "BackupError",
    "BackupResult",
    "DatabaseStats",
    "RestoreResult",
    "check_integrity",
    "compact_database",
    "create_backup",
    "database_stats",
    "inspect_backup",
    "log_files",
    "restore_backup",
]
