"""Diagrammi Mermaid: ``mmdc`` prima, ``dot`` come fallback, altrimenti sorgente.

La catena è deliberata: un diagramma con etichette non diventa mai
un'immagine in silenzio. Se nessun motore sa renderizzarlo, resta la sorgente
Mermaid e l'export lo dichiara.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MMDC_TIMEOUT = 90
DOT_TIMEOUT = 30
_WIDTH = "1400"

_UNSUPPORTED = re.compile(
    r"^\s*(sequenceDiagram|classDiagram|stateDiagram|erDiagram|journey|gantt|"
    r"pie|mindmap|timeline|gitGraph|C4\w+|sankey|quadrantChart|xychart|"
    r"block-beta|architecture-beta|packet-beta|requirementDiagram)\b",
    re.IGNORECASE,
)
_HEADER = re.compile(r"^\s*(flowchart|graph)\s+(TD|TB|BT|LR|RL)\b", re.IGNORECASE)
_ARROW = re.compile(r"\s*(-->|---|-.->|==>|--)\s*")
_NODE = re.compile(r"^([\w-]+)(?:\[(.*)\]|\((.*)\)|\{(.*)\})?$")
_SKIP = re.compile(
    r"^\s*(%%|classDef|class\s|style\s|linkStyle|click\s|direction\s|"
    r"subgraph\b|end\b|title\s)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DiagramRender:
    engine: str
    path: Path | None
    message: str = ""

    @property
    def rendered(self) -> bool:
        return self.path is not None and self.path.exists()


@dataclass(frozen=True)
class DiagramReport:
    rendered: int = 0
    sources: int = 0
    warnings: tuple[str, ...] = ()


def flowchart_to_dot(source: str) -> str | None:
    """Converte un flowchart Mermaid in DOT; ``None`` se non è convertibile."""
    lines = [line.strip() for line in (source or "").splitlines() if line.strip()]
    if not lines or _UNSUPPORTED.match(lines[0]):
        return None
    header = _HEADER.match(lines[0])
    if header is None:
        return None
    direction = header.group(2).upper()
    rankdir = {"TD": "TB", "TB": "TB", "BT": "BT", "LR": "LR", "RL": "RL"}[
        direction
    ]
    nodes: dict[str, tuple[str, str]] = {}
    edges: list[tuple[str, str, str]] = []
    for line in lines[1:]:
        if _SKIP.match(line):
            if line.lower().startswith(("subgraph", "end")):
                return None
            continue
        parsed = _parse_line(line, nodes, edges)
        if parsed is False:
            return None
    if not edges:
        return None
    for source_id, target_id, _label in edges:
        nodes.setdefault(source_id, (source_id, "box"))
        nodes.setdefault(target_id, (target_id, "box"))
    out = [
        "digraph G {",
        f"  rankdir={rankdir};",
        '  graph [bgcolor="transparent"];',
        '  node [shape="box", style="rounded", fontname="Helvetica"];',
        '  edge [fontname="Helvetica"];',
    ]
    for node_id, (label, shape) in nodes.items():
        label_dot = _escape(label or node_id)
        out.append(f'  "{node_id}" [label="{label_dot}", shape="{shape}"];')
    for source_id, target_id, label in edges:
        suffix = f' [label="{_escape(label)}"]' if label else ""
        out.append(f'  "{source_id}" -> "{target_id}"{suffix};')
    out.append("}")
    return "\n".join(out) + "\n"


def _parse_line(
    line: str,
    nodes: dict[str, tuple[str, str]],
    edges: list[tuple[str, str, str]],
) -> bool | None:
    parts = _ARROW.split(line)
    if len(parts) < 3 or len(parts) % 2 == 0:
        return False
    current = parts[0].strip()
    label = ""
    for index in range(1, len(parts), 2):
        rest = parts[index + 1].strip()
        if rest.startswith("|"):
            end = rest.find("|", 1)
            if end == -1:
                return False
            label = rest[1:end].strip()
            rest = rest[end + 1 :].strip()
        target = _parse_node(rest)
        if target is None:
            return False
        origin = _parse_node(current)
        if origin is None:
            return False
        nodes.setdefault(origin[0], (origin[1], origin[2]))
        nodes.setdefault(target[0], (target[1], target[2]))
        edges.append((origin[0], target[0], label))
        current = target[0]
        label = ""
    return True


def _parse_node(token: str) -> tuple[str, str, str] | None:
    match = _NODE.match(token.strip())
    if match is None:
        return None
    node_id = match.group(1)
    if match.group(2) is not None:
        return node_id, match.group(2).strip(), "box"
    if match.group(3) is not None:
        return node_id, match.group(3).strip(), "ellipse"
    if match.group(4) is not None:
        return node_id, match.group(4).strip(), "diamond"
    return node_id, "", "box"


def _escape(value: str) -> str:
    text = value.replace("\\", "\\\\").replace('"', "'")
    text = re.sub(r"<br\s*/?>", r"\\n", text, flags=re.IGNORECASE)
    text = text.replace("\n", "\\n")
    return text[:200]


def render_diagram(
    source: str,
    output: Path,
    *,
    which: Callable[[str], str | None] = shutil.which,
    runner: Callable[..., Any] = subprocess.run,
    timeout: int = DOT_TIMEOUT,
) -> DiagramRender:
    """Renderizza con mmdc, poi con dot; altrimenti restituisce la sorgente."""
    text = (source or "").strip()
    if not text:
        return DiagramRender("", None, "sorgente vuota")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    mmdc = which("mmdc")
    if mmdc:
        with tempfile.TemporaryDirectory(prefix="book-consultant-mmd-") as temp:
            source_path = Path(temp) / "diagram.mmd"
            source_path.write_text(text + "\n", encoding="utf-8")
            args = [
                mmdc,
                "-i",
                str(source_path),
                "-o",
                str(output),
                "-b",
                "transparent",
                "-w",
                _WIDTH,
            ]
            if _run(runner, args, None, timeout) and output.exists() and (
                output.stat().st_size > 0
            ):
                return DiagramRender("mmdc", output)
    dot = which("dot")
    dot_source = flowchart_to_dot(text)
    if dot and dot_source:
        args = [dot, "-Tpng", "-o", str(output)]
        if _run(runner, args, dot_source, timeout) and output.exists() and (
            output.stat().st_size > 0
        ):
            return DiagramRender("dot", output)
    return DiagramRender(
        "",
        None,
        "Nessun motore ha renderizzato il diagramma: resta la sorgente "
        "Mermaid.",
    )


def _run(
    runner: Callable[..., Any],
    args: list[str],
    input_text: str | None,
    timeout: int,
) -> bool:
    try:
        result = runner(
            args,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return getattr(result, "returncode", 0) == 0


def render_document_diagrams(
    state,
    assets_dir: Path,
    *,
    which: Callable[[str], str | None] = shutil.which,
    runner: Callable[..., Any] = subprocess.run,
) -> DiagramReport:
    """Renderizza i diagrammi del documento e aggiorna gli attributi dei blocchi."""
    document = getattr(state, "document", None)
    if document is None:
        return DiagramReport()
    diagrams_dir = Path(assets_dir) / "diagrams"
    rendered = 0
    sources = 0
    warnings: list[str] = []
    for block in state.repos.blocks.list_for_document(document.id):
        if block.type != "diagram" or not block.text.strip():
            continue
        digest = hashlib.sha256(block.text.encode("utf-8")).hexdigest()
        attrs = dict(block.attrs)
        output = diagrams_dir / f"{block.id}.png"
        if (
            attrs.get("source_sha256") == digest
            and attrs.get("rendered_path")
            and output.exists()
        ):
            rendered += 1
            continue
        result = render_diagram(block.text, output, which=which, runner=runner)
        if result.rendered:
            attrs.update(
                {
                    "render_status": "rendered",
                    "render_engine": result.engine,
                    "rendered_path": f"diagrams/{output.name}",
                    "source_sha256": digest,
                }
            )
            state.repos.blocks.update_attrs(block.id, attrs)
            rendered += 1
        else:
            attrs = {
                key: value
                for key, value in attrs.items()
                if key not in {"rendered_path", "render_engine"}
            }
            attrs["render_status"] = "source"
            attrs["source_sha256"] = digest
            state.repos.blocks.update_attrs(block.id, attrs)
            sources += 1
            warnings.append(
                f"Diagramma «{attrs.get('title') or block.id}» esportato come "
                "sorgente Mermaid."
            )
    return DiagramReport(
        rendered=rendered, sources=sources, warnings=tuple(warnings)
    )


__all__ = [
    "DiagramRender",
    "DiagramReport",
    "flowchart_to_dot",
    "render_diagram",
    "render_document_diagrams",
]
