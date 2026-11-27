"""Gateway OpenAI-compatible per OpenRouter: streaming, retry e errori puliti.

Un solo punto di accesso alla rete. La chiave arriva da ``keys.load_api_key``
oppure viene iniettata nei test; non compare mai in messaggi, log o eccezioni.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from ..config import (
    APP_NAME,
    DEFAULT_MODEL,
    OPENROUTER_BASE_URL,
)
from ..keys import load_api_key
from .errors import (
    AccessDeniedError,
    AuthenticationError,
    CreditError,
    GatewayError,
    GatewayTimeoutError,
    InvalidResponseError,
    MissingKeyError,
    NetworkError,
    ProviderUnavailableError,
    RateLimitError,
)

Role = Literal["system", "user", "assistant", "tool"]

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
DEFAULT_MAX_TOKENS = 3000
DEFAULT_TIMEOUT = 120.0
MAX_RETRY_AFTER = 30.0
MAX_ERROR_DETAIL = 400


@dataclass(frozen=True)
class ProviderConfig:
    """Parametri del provider; il default è OpenRouter."""

    base_url: str = OPENROUTER_BASE_URL
    model: str = DEFAULT_MODEL
    referer: str = "https://github.com/vigliafg/book-consultant"
    title: str = APP_NAME
    timeout: float = DEFAULT_TIMEOUT
    max_retries: int = 2
    backoff_base: float = 0.8
    include_usage: bool = True

    @property
    def chat_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/chat/completions"


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str | list[dict[str, Any]]

    def as_dict(self) -> dict[str, Any]:
        return {"role": self.role, "content": self.content}


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost: float | None = None

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any] | None) -> Usage | None:
        if not payload:
            return None
        prompt = _as_int(payload.get("prompt_tokens"))
        completion = _as_int(payload.get("completion_tokens"))
        total = _as_int(payload.get("total_tokens")) or prompt + completion
        cost = payload.get("cost")
        return cls(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=total,
            cost=float(cost) if isinstance(cost, int | float) else None,
        )


@dataclass(frozen=True)
class StreamEvent:
    """Evento di streaming: testo, ragionamento, usage o chiusura."""

    kind: Literal["text", "reasoning", "usage", "done"]
    text: str = ""
    usage: Usage | None = None
    finish_reason: str | None = None


@dataclass(frozen=True)
class ChatResult:
    text: str
    reasoning: str = ""
    usage: Usage | None = None
    finish_reason: str | None = None
    model: str = ""
    events: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


Sleep = Callable[[float], Awaitable[None]]


class LLMGateway:
    """Client asincrono con streaming SSE, retry e cancellazione.

    ``max_retries`` conta i tentativi **aggiuntivi**: 2 significa al massimo
    tre richieste. Il retry vale per 429/5xx, timeout e errori di rete, ma solo
    prima che lo streaming abbia emesso testo: dopo non si può ripetere senza
    duplicare la risposta.
    """

    def __init__(
        self,
        config: ProviderConfig | None = None,
        *,
        api_key: str | None = None,
        client: httpx.AsyncClient | None = None,
        sleep: Sleep | None = None,
    ) -> None:
        self.config = config or ProviderConfig()
        self._api_key = (api_key if api_key is not None else load_api_key()) or ""
        self._api_key = self._api_key.strip()
        self._client = client
        self._owns_client = client is None
        self._sleep = sleep or asyncio.sleep

    @property
    def has_key(self) -> bool:
        return bool(self._api_key)

    def _require_key(self) -> str:
        if not self._api_key:
            raise MissingKeyError(
                "Chiave OpenRouter assente: impostare OPENROUTER_API_KEY, "
                "~/openr.txt oppure il keyring."
            )
        return self._api_key

    def _http_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.config.timeout, connect=15.0)
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
        if self._owns_client:
            self._client = None

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._require_key()}",
            "Content-Type": "application/json",
            "HTTP-Referer": self.config.referer,
            "X-Title": self.config.title,
        }

    def _payload(
        self,
        messages: list[ChatMessage],
        *,
        stream: bool,
        temperature: float | None,
        max_tokens: int,
        response_format: Mapping[str, Any] | None,
        reasoning_effort: str | None,
        extra: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": [message.as_dict() for message in messages],
            "max_tokens": max_tokens,
            "stream": stream,
        }
        if stream and self.config.include_usage:
            payload["usage"] = {"include": True}
        if temperature is not None:
            payload["temperature"] = temperature
        if response_format is not None:
            payload["response_format"] = dict(response_format)
        if reasoning_effort:
            payload["reasoning"] = {"effort": reasoning_effort}
        if extra:
            payload.update(extra)
        return payload

    async def stream(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        response_format: Mapping[str, Any] | None = None,
        reasoning_effort: str | None = "low",
        extra: Mapping[str, Any] | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """Esegue la richiesta e restituisce gli eventi SSE in ordine."""
        headers = self._headers()
        payload = self._payload(
            messages,
            stream=True,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format=response_format,
            reasoning_effort=reasoning_effort,
            extra=extra,
        )
        attempt = 0
        while True:
            emitted = False
            try:
                async with self._http_client().stream(
                    "POST",
                    self.config.chat_url,
                    json=payload,
                    headers=headers,
                ) as response:
                    if response.status_code >= 400:
                        body = await response.aread()
                        error = self._error_for(
                            response.status_code,
                            body,
                            response.headers,
                        )
                        if error.retryable and attempt < self.config.max_retries:
                            attempt += 1
                            await self._sleep(
                                self._delay(attempt, response.headers)
                            )
                            continue
                        raise error

                    async for event in self._events(response):
                        emitted = True
                        yield event
                    return
            except httpx.TimeoutException as exc:
                if emitted or attempt >= self.config.max_retries:
                    raise GatewayTimeoutError(
                        "Il provider non ha risposto in tempo. Riprova tra poco."
                    ) from exc
                attempt += 1
                await self._sleep(self._delay(attempt, None))
            except httpx.TransportError as exc:
                if emitted or attempt >= self.config.max_retries:
                    raise NetworkError(
                        "Connessione al provider non riuscita. "
                        "Controlla la rete e riprova."
                    ) from exc
                attempt += 1
                await self._sleep(self._delay(attempt, None))

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        response_format: Mapping[str, Any] | None = None,
        reasoning_effort: str | None = "low",
        extra: Mapping[str, Any] | None = None,
        on_text: Callable[[str], None] | None = None,
    ) -> ChatResult:
        """Consuma lo stream e restituisce testo, ragionamento e usage."""
        parts: list[str] = []
        reasoning: list[str] = []
        usage: Usage | None = None
        finish: str | None = None
        events = 0
        model = self.config.model
        async for event in self.stream(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format=response_format,
            reasoning_effort=reasoning_effort,
            extra=extra,
        ):
            events += 1
            if event.kind == "text":
                parts.append(event.text)
                if on_text is not None:
                    on_text(event.text)
            elif event.kind == "reasoning":
                reasoning.append(event.text)
            elif event.kind == "usage":
                usage = event.usage or usage
            elif event.kind == "done":
                finish = event.finish_reason or finish
                usage = event.usage or usage
        return ChatResult(
            text="".join(parts),
            reasoning="".join(reasoning),
            usage=usage,
            finish_reason=finish,
            model=model,
            events=events,
        )

    async def _events(self, response: httpx.Response) -> AsyncIterator[StreamEvent]:
        """Decodifica SSE e chiude sempre con un solo evento ``done``."""
        buffer: list[str] = []
        finish: str | None = None
        usage: Usage | None = None

        async def handle(data: str) -> AsyncIterator[StreamEvent]:
            nonlocal finish, usage
            async for event in self._consume(data):
                if event.kind == "done":
                    finish = event.finish_reason or finish
                    usage = event.usage or usage
                elif event.kind == "usage":
                    usage = event.usage or usage
                    yield event
                else:
                    yield event

        async for line in response.aiter_lines():
            if line == "":
                if buffer:
                    async for event in handle("\n".join(buffer)):
                        yield event
                    buffer.clear()
                continue
            if line.startswith(":"):
                continue
            if line.startswith("data:"):
                buffer.append(line[5:].lstrip())
        if buffer:
            async for event in handle("\n".join(buffer)):
                yield event
        yield StreamEvent(kind="done", usage=usage, finish_reason=finish)

    async def _consume(self, data: str) -> AsyncIterator[StreamEvent]:
        if data.strip() == "[DONE]":
            return
        try:
            chunk = json.loads(data)
        except json.JSONDecodeError as exc:
            raise InvalidResponseError(
                "Il provider ha inviato uno stream non leggibile."
            ) from exc
        if not isinstance(chunk, dict):
            raise InvalidResponseError(
                "Il provider ha inviato uno stream non riconosciuto."
            )
        if "error" in chunk:
            raise self._stream_error(chunk["error"])

        usage = Usage.from_payload(chunk.get("usage"))
        if usage is not None:
            yield StreamEvent(kind="usage", usage=usage)

        choices = chunk.get("choices") or []
        if not isinstance(choices, list) or not choices:
            return
        choice = choices[0] if isinstance(choices[0], dict) else {}
        delta = choice.get("delta") or {}
        if isinstance(delta, dict):
            content = delta.get("content")
            if isinstance(content, str) and content:
                yield StreamEvent(kind="text", text=content)
            thought = delta.get("reasoning") or delta.get("reasoning_content")
            if isinstance(thought, str) and thought:
                yield StreamEvent(kind="reasoning", text=thought)
        finish = choice.get("finish_reason")
        if isinstance(finish, str) and finish:
            yield StreamEvent(
                kind="done",
                usage=usage,
                finish_reason=finish,
            )

    def _delay(self, attempt: int, headers: Mapping[str, str] | None) -> float:
        retry_after = _retry_after(headers)
        if retry_after is not None:
            return min(retry_after, MAX_RETRY_AFTER)
        return self.config.backoff_base * (2 ** (attempt - 1))

    def _error_for(
        self,
        status: int,
        body: bytes,
        headers: Mapping[str, str],
    ) -> GatewayError:
        detail = self._detail(body)
        if status == 401:
            return AuthenticationError(
                "Chiave OpenRouter non valida o scaduta." + _suffix(detail),
                status=status,
            )
        if status == 402:
            return CreditError(
                "Credito OpenRouter esaurito. Controlla il saldo e riprova."
                + _suffix(detail),
                status=status,
            )
        if status == 403:
            return AccessDeniedError(
                "Il provider ha negato l'accesso al modello scelto."
                + _suffix(detail),
                status=status,
            )
        if status == 429:
            return RateLimitError(
                "Troppe richieste al provider. Attendi e riprova."
                + _suffix(detail),
                status=status,
                retry_after=_retry_after(headers),
            )
        if status in RETRYABLE_STATUS or status >= 500:
            return ProviderUnavailableError(
                "Il provider non è disponibile in questo momento."
                + _suffix(detail),
                status=status,
            )
        return GatewayError(
            f"Richiesta al provider rifiutata (HTTP {status})." + _suffix(detail),
            status=status,
        )

    def _stream_error(self, payload: Any) -> GatewayError:
        if isinstance(payload, dict):
            raw = payload.get("message") or payload.get("code") or "errore"
        else:
            raw = payload
        detail = self._sanitize(str(raw))[:MAX_ERROR_DETAIL]
        return GatewayError(f"Il provider ha interrotto lo stream: {detail}")

    def _detail(self, body: bytes) -> str:
        text = ""
        if body:
            try:
                data = json.loads(body)
            except (json.JSONDecodeError, UnicodeDecodeError):
                data = None
            if isinstance(data, dict):
                error = data.get("error")
                if isinstance(error, dict):
                    text = str(error.get("message") or error.get("code") or "")
                elif error:
                    text = str(error)
                elif data.get("message"):
                    text = str(data["message"])
            if not text:
                try:
                    text = body.decode("utf-8", "replace")
                except Exception:  # pragma: no cover - difensivo
                    text = ""
        return self._sanitize(text)[:MAX_ERROR_DETAIL]

    def _sanitize(self, text: str) -> str:
        cleaned = " ".join(text.split())
        if self._api_key:
            cleaned = cleaned.replace(self._api_key, "***")
        return cleaned


def _suffix(detail: str) -> str:
    return f" Dettaglio: {detail}" if detail else ""


def _retry_after(headers: Mapping[str, str] | None) -> float | None:
    if not headers:
        return None
    raw = headers.get("retry-after") or headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return None


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
