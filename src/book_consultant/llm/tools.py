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

TABLE_ARGS = {
    "type": "object",
    "properties": {
        "section_id": REFERENCE_SCHEMA,
        "after_block_id": REFERENCE_SCHEMA,
        "replace_block_id": REFERENCE_SCHEMA,
        "expected_hash": {"type": "string"},
        "columns": {
            "type": "array",
            "minItems": 1,
            "items": {"type": "string", "minLength": 1},
        },
        "rows": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "array",
                "minItems": 1,
                "items": {"type": "string"},
            },
        },
        "caption": {"type": "string"},
        "base_revision": {"type": "string"},
    },
    "required": ["section_id", "columns", "rows"],
    "additionalProperties": False,
}

DIAGRAM_ARGS = {
    "type": "object",
    "properties": {
        "section_id": REFERENCE_SCHEMA,
        "after_block_id": REFERENCE_SCHEMA,
        "replace_block_id": REFERENCE_SCHEMA,
        "expected_hash": {"type": "string"},
        "title": {"type": "string", "minLength": 1},
        "source": {"type": "string", "minLength": 1},
        "caption": {"type": "string"},
        "base_revision": {"type": "string"},
    },
    "required": ["section_id", "title", "source"],
    "additionalProperties": False,
}

IMAGE_ARGS = {
    "type": "object",
    "properties": {
        "section_id": REFERENCE_SCHEMA,
        "after_block_id": REFERENCE_SCHEMA,
        "replace_block_id": REFERENCE_SCHEMA,
        "expected_hash": {"type": "string"},
        "prompt": {"type": "string", "minLength": 1},
        "alt": {"type": "string", "minLength": 1},
        "caption": {"type": "string"},
        "aspect_ratio": {
            "type": "string",
            "enum": ["1:1", "4:3", "3:4", "16:9", "9:16"],
        },
        "base_revision": {"type": "string"},
    },
    "required": ["section_id", "prompt", "alt"],
    "additionalProperties": False,
}

OUTLINE_ITEM_ARGS = {
    "type": "object",
    "properties": {
        "section_id": REFERENCE_SCHEMA,
        "title": {"type": "string", "minLength": 1},
        "parent_id": REFERENCE_SCHEMA,
        "after_section_id": REFERENCE_SCHEMA,
    },
    "required": ["title"],
    "additionalProperties": False,
}

OUTLINE_ARGS = {
    "type": "object",
    "properties": {
        "sections": {
            "type": "array",
            "minItems": 1,
            "items": OUTLINE_ITEM_ARGS,
        },
        "base_revision": {"type": "string"},
    },
    "required": ["sections"],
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
            "Richiede un ampliamento del contesto (indice, fonti, sessioni, "
            "selezione). Il contesto principale è già incluso nel messaggio: "
            "non serve per ottenere il documento."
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
    "proposal.table": ToolSpec(
        name="proposal.table",
        description=(
            "Crea o sostituisce una tabella con columns e rows. Può inserirla "
            "dopo after_block_id o trasformare replace_block_id. Usa caption "
            "per la didascalia."
        ),
        args_schema=TABLE_ARGS,
        mutating=True,
    ),
    "proposal.diagram": ToolSpec(
        name="proposal.diagram",
        description=(
            "Crea o sostituisce un diagramma Mermaid con title e source; "
            "caption è facoltativa. Non genera immagini."
        ),
        args_schema=DIAGRAM_ARGS,
        mutating=True,
    ),
    "proposal.image": ToolSpec(
        name="proposal.image",
        description=(
            "Registra una richiesta di figura con prompt, alt e caption. "
            "L'immagine viene generata in una fase successiva, solo dopo "
            "l'approvazione dell'utente."
        ),
        args_schema=IMAGE_ARGS,
        mutating=True,
    ),
    "proposal.outline": ToolSpec(
        name="proposal.outline",
        description=(
            "Crea, rinomina o sposta più sezioni in un solo intervento. Ogni "
            "voce richiede title e può indicare section_id, parent_id e "
            "after_section_id. Per una nuova sezione ometti section_id oppure "
            "usa un'etichetta temporanea (es. new_parte1) e richiamala nelle "
            "voci successive."
        ),
        args_schema=OUTLINE_ARGS,
        mutating=True,
    ),
}

PERMISSIONS: dict[str, frozenset[str]] = {
    "assistente": frozenset(TOOLS),
    "ricercatore": frozenset({"editor.context"}),
    "integratore": frozenset(
        {
            "editor.context",
            "proposal.insert",
            "proposal.section",
            "proposal.outline",
        }
    ),
    "rifinitore": frozenset({"editor.context", "proposal.rewrite"}),
    "illustratore": frozenset(
        {
            "editor.context",
            "proposal.rewrite",
            "proposal.table",
            "proposal.diagram",
            "proposal.image",
        }
    ),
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
    _validate_semantics(tool, args)


def _validate_semantics(tool: str, args: Mapping[str, Any]) -> None:
    """Regole che il sottoinsieme JSON Schema non esprime da solo."""
    if tool in {"proposal.table", "proposal.diagram", "proposal.image"}:
        after = args.get("after_block_id")
        replace = args.get("replace_block_id")
        if after and replace:
            raise ToolError(
                "after_block_id e replace_block_id non possono convivere"
            )
        if tool == "proposal.image":
            if len(str(args.get("prompt") or "")) > 4000:
                raise ToolError("prompt della figura troppo lungo")
            if len(str(args.get("alt") or "")) > 500:
                raise ToolError("alt della figura troppo lungo")
    if tool == "proposal.table":
        columns = args.get("columns") or []
        rows = args.get("rows") or []
        if len(columns) > 16:
            raise ToolError("La tabella supera 16 colonne")
        if len(rows) > 200:
            raise ToolError("La tabella supera 200 righe")
        for index, row in enumerate(rows, 1):
            if len(row) != len(columns):
                raise ToolError(
                    f"La riga {index} deve avere {len(columns)} celle"
                )
    if tool == "proposal.diagram" and len(
        str(args.get("source") or "")
    ) > 20000:
        raise ToolError("Sorgente del diagramma troppo lunga")
    if tool == "proposal.outline":
        sections = args.get("sections") or []
        seen: set[str] = set()
        for item in sections:
            section_id = item.get("section_id")
            if not isinstance(section_id, str) or not section_id:
                continue
            if section_id in seen:
                raise ToolError(
                    f"La sezione {section_id} compare più volte nell'outline"
                )
            seen.add(section_id)
            if item.get("after_section_id") == section_id:
                raise ToolError(
                    "Una sezione non può essere spostata dopo se stessa"
                )
            if item.get("parent_id") == section_id:
                raise ToolError(
                    "Una sezione non può essere figlia di se stessa"
                )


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
        minimum = schema.get("minItems")
        if isinstance(minimum, int) and minimum > 0 and len(value) < minimum:
            raise ToolError(f"{path} deve avere almeno {minimum} elementi")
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
        properties = ", ".join(spec.args_schema.get("properties") or {})
        required = ", ".join(spec.required) or "nessun campo"
        lines.append(
            f"- {name}: {spec.description} Argomenti: {properties}. "
            f"Obbligatori: {required}."
        )
    lines.append(
        "Non usare altri tool. Se un tool non serve, lascia actions vuoto."
    )
    return "\n".join(lines)


def example_action(tool: str, args: Mapping[str, Any]) -> dict[str, str]:
    return {"tool": tool, "args_json": json.dumps(args, ensure_ascii=False)}
