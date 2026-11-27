"""Contesto dell'editor: blocco attivo, cursore, selezione, sezioni.

Vive fuori da Flet: la vista gli passa gli eventi di focus, blur e selezione;
gli agenti ricevono `EditorState.context_payload()`. Il contesto non tocca il
database, quindi si testa senza display.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class TextRange:
    """Intervallo di caratteri dentro un blocco, con estremi già ordinati."""

    start: int
    end: int

    def __post_init__(self) -> None:
        if self.start < 0 or self.end < 0:
            raise ValueError("Gli offset non possono essere negativi")
        if self.end < self.start:
            raise ValueError("La fine della selezione precede l'inizio")

    @classmethod
    def from_offsets(cls, start: int, end: int) -> TextRange:
        first, second = sorted((max(0, start), max(0, end)))
        return cls(first, second)

    @property
    def is_collapsed(self) -> bool:
        return self.start == self.end

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclass
class EditorContext:
    """Cosa sta guardando l'autore in questo momento."""

    document_id: str | None = None
    active_block_id: str | None = None
    caret: int = 0
    text_selection: TextRange | None = None
    blocks: tuple[str, ...] = ()
    sections: tuple[str, ...] = ()
    section_anchor: str | None = None
    focused: bool = False

    # --- documento ------------------------------------------------------

    def open_document(self, document_id: str) -> None:
        self.document_id = document_id
        self.clear()
        self.focused = False

    def clear(self) -> None:
        """Dimentica selezioni e blocco attivo; il fuoco resta com'è."""
        self.active_block_id = None
        self.caret = 0
        self.text_selection = None
        self.blocks = ()
        self.sections = ()
        self.section_anchor = None

    # --- blocco attivo --------------------------------------------------

    def focus_block(
        self,
        block_id: str,
        *,
        caret: int = 0,
        selection: TextRange | None = None,
    ) -> None:
        self._set_active(block_id, caret, selection)
        self.focused = True

    def update_caret(
        self,
        block_id: str,
        *,
        caret: int = 0,
        selection: TextRange | None = None,
    ) -> None:
        self._set_active(block_id, caret, selection)

    def blur(self) -> None:
        """Il fuoco va alla chat: blocco e ultima selezione restano."""
        self.focused = False

    def _set_active(
        self, block_id: str, caret: int, selection: TextRange | None
    ) -> None:
        self.active_block_id = block_id
        self.caret = max(0, caret)
        self.text_selection = (
            selection
            if selection is not None and not selection.is_collapsed
            else None
        )

    # --- blocchi --------------------------------------------------------

    def replace_blocks(self, block_ids: list[str] | tuple[str, ...]) -> None:
        self.blocks = tuple(dict.fromkeys(block_ids))

    def toggle_block(self, block_id: str) -> bool:
        if block_id in self.blocks:
            self.blocks = tuple(item for item in self.blocks if item != block_id)
            return False
        self.blocks = (*self.blocks, block_id)
        return True

    # --- sezioni --------------------------------------------------------

    def select_section(self, section_id: str) -> None:
        self.sections = (section_id,)
        self.section_anchor = section_id

    def toggle_section(self, section_id: str) -> bool:
        if section_id in self.sections:
            self.sections = tuple(
                item for item in self.sections if item != section_id
            )
            self.section_anchor = (
                self.sections[-1] if self.sections else None
            )
            return False
        self.sections = (*self.sections, section_id)
        self.section_anchor = section_id
        return True

    def extend_sections(
        self, ordered_ids: list[str] | tuple[str, ...], section_id: str
    ) -> None:
        """Selezione a intervallo dall'ancora, nell'ordine di lettura."""
        ordered = list(ordered_ids)
        if section_id not in ordered:
            self.select_section(section_id)
            return
        anchor = self.section_anchor
        if anchor not in ordered:
            anchor = self.sections[-1] if self.sections else None
        if anchor is None or anchor not in ordered:
            self.select_section(section_id)
            return
        first, second = sorted((ordered.index(anchor), ordered.index(section_id)))
        self.sections = tuple(ordered[first : second + 1])

    # --- descrizione ----------------------------------------------------

    def describe(
        self,
        *,
        block_positions: Mapping[str, int] | None = None,
        section_positions: Mapping[str, int] | None = None,
        section_titles: Mapping[str, str] | None = None,
    ) -> str:
        """Testo del chip: blocchi prima, poi sezioni, poi il blocco attivo."""
        block_positions = block_positions or {}
        section_positions = section_positions or {}
        section_titles = section_titles or {}
        if self.blocks:
            if len(self.blocks) > 1:
                return f"{len(self.blocks)} blocchi selezionati"
            return self._describe_block(self.blocks[0], block_positions)
        if self.sections:
            if len(self.sections) > 1:
                return f"{len(self.sections)} sezioni selezionate"
            section_id = self.sections[0]
            number = section_positions.get(section_id)
            title = section_titles.get(section_id) or "Senza titolo"
            head = f"sezione {number}" if number is not None else "sezione"
            return f"{head} · {title}"
        if self.active_block_id is not None:
            return self._describe_block(self.active_block_id, block_positions)
        return ""

    def _describe_block(
        self, block_id: str, positions: Mapping[str, int]
    ) -> str:
        number = positions.get(block_id)
        head = f"blocco {number}" if number is not None else "blocco"
        if block_id != self.active_block_id:
            return head
        selection = self.text_selection
        if selection is not None and not selection.is_collapsed:
            return f"{head} · selezione {selection.start}–{selection.end}"
        return f"{head} · cursore {self.caret}"

    def to_payload(self) -> dict:
        selection = self.text_selection
        return {
            "document_id": self.document_id,
            "active_block_id": self.active_block_id,
            "focused": self.focused,
            "caret": self.caret,
            "text_selection": (
                {"start": selection.start, "end": selection.end}
                if selection is not None and not selection.is_collapsed
                else None
            ),
            "block_ids": list(self.blocks),
            "section_ids": list(self.sections),
        }
