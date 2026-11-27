"""Tool degli agenti: schemi, permessi e validazione degli argomenti.

Il modello non esegue nulla: propone azioni con ``args_json``. Qui vivono la
descrizione dei tool, la matrice dei permessi per personalità e il validatore
degli argomenti. L'applicazione vera sta in ``proposals.py``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..repo import ValidationError

AGENTS = (
    "assistente",
    "ricercatore",
    "integratore",
    "rifinitore",
    "illustratore",
    "editore",
)

REFERENCE_SCHEMA = {
    "type": "string",
    "minLength": 1,
}

REWRITE_ARGS = {
    "type": "object",
    "properties": {
        "block_id": REFERENCE_SCHEMA,
        "text": {"type": "string"},
        "expected_hash": {"type": "string"},
        "base_revision": {"type": "string"},
        "start": {"type": "integer", "minimum": 0},
        "end": {"type": "integer", "minimum": 0},
    },
    "required": ["block_id", "text"],
    "additionalProperties": False,
}

INSERT_ARGS = {
    "type": "object",
    "properties": {
        "section_id": REFERENCE_SCHEMA,
        "after_block_id": REFERENCE_SCHEMA,
        "type": {
            "type": "string",
            "enum": [
                "paragraph",
                "heading",
                "quote",
                "list",
                "table",
                "image",
                "diagram",
                "code",
            ],
        },
        "text": {"type": "string"},
        "attrs": {"type": "object"},
        "base_revision": {"type": "string"},
    },
    "required": ["section_id", "text"],
    "additionalProperties": False,
}

DELETE_ARGS = {
    "type": "object",
    "properties": {
        "block_id": REFERENCE_SCHEMA,
        "expected_hash": {"type": "string"},
        "base_revision": {"type": "string"},
    },
    "required": ["block_id"],
    "additionalProperties": False,
}

SECTION_ARGS = {
    "type": "object",
    "properties": {
        "section_id": REFERENCE_SCHEMA,
        "parent_id": REFERENCE_SCHEMA,
        "title": {"type": "string", "minLength": 1},
        "base_revision": {"type": "string"},
    },
    "required": ["title"],
    "additionalProperties": False,
}

CONTEXT_ARGS = {
    "type": "object",
    "properties": {
        "include": {
            "type": "array",
            "items": {
                "type": "string",
                "enum": ["outline", "sources", "sessions", "selection"],
            },
        }
    },
    "additionalProperties": False,
}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args_schema: dict[str, Any]
    mutating: bool

    @property
    def required(self) -> list[str]:
        value = self.args_schema.get("required") or []
        return [str(item) for item in value]


TOOLS: dict[str, ToolSpec] = {
    "editor.context": ToolSpec(
        name="editor.context",
        description=(
            "Legge il contesto dell'editor (indice, fonti, sessioni, "
            "selezione). Non modifica nulla."
        ),
        args_schema=CONTEXT_ARGS,
        mutating=False,
    ),
    "proposal.rewrite": ToolSpec(
        name="proposal.rewrite",
        description=(
            "Sostituisce tutto il testo di un blocco, oppure l'intervallo "
            "start/end se indicato. Richiede block_id e text."
        ),
        args_schema=REWRITE_ARGS,
        mutating=True,
    ),
    "proposal.insert": ToolSpec(
        name="proposal.insert",
        description=(
            "Inserisce un blocco in una sezione, eventualmente dopo "
            "after_block_id. Richiede section_id e text."
        ),
        args_schema=INSERT_ARGS,
        mutating=True,
    ),
    "proposal.delete": ToolSpec(
        name="proposal.delete",
        description="Elimina un blocco (cancellazione logica).",
        args_schema=DELETE_ARGS,
        mutating=True,
    ),
    "proposal.section": ToolSpec(
        name="proposal.section",
        description=(
            "Rinomina la sezione section_id oppure ne crea una nuova con "
            "title, sotto parent_id se indicato."
        ),
        args_schema=SECTION_ARGS,
        mutating=True,
    ),
}

PERMISSIONS: dict[str, frozenset[str]] = {
    "assistente": frozenset(TOOLS),
    "ricercatore": frozenset({"editor.context"}),
    "integratore": frozenset(
        {"editor.context", "proposal.insert", "proposal.section"}
    ),
    "rifinitore": frozenset({"editor.context", "proposal.rewrite"}),
    "illustratore": frozenset({"editor.context", "proposal.rewrite"}),
    "editore": frozenset(
        {"editor.context", "proposal.rewrite", "proposal.section"}
    ),
}


class ToolError(ValueError):
    """Tool sconosciuto, non permesso o argomenti non validi."""


def validate_agent(agent: str) -> str:
    if agent not in PERMISSIONS:
        raise ValidationError(f"Agente sconosciuto: {agent}")
    return agent


def allowed_tools(agent: str) -> tuple[str, ...]:
    return tuple(name for name in TOOLS if name in PERMISSIONS.get(agent, ()))


def can_use(agent: str, tool: str) -> bool:
    return tool in PERMISSIONS.get(agent, ())


def check_permissions(agent: str, tools: list[str] | tuple[str, ...]) -> list[str]:
    """Errori di permesso, nell'ordine delle azioni."""
    errors: list[str] = []
    for tool in tools:
        if tool not in TOOLS:
            errors.append(f"Tool sconosciuto: {tool}")
        elif not can_use(agent, tool):
            errors.append(f"L'agente {agent} non può usare {tool}")
    return errors


def validate_action(tool: str, args: Mapping[str, Any]) -> None:
    spec = TOOLS.get(tool)
    if spec is None:
        raise ToolError(f"Tool sconosciuto: {tool}")
    validate_value(args, spec.args_schema, "args")


def validate_value(value: Any, schema: Mapping[str, Any], path: str) -> None:
    """Validatore del sottoinsieme JSON Schema usato dai tool."""
    expected = schema.get("type")
    if expected == "string":
        if not isinstance(value, str):
            raise ToolError(f"{path} deve essere una stringa")
        minimum = schema.get("minLength")
        if isinstance(minimum, int) and minimum > 0 and len(value) < minimum:
            raise ToolError(f"{path} è troppo corto")
        enum = schema.get("enum")
        if isinstance(enum, list) and value not in enum:
            raise ToolError(f"{path} non è tra i valori ammessi")
        return
    if expected == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            raise ToolError(f"{path} deve essere un intero")
        minimum = schema.get("minimum")
        if isinstance(minimum, int) and value < minimum:
            raise ToolError(f"{path} deve essere almeno {minimum}")
        return
    if expected == "number":
        if not isinstance(value, int | float) or isinstance(value, bool):
            raise ToolError(f"{path} deve essere un numero")
        return
    if expected == "boolean":
        if not isinstance(value, bool):
            raise ToolError(f"{path} deve essere un booleano")
        return
    if expected == "array":
        if not isinstance(value, list):
            raise ToolError(f"{path} deve essere una lista")
        items = schema.get("items")
        if isinstance(items, Mapping):
            for index, item in enumerate(value):
                validate_value(item, items, f"{path}[{index}]")
        return
    if expected == "object":
        if not isinstance(value, dict):
            raise ToolError(f"{path} deve essere un oggetto")
        properties = schema.get("properties") or {}
        required = schema.get("required") or []
        for key in required:
            if key not in value:
                raise ToolError(f"{path}.{key} è obbligatorio")
        if schema.get("additionalProperties") is False:
            extra = set(value) - set(properties)
            if extra:
                raise ToolError(
                    f"{path}: campi non ammessi: {', '.join(sorted(extra))}"
                )
        for key, item in value.items():
            child = properties.get(key)
            if isinstance(child, Mapping):
                validate_value(item, child, f"{path}.{key}")
        return
    raise ToolError(f"{path}: schema non supportato")


def tool_hints(agent: str) -> str:
    """Elenco compatto dei tool abilitati, da mettere nel system prompt."""
    names = allowed_tools(agent)
    if not names:
        return "Non hai tool disponibili: rispondi solo con il testo."
    lines = ["Tool disponibili per questo agente:"]
    for name in names:
        spec = TOOLS[name]
        required = ", ".join(spec.required) or "nessun campo obbligatorio"
        lines.append(f"- {name}: {spec.description} Campi: {required}.")
    lines.append(
        "Non usare altri tool. Se un tool non serve, lascia actions vuoto."
    )
    return "\n".join(lines)


def example_action(tool: str, args: Mapping[str, Any]) -> dict[str, str]:
    return {"tool": tool, "args_json": json.dumps(args, ensure_ascii=False)}
