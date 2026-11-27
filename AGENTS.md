# Istruzioni per gli agenti — Book Consultant

Assistente desktop alla costruzione di documenti e libri: Flet 1.1.x, SQLite,
Markdown come formato interno. UI in italiano, codice e identificatori in
inglese. La documentazione di progetto è la fonte di verità:

- piano completo: `docs/plans/2026-11-27-book-consultant.md`
- ondate e regole: `docs/implementation/ONDATE.md`
- stato corrente: `docs/implementation/STATO.md`
- diario: `docs/implementation/DIARIO.md`
- misure M0: `docs/plans/spike-report.md`

## Comandi

```bash
cd /home/vigliafg/Documenti/GitHub/book-consultant
source .venv/bin/activate

pytest -q                     # test
python tools/check_env.py     # ambiente, senza stampare la chiave
flet run src/main.py          # app desktop
python -m book_consultant     # equivalente, pacchetto installato in editable
flet pack src/main.py -n book-consultant -y   # pacchetto Linux
python tools/backup.py create                 # backup ZIP
```

Setup da zero:

```bash
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -e ".[dev]"
```

## Struttura

```
src/main.py                     entry per `flet run`
src/book_consultant/
  app.py                        avvio, tema, apertura DB
  config.py                     percorsi, impostazioni, modelli
  keys.py                       chiave OpenRouter (env → ~/openr.txt → keyring)
  env_check.py                  ispezione ambiente
  models.py                     dataclass delle entità
  versioning.py                 flush 1,5 s, snapshot zlib, checkpoint, restore, diff
  retention.py                  diradamento revisioni e cap di dimensione
  brain.py                      Second Brain: outline, ricerca FTS5, contesto, brain.json
  context.py                    blocco attivo, cursore, selezione testo, sezioni
  editor.py                     stato dell'editor, testabile senza Flet
  importer.py                   import PDF/DOCX/HTML/MD/TXT in sezioni e fonti
  research/                     ricerca web: SSRF, fetch, DuckDuckGo, note, pagine PDF
  rendering/                    diagrammi Mermaid→DOT/PNG, immagini AI in assets/
  analysis.py                   controlli editoriali (sezioni, segnaposto, figure)
  backup.py                     backup ZIP, ripristino, integrità, spazio, VACUUM
  logs.py                       log ruotati con redazione di chiavi e token
  render.py                     blocchi → Markdown con frontmatter e indice
  exporters.py                  preflight e export MD/DOCX/PDF/EPUB/HTML
  llm/                          gateway, agenti, protocollo, contesto, orchestrator, tool, proposte
  db/                           connessione SQLite e schema v1
  repo/                         repository (progetti, documenti, sezioni, blocchi, revisioni, fonti, asset)
  ui/theme.py                   palette e tema
  ui/shell.py                   rail, area lavoro, chat, barra di stato
  ui/chat.py                    chat: streaming, sessioni, personalità, proposte
  ui/editor.py                  vista editor: sezioni lazy, blocchi, indice, focus, import
  ui/preview.py                 anteprima Markdown e popup a schermo intero
  ui/export.py                  dialogo di export con formati e preflight
  ui/sources.py                 vista Sorgenti: file, pagine web e note di ricerca
tools/check_env.py              CLI ambiente
tools/backup.py                 backup, ispezione e ripristino da riga di comando
spikes/                         sonde M0 (non codice applicativo)
tests/                          pytest
```

## Regole non negoziabili

1. **Nessun segreto** in codice, test, diario, log o repository. La chiave si
   legge solo da `keys.load_api_key()`; mai stamparla, mai salvarla nel DB.
2. **Una ondata = un risultato verificabile.** Ogni ondata finisce con test
   verdi, `DIARIO.md` e `STATO.md` aggiornati, commit e push. Stop e handoff
   dopo le ondate 3, 6, 9, 12, 15, 18.
3. **Rendering lazy**: solo le sezioni espanse costruiscono i blocchi; massimo
   ~100 blocchi vivi per sezione. Mai ricostruire una sezione a ogni tasto:
   aggiornare il singolo controllo.
4. **Protocollo LLM**: `actions[].args_json` è una stringa JSON; schema strict
   con `additionalProperties: false` su ogni oggetto; `max_tokens` ≥ 3000;
   `reasoning.effort` basso per le operazioni routinarie; streaming in chat.
5. **Diagrammi**: `mmdc` → `dot` → figura AI esplicita → sorgente. Un diagramma
   con etichette non diventa mai un'immagine in silenzio.
6. **Migrazioni**: cambiare `db/schema.py` significa incrementare
   `SCHEMA_VERSION` e aggiungere una migrazione; mai `DROP` su dati utente.
7. **UI italiana**, date ISO, percorsi con `pathlib`. Evitare dipendenze nuove
   senza necessità dimostrata.

## Flet 1.1.4 — cose imparate sul campo

- `page.update(control)` fa il patch del solo controllo: usarlo per la digitazione.
- `page.update()` è sincrono e accoda il patch; per un round-trip reale usare
  `await control.focus()` (o un'altra `_invoke_method`).
- `TextField.on_selection_change` fornisce `e.selected_text` e `e.selection`;
  `page.selection_text` non esiste.
- `AlertDialog` si apre con `page.show_dialog(...)` e si chiude con
  `page.pop_dialog()`.
- `ft.run(main, assets_dir=...)`: le immagini Markdown si risolvono rispetto
  alla cartella asset.
- `flet mcp` non esiste nella CLI 1.1.4; non usarlo.
- `page.window.close()` è una coroutine: `await page.window.close()`.
- Attenzione a `GDK_BACKEND=x11` e a `xdotool`: su Wayland può scrivere in altre
  finestre. Non automatizzare input di tastiera.

## Test

- I test non devono richiedere display, rete o chiavi.
- I test del DB usano `tmp_path`; niente database reali.
- La rete si testa con fake provider; le chiamate reali solo negli spike.
- `pytest -q` deve restare verde prima di ogni commit.

## Stile

- Type hint ovunque, `from __future__ import annotations`.
- Funzioni pure e testabili fuori da Flet; la UI chiama servizi, non viceversa.
- Messaggi d'errore per l'utente in italiano, senza dettagli sensibili.
