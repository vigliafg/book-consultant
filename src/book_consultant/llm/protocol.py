"""Protocollo JSON degli agenti: schema strict, parsing e riparazione.

La risposta è sempre un oggetto con ``reply_markdown``, ``actions`` e ``done``.
Ogni azione porta il nome del tool e ``args_json``, che è una **stringa** JSON:
è il compromesso che rende lo schema strict accettabile da tutti i provider.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .client import ChatMessage

PROTOCOL_FIELDS = ("reply_markdown", "actions", "done")
ACTION_FIELDS = ("tool", "args_json")
MAX_REPAIR_TEXT = 4000


class ProtocolError(ValueError):
    """La risposta del modello non rispetta il protocollo."""

    def __init__(self, reason: str, *, text: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.text = text


@dataclass(frozen=True)
class Action:
    tool: str
    args: dict[str, Any]
    args_json: str

    def as_dict(self) -> dict[str, str]:
        return {"tool": self.tool, "args_json": self.args_json}


@dataclass(frozen=True)
class AgentResponse:
    reply_markdown: str
    actions: tuple[Action, ...] = ()
    done: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "reply_markdown": self.reply_markdown,
            "actions": [action.as_dict() for action in self.actions],
            "done": self.done,
        }


RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "book_consultant_response",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "reply_markdown": {"type": "string"},
                "actions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "tool": {"type": "string"},
                            "args_json": {"type": "string"},
                        },
                        "required": ["tool", "args_json"],
                        "additionalProperties": False,
                    },
                },
                "done": {"type": "boolean"},
            },
            "required": ["reply_markdown", "actions", "done"],
            "additionalProperties": False,
        },
    },
}


def parse_response(text: str) -> AgentResponse:
    """Valida la risposta e converte ``args_json`` in oggetti."""
    if not isinstance(text, str) or not text.strip():
        raise ProtocolError("La risposta è vuota", text=text or "")
    cleaned = _strip_code_fence(text.strip())
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ProtocolError(f"JSON non valido: {exc.msg}", text=text) from exc
    if not isinstance(payload, dict):
        raise ProtocolError("La risposta non è un oggetto JSON", text=text)

    extra = set(payload) - set(PROTOCOL_FIELDS)
    if extra:
        raise ProtocolError(
            f"Campi non ammessi nella risposta: {', '.join(sorted(extra))}",
            text=text,
        )
    for field in PROTOCOL_FIELDS:
        if field not in payload:
            raise ProtocolError(f"Campo obbligatorio mancante: {field}", text=text)

    reply = payload["reply_markdown"]
    if not isinstance(reply, str):
        raise ProtocolError("reply_markdown deve essere una stringa", text=text)
    done = payload["done"]
    if not isinstance(done, bool):
        raise ProtocolError("done deve essere un booleano", text=text)
    raw_actions = payload["actions"]
    if not isinstance(raw_actions, list):
        raise ProtocolError("actions deve essere una lista", text=text)

    actions: list[Action] = []
    for index, raw in enumerate(raw_actions, 1):
        if not isinstance(raw, dict):
            raise ProtocolError(f"L'azione {index} non è un oggetto", text=text)
        extra = set(raw) - set(ACTION_FIELDS)
        if extra:
            raise ProtocolError(
                f"Campi non ammessi nell'azione {index}: {', '.join(sorted(extra))}",
                text=text,
            )
        for field in ACTION_FIELDS:
            if field not in raw:
                raise ProtocolError(
                    f"Campo mancante nell'azione {index}: {field}", text=text
                )
        tool = raw["tool"]
        if not isinstance(tool, str) or not tool.strip():
            raise ProtocolError(
                f"tool dell'azione {index} non valido", text=text
            )
        args_json = raw["args_json"]
        if not isinstance(args_json, str):
            raise ProtocolError(
                f"args_json dell'azione {index} deve essere una stringa",
                text=text,
            )
        args = _parse_args(args_json, index, text)
        actions.append(Action(tool=tool.strip(), args=args, args_json=args_json))

    return AgentResponse(
        reply_markdown=reply,
        actions=tuple(actions),
        done=done,
    )


def repair_message(error: ProtocolError, bad_text: str) -> ChatMessage:
    """Messaggio utente che chiede al modello di correggere una sola volta."""
    detail = bad_text.strip()
    if len(detail) > MAX_REPAIR_TEXT:
        detail = detail[:MAX_REPAIR_TEXT] + "…"
    return ChatMessage(
        "user",
        "La tua risposta precedente non rispetta il protocollo.\n"
        f"Errore: {error.reason}\n"
        "Rispondi di nuovo e **solo** con un oggetto JSON valido, senza testo "
        "fuori dal JSON, con i campi reply_markdown, actions e done. "
        "Ogni azione deve avere tool e args_json come stringa JSON.\n\n"
        f"Risposta da correggere:\n{detail}",
    )


def fallback_response(text: str) -> AgentResponse:
    """Risposta testuale quando anche la riparazione fallisce.

    Nessuna azione viene eseguita: il testo resta visibile all'utente.
    """
    return AgentResponse(
        reply_markdown=text.strip() or "Il modello non ha restituito testo.",
        actions=(),
        done=True,
    )


def partial_reply(text: str) -> str:
    """Estrae il prefisso di ``reply_markdown`` da un JSON ancora incompleto.

    Serve alla chat per mostrare le parole mentre arrivano. Non valida il
    protocollo: se il campo non è ancora iniziato restituisce una stringa
    vuota, e si ferma al primo errore di escape.
    """
    marker = '"reply_markdown"'
    start = text.find(marker)
    if start < 0:
        return ""
    colon = text.find(":", start + len(marker))
    if colon < 0:
        return ""
    quote = text.find('"', colon + 1)
    if quote < 0:
        return ""
    result: list[str] = []
    index = quote + 1
    escaped = False
    while index < len(text):
        char = text[index]
        if escaped:
            if char == "u":
                if index + 4 >= len(text):
                    break
                try:
                    result.append(chr(int(text[index + 1 : index + 5], 16)))
                except ValueError:
                    break
                index += 5
                escaped = False
                continue
            result.append(_ESCAPES.get(char, char))
            escaped = False
            index += 1
            continue
        if char == "\\":
            escaped = True
            index += 1
            continue
        if char == '"':
            break
        result.append(char)
        index += 1
    return "".join(result)


_ESCAPES = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "b": "\b",
    "f": "\f",
    '"': '"',
    "\\": "\\",
    "/": "/",
}


def _parse_args(args_json: str, index: int, text: str) -> dict[str, Any]:
    try:
        parsed = json.loads(args_json or "{}")
    except json.JSONDecodeError as exc:
        raise ProtocolError(
            f"args_json dell'azione {index} non è JSON valido: {exc.msg}",
            text=text,
        ) from exc
    if not isinstance(parsed, dict):
        raise ProtocolError(
            f"args_json dell'azione {index} deve essere un oggetto", text=text
        )
    return parsed


def _strip_code_fence(text: str) -> str:
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    if len(lines) < 3 or not lines[-1].strip().startswith("```"):
        return text
    return "\n".join(lines[1:-1]).strip()


def action_target(action: Mapping[str, Any]) -> str:
    """Etichetta leggibile del target di un'azione, per log e test."""
    args = action.get("args") or {}
    for key in ("block_id", "section_id", "document_id"):
        value = args.get(key)
        if isinstance(value, str) and value:
            return value
    return ""
