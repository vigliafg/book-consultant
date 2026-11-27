from __future__ import annotations

from types import SimpleNamespace

from book_consultant.config import app_paths
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.render import render_block, render_warnings
from book_consultant.rendering.mermaid import (
    DiagramReport,
    flowchart_to_dot,
    render_diagram,
    render_document_diagrams,
)


class FakeRunner:
    def __init__(self, tools: set[str] | None = None) -> None:
        self.tools = tools or {"mmdc", "dot"}
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        tool = args[0].rsplit("/", 1)[-1]
        if tool in self.tools:
            output = args[args.index("-o") + 1]
            with open(output, "wb") as handle:
                handle.write(b"PNG-FINTO")
            return SimpleNamespace(returncode=0, stderr="")
        return SimpleNamespace(returncode=1, stderr="errore")


def _which(available: set[str]):
    def resolve(name: str):
        return f"/usr/bin/{name}" if name in available else None

    return resolve


FLOWCHART = """flowchart TD
    A[Inizio] --> B{Scelta}
    B -->|sì| C[Fine]
    B -->|no| D[Altro]
"""


def test_flowchart_to_dot_keeps_nodes_labels_and_edges():
    dot = flowchart_to_dot(FLOWCHART)

    assert dot is not None
    assert dot.startswith("digraph G {")
    assert "rankdir=TB;" in dot
    assert '"A" [label="Inizio", shape="box"]' in dot
    assert '"B" [label="Scelta", shape="diamond"]' in dot
    assert '"B" -> "C" [label="sì"];' in dot


def test_flowchart_to_dot_lr_and_ellipse():
    dot = flowchart_to_dot("graph LR\n  start(Ciao) --> fine\n")
    assert dot is not None
    assert "rankdir=LR;" in dot
    assert 'shape="ellipse"' in dot


def test_unsupported_or_ambiguous_diagrams_return_none():
    assert flowchart_to_dot("sequenceDiagram\n A->>B: ciao") is None
    assert flowchart_to_dot("pie\n  \"a\": 1") is None
    assert flowchart_to_dot("flowchart TD\n  subgraph uno\n A --> B") is None
    assert flowchart_to_dot("flowchart TD\n  This is not a node !!!") is None
    assert flowchart_to_dot("") is None


def test_render_diagram_prefers_mmdc(tmp_path):
    runner = FakeRunner({"mmdc"})
    result = render_diagram(
        FLOWCHART,
        tmp_path / "diagramma.png",
        which=_which({"mmdc", "dot"}),
        runner=runner,
    )

    assert result.engine == "mmdc"
    assert result.rendered is True
    assert runner.calls[0][0][0].endswith("mmdc")


def test_render_diagram_falls_back_to_dot(tmp_path):
    runner = FakeRunner({"dot"})
    result = render_diagram(
        FLOWCHART,
        tmp_path / "diagramma.png",
        which=_which({"dot"}),
        runner=runner,
    )

    assert result.engine == "dot"
    assert result.path is not None and result.path.exists()
    assert "digraph G {" in runner.calls[0][1]["input"]


def test_render_diagram_without_engines_keeps_the_source(tmp_path):
    runner = FakeRunner()
    result = render_diagram(
        "sequenceDiagram\n A->>B: ciao",
        tmp_path / "diagramma.png",
        which=_which(set()),
        runner=runner,
    )

    assert result.engine == ""
    assert result.path is None
    assert runner.calls == []


def test_render_document_diagrams_updates_blocks_and_warnings(tmp_path):
    paths = app_paths(tmp_path / "home")
    paths.ensure()
    conn = open_database(tmp_path / "mermaid.db")
    state = EditorState.create(conn, "Libro")
    section = state.tree()[0].section
    flowchart = state.repos.blocks.create(
        state.document.id,
        section.id,
        "diagram",
        FLOWCHART,
        {"title": "Flusso", "caption": "Il processo"},
    )
    states = state.repos.blocks.create(
        state.document.id,
        section.id,
        "diagram",
        "stateDiagram-v2\n  [*] --> Uno",
        {"title": "Stati"},
    )

    report = render_document_diagrams(
        state,
        paths.assets,
        which=_which({"dot"}),
        runner=FakeRunner({"dot"}),
    )

    assert report.rendered == 1
    assert report.sources == 1
    assert len(report.warnings) == 1
    assert "Diagramma" in report.warnings[0]
    rendered = state.repos.blocks.require(flowchart.id)
    assert rendered.attrs["render_status"] == "rendered"
    assert rendered.attrs["render_engine"] == "dot"
    assert rendered.attrs["rendered_path"] == f"diagrams/{flowchart.id}.png"
    assert (paths.assets / rendered.attrs["rendered_path"]).exists()

    markdown = render_block(state, rendered, asset_prefix=str(paths.assets))
    assert f"![Flusso]({paths.assets}/diagrams/{flowchart.id}.png)" in markdown
    source_block = state.repos.blocks.require(states.id)
    source_markdown = render_block(state, source_block)
    assert "```mermaid" in source_markdown
    assert not any("Diagramma" in item for item in render_warnings(state))


def test_export_uses_rendered_diagrams_and_reports_sources(tmp_path, monkeypatch):
    from book_consultant import exporters

    paths = app_paths(tmp_path / "home")
    paths.ensure()
    conn = open_database(tmp_path / "export-diagram.db")
    state = EditorState.create(conn, "Libro")
    section = state.tree()[0].section
    state.repos.blocks.create(
        state.document.id,
        section.id,
        "diagram",
        FLOWCHART,
        {"title": "Flusso"},
    )
    calls: list[dict] = []

    def fake_render(state_arg, assets_dir, **kwargs):
        calls.append(kwargs)
        return DiagramReport(
            rendered=1, sources=0, warnings=("resoconto finto",)
        )

    monkeypatch.setattr(
        exporters, "render_document_diagrams", fake_render
    )

    result = exporters.export_document(
        state,
        paths,
        tmp_path / "out.md",
        exporters.ExportOptions(format="md"),
    )

    assert calls and calls[0]["which"] is not None
    assert "resoconto finto" in result.warnings
    assert (tmp_path / "out.md").exists()
