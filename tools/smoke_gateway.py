"""Smoke test del gateway: una chiamata reale, senza mai stampare la chiave."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time

from book_consultant.config import DEFAULT_MODEL, STANDARD_MODEL
from book_consultant.keys import key_source
from book_consultant.llm import ChatMessage, GatewayError, LLMGateway, ProviderConfig

SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "risposta_smoke",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "ok": {"type": "boolean"},
                "messaggio": {"type": "string"},
            },
            "required": ["ok", "messaggio"],
            "additionalProperties": False,
        },
    },
}


async def run(args: argparse.Namespace) -> int:
    config = ProviderConfig(
        model=args.model,
        max_retries=1,
    )
    gateway = LLMGateway(config)
    if not gateway.has_key:
        print("Chiave OpenRouter assente: nessuna chiamata.", file=sys.stderr)
        return 2

    print(f"origine chiave: {key_source()} · modello: {config.model}")
    messages = [
        ChatMessage("system", "Sei un assistente conciso."),
        ChatMessage("user", args.prompt),
    ]
    started = time.perf_counter()
    try:
        if args.text:
            result = await gateway.complete(messages, max_tokens=args.max_tokens)
            payload = result.text
        else:
            result = await gateway.complete(
                messages,
                max_tokens=args.max_tokens,
                response_format=SCHEMA,
            )
            payload = result.text
            parsed = json.loads(payload)
            if parsed.get("ok") is not True:
                print(f"JSON inatteso: {parsed}", file=sys.stderr)
                return 3
    except GatewayError as exc:
        print(f"errore [{exc.kind}]: {exc}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"JSON non valido: {exc}", file=sys.stderr)
        return 3
    finally:
        await gateway.aclose()

    elapsed = time.perf_counter() - started
    usage = result.usage
    print(f"latenza: {elapsed:.2f} s · caratteri: {len(payload)}")
    if usage:
        cost = f" · costo: ${usage.cost:.6f}" if usage.cost is not None else ""
        print(
            f"token: {usage.prompt_tokens} + {usage.completion_tokens} "
            f"= {usage.total_tokens}{cost}"
        )
    print(f"risposta: {payload[:500]}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--prompt",
        default="Rispondi con ok=true e un messaggio di una frase.",
    )
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument(
        "--standard",
        action="store_true",
        help=f"usa il modello non-Contributor ({STANDARD_MODEL})",
    )
    parser.add_argument("--max-tokens", type=int, default=3000)
    parser.add_argument("--text", action="store_true", help="testo semplice")
    args = parser.parse_args()
    if args.standard:
        args.model = STANDARD_MODEL
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
