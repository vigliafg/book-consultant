# Book Consultant

Assistente desktop alla costruzione di documenti e libri: editor a sezioni collassabili, chat con cinque personalità AI, Second Brain sempre consultabile, versioning live, anteprima ed export.

**Stato: M8 — export e anteprima.** Shell Flet, database SQLite, repository tipizzati, versioning live, Second Brain, editor completo (indice, segnalibri, focus, contesto), import di PDF/DOCX/HTML/MD/TXT, gateway OpenRouter, orchestrator e cinque personalità con prompt e tool dedicati, tabelle, diagrammi, richieste immagine, outline, applicazione/rifiuto delle proposte, chat con streaming/sessioni/card, anteprima ed export Markdown/DOCX/PDF/EPUB/HTML. La verticale è completa; ricerca web, immagini AI e release arrivano con M9–M10.

## Documenti

- [Piano di implementazione](docs/plans/2026-11-27-book-consultant.md)
- [Report spike M0](docs/plans/spike-report.md)
- [Ondate di implementazione](docs/implementation/ONDATE.md)
- [Stato corrente](docs/implementation/STATO.md)
- [Diario](docs/implementation/DIARIO.md)
- [Mockup navigabile](docs/mockups/ui-mockup.html)
- [Schermate del mockup](docs/mockups/README.md)

## Requisiti

- Python 3.12
- Linux con ambiente grafico (testato su KDE/Wayland); Flet 1.1.4
- Per l'export: Pandoc e una distribuzione LaTeX
- Per i diagrammi: Graphviz `dot`; `mmdc` per Mermaid
- Chiave OpenRouter in `OPENROUTER_API_KEY`, `~/openr.txt` (permessi `600`) o keyring

## Setup

```bash
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -e ".[dev]"
python tools/check_env.py
```

## Avvio

```bash
flet run src/main.py
# oppure
python -m book_consultant
```

I dati stanno in `~/.local/share/book-consultant/` (override con
`BOOK_CONSULTANT_HOME`): database SQLite, asset, export, log.

## Test

```bash
pytest -q
```

## Struttura

```
src/book_consultant/   app, config, chiavi, database, UI
src/main.py            entry point per `flet run`
tools/check_env.py     ispezione dell'ambiente
tools/smoke_gateway.py una chiamata reale al provider, senza stampare la chiave
spikes/                sonde tecniche M0
tests/                 test unitari
```

## Licenza

Da definire.
