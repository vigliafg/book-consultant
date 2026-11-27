# Book Consultant

Assistente desktop alla costruzione di documenti e libri: editor a sezioni
collassabili, chat con cinque personalità AI, Second Brain consultabile,
versioning live, ricerca web, figure generate, anteprima ed export.

**Stato: v1.0 — release.** Shell Flet, database SQLite, repository tipizzati,
versioning live, Second Brain, editor completo (indice, segnalibri, focus,
contesto), import di PDF/DOCX/HTML/MD/TXT, gateway OpenRouter, orchestrator e
cinque personalità con prompt e tool dedicati, tabelle e diagrammi
renderizzati, figure generate via API Images, outline, applicazione/rifiuto
delle proposte, chat con streaming/sessioni/card, export
Markdown/DOCX/PDF/EPUB/HTML, ricerca web con guardie SSRF, note di ricerca in
Sorgenti, controlli editoriali, backup, log ruotati e retention.

## Documenti

- [Piano di implementazione](docs/plans/2026-11-27-book-consultant.md)
- [Report spike M0](docs/plans/spike-report.md)
- [Ondate di implementazione](docs/implementation/ONDATE.md)
- [Stato corrente](docs/implementation/STATO.md)
- [Diario](docs/implementation/DIARIO.md)
- [Manuale e checklist di accettazione](docs/manual-checklist.md)
- [Release checklist v1.0](docs/release-checklist.md)
- [Mockup navigabile](docs/mockups/ui-mockup.html)

## Requisiti

- Python 3.12
- Linux con ambiente grafico (testato su KDE/Wayland); Flet 1.1.4
- Per l'export: Pandoc e una distribuzione LaTeX
- Per i diagrammi: Graphviz `dot`; `mmdc` per Mermaid (opzionale)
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
`BOOK_CONSULTANT_HOME`): database SQLite, asset, fonti, export, log.

## Manutenzione

Dalle **Impostazioni**: spazio occupato, **Retention** (diradamento delle
autosave), **Backup** (ZIP consistente con database, impostazioni, asset e
fonti) e **Compatta** (checkpoint WAL + VACUUM). I log sono in
`logs/app.log`, ruotati a 1 MB × 3 e senza chiavi o token.

Ripristino: estrarre il backup in una cartella vuota e avviare con
`BOOK_CONSULTANT_HOME` puntato alla cartella.

## Test

```bash
pytest -q
ruff check src tests tools
```

## Pacchetto Linux

```bash
flet pack src/main.py -n book-consultant -y
./dist/book-consultant
```

## Struttura

```
src/book_consultant/   app, config, chiavi, database, UI
src/main.py            entry point per `flet run`
tools/check_env.py     ispezione dell'ambiente
tools/backup.py        (vedi book_consultant/backup.py) backup e manutenzione
tools/smoke_*.py       smoke reali: gateway, ricerca, rendering
spikes/                sonde tecniche M0
tests/                 test unitari
docs/                  piano, ondate, stato, diario, manuale, release
```

## Licenza

Da definire.
