# Book Consultant

Assistente desktop alla costruzione di documenti e libri: editor a sezioni collassabili, chat con cinque personalità AI, Second Brain sempre consultabile, versioning live, anteprima ed export.

**Stato: pianificazione.** Non c'è ancora codice applicativo; il repository contiene il piano e il mockup dell'interfaccia.

## Documenti

- [Piano di implementazione](docs/plans/2026-11-27-book-consultant.md)
- [Report spike M0](docs/plans/spike-report.md)
- [Ondate di implementazione](docs/implementation/ONDATE.md)
- [Stato corrente](docs/implementation/STATO.md)
- [Diario](docs/implementation/DIARIO.md)
- [Mockup navigabile](docs/mockups/ui-mockup.html)
- [Schermate del mockup](docs/mockups/README.md)

## Stack previsto

- Python 3.14 + Flet 1.1.x
- SQLite (WAL, FTS5) per progetto
- Markdown come formato interno; Pandoc per l'export; `markitdown` per l'import
- Provider AI: OpenRouter, modelli configurabili (testo e immagini)

## Mockup

Apri `docs/mockups/ui-mockup.html` nel browser. È un file unico, senza dipendenze esterne; la tela è 1440×900 e si adatta alla finestra.

## Prossimi passi

1. ~~Spike tecnico M0~~ (fatto: [report](docs/plans/spike-report.md)).
2. Fondamenta M1 (scaffolding Flet, SQLite, tema, shell).
3. Modello, versioning e Second Brain (M2), poi l'editor (M3).

## Licenza

Da definire.
