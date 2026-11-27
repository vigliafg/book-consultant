"""Sonda dei motori diagrammi: `mmdc`, Graphviz `dot`, Node e Chrome.

Uso:
    python -m spikes.diagram_probe
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

DOT_SOURCE = """digraph book {
    rankdir=LR;
    node [shape=box, style=rounded];
    import [label="Import"];
    structure [label="Struttura"];
    review [label="Revisione"];
    export [label="Export"];
    import -> structure -> review -> export;
    review -> structure [label="itera", style=dashed];
}
"""

MERMAID_SOURCE = """flowchart LR
    A[Import] --> B[Struttura]
    B --> C[Revisione]
    C -->|itera| B
    C --> D[Export]
"""


def which_all(names: list[str]) -> dict[str, str | None]:
    return {name: shutil.which(name) for name in names}


def probe_dot() -> dict[str, object]:
    dot = shutil.which("dot")
    if not dot:
        return {"available": False}
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "graph.dot"
        target = Path(tmp) / "graph.svg"
        source.write_text(DOT_SOURCE, encoding="utf-8")
        t0 = time.perf_counter()
        proc = subprocess.run(
            [dot, "-Tsvg", str(source), "-o", str(target)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        return {
            "available": True,
            "path": dot,
            "version": subprocess.run(
                [dot, "-V"], capture_output=True, text=True, timeout=20
            ).stderr.strip(),
            "returncode": proc.returncode,
            "stderr": proc.stderr[:300],
            "render_ms": round(elapsed_ms, 2),
            "svg_bytes": target.stat().st_size if target.exists() else 0,
            "valid_svg": target.exists()
            and target.read_text(encoding="utf-8", errors="ignore").lstrip().startswith(
                "<?xml"
            ),
        }


def probe_mmdc() -> dict[str, object]:
    mmdc = shutil.which("mmdc")
    if not mmdc:
        return {
            "available": False,
            "install_hint": "npm install --prefix ~/.local/share/book-consultant/tools @mermaid-js/mermaid-cli",
        }
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "graph.mmd"
        target = Path(tmp) / "graph.svg"
        source.write_text(MERMAID_SOURCE, encoding="utf-8")
        t0 = time.perf_counter()
        proc = subprocess.run(
            [mmdc, "-i", str(source), "-o", str(target), "-b", "transparent"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        return {
            "available": True,
            "path": mmdc,
            "version": subprocess.run(
                [mmdc, "--version"], capture_output=True, text=True, timeout=60
            ).stdout.strip(),
            "returncode": proc.returncode,
            "stderr": proc.stderr[-500:],
            "render_ms": round(elapsed_ms, 2),
            "svg_bytes": target.stat().st_size if target.exists() else 0,
        }


def main() -> None:
    tools = which_all(
        [
            "mmdc",
            "dot",
            "node",
            "npm",
            "npx",
            "google-chrome",
            "google-chrome-stable",
            "chromium",
            "chromium-browser",
        ]
    )
    report = {
        "tools": tools,
        "node_version": subprocess.run(
            ["node", "--version"], capture_output=True, text=True, timeout=20
        ).stdout.strip()
        if tools["node"]
        else None,
        "graphviz": probe_dot(),
        "mermaid": probe_mmdc(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
