"""Generazione e modifica di figure con l'API Images di OpenRouter.

Il modello immagini è ``google/gemini-3.1-flash-lite-image`` (Nano Banana 2
Lite): 1K, una immagine per richiesta, fino a 14 immagini di riferimento. La
chiave arriva solo da ``keys.load_api_key()`` e non compare mai nei messaggi.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from ..config import IMAGE_MODEL, AppPaths
from ..db.schema import now_iso
from ..keys import load_api_key
from ..models import Asset, Block

IMAGES_URL = "https://openrouter.ai/api/v1/images"
MAX_REFERENCES = 14
MAX_PROMPT = 4000
SUPPORTED_RATIOS = frozenset(
    {
        "1:1",
        "1:4",
        "1:8",
        "2:3",
        "3:2",
        "3:4",
        "4:1",
        "4:3",
        "4:5",
        "5:4",
        "8:1",
        "9:16",
        "16:9",
        "21:9",
    }
)
MIME_EXTENSION = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
    "image/gif": ".gif",
}


class ImageError(ValueError):
    """Generazione non riuscita, con messaggio pronto per l'utente."""


@dataclass(frozen=True)
class GeneratedImage:
    data: bytes
    mime: str
    model: str
    width: int | None = None
    height: int | None = None
    usage: dict[str, Any] = field(default_factory=dict)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


class ImageGenerator:
    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        model: str = IMAGE_MODEL,
        api_key: str | None = None,
        timeout: float = 120.0,
    ) -> None:
        self.client = client
        self.model = model
        self._api_key = api_key
        self.timeout = timeout

    @property
    def api_key(self) -> str | None:
        if self._api_key is not None:
            return self._api_key or None
        return load_api_key()

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)

    async def agenerate(
        self,
        prompt: str,
        *,
        aspect_ratio: str = "1:1",
        references: Sequence[str] = (),
        resolution: str = "1K",
    ) -> GeneratedImage:
        text = " ".join((prompt or "").split())
        if not text:
            raise ImageError("Il prompt della figura è vuoto")
        if len(text) > MAX_PROMPT:
            raise ImageError("Il prompt della figura è troppo lungo")
        ratio = aspect_ratio if aspect_ratio in SUPPORTED_RATIOS else "1:1"
        refs = list(references)
        if len(refs) > MAX_REFERENCES:
            raise ImageError(
                f"Massimo {MAX_REFERENCES} immagini di riferimento"
            )
        key = self.api_key
        if not key:
            raise ImageError(
                "Chiave OpenRouter assente: impossibile generare la figura"
            )
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": text,
            "resolution": resolution,
            "aspect_ratio": ratio,
            "n": 1,
            "response_format": "b64_json",
        }
        if refs:
            payload["input_references"] = [
                {"type": "image_url", "image_url": {"url": url}}
                for url in refs
            ]
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        try:
            response = await self._post(headers, payload)
        except httpx.HTTPError as exc:
            raise ImageError("Servizio immagini non raggiungibile") from exc
        _raise_for_status(response)
        try:
            body = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise ImageError("Risposta del servizio immagini non valida") from exc
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, list) or not data:
            raise ImageError("Il servizio immagini non ha restituito figure")
        entry = data[0] if isinstance(data[0], dict) else {}
        raw = entry.get("b64_json")
        if not isinstance(raw, str) or not raw:
            raise ImageError("Il servizio immagini non ha restituito i byte")
        try:
            content = base64.b64decode(raw, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ImageError("Immagine base64 non valida") from exc
        mime = str(entry.get("media_type") or "image/png")
        width, height = image_size(content)
        usage = body.get("usage") if isinstance(body, dict) else None
        return GeneratedImage(
            data=content,
            mime=mime,
            model=str(body.get("model") or self.model),
            width=width,
            height=height,
            usage=usage if isinstance(usage, dict) else {},
        )

    async def _post(
        self, headers: dict[str, str], payload: dict[str, Any]
    ) -> httpx.Response:
        if self.client is not None:
            return await self.client.post(
                IMAGES_URL,
                headers=headers,
                json=payload,
                timeout=self.timeout,
            )
        async with httpx.AsyncClient() as client:
            return await client.post(
                IMAGES_URL,
                headers=headers,
                json=payload,
                timeout=self.timeout,
            )

    def generate(
        self,
        prompt: str,
        *,
        aspect_ratio: str = "1:1",
        references: Sequence[str] = (),
    ) -> GeneratedImage:
        """Versione sincrona per script e smoke; non usarla in un loop attivo."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(
                self.agenerate(
                    prompt, aspect_ratio=aspect_ratio, references=references
                )
            )
        raise ImageError("Usa agenerate dentro un loop asincrono attivo")


def _raise_for_status(response: httpx.Response) -> None:
    status = response.status_code
    if 200 <= status < 300:
        return
    if status == 401:
        raise ImageError("Chiave OpenRouter non valida per le immagini")
    if status == 402:
        raise ImageError(
            "Credito OpenRouter insufficiente per generare la figura"
        )
    if status == 403:
        raise ImageError(
            "La chiave OpenRouter non ha i permessi per le immagini"
        )
    if status == 429:
        raise ImageError("Troppe richieste: attendi e riprova")
    if status >= 500:
        raise ImageError("Il servizio immagini non è disponibile")
    raise ImageError(f"Generazione figure non riuscita ({status})")


def image_size(data: bytes) -> tuple[int | None, int | None]:
    """Dimensioni di un PNG o JPEG, senza dipendenze."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        return width or None, height or None
    if data.startswith(b"\xff\xd8"):
        index = 2
        while index + 9 < len(data):
            if data[index] != 0xFF:
                index += 1
                continue
            marker = data[index + 1]
            if marker in {0xC0, 0xC1, 0xC2}:
                height = int.from_bytes(data[index + 5 : index + 7], "big")
                width = int.from_bytes(data[index + 7 : index + 9], "big")
                return width or None, height or None
            length = int.from_bytes(data[index + 2 : index + 4], "big")
            index += 2 + max(2, length)
    return None, None


def store_image(
    state,
    block: Block,
    image: GeneratedImage,
    paths: AppPaths,
) -> Asset:
    """Salva la figura in ``assets/figures`` e aggiorna il blocco."""
    document = getattr(state, "document", None)
    if document is None:
        raise ImageError("Nessun documento aperto")
    if block.type != "image":
        raise ImageError("Il blocco non è una figura")
    if block.document_id != document.id:
        raise ImageError("La figura appartiene a un altro documento")
    suffix = MIME_EXTENSION.get(image.mime, ".png")
    relative = f"figures/{block.id}{suffix}"
    target = Path(paths.assets) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_bytes(image.data)
    temporary.replace(target)
    asset = next(
        (
            item
            for item in state.repos.assets.list_for_project(
                document.project_id
            )
            if item.sha256 == image.sha256
        ),
        None,
    )
    if asset is None:
        asset = state.repos.assets.create(
            document.project_id,
            "image",
            image.sha256,
            relative,
            mime=image.mime,
            width=image.width,
            height=image.height,
            caption=str(block.attrs.get("caption") or ""),
            alt=str(block.attrs.get("alt") or block.text or ""),
            prompt=str(block.attrs.get("prompt") or ""),
            origin="ai",
        )
    attrs = dict(block.attrs)
    attrs.update(
        {
            "status": "ready",
            "asset_id": asset.id,
            "rel_path": relative,
            "mime": image.mime,
            "sha256": image.sha256,
            "width": image.width,
            "height": image.height,
            "model": image.model,
            "generated_at": now_iso(),
        }
    )
    state.repos.blocks.update_attrs(block.id, attrs)
    return asset


def reference_data_url(state, paths: AppPaths, asset_id: str) -> str:
    """Data URL di un asset immagine, per la modifica con riferimento."""
    asset = state.repos.assets.require(asset_id)
    file_path = Path(paths.assets) / asset.rel_path
    if not file_path.exists():
        raise ImageError(f"File dell'asset mancante: {asset.rel_path}")
    encoded = base64.b64encode(file_path.read_bytes()).decode("ascii")
    return f"data:{asset.mime or 'image/png'};base64,{encoded}"


__all__ = [
    "GeneratedImage",
    "IMAGES_URL",
    "ImageError",
    "ImageGenerator",
    "MAX_REFERENCES",
    "SUPPORTED_RATIOS",
    "image_size",
    "reference_data_url",
    "store_image",
]
