from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from book_consultant.config import OPENROUTER_BASE_URL
from book_consultant.llm import (
    AuthenticationError,
    ChatMessage,
    CreditError,
    GatewayError,
    GatewayTimeoutError,
    InvalidResponseError,
    LLMGateway,
    MissingKeyError,
    NetworkError,
    ProviderConfig,
    ProviderUnavailableError,
    RateLimitError,
)

KEY = "sk-or-v1-test-secret-key"
Handler = Callable[[httpx.Request], httpx.Response]


def _sse(*chunks: dict | str) -> bytes:
    lines: list[str] = []
    for chunk in chunks:
        payload = chunk if isinstance(chunk, str) else json.dumps(chunk)
        lines.append(f"data: {payload}\n\n")
    lines.append("data: [DONE]\n\n")
    return "".join(lines).encode()


def _delta(text: str = "", *, reasoning: str = "", finish: str | None = None) -> dict:
    delta: dict = {}
    if text:
        delta["content"] = text
    if reasoning:
        delta["reasoning"] = reasoning
    choice: dict = {"delta": delta}
    if finish:
        choice["finish_reason"] = finish
    return {"choices": [choice]}


def _gateway(
    handler: Handler,
    *,
    retries: int = 0,
    key: str = KEY,
    config: ProviderConfig | None = None,
) -> tuple[LLMGateway, list[float], httpx.AsyncClient]:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    gateway = LLMGateway(
        config
        or ProviderConfig(max_retries=retries, backoff_base=0.5),
        api_key=key,
        client=client,
        sleep=fake_sleep,
    )
    return gateway, sleeps, client


async def _collect(gateway: LLMGateway, messages: list[ChatMessage] | None = None):
    result = []
    async for event in gateway.stream(messages or [ChatMessage("user", "ciao")]):
        result.append(event)
    return result


def _body(request: httpx.Request) -> dict:
    return json.loads(request.content)


@pytest.mark.asyncio
async def test_missing_key_raises_before_network():
    gateway = LLMGateway(api_key="")

    with pytest.raises(MissingKeyError) as caught:
        await gateway.complete([ChatMessage("user", "ciao")])

    assert "OPENROUTER_API_KEY" in str(caught.value)
    assert gateway.has_key is False


@pytest.mark.asyncio
async def test_complete_builds_request_and_result():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse(
                _delta(reasoning="penso"),
                _delta("Ciao "),
                _delta("mondo", finish="stop"),
                {"choices": [], "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 3,
                    "total_tokens": 15,
                    "cost": 0.0004,
                }},
            ),
        )

    gateway, _, client = _gateway(handler)
    try:
        result = await gateway.complete(
            [ChatMessage("system", "sei un editor"), ChatMessage("user", "saluta")],
            temperature=0.2,
            max_tokens=3200,
        )
    finally:
        await client.aclose()

    assert result.text == "Ciao mondo"
    assert result.reasoning == "penso"
    assert result.finish_reason == "stop"
    assert result.usage is not None
    assert result.usage.total_tokens == 15
    assert result.usage.cost == pytest.approx(0.0004)
    assert seen[0].url == f"{OPENROUTER_BASE_URL}/chat/completions"
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert seen[0].headers["http-referer"].endswith("book-consultant")
    body = _body(seen[0])
    assert body["model"] == ProviderConfig().model
    assert body["messages"] == [
        {"role": "system", "content": "sei un editor"},
        {"role": "user", "content": "saluta"},
    ]
    assert body["max_tokens"] == 3200
    assert body["temperature"] == 0.2
    assert body["stream"] is True
    assert body["reasoning"] == {"effort": "low"}
    assert body["usage"] == {"include": True}


@pytest.mark.asyncio
async def test_default_max_tokens_is_at_least_3000():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(_body(request))
        return httpx.Response(200, content=_sse(_delta("ok", finish="stop")))

    gateway, _, client = _gateway(handler)
    try:
        await gateway.complete([ChatMessage("user", "ciao")])
    finally:
        await client.aclose()

    assert captured["max_tokens"] == 3000


@pytest.mark.asyncio
async def test_structured_output_is_forwarded():
    captured: dict = {}
    schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "risposta",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {"reply_markdown": {"type": "string"}},
                "required": ["reply_markdown"],
                "additionalProperties": False,
            },
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(_body(request))
        return httpx.Response(
            200,
            content=_sse(_delta('{"reply_markdown": "ok"}', finish="stop")),
        )

    gateway, _, client = _gateway(handler)
    try:
        result = await gateway.complete(
            [ChatMessage("user", "ciao")], response_format=schema
        )
    finally:
        await client.aclose()

    assert captured["response_format"] == schema
    assert json.loads(result.text) == {"reply_markdown": "ok"}


@pytest.mark.asyncio
async def test_complete_forwards_text_chunks_to_callback():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse(_delta("Ciao "), _delta("mondo", finish="stop")),
        )

    gateway, _, client = _gateway(handler)
    chunks: list[str] = []
    try:
        result = await gateway.complete(
            [ChatMessage("user", "saluta")], on_text=chunks.append
        )
    finally:
        await client.aclose()

    assert result.text == "Ciao mondo"
    assert chunks == ["Ciao ", "mondo"]


@pytest.mark.asyncio
async def test_stream_emits_text_reasoning_usage_and_done():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=_sse(
                _delta(reasoning="considero"),
                _delta("uno "),
                _delta("due", finish="stop"),
                {"usage": {"prompt_tokens": 4, "completion_tokens": 2}},
            ),
        )

    gateway, _, client = _gateway(handler)
    try:
        events = await _collect(gateway)
    finally:
        await client.aclose()

    kinds = [event.kind for event in events]
    assert kinds == ["reasoning", "text", "text", "usage", "done"]
    assert "".join(event.text for event in events if event.kind == "text") == "uno due"
    assert events[-1].finish_reason == "stop"
    assert events[-1].usage is not None
    assert events[-1].usage.prompt_tokens == 4


@pytest.mark.asyncio
async def test_stream_uses_single_terminal_event():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=_sse(_delta("x")))

    gateway, _, client = _gateway(handler)
    try:
        events = await _collect(gateway)
    finally:
        await client.aclose()

    assert [event.kind for event in events].count("done") == 1


@pytest.mark.asyncio
async def test_stream_ignores_comments_and_multiline_events():
    body = (
        b": keep-alive\n\n"
        b"data: {\"choices\":\n"
        b"data: [{\"delta\": {\"content\": \"ok\"}}]}\n\n"
        b"data: [DONE]\n\n"
    )

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body)

    gateway, _, client = _gateway(handler)
    try:
        events = await _collect(gateway)
    finally:
        await client.aclose()

    assert "".join(e.text for e in events if e.kind == "text") == "ok"


@pytest.mark.asyncio
async def test_rate_limit_is_retried_with_retry_after():
    calls: list[int] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(
                429,
                headers={"retry-after": "0.75"},
                json={"error": {"message": "slow down"}},
            )
        return httpx.Response(200, content=_sse(_delta("ok", finish="stop")))

    gateway, sleeps, client = _gateway(handler, retries=2)
    try:
        result = await gateway.complete([ChatMessage("user", "ciao")])
    finally:
        await client.aclose()

    assert result.text == "ok"
    assert len(calls) == 2
    assert sleeps == [0.75]


@pytest.mark.asyncio
async def test_rate_limit_exhausted_raises_typed_error():
    calls: list[int] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(
            429,
            json={"error": {"message": "rate limited"}},
        )

    gateway, sleeps, client = _gateway(handler, retries=1)
    try:
        with pytest.raises(RateLimitError) as caught:
            await gateway.complete([ChatMessage("user", "ciao")])
    finally:
        await client.aclose()

    assert caught.value.status == 429
    assert caught.value.retryable is True
    assert len(calls) == 2
    assert len(sleeps) == 1


@pytest.mark.asyncio
async def test_auth_error_is_not_retried():
    calls: list[int] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(
            401,
            json={"error": {"message": f"invalid key {KEY}"}},
        )

    gateway, sleeps, client = _gateway(handler, retries=2)
    try:
        with pytest.raises(AuthenticationError) as caught:
            await gateway.complete([ChatMessage("user", "ciao")])
    finally:
        await client.aclose()

    assert caught.value.status == 401
    assert KEY not in str(caught.value)
    assert "***" in str(caught.value)
    assert calls == [1]
    assert sleeps == []


@pytest.mark.asyncio
async def test_credit_error_has_actionable_message():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            402,
            json={"error": {"message": "insufficient credits"}},
        )

    gateway, _, client = _gateway(handler, retries=2)
    try:
        with pytest.raises(CreditError) as caught:
            await gateway.complete([ChatMessage("user", "ciao")])
    finally:
        await client.aclose()

    assert "Credito" in str(caught.value)
    assert "insufficient credits" in str(caught.value)
    assert caught.value.status == 402


@pytest.mark.asyncio
async def test_server_error_is_retried_then_reported():
    calls: list[int] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(503, text="temporaneo")
        return httpx.Response(500, json={"message": "guasto"})

    gateway, sleeps, client = _gateway(handler, retries=1)
    try:
        with pytest.raises(ProviderUnavailableError) as caught:
            await gateway.complete([ChatMessage("user", "ciao")])
    finally:
        await client.aclose()

    assert caught.value.status == 500
    assert "guasto" in str(caught.value)
    assert len(calls) == 2
    assert len(sleeps) == 1


@pytest.mark.asyncio
async def test_timeout_raises_gateway_timeout():
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("troppo lento")

    gateway, _, client = _gateway(handler)
    try:
        with pytest.raises(GatewayTimeoutError):
            await gateway.complete([ChatMessage("user", "ciao")])
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_network_error_is_retried_then_reported():
    calls: list[int] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        calls.append(1)
        raise httpx.ConnectError("rete assente")

    gateway, sleeps, client = _gateway(handler, retries=1)
    try:
        with pytest.raises(NetworkError):
            await gateway.complete([ChatMessage("user", "ciao")])
    finally:
        await client.aclose()

    assert len(calls) == 2
    assert len(sleeps) == 1


@pytest.mark.asyncio
async def test_stream_error_payload_is_raised():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=_sse(
                _delta("parziale"),
                {"error": {"message": "provider interrotto"}},
            ),
        )

    gateway, _, client = _gateway(handler)
    try:
        with pytest.raises(GatewayError) as caught:
            await _collect(gateway)
    finally:
        await client.aclose()

    assert "provider interrotto" in str(caught.value)


@pytest.mark.asyncio
async def test_invalid_stream_after_text_is_not_retried():
    calls: list[int] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        calls.append(1)
        body = (
            b'data: {"choices": [{"delta": {"content": "parziale"}}]}\n\n'
            b"data: non-json\n\n"
            b"data: [DONE]\n\n"
        )
        return httpx.Response(200, content=body)

    gateway, _, client = _gateway(handler, retries=2)
    try:
        with pytest.raises(InvalidResponseError):
            await _collect(gateway)
    finally:
        await client.aclose()

    assert len(calls) == 1


@pytest.mark.asyncio
async def test_custom_provider_url_and_no_reasoning():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=_sse(_delta("ok", finish="stop")))

    config = ProviderConfig(
        base_url="http://localhost:11434/v1/",
        model="locale",
        max_retries=0,
    )
    gateway, _, client = _gateway(handler, config=config)
    try:
        await gateway.complete(
            [ChatMessage("user", "ciao")], reasoning_effort=None
        )
    finally:
        await client.aclose()

    assert seen[0].url == "http://localhost:11434/v1/chat/completions"
    assert "reasoning" not in _body(seen[0])
    assert _body(seen[0])["model"] == "locale"
