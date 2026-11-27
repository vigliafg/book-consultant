"""Export del documento: Markdown diretto e DOCX/PDF/EPUB/HTML via Pandoc.

Il servizio non nasconde le dipendenze: il preflight dice cosa manca e
disabilita i formati non disponibili. Ogni export riuscito crea un checkpoint.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import AppPaths
from .editor import EditorState
from .models import Revision
from .render import RenderOptions, render_document, render_warnings
from .rendering.mermaid import render_document_diagrams
from .repo import ValidationError

FORMAT_LABELS = {
    "md": "Markdown",
    "docx": "DOCX",
    "pdf": "PDF",
    "epub": "EPUB",
    "html": "HTML",
}
FORMAT_SUFFIX = {
    "md": ".md",
    "docx": ".docx",
    "pdf": ".pdf",
    "epub": ".epub",
    "html": ".html",
}
PANDOC_FORMATS = frozenset({"docx", "pdf", "epub", "html"})
EXPORT_TIMEOUT = 180
FIGURE_WITH_CAPTION = re.compile(
    r"!\[[^\]\n]*\]\((?P<src>[^)\s]+)\)\n\n\*(?P<caption>[^*\n]+)\*"
)


def normalize_figures(markdown: str) -> str:
    """Per Pandoc: la didascalia diventa il testo alternativo della figura.

    Il rendering Markdown emette ``![alt](path)`` seguito da ``*didascalia*``.
    Con ``implicit_figures`` Pandoc userebbe l'alt come didascalia e la riga in
    corsivo resterebbe come paragrafo separato: la figura apparirebbe con due
    didascalie (e quella in corsivo orfana nella pagina precedente). Qui la
    didascalia prende il posto dell'alt, così ogni figura ne ha una sola.
    """
    def replace(match: re.Match[str]) -> str:
        caption = " ".join(match.group("caption").split())
        return f"![{caption}]({match.group('src')})"

    return FIGURE_WITH_CAPTION.sub(replace, markdown)


class ExportError(ValueError):
    """Export non possibile o fallito, con messaggio per l'utente."""


@dataclass(frozen=True)
class Preflight:
    pandoc: str | None
    pdf_engine: str | None
    messages: tuple[str, ...] = ()

    def available(self, fmt: str) -> bool:
        if fmt == "md":
            return True
        if fmt in {"docx", "epub", "html"}:
            return bool(self.pandoc)
        if fmt == "pdf":
            return bool(self.pandoc and self.pdf_engine)
        return False

    def unavailable_message(self, fmt: str) -> str:
        label = FORMAT_LABELS.get(fmt, fmt.upper())
        if fmt == "pdf" and self.pandoc and not self.pdf_engine:
            return (
                "PDF non disponibile: manca un motore LaTeX "
                "(lualatex o pdflatex)."
            )
        if fmt != "md" and not self.pandoc:
            return (
                f"{label} non disponibile: Pandoc non è installato. "
                "Puoi esportare in Markdown."
            )
        return f"{label} non disponibile."


@dataclass(frozen=True)
class ExportOptions:
    format: str = "md"
    include_toc: bool = True
    include_frontmatter: bool = True
    reference_doc: Path | None = None
    timeout: int = EXPORT_TIMEOUT


@dataclass(frozen=True)
class ExportResult:
    path: Path
    format: str
    markdown: str
    bytes_written: int
    warnings: tuple[str, ...]
    revision: Revision | None


Runner = Callable[..., Any]


def check_export_environment(
    which: Callable[[str], str | None] = shutil.which,
) -> Preflight:
    pandoc = which("pandoc")
    pdf_engine = which("lualatex") or which("pdflatex")
    messages: list[str] = []
    if pandoc is None:
        messages.append(
            "Pandoc non trovato: DOCX, PDF, EPUB e HTML sono disabilitati. "
            "Installa Pandoc o esporta in Markdown."
        )
    if pdf_engine is None:
        messages.append(
            "Nessun motore LaTeX trovato: il PDF è disabilitato. "
            "Installa lualatex o pdflatex."
        )
    return Preflight(
        pandoc=pandoc,
        pdf_engine=pdf_engine,
        messages=tuple(messages),
    )


def export_document(
    state: EditorState,
    paths: AppPaths,
    destination: Path,
    options: ExportOptions | None = None,
    *,
    preflight: Preflight | None = None,
    runner: Runner | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> ExportResult:
    if not state.is_open or state.document is None:
        raise ValidationError("Nessun documento aperto")
    options = options or ExportOptions()
    fmt = options.format.lower().strip()
    if fmt not in FORMAT_SUFFIX:
        raise ExportError(f"Formato di export non supportato: {options.format}")
    preflight = preflight or check_export_environment(which)
    if not preflight.available(fmt):
        raise ExportError(preflight.unavailable_message(fmt))

    destination = Path(destination).expanduser()
    if destination.suffix.lower() != FORMAT_SUFFIX[fmt]:
        destination = destination.with_suffix(FORMAT_SUFFIX[fmt])
    destination.parent.mkdir(parents=True, exist_ok=True)

    diagram_report = render_document_diagrams(
        state, paths.assets, which=which
    )
    markdown = render_document(
        state,
        RenderOptions(
            include_frontmatter=options.include_frontmatter,
            include_toc=options.include_toc and fmt == "md",
        ),
    )
    warnings = [*diagram_report.warnings, *render_warnings(state)]
    if fmt == "md":
        _copy_assets(paths, destination.parent)
        destination.write_text(markdown, encoding="utf-8")
        size = destination.stat().st_size
    else:
        size = _run_pandoc(
            paths,
            destination,
            markdown,
            fmt,
            options,
            preflight,
            runner or subprocess.run,
        )

    revision = state.checkpoint(f"Export {FORMAT_LABELS[fmt]}")
    return ExportResult(
        path=destination,
        format=fmt,
        markdown=markdown,
        bytes_written=size,
        warnings=tuple(warnings),
        revision=revision,
    )


def _run_pandoc(
    paths: AppPaths,
    destination: Path,
    markdown: str,
    fmt: str,
    options: ExportOptions,
    preflight: Preflight,
    runner: Runner,
) -> int:
    if preflight.pandoc is None:  # pragma: no cover - già bloccato dal preflight
        raise ExportError(preflight.unavailable_message(fmt))
    with tempfile.TemporaryDirectory(prefix="book-consultant-export-") as temp:
        root = Path(temp)
        source = root / "document.md"
        source.write_text(normalize_figures(markdown), encoding="utf-8")
        _copy_assets(paths, root)
        target = destination.resolve()
        args: list[str] = [
            preflight.pandoc,
            str(source),
            "-o",
            str(target),
            "--standalone",
            "--resource-path",
            str(root),
        ]
        if options.include_toc:
            args.append("--toc")
        if fmt == "html":
            args.append("--embed-resources")
        if fmt == "pdf":
            assert preflight.pdf_engine is not None
            args.extend(["--pdf-engine", preflight.pdf_engine])
        if fmt == "docx" and options.reference_doc is not None:
            args.extend(["--reference-doc", str(options.reference_doc)])
        result = runner(
            args,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=options.timeout,
            check=False,
        )
        if getattr(result, "returncode", 0) != 0:
            detail = _clean_detail(getattr(result, "stderr", ""))
            raise ExportError(
                f"Pandoc non è riuscito a creare {FORMAT_LABELS[fmt]}."
                + (f" Dettaglio: {detail}" if detail else "")
            )
    if not target.exists():
        raise ExportError("Pandoc non ha prodotto il file richiesto.")
    size = target.stat().st_size
    if size <= 0:
        raise ExportError("Il file esportato è vuoto.")
    return size


def _copy_assets(paths: AppPaths, target_parent: Path) -> None:
    source = paths.assets
    if not source.exists():
        return
    destination = target_parent / "assets"
    resolved_source = source.resolve()
    resolved_target = destination.resolve()
    if resolved_source == resolved_target or resolved_source in resolved_target.parents:
        return
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination, dirs_exist_ok=True)


def _clean_detail(value: Any) -> str:
    text = " ".join(str(value or "").split())
    return text[:400]


def default_export_path(
    paths: AppPaths, project_name: str, fmt: str
) -> Path:
    suffix = FORMAT_SUFFIX.get(fmt, ".md")
    slug = re.sub(r"[^a-z0-9]+", "-", project_name.lower()).strip("-")
    return paths.exports / f"{slug or 'documento'}{suffix}"


__all__ = [
    "FORMAT_LABELS",
    "FORMAT_SUFFIX",
    "ExportError",
    "ExportOptions",
    "ExportResult",
    "Preflight",
    "check_export_environment",
    "default_export_path",
    "export_document",
    "normalize_figures",
]
