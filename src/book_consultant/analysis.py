"""Controlli di coerenza per l'Editore: problemi strutturali e testuali.

Il modulo è puro rispetto a Flet: legge i repository e restituisce un elenco
di problemi con gravità e riferimenti. L'Editore lo usa tramite il tool
``doc.analyze``; la UI non lo chiama direttamente.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .models import Block, Section

SEVERITIES = ("error", "warning", "info")
SEVERITY_LABELS = {"error": "Errore", "warning": "Avviso", "info": "Nota"}
MAX_PARAGRAPH = 1200
MAX_EXCERPT = 90

_TODO = re.compile(r"\b(TODO|TBD|FIXME|XXX)\b", re.IGNORECASE)
_PLACEHOLDER = re.compile(
    r"(lorem ipsum|da completare|da scrivere|\[Figura:)", re.IGNORECASE
)
_REPEATED_WORD = re.compile(r"\b(\w{3,})\s+\1\b", re.IGNORECASE)


@dataclass(frozen=True)
class CheckIssue:
    code: str
    severity: str
    message: str
    section_id: str = ""
    section_title: str = ""
    block_id: str = ""
    excerpt: str = ""

    def as_metadata(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "section_id": self.section_id,
            "section_title": self.section_title,
            "block_id": self.block_id,
            "excerpt": self.excerpt,
        }


def run_checks(
    state,
    *,
    section_id: str | None = None,
) -> tuple[CheckIssue, ...]:
    """Controlli sull'intero documento o su una sola sezione."""
    document = getattr(state, "document", None)
    if document is None:
        return (CheckIssue("no_document", "error", "Nessun documento aperto"),)
    sections = state.repos.sections.list_for_document(document.id)
    if section_id is not None:
        sections = [item for item in sections if item.id == section_id]
        if not sections:
            return (
                CheckIssue(
                    "unknown_section",
                    "error",
                    "La sezione indicata non esiste",
                ),
            )
    if not sections and section_id is None:
        return (
            CheckIssue(
                "empty_document",
                "error",
                "Il documento non ha sezioni: manca la struttura di base.",
            ),
        )

    blocks_by_section: dict[str, list[Block]] = {}
    for block in state.repos.blocks.list_for_document(document.id):
        blocks_by_section.setdefault(block.section_id, []).append(block)

    issues: list[CheckIssue] = []
    issues.extend(_duplicate_titles(sections))
    for section in sections:
        blocks = blocks_by_section.get(section.id, [])
        issues.extend(_section_checks(section, blocks))
        for block in blocks:
            issues.extend(_block_checks(section, block))
    order = {section.id: index for index, section in enumerate(sections)}
    return tuple(
        sorted(
            issues,
            key=lambda issue: (
                order.get(issue.section_id, len(order)),
                SEVERITIES.index(issue.severity)
                if issue.severity in SEVERITIES
                else len(SEVERITIES),
                issue.code,
            ),
        )
    )


def _duplicate_titles(sections: list[Section]) -> list[CheckIssue]:
    seen: dict[str, str] = {}
    issues: list[CheckIssue] = []
    for section in sections:
        key = " ".join(section.title.lower().split())
        if not key:
            issues.append(
                CheckIssue(
                    "empty_section_title",
                    "warning",
                    "Una sezione non ha titolo.",
                    section_id=section.id,
                    section_title=section.title,
                )
            )
            continue
        if key in seen:
            issues.append(
                CheckIssue(
                    "duplicate_section_title",
                    "warning",
                    f"Titolo di sezione ripetuto: «{section.title}».",
                    section_id=section.id,
                    section_title=section.title,
                )
            )
        else:
            seen[key] = section.id
    return issues


def _section_checks(section: Section, blocks: list[Block]) -> list[CheckIssue]:
    if not blocks:
        return [
            CheckIssue(
                "empty_section",
                "warning",
                "La sezione è vuota: contiene solo il titolo.",
                section_id=section.id,
                section_title=section.title,
            )
        ]
    return []


def _block_checks(section: Section, block: Block) -> list[CheckIssue]:
    issues: list[CheckIssue] = []
    text = block.text.strip()
    base = {
        "section_id": section.id,
        "section_title": section.title,
        "block_id": block.id,
        "excerpt": _excerpt(text),
    }
    if block.type in {"paragraph", "heading", "quote", "list", "code"} and not text:
        issues.append(
            CheckIssue("empty_block", "warning", "Blocco vuoto.", **base)
        )
        return issues
    if _TODO.search(text):
        issues.append(
            CheckIssue(
                "todo_marker",
                "warning",
                "Segnaposto da completare (TODO/TBD/FIXME).",
                **base,
            )
        )
    if _PLACEHOLDER.search(text):
        issues.append(
            CheckIssue(
                "placeholder",
                "info",
                "Testo segnaposto o figura mancante.",
                **base,
            )
        )
    if block.type == "paragraph":
        if len(text) > MAX_PARAGRAPH:
            issues.append(
                CheckIssue(
                    "long_paragraph",
                    "info",
                    f"Paragrafo molto lungo ({len(text)} caratteri).",
                    **base,
                )
            )
        match = _REPEATED_WORD.search(text)
        if match:
            issues.append(
                CheckIssue(
                    "repeated_word",
                    "warning",
                    f"Parola ripetuta: «{match.group(1)}».",
                    **base,
                )
            )
        if text.count("(") != text.count(")"):
            issues.append(
                CheckIssue(
                    "unbalanced_parentheses",
                    "info",
                    "Parentesi non bilanciate nel paragrafo.",
                    **base,
                )
            )
    if block.type == "image":
        attrs = block.attrs
        has_file = bool(attrs.get("rel_path") or attrs.get("asset_id"))
        if not has_file:
            issues.append(
                CheckIssue(
                    "image_requested",
                    "warning",
                    "Figura richiesta ma non ancora generata.",
                    **base,
                )
            )
        if not str(attrs.get("caption") or "").strip():
            issues.append(
                CheckIssue(
                    "image_without_caption",
                    "info",
                    "Figura senza didascalia.",
                    **base,
                )
            )
        if not str(attrs.get("alt") or block.text or "").strip():
            issues.append(
                CheckIssue(
                    "image_without_alt",
                    "warning",
                    "Figura senza testo alternativo.",
                    **base,
                )
            )
    if block.type == "diagram":
        if not str(block.attrs.get("title") or "").strip():
            issues.append(
                CheckIssue(
                    "diagram_without_title",
                    "info",
                    "Diagramma senza titolo.",
                    **base,
                )
            )
        if str(block.attrs.get("render_status") or "") == "source":
            issues.append(
                CheckIssue(
                    "diagram_source_only",
                    "info",
                    "Il diagramma verrà esportato come sorgente Mermaid.",
                    **base,
                )
            )
    if block.type == "table" and not str(
        block.attrs.get("caption") or ""
    ).strip():
        issues.append(
            CheckIssue(
                "table_without_caption",
                "info",
                "Tabella senza didascalia.",
                **base,
            )
        )
    return issues


def render_report(
    issues: tuple[CheckIssue, ...] | list[CheckIssue],
    *,
    title: str = "Controlli editoriali",
) -> str:
    """Report in Markdown nella forma attesa dall'Editore."""
    counts = {severity: 0 for severity in SEVERITIES}
    for issue in issues:
        counts[issue.severity] = counts.get(issue.severity, 0) + 1
    lines = [
        f"# {title}",
        "",
        "## Sintesi",
        "",
        f"- Errori: {counts['error']} · Avvisi: {counts['warning']} · "
        f"Note: {counts['info']}",
    ]
    if not issues:
        lines.extend(
            ["", "Nessun problema rilevato: struttura e testo sono coerenti."]
        )
        return "\n".join(lines) + "\n"
    lines.extend(["", "## Problemi per sezione", ""])
    current: str | None = None
    for issue in issues:
        heading = issue.section_title or "Documento"
        if heading != current:
            lines.extend([f"### {heading}", ""])
            current = heading
        label = SEVERITY_LABELS.get(issue.severity, issue.severity)
        detail = f"- **{label}** · {issue.message}"
        if issue.excerpt:
            detail += f" — «{issue.excerpt}»"
        lines.append(detail)
    lines.extend(["", "## Azioni proposte", ""])
    codes = {issue.code for issue in issues}
    actions: list[str] = []
    if codes & {"empty_section", "empty_block", "empty_section_title"}:
        actions.append("Completa le sezioni e i blocchi vuoti.")
    if "duplicate_section_title" in codes:
        actions.append("Differenzia i titoli delle sezioni ripetuti.")
    if codes & {"todo_marker", "placeholder"}:
        actions.append("Sostituisci i segnaposto con il testo definitivo.")
    if "image_requested" in codes:
        actions.append("Genera o importa le figure mancanti.")
    if "diagram_source_only" in codes:
        actions.append("Installa `mmdc` o semplifica i diagrammi non convertibili.")
    if codes & {"repeated_word", "unbalanced_parentheses", "long_paragraph"}:
        actions.append("Rifinisci i paragrafi segnalati.")
    if not actions:
        actions.append("Nessuna azione urgente.")
    lines.extend(f"- {action}" for action in actions)
    return "\n".join(lines) + "\n"


def _excerpt(text: str) -> str:
    compact = " ".join(text.split())
    return compact[:MAX_EXCERPT] + ("…" if len(compact) > MAX_EXCERPT else "")


__all__ = [
    "CheckIssue",
    "MAX_PARAGRAPH",
    "SEVERITIES",
    "SEVERITY_LABELS",
    "render_report",
    "run_checks",
]
