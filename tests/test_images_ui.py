from __future__ import annotations

import json

import flet as ft
import pytest

from book_consultant import ui
from book_consultant.config import Settings, app_paths
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.rendering.images import GeneratedImage
from book_consultant.ui.chat import ChatPanel


class FakePage:
    def __init__(self) -> None:
        self.updates = 0
        self.tasks: list[object] = []

    def update(self, control: ft.Control | None = None) -> None:
        self.updates += 1

    def run_task(self, handler, *args, **kwargs):
        coroutine = handler(*args, **kwargs)
        coroutine.close()
        self.tasks.append(handler)
        return None


class FakeView:
    def __init__(self, state: EditorState, paths) -> None:
        self.state = state
        self.paths = paths
        self.refreshes = 0

    def refresh(self, **kwargs) -> None:
        self.refreshes += 1


def _png() -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\rIHDR"
        + (64).to_bytes(4, "big")
        + (48).to_bytes(4, "big")
        + b"\x08\x06\x00\x00\x00"
        + b"\x00" * 8
    )


def _fixture(tmp_path):
    paths = app_paths(tmp_path / "home")
    paths.ensure()
    conn = open_database(tmp_path / "images-ui.db")
    state = EditorState.create(conn, "Libro")
    section = state.tree()[0].section
    block = state.repos.blocks.create(
        state.document.id,
        section.id,
        "image",
        "Una figura",
        {
            "prompt": "Un paesaggio",
            "alt": "Un paesaggio",
            "caption": "Figura",
            "status": "requested",
            "aspect_ratio": "16:9",
        },
    )
    page = FakePage()
    view = FakeView(state, paths)
    panel = ChatPanel(
        page,
        view,
        Settings(image_generation=True),
        orchestrator_factory=lambda item: None,
    )
    panel.mount()
    return conn, state, paths, block, panel, page, view


def _proposal_message(state: EditorState, block_id: str):
    document = state.document
    assert document is not None
    latest = state.repos.revisions.latest(document.id)
    action = {
        "tool": "proposal.image",
        "args_json": json.dumps(
            {
                "section_id": state.repos.blocks.require(block_id).section_id,
                "prompt": "Un paesaggio",
                "alt": "Un paesaggio",
                "caption": "Figura",
                "aspect_ratio": "16:9",
            }
        ),
    }
    proposal = {
        "actions": [action],
        "target": {"kind": "section", "id": "s"},
        "base_revision_id": latest.id if latest else None,
        "stale": False,
        "reason": "",
        "status": "pending",
    }
    session = state.repos.sessions.create(
        state.project.id, "Test", agent="illustratore"
    )
    return state.repos.sessions.append(
        session.id,
        "assistant",
        "Figura pronta",
        agent="illustratore",
        meta={"proposal": proposal, "agent": "illustratore"},
    )


def test_applying_an_image_proposal_schedules_generation(tmp_path):
    conn, state, _paths, block, panel, page, _view = _fixture(tmp_path)
    try:
        message = _proposal_message(state, block.id)

        panel._apply(message.id)

        assert page.tasks == [panel._generate_images]
        assert "Generazione" in panel._notice
        created = [
            item
            for item in state.repos.blocks.list_for_section(block.section_id)
            if item.type == "image" and item.id != block.id
        ]
        assert created and created[0].attrs["status"] == "requested"
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_generate_images_stores_the_figure(tmp_path, monkeypatch):
    conn, state, paths, block, panel, _page, view = _fixture(tmp_path)
    try:
        class FakeGenerator:
            has_key = True

            def __init__(self, **kwargs) -> None:
                self.kwargs = kwargs

            async def agenerate(self, prompt, *, aspect_ratio="1:1", references=()):
                assert prompt == "Un paesaggio"
                assert aspect_ratio == "16:9"
                assert references == []
                return GeneratedImage(
                    data=_png(),
                    mime="image/png",
                    model="fake/model",
                    width=64,
                    height=48,
                )

        monkeypatch.setattr(ui.chat, "ImageGenerator", FakeGenerator)

        await panel._generate_images([block.id])

        updated = state.repos.blocks.require(block.id)
        assert updated.attrs["status"] == "ready"
        assert (paths.assets / updated.attrs["rel_path"]).exists()
        assert view.refreshes > 0
        assert "figura generata" in panel._notice
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_generate_images_without_key_leaves_the_block(tmp_path, monkeypatch):
    conn, state, _paths, block, panel, _page, _view = _fixture(tmp_path)
    try:
        class NoKeyGenerator:
            has_key = False

            def __init__(self, **kwargs) -> None:
                pass

        monkeypatch.setattr(ui.chat, "ImageGenerator", NoKeyGenerator)

        await panel._generate_images([block.id])

        assert state.repos.blocks.require(block.id).attrs["status"] == "requested"
        assert "chiave" in panel._notice.lower()
    finally:
        conn.close()
