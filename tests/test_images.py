from __future__ import annotations

import base64
import json

import httpx
import pytest

from book_consultant.config import app_paths
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.rendering.images import (
    GeneratedImage,
    ImageError,
    ImageGenerator,
    image_size,
    reference_data_url,
    store_image,
)


def _png(width: int = 8, height: int = 6) -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\rIHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + b"\x08\x06\x00\x00\x00"
        + b"\x00" * 8
    )


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _fixture(tmp_path):
    paths = app_paths(tmp_path / "home")
    paths.ensure()
    conn = open_database(tmp_path / "images.db")
    state = EditorState.create(conn, "Libro")
    section = state.tree()[0].section
    block = state.repos.blocks.create(
        state.document.id,
        section.id,
        "image",
        "Un gatto sul tavolo",
        {
            "prompt": "Un gatto sul tavolo, luce naturale",
            "alt": "Un gatto sul tavolo",
            "caption": "Figura 1",
            "status": "requested",
            "aspect_ratio": "1:1",
        },
    )
    return conn, state, paths, block


def test_image_size_reads_png_dimensions():
    assert image_size(_png(640, 480)) == (640, 480)
    assert image_size(b"non una immagine") == (None, None)


@pytest.mark.asyncio
async def test_generate_sends_prompt_ratio_and_references():
    payload = _png(1024, 1024)
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "b64_json": base64.b64encode(payload).decode(),
                        "media_type": "image/png",
                    }
                ],
                "usage": {"cost": 0.04, "total_tokens": 1290},
                "model": "google/gemini-3.1-flash-lite-image",
            },
        )

    async with _client(handler) as client:
        generator = ImageGenerator(client=client, api_key="chiave-di-prova")
        image = await generator.agenerate(
            "  un gatto   sul tavolo  ",
            aspect_ratio="16:9",
            references=["data:image/png;base64,AAAA"],
        )

    assert captured["body"]["model"] == "google/gemini-3.1-flash-lite-image"
    assert captured["body"]["prompt"] == "un gatto sul tavolo"
    assert captured["body"]["aspect_ratio"] == "16:9"
    assert captured["body"]["resolution"] == "1K"
    assert captured["body"]["n"] == 1
    assert captured["body"]["response_format"] == "b64_json"
    assert len(captured["body"]["input_references"]) == 1
    assert captured["headers"]["authorization"] == "Bearer chiave-di-prova"
    assert image.data == payload
    assert image.mime == "image/png"
    assert image.width == 1024
    assert image.height == 1024
    assert image.usage["cost"] == 0.04
    assert len(image.sha256) == 64


@pytest.mark.asyncio
async def test_generate_clamps_ratio_and_rejects_too_many_references():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["aspect_ratio"] == "1:1"
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "b64_json": base64.b64encode(_png()).decode(),
                        "media_type": "image/png",
                    }
                ]
            },
        )

    async with _client(handler) as client:
        generator = ImageGenerator(client=client, api_key="k")
        image = await generator.agenerate("gatto", aspect_ratio="999:1")
        assert image.mime == "image/png"

        with pytest.raises(ImageError, match="riferimento"):
            await generator.agenerate(
                "gatto", references=["data:image/png;base64,AA"] * 15
            )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "message"),
    [
        (401, "non valida"),
        (402, "Credito"),
        (403, "permessi"),
        (429, "Troppe richieste"),
        (502, "non è disponibile"),
        (400, "non riuscita"),
    ],
)
async def test_generate_maps_errors(status, message):
    async with _client(
        lambda request: httpx.Response(status, json={"error": "x"})
    ) as client:
        generator = ImageGenerator(client=client, api_key="k")
        with pytest.raises(ImageError, match=message):
            await generator.agenerate("gatto")


@pytest.mark.asyncio
async def test_generate_rejects_invalid_payloads():
    async with _client(
        lambda request: httpx.Response(200, json={"data": []})
    ) as client:
        with pytest.raises(ImageError, match="non ha restituito"):
            await ImageGenerator(client=client, api_key="k").agenerate("gatto")

    async with _client(
        lambda request: httpx.Response(
            200, json={"data": [{"b64_json": "!!!non-base64!!!"}]}
        )
    ) as client:
        with pytest.raises(ImageError, match="base64"):
            await ImageGenerator(client=client, api_key="k").agenerate("gatto")

    async with _client(
        lambda request: httpx.Response(200, text="non json")
    ) as client:
        with pytest.raises(ImageError, match="non valida"):
            await ImageGenerator(client=client, api_key="k").agenerate("gatto")


@pytest.mark.asyncio
async def test_missing_key_and_empty_prompt():
    generator = ImageGenerator(api_key="")
    assert generator.has_key is False
    with pytest.raises(ImageError, match="Chiave"):
        await generator.agenerate("gatto")
    with pytest.raises(ImageError, match="vuoto"):
        await ImageGenerator(api_key="k").agenerate("   ")


def test_store_image_writes_asset_and_updates_block(tmp_path):
    conn, state, paths, block = _fixture(tmp_path)
    try:
        image = GeneratedImage(
            data=_png(512, 512),
            mime="image/png",
            model="fake/model",
            width=512,
            height=512,
        )

        asset = store_image(state, block, image, paths)

        target = paths.assets / f"figures/{block.id}.png"
        assert target.exists()
        assert target.read_bytes() == image.data
        assert asset.sha256 == image.sha256
        assert asset.width == 512
        assert asset.mime == "image/png"
        updated = state.repos.blocks.require(block.id)
        assert updated.attrs["status"] == "ready"
        assert updated.attrs["rel_path"] == f"figures/{block.id}.png"
        assert updated.attrs["asset_id"] == asset.id
        assert updated.attrs["model"] == "fake/model"

        data_url = reference_data_url(state, paths, asset.id)
        assert data_url.startswith("data:image/png;base64,")
        assert base64.b64decode(data_url.split(",", 1)[1]) == image.data
    finally:
        conn.close()


def test_store_image_reuses_the_same_asset(tmp_path):
    conn, state, paths, block = _fixture(tmp_path)
    try:
        section = block.section_id
        other = state.repos.blocks.create(
            state.document.id,
            section,
            "image",
            "Stessa figura",
            {"prompt": "stesso prompt", "alt": "Stessa figura", "status": "requested"},
        )
        image = GeneratedImage(
            data=_png(32, 32), mime="image/png", model="fake/model"
        )

        first = store_image(state, block, image, paths)
        second = store_image(state, other, image, paths)

        assert first.id == second.id
        assert (paths.assets / f"figures/{other.id}.png").exists()
        assert state.repos.blocks.require(other.id).attrs["asset_id"] == first.id
    finally:
        conn.close()
