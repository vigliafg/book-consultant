from __future__ import annotations

import pytest

from book_consultant.db import open_database
from book_consultant.repo import NotFound, Repositories, ValidationError


def _repos(tmp_path):
    conn = open_database(tmp_path / "sessions.db")
    repos = Repositories.from_connection(conn)
    project = repos.projects.create("Libro", "Autore")
    return conn, repos, project


def test_create_and_list_sessions(tmp_path):
    conn, repos, project = _repos(tmp_path)
    try:
        first = repos.sessions.create(project.id, "Prima", agent="editore")
        second = repos.sessions.create(project.id, "Seconda")

        assert first.project_id == project.id
        assert first.summary == ""
        assert first.last_agent == "editore"
        assert [item.id for item in repos.sessions.list_for_project(project.id)] == [
            second.id,
            first.id,
        ]
        assert repos.sessions.require(first.id).title == "Prima"
    finally:
        conn.close()


def test_create_requires_existing_project(tmp_path):
    conn, repos, _ = _repos(tmp_path)
    try:
        with pytest.raises(NotFound):
            repos.sessions.create("prj_missing", "X")
    finally:
        conn.close()


def test_append_messages_in_order_and_limit(tmp_path):
    conn, repos, project = _repos(tmp_path)
    try:
        session = repos.sessions.create(project.id)
        repos.sessions.append(session.id, "user", "Ciao")
        repos.sessions.append(
            session.id,
            "assistant",
            "Salve",
            agent="editore",
            meta={"actions": []},
        )

        messages = repos.sessions.messages(session.id)
        assert [message.role for message in messages] == ["user", "assistant"]
        assert messages[1].agent == "editore"
        assert messages[1].meta == {"actions": []}
        assert repos.sessions.message_count(session.id) == 2
        assert len(repos.sessions.messages(session.id, limit=1)) == 1
        assert repos.sessions.require(session.id).last_agent == "editore"
    finally:
        conn.close()


def test_append_rejects_empty_and_bad_role(tmp_path):
    conn, repos, project = _repos(tmp_path)
    try:
        session = repos.sessions.create(project.id)
        with pytest.raises(ValidationError):
            repos.sessions.append(session.id, "user", "   ")
        with pytest.raises(ValidationError):
            repos.sessions.append(session.id, "robot", "ciao")
    finally:
        conn.close()


def test_end_sets_summary_and_timestamp(tmp_path):
    conn, repos, project = _repos(tmp_path)
    try:
        session = repos.sessions.create(project.id)
        ended = repos.sessions.end(session.id, summary="  riassunto  ")

        assert ended.summary == "riassunto"
        assert ended.ended_at is not None
        summaries = repos.sessions.summaries(project.id)
        assert [item["summary"] for item in summaries] == ["riassunto"]
    finally:
        conn.close()


def test_update_summary_does_not_end_session(tmp_path):
    conn, repos, project = _repos(tmp_path)
    try:
        session = repos.sessions.create(project.id)
        updated = repos.sessions.update_summary(
            session.id, "parziale", agent="rifinitore"
        )

        assert updated.summary == "parziale"
        assert updated.last_agent == "rifinitore"
        assert updated.ended_at is None
        assert repos.sessions.summaries(project.id)[0]["summary"] == "parziale"
    finally:
        conn.close()


def test_update_title_keeps_session_open(tmp_path):
    conn, repos, project = _repos(tmp_path)
    try:
        session = repos.sessions.create(project.id)
        updated = repos.sessions.update_title(
            session.id, "  Come si struttura un libro  "
        )

        assert updated.title == "Come si struttura un libro"
        assert updated.ended_at is None
        assert repos.sessions.require(session.id).title == (
            "Come si struttura un libro"
        )
    finally:
        conn.close()
