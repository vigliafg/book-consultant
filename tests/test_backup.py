from __future__ import annotations

import json
import zipfile

import pytest

from book_consultant.backup import (
    BackupError,
    check_integrity,
    compact_database,
    create_backup,
    database_stats,
    inspect_backup,
    log_files,
    restore_backup,
)
from book_consultant.config import Settings, app_paths, save_settings
from book_consultant.db import open_database
from book_consultant.editor import EditorState


def _fixture(tmp_path):
    paths = app_paths(tmp_path / "home")
    paths.ensure()
    save_settings(paths, Settings())
    conn = open_database(paths.database)
    state = EditorState.create(conn, "Libro da salvare", author="Ada")
    section = state.tree()[0].section
    block = state.repos.blocks.list_for_section(section.id)[0]
    state.repos.blocks.update_text(block.id, "Testo del backup.")
    state.repos.sources.create(
        state.project.id,
        "text",
        "Fonte",
        extracted_text="Una fonte importata.",
    )
    (paths.assets / "figures").mkdir(parents=True, exist_ok=True)
    (paths.assets / "figures" / "figura.png").write_bytes(b"png-finto")
    (paths.sources / "documento.txt").write_text("fonte", encoding="utf-8")
    state.checkpoint("Prima del backup")
    return paths, conn, state, block


def test_backup_contains_database_settings_assets_and_sources(tmp_path):
    paths, conn, _state, _block = _fixture(tmp_path)
    try:
        result = create_backup(paths, tmp_path / "backup")

        assert result.path.suffix == ".zip"
        assert result.path.exists()
        assert result.bytes_written > 0
        assert result.schema_version >= 1
        with zipfile.ZipFile(result.path) as archive:
            names = set(archive.namelist())
            manifest = json.loads(archive.read("manifest.json"))
        assert "book-consultant.db" in names
        assert "settings.json" in names
        assert "assets/figures/figura.png" in names
        assert "sources/documento.txt" in names
        assert manifest["app"] == "book-consultant"
        assert manifest["schema_version"] == result.schema_version
        assert manifest["files"] >= 2
        assert not any(name.startswith("logs/") for name in names)

        inspected = inspect_backup(result.path)
        assert inspected["app"] == "book-consultant"
        assert inspected["entries"] == len(names)
    finally:
        conn.close()


def test_restore_opens_the_database_snapshot(tmp_path):
    paths, conn, state, block = _fixture(tmp_path)
    try:
        result = create_backup(paths, tmp_path / "backup.zip")
        state.repos.blocks.update_text(block.id, "Modifica dopo il backup.")
        state.checkpoint("Dopo il backup")

        restored = restore_backup(result.path, tmp_path / "ripristino")

        copy = open_database(restored.database)
        try:
            copy_state = EditorState(copy, project_id=state.project.id)
            text = copy_state.repos.blocks.require(block.id).text
            assert text == "Testo del backup."
            assert copy_state.project is not None
            assert copy_state.project.name == "Libro da salvare"
        finally:
            copy.close()
        assert (tmp_path / "ripristino" / "assets" / "figures" / "figura.png").exists()
        assert restored.entries >= 4
    finally:
        conn.close()


def test_restore_refuses_a_non_empty_destination(tmp_path):
    paths, conn, _state, _block = _fixture(tmp_path)
    try:
        result = create_backup(paths, tmp_path / "backup.zip")
        target = tmp_path / "occupata"
        target.mkdir()
        (target / "file.txt").write_text("x", encoding="utf-8")

        with pytest.raises(BackupError, match="non è vuota"):
            restore_backup(result.path, target)
    finally:
        conn.close()


def test_restore_rejects_zip_slip_entries(tmp_path):
    archive_path = tmp_path / "cattivo.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "manifest.json",
            json.dumps(
                {
                    "app": "book-consultant",
                    "schema_version": 1,
                    "database": "book-consultant.db",
                }
            ),
        )
        archive.writestr("book-consultant.db", b"")
        archive.writestr("../fuori.txt", "male")
    target = tmp_path / "destinazione"

    with pytest.raises(BackupError, match="non sicuro"):
        restore_backup(archive_path, target)
    assert not (tmp_path / "fuori.txt").exists()
    assert not target.exists()


def test_restore_rejects_missing_or_foreign_manifest(tmp_path):
    empty = tmp_path / "vuoto.zip"
    with zipfile.ZipFile(empty, "w") as archive:
        archive.writestr("book-consultant.db", b"")
    with pytest.raises(BackupError, match="manifest"):
        inspect_backup(empty)

    foreign = tmp_path / "altro.zip"
    with zipfile.ZipFile(foreign, "w") as archive:
        archive.writestr("manifest.json", json.dumps({"app": "altro"}))
    with pytest.raises(BackupError, match="Book Consultant"):
        restore_backup(foreign, tmp_path / "dest")


def test_restore_rejects_a_newer_schema(tmp_path):
    archive_path = tmp_path / "futuro.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "manifest.json",
            json.dumps(
                {
                    "app": "book-consultant",
                    "schema_version": 999,
                    "database": "book-consultant.db",
                }
            ),
        )
        archive.writestr("book-consultant.db", b"")

    with pytest.raises(BackupError, match="più recente"):
        restore_backup(archive_path, tmp_path / "dest")


def test_integrity_and_stats_and_compaction(tmp_path):
    paths, conn, _state, _block = _fixture(tmp_path)
    try:
        ok, detail = check_integrity(conn)
        assert ok is True
        assert detail.lower() == "ok"

        stats = database_stats(paths, conn)
        assert stats.database_bytes > 0
        assert stats.revision_count >= 1
        assert stats.revision_bytes > 0
        assert stats.asset_bytes == len(b"png-finto")
        assert stats.source_bytes == len("fonte")
        assert stats.project_count == 1
        assert stats.total_bytes >= stats.database_bytes

        size = compact_database(paths, conn)
        assert size > 0
    finally:
        conn.close()


def test_check_integrity_on_a_corrupt_file(tmp_path):
    broken = tmp_path / "rotto.db"
    broken.write_bytes(b"non e un database sqlite" * 20)
    import sqlite3

    conn = sqlite3.connect(str(broken))
    try:
        ok, _detail = check_integrity(conn)
        assert ok is False
    finally:
        conn.close()


def test_log_files_lists_rotations(tmp_path):
    paths, conn, _state, _block = _fixture(tmp_path)
    try:
        assert log_files(paths) == []
        (paths.logs / "app.log").write_text("x", encoding="utf-8")
        (paths.logs / "app.log.1").write_text("x", encoding="utf-8")
        assert [path.name for path in log_files(paths)] == ["app.log", "app.log.1"]
    finally:
        conn.close()
