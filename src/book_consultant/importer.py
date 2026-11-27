"""Import di PDF, DOCX, HTML, Markdown e testo in sezioni e blocchi.

Il modulo non dipende da Flet: la UI gli passa un percorso e riceve una
struttura pronta, che `apply_import` salva nel progetto con una fonte e un
checkpoint. La rete non è coinvolta.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import statistics
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

from .repo import ValidationError

if TYPE_CHECKING:  # pragma: no cover - solo per i tipi
    from .config import AppPaths
    from .editor import EditorState

MAX_BYTES = 40 * 1024 * 1024

KIND_BY_SUFFIX = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".html": "html",
    ".htm": "html",
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "text",
}
SUPPORTED_EXTENSIONS = tuple(sorted(KIND_BY_SUFFIX))

MIME_BY_KIND = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "html": "text/html",
    "markdown": "text/markdown",
    "text": "text/plain",
}

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_QUOTE_RE = re.compile(r"^\s*>\s?")


class ImportFailure(Exception):
    """Import non riuscito, con messaggio già pronto per l'utente."""


@dataclass(frozen=True)
class ImportedBlock:
    type: str
    text: str


@dataclass(frozen=True)
class ImportedSection:
    title: str
    blocks: tuple[ImportedBlock, ...] = ()
    children: tuple[ImportedSection, ...] = ()

    @property
    def block_count(self) -> int:
        return len(self.blocks) + sum(child.block_count for child in self.children)

    @property
    def section_count(self) -> int:
        return 1 + sum(child.section_count for child in self.children)


@dataclass(frozen=True)
class ImportResult:
    path: Path
    kind: str
    title: str
    sections: tuple[ImportedSection, ...]
    text: str = ""
    page_count: int = 0
    needs_ocr: bool = False
    warnings: tuple[str, ...] = ()
    sha256: str = ""

    @property
    def section_count(self) -> int:
        return sum(section.section_count for section in self.sections)

    @property
    def block_count(self) -> int:
        return sum(section.block_count for section in self.sections)

    def preview(self, limit: int = 15) -> list[str]:
        """Righe leggibili per il dialogo di conferma."""
        lines: list[str] = []

        def walk(sections: tuple[ImportedSection, ...], depth: int) -> None:
            for section in sections:
                if len(lines) >= limit:
                    return
                indent = "  " * depth
                blocks = (
                    f"{section.block_count} blocchi"
                    if section.block_count != 1
                    else "1 blocco"
                )
                lines.append(f"{indent}{section.title} · {blocks}")
                walk(section.children, depth + 1)

        walk(self.sections, 0)
        if self.section_count > limit:
            lines.append(f"… e altre {self.section_count - limit} sezioni")
        return lines


@dataclass(frozen=True)
class AppliedImport:
    project_id: str
    document_id: str
    source_id: str
    section_count: int
    block_count: int
    mode: str
    revision_id: str | None = None


# --- lettura ----------------------------------------------------------------


def read_document(path: Path | str) -> ImportResult:
    """Legge un file supportato e ne propone la struttura a sezioni."""
    source = Path(path).expanduser()
    if not source.is_file():
        raise ImportFailure("Il file selezionato non esiste")
    size = source.stat().st_size
    if size == 0:
        raise ImportFailure("Il file è vuoto")
    if size > MAX_BYTES:
        raise ImportFailure("Il file supera il limite di 40 MB")
    kind = kind_for(source)
    digest = _sha256(source)

    if kind == "pdf":
        result = _read_pdf(source)
    elif kind == "text":
        result = _read_text(source)
    else:
        result = _read_markitdown(source, kind)

    return replace(
        result,
        sha256=digest,
        title=result.title.strip() or source.stem,
    )


def kind_for(path: Path) -> str:
    kind = KIND_BY_SUFFIX.get(path.suffix.lower())
    if kind is None:
        raise ImportFailure(
            "Formato non supportato: usa PDF, DOCX, HTML, Markdown o testo"
        )
    return kind


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_text(path: Path) -> ImportResult:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ImportFailure("Impossibile leggere il file") from exc
    title, sections = _sections_from_text(text, path.stem)
    return ImportResult(
        path=path, kind="text", title=title, sections=sections, text=text
    )


def _read_markitdown(path: Path, kind: str) -> ImportResult:
    markdown = _markitdown_text(path)
    if markdown is None and kind in {"docx", "html"}:
        markdown = _pandoc_markdown(path)
    if markdown is None:
        raise ImportFailure("Impossibile estrarre il testo dal documento")
    title, sections = _sections_from_markdown(markdown, path.stem)
    return ImportResult(
        path=path, kind=kind, title=title, sections=sections, text=markdown
    )


def _markitdown_text(path: Path) -> str | None:
    try:
        from markitdown import MarkItDown
    except ImportError:  # pragma: no cover - dipende dall'ambiente
        return None
    try:
        result = MarkItDown().convert_local(str(path))
    except Exception:
        return None
    text = getattr(result, "text_content", "") or ""
    return text if text.strip() else None


def _pandoc_markdown(path: Path) -> str | None:
    """Fallback per DOCX/HTML quando markitdown non riesce."""
    try:
        completed = subprocess.run(
            ["pandoc", str(path), "--to", "gfm", "--wrap=none"],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    output = completed.stdout or ""
    return output if output.strip() else None


# --- PDF --------------------------------------------------------------------


def _read_pdf(path: Path) -> ImportResult:
    pages = _pdf_pages(path)
    text = "\n\n".join(
        f"[Pagina {number}]\n{body}"
        for number, body in pages
        if body.strip()
    )
    letters = len(re.sub(r"\s+", "", text))
    needs_ocr = letters < max(50, 30 * max(1, len(pages)))
    warnings: list[str] = []
    if needs_ocr:
        warnings.append(
            "Il PDF sembra scansionato: serve OCR, non incluso in questa versione."
        )
    sections: tuple[ImportedSection, ...] = ()
    title = path.stem
    if not needs_ocr:
        try:
            title, sections = _sections_from_pdf_lines(
                list(_pdf_lines(path)), path.stem
            )
        except Exception:
            sections = ()
    if not sections:
        title, sections = _sections_from_text(text, path.stem)
    return ImportResult(
        path=path,
        kind="pdf",
        title=title,
        sections=sections,
        text=text,
        page_count=len(pages),
        needs_ocr=needs_ocr,
        warnings=tuple(warnings),
    )


def _pdf_pages(path: Path) -> list[tuple[int, str]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dipende dall'ambiente
        raise ImportFailure("Lettura PDF non disponibile") from exc
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:
                raise ImportFailure("Il PDF è protetto da password") from exc
        pages: list[tuple[int, str]] = []
        for number, page in enumerate(reader.pages, 1):
            try:
                body = page.extract_text() or ""
            except Exception:
                body = ""
            pages.append((number, body))
        return pages
    except ImportFailure:
        raise
    except Exception as exc:
        raise ImportFailure("PDF illeggibile o danneggiato") from exc


def _pdf_lines(path: Path) -> list[tuple[str, float, float, float, bool]]:
    """Righe con dimensione, coordinate e grassetto, via pdfplumber."""
    try:
        import pdfplumber
    except ImportError:  # pragma: no cover - dipende dall'ambiente
        return []
    lines: list[tuple[str, float, float, float, bool]] = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            try:
                raw_lines = page.extract_text_lines()
            except Exception:
                continue
            for line in raw_lines:
                text = str(line.get("text") or "").strip()
                if not text:
                    continue
                chars = line.get("chars") or []
                sizes = [
                    round(float(char.get("size", 0.0)), 1) for char in chars
                ]
                size = statistics.median(sizes) if sizes else 0.0
                bold_chars = sum(
                    1
                    for char in chars
                    if "bold" in str(char.get("fontname", "")).lower()
                )
                is_bold = bool(chars) and bold_chars >= len(chars) * 0.6
                lines.append(
                    (
                        text,
                        float(size),
                        float(line.get("top", 0.0)),
                        float(line.get("bottom", 0.0)),
                        is_bold,
                    )
                )
    return lines


def _sections_from_pdf_lines(
    lines: list[tuple[str, float, float, float, bool]], fallback_title: str
) -> tuple[str, tuple[ImportedSection, ...]]:
    if not lines:
        return fallback_title, ()
    sizes = [size for _, size, _, _, _ in lines if size > 0]
    body_size = statistics.median(sizes) if sizes else 0.0
    heading_sizes = sorted(
        {
            size
            for text, size, _, _, bold in lines
            if _is_pdf_heading(text, size, body_size, bold)
        },
        reverse=True,
    )
    if not heading_sizes:
        paragraphs = _pdf_paragraphs(lines)
        blocks = tuple(ImportedBlock("paragraph", text) for text in paragraphs)
        return fallback_title, (ImportedSection(fallback_title, blocks),)

    roots: list[_Builder] = []
    stack: list[_Builder] = []
    current: _Builder | None = None
    preamble: list[ImportedBlock] = []
    buffer: list[str] = []
    previous_bottom: float | None = None
    heights = [
        bottom - top for _, _, top, bottom, _ in lines if bottom > top
    ]
    median_height = statistics.median(heights) if heights else 12.0

    def flush() -> None:
        nonlocal buffer
        text = " ".join(part.strip() for part in buffer).strip()
        buffer = []
        if not text:
            return
        target = current.blocks if current is not None else preamble
        target.append(ImportedBlock("paragraph", text))

    for text, size, top, bottom, bold in lines:
        if _is_pdf_heading(text, size, body_size, bold):
            flush()
            level = min(3, heading_sizes.index(size) + 1)
            builder = _Builder(title=text, level=level, blocks=[], children=[])
            _attach(roots, stack, builder)
            current = builder
        else:
            if (
                previous_bottom is not None
                and top - previous_bottom > max(6.0, median_height * 0.9)
            ):
                flush()
            buffer.append(text)
        previous_bottom = bottom
    flush()
    if preamble:
        roots.insert(
            0, _Builder(title="Introduzione", level=0, blocks=preamble, children=[])
        )
    title = roots[0].title if roots else fallback_title
    return title, _freeze(roots)


def _pdf_paragraphs(
    lines: list[tuple[str, float, float, float, bool]]
) -> list[str]:
    paragraphs: list[str] = []
    buffer: list[str] = []
    previous_bottom: float | None = None
    heights = [
        bottom - top for _, _, top, bottom, _ in lines if bottom > top
    ]
    median_height = statistics.median(heights) if heights else 12.0
    for text, _size, top, bottom, _bold in lines:
        if (
            previous_bottom is not None
            and top - previous_bottom > max(6.0, median_height * 0.9)
        ):
            _flush_paragraph(paragraphs, buffer)
        buffer.append(text)
        previous_bottom = bottom
    _flush_paragraph(paragraphs, buffer)
    return paragraphs


def _flush_paragraph(paragraphs: list[str], buffer: list[str]) -> None:
    text = " ".join(part.strip() for part in buffer).strip()
    buffer.clear()
    if text:
        paragraphs.append(text)


def _is_pdf_heading(
    text: str, size: float, body_size: float, bold: bool = False
) -> bool:
    if len(text) > 140 or text.endswith("."):
        return False
    if body_size > 0 and size > 0 and size >= body_size * 1.15:
        return True
    # Nei DOCX/LaTeX i titoli di terzo livello hanno spesso la stessa
    # dimensione del corpo ma sono in grassetto.
    return bold and len(text) <= 90


# --- Markdown e testo -------------------------------------------------------


def _sections_from_text(
    text: str, fallback_title: str
) -> tuple[str, tuple[ImportedSection, ...]]:
    paragraphs = [
        paragraph.strip()
        for paragraph in re.split(r"\n\s*\n", text.replace("\r\n", "\n"))
        if paragraph.strip()
    ]
    blocks = tuple(ImportedBlock("paragraph", item) for item in paragraphs)
    return fallback_title, (ImportedSection(fallback_title, blocks),)


def _sections_from_markdown(
    markdown: str, fallback_title: str
) -> tuple[str, tuple[ImportedSection, ...]]:
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    roots: list[_Builder] = []
    stack: list[_Builder] = []
    current: _Builder | None = None
    preamble: list[ImportedBlock] = []
    buffer: list[str] = []
    mode = "paragraph"
    title = fallback_title
    saw_h1 = False

    def flush() -> None:
        nonlocal buffer
        if not buffer:
            return
        block_type = _block_type(buffer)
        if block_type == "code" and len(buffer) >= 2:
            text = "\n".join(buffer[1:-1]).strip("\n")
        else:
            text = "\n".join(buffer).strip()
        buffer = []
        if not text.strip():
            return
        target = current.blocks if current is not None else preamble
        target.append(ImportedBlock(block_type, text))

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            if mode == "code":
                buffer.append(line)
                flush()
                mode = "paragraph"
            else:
                flush()
                mode = "code"
                buffer.append(line)
            continue
        if mode == "code":
            buffer.append(line)
            continue
        heading = _HEADING_RE.match(line)
        if heading:
            flush()
            level = len(heading.group(1))
            text = heading.group(2).strip()
            if level == 1 and not saw_h1:
                saw_h1 = True
                title = text or fallback_title
                continue
            builder = _Builder(
                title=text or "Senza titolo",
                level=level,
                blocks=[],
                children=[],
            )
            _attach(roots, stack, builder)
            current = builder
            continue
        if not stripped:
            flush()
            continue
        buffer.append(line)
    flush()

    if preamble:
        roots.insert(
            0, _Builder(title="Introduzione", level=0, blocks=preamble, children=[])
        )
    if not roots:
        blocks = tuple(
            ImportedBlock("paragraph", paragraph)
            for paragraph in _split_paragraphs("\n".join(lines))
        )
        return title, (ImportedSection(title, blocks),)
    return title, _freeze(roots)


def _split_paragraphs(text: str) -> list[str]:
    return [
        paragraph.strip()
        for paragraph in re.split(r"\n\s*\n", text)
        if paragraph.strip()
    ]


def _block_type(lines: list[str]) -> str:
    content = [line for line in lines if line.strip()]
    if not content:
        return "paragraph"
    if content[0].strip().startswith("```"):
        return "code"
    if all(_LIST_RE.match(line) for line in content):
        return "list"
    if all(_QUOTE_RE.match(line) for line in content):
        return "quote"
    return "paragraph"


# --- albero -----------------------------------------------------------------


@dataclass
class _Builder:
    title: str
    level: int
    blocks: list[ImportedBlock] = field(default_factory=list)
    children: list[_Builder] = field(default_factory=list)


def _attach(
    roots: list[_Builder], stack: list[_Builder], builder: _Builder
) -> None:
    while stack and stack[-1].level >= builder.level:
        stack.pop()
    if stack:
        stack[-1].children.append(builder)
    else:
        roots.append(builder)
    stack.append(builder)


def _freeze(builders: list[_Builder]) -> tuple[ImportedSection, ...]:
    return tuple(
        ImportedSection(
            title=builder.title,
            blocks=tuple(builder.blocks),
            children=_freeze(builder.children),
        )
        for builder in builders
    )


# --- applicazione -----------------------------------------------------------


def apply_import(
    state: EditorState,
    result: ImportResult,
    paths: AppPaths,
    *,
    mode: str = "append",
) -> AppliedImport:
    """Crea o aggiorna un progetto, copia la fonte e crea un checkpoint."""
    if mode not in {"append", "new"}:
        raise ValidationError("Modalità di import non valida")
    repos = state.repos

    if mode == "new":
        project = repos.projects.create(result.title, "")
        document = repos.documents.create(project.id, "Manoscritto")
        state.open(project.id)
    else:
        if not state.is_open:
            raise ValidationError("Nessun progetto aperto")
        project = state.project
        document = state.document
    assert project is not None and document is not None

    stored = _store_source(paths, result)
    source = repos.sources.create(
        project.id,
        result.kind,
        result.title,
        origin_path=str(result.path),
        stored_path=str(stored),
        sha256=result.sha256,
        mime=MIME_BY_KIND.get(result.kind, ""),
        status="needs_ocr" if result.needs_ocr else "ready",
        extracted_text=result.text,
        metadata={
            "pages": result.page_count,
            "sections": result.section_count,
            "blocks": result.block_count,
            "warnings": list(result.warnings),
            "original_name": result.path.name,
        },
    )
    section_count, block_count = _insert_sections(
        repos, document.id, result.sections
    )
    revision = state.checkpoint(f"Import: {result.path.name}")
    return AppliedImport(
        project_id=project.id,
        document_id=document.id,
        source_id=source.id,
        section_count=section_count,
        block_count=block_count,
        mode=mode,
        revision_id=revision.id if revision is not None else None,
    )


def _store_source(paths: AppPaths, result: ImportResult) -> Path:
    directory = paths.sources
    directory.mkdir(parents=True, exist_ok=True)
    suffix = result.path.suffix.lower()
    prefix = result.sha256[:16] or "documento"
    target = directory / f"{prefix}{suffix}"
    if not target.exists():
        shutil.copy2(result.path, target)
    return target


def _insert_sections(
    repos,
    document_id: str,
    sections: tuple[ImportedSection, ...],
    parent_id: str | None = None,
) -> tuple[int, int]:
    section_count = 0
    block_count = 0
    for section in sections:
        created = repos.sections.create(document_id, section.title, parent_id)
        section_count += 1
        for block in section.blocks:
            repos.blocks.create(document_id, created.id, block.type, block.text)
            block_count += 1
        child_sections, child_blocks = _insert_sections(
            repos, document_id, section.children, created.id
        )
        section_count += child_sections
        block_count += child_blocks
    return section_count, block_count
