# Diario di implementazione

Registro cronologico. Le voci si aggiungono **alla fine di ogni ondata**, non durante. Lo stato corrente è in [`STATO.md`](STATO.md); il piano delle ondate in [`ONDATE.md`](ONDATE.md).

## Formato di una voce

```
## Onda N — <titolo> — <data>
- Obiettivo:
- Fatto:
- File:
- Test:
- Decisioni:
- Problemi/blocchi:
- Prossimo passo:
```

## Onda 0 — Pre-implementazione — 2026-11-27

- **Obiettivo**: chiudere piano, mockup, repository e ambiente prima di scrivere codice.
- **Fatto**:
  - piano completo con riconciliazione del Concilio e decisioni chiuse;
  - mockup navigabile e schermate in `docs/mockups/`;
  - repository pubblico `https://github.com/vigliafg/book-consultant`, branch `main`;
  - venv Python 3.12 con Flet 1.1.4, `flet-code-editor`, `markitdown`, `pypdf`, `nh3`, `keyring`, `httpx`, `pytest`;
  - `flet doctor` senza problemi;
  - smoke test `flet run`: finestra aperta con “Flet 1.1.4 funziona”;
  - provider deciso: OpenRouter `meta/muse-spark-1.3-contributor` e immagini `google/gemini-3.1-flash-lite-image` (Nano Banana 2 Lite).
- **File**: `docs/plans/2026-11-27-book-consultant.md`, `docs/mockups/*`, `README.md`, `.gitignore`.
- **Test**: `flet run` smoke; `flet doctor`; nessun test applicativo (non c'è ancora codice).
- **Decisioni**: 18 ondate in 6 cicli; diario + stato + handoff ogni 3 ondate.
- **Problemi/blocchi**:
  - `~/openr.txt` è `644 root:root`: va reso dell'utente e `600`;
  - la CLI Flet 1.1.4 non espone `flet mcp`;
  - `mmdc` non installato (serve da M9);
  - Flutter è riportato da Flet (3.47.9) ma `flet test`/`flet build` non sono stati provati.
- **Prossimo passo**: Onda 1 — spike tecnico M0, nessuna feature.

## Onda 1 — Spike tecnico M0 — 2026-11-27

- **Obiettivo**: misurare editor, asset Markdown, snapshot, import, protocollo JSON e diagrammi prima di scrivere l'app.
- **Fatto**:
  - `spikes/` con sei sonde riproducibili e un runner; risultati sintetizzati in `docs/plans/spike-report.md`;
  - editor: 51 campi → primo update 83–92 ms, patch 0,18 ms, round-trip 2 ms, espansione sezione 16–29 ms; 1001 campi → round-trip 121–246 ms (soglia superata);
  - Markdown con immagine da `assets_dir`, tabelle, dialog scrollabile e `on_selection_change` verificati a schermo;
  - snapshot 300 pagine: 296 KB raw → 40 KB zlib, encode 15 ms, restore 2 ms, BLOB SQLite 40 KB;
  - import: 2 PDF (31k e 66k caratteri, zero pagine vuote) e 1 DOCX (33k caratteri, 16 heading, 6 tabelle); i PDF non producono heading strutturati;
  - OpenRouter: 20/20 JSON validi al primo colpo, mediana 7,8 s, p95 13,3 s, $0,0043 totali, 553 token di reasoning per risposta;
  - diagrammi: `dot` 14.1.2 rende SVG in 34 ms; `mmdc` assente, Node 24 e Chrome presenti.
- **File**: `spikes/*`, `tests/test_snapshot_bench.py`, `conftest.py`, `docs/plans/spike-report.md`, `.gitignore`, `README.md`.
- **Test**: `pytest -q` → 5 verdi. Sonde eseguite su documenti reali; screenshot in `/tmp/opencode/assets_probe*.png`.
- **Decisioni**: lazy rendering obbligatorio e tetto ~100 blocchi per sezione; patch del solo blocco attivo; snapshot JSON+zlib; PDF come testo paginato con heading da font/coordinate (M4); protocollo con `args_json` stringa, schema strict, `max_tokens` 3000, streaming; `mmdc` in M9.
- **Problemi/blocchi**:
  - schema strict di Meta rifiuta oggetti liberi: `args` è diventato `args_json` (stringa);
  - il modello è di reasoning: con `max_tokens` 700 il content è `null`; servono ≥3000 token e `reasoning.effort=low`;
  - latenza di digitazione end-to-end non misurata: `xdotool` inaffidabile su Wayland, automazione rimossa (rischio di scrivere in altre finestre);
  - l'euristica heading sui PDF sovra-rileva (125 candidati su 11 pagine): serve analisi font/coordinate;
  - `openr.txt` resta `644 root:root`.
- **Prossimo passo**: Onda 2 — scaffolding M1 (`pyproject.toml`, shell Flet, tema, SQLite, `check_env`, `AGENTS.md`).

## Onda 2 — Scaffolding M1 — 2026-11-27

- **Obiettivo**: creare le fondamenta dell'app: pacchetto Python, shell Flet, tema, database, verifica ambiente.
- **Fatto**:
  - `pyproject.toml` con dipendenze, `pytest`, `ruff` e console script; pacchetto installato in editable;
  - shell Flet: rail verticale (Editor, Indice, Anteprima, Second Brain, Sorgenti), area di lavoro con placeholder, chat collassabile con le cinque personalità, barra di stato con database, chiave, modello e badge Contributor;
  - tema scuro con palette dedicata e toggle chiaro/scuro persistito in `settings.json`;
  - SQLite schema v1: 10 tabelle, foreign key, indici, FTS5 `brain_index` con rimozione dei diacritici;
  - `AppPaths` con override `BOOK_CONSULTANT_HOME`, impostazioni JSON con scrittura atomica;
  - `keys.py`: chiave da ambiente → `~/openr.txt` → keyring, mascherata, mai loggata;
  - `env_check.py` + `tools/check_env.py`: Python, Flet, FTS5, Pandoc, LaTeX, Node, Chrome, `dot`, `mmdc`, chiave e modelli;
  - `AGENTS.md` con comandi, struttura, regole e lezioni Flet di M0;
  - README aggiornato con setup, avvio, dati e struttura.
- **File**: `pyproject.toml`, `AGENTS.md`, `src/main.py`, `src/book_consultant/*`, `src/book_consultant/db/*`, `src/book_consultant/ui/*`, `tools/check_env.py`, `tests/*`, `README.md`.
- **Test**: `pytest -q` → 30 verdi; `python tools/check_env.py` → tutto ok tranne `mmdc` (atteso); app avviata con `flet run src/main.py`, screenshot `/tmp/opencode/app_m1b.png`.
- **Decisioni**: un solo database per installazione con `project_id`; migrazioni via `PRAGMA user_version`; impostazioni applicative in JSON, impostazioni di progetto nel DB; tema scuro predefinito; placeholder espliciti per le funzioni delle ondate future.
- **Problemi/blocchi**: la barra del titolo della finestra resta chiara (chrome di sistema, non tema Flet); `python -m book_consultant` ignora gli argomenti e apre la UI; `mmdc` ancora assente.
- **Prossimo passo**: Onda 3 — M2a, modello dati tipizzato, repository e test CRUD.

## Onda 3 — Modello dati e repository (M2a) — 2026-11-27

- **Obiettivo**: modello tipizzato e repository CRUD sopra lo schema SQLite, con test.
- **Fatto**:
  - `models.py`: `Project`, `Document`, `Section`, `Block` con deserializzazione da riga e JSON tipizzato;
  - `repo/`: `ProjectRepository`, `DocumentRepository`, `SectionRepository`, `BlockRepository`, contenitore `Repositories`;
  - ID prefissati (`prj_`, `doc_`, `sec_`, `blk_`), errori `NotFound`/`ValidationError`, operazioni transazionali;
  - ordinamento automatico di sezioni e blocchi, riordino dopo cancellazione, spostamento tra padre/sezione con normalizzazione degli indici;
  - soft delete ricorsivo delle sezioni (figli e blocchi) e riordino dei fratelli;
  - protezione dai cicli: una sezione non può essere spostata dentro la propria discendenza;
  - validazioni: nome progetto e titolo documento obbligatori, tipi di blocco ammessi, coerenza documento/sezione.
- **File**: `src/book_consultant/models.py`, `src/book_consultant/repo/*`, `tests/test_repo.py`, `AGENTS.md`.
- **Test**: `pytest -q` → 70 verdi; `ruff check src tests` pulito.
- **Decisioni**: repository come unico accesso al DB (la UI non scrive SQL); ritornano modelli immutabili; le cancellazioni sono logiche; gli indici di ordinamento sono sempre normalizzati; il controllo di ciclo è nel repository, non nel DB.
- **Problemi/blocchi**: nessuno. Il vincolo “un documento primario per progetto” è applicativo (`primary_for_project`), non un indice unico: da rivalutare se in futuro serviranno documenti secondari.
- **Prossimo passo**: Onda 4 — M2b, versioning live (flush 1,5 s, snapshot zlib, checkpoint, restore, retention).

## Handoff ciclo 1 — dopo l'onda 3 — 2026-11-27

**Ciclo 1 concluso: onde 1–3.** Il progetto ha superato lo spike e ha le fondamenta dell'app.

- **Onda 1 (M0)**: report [`docs/plans/spike-report.md`](../plans/spike-report.md). Numeri chiave: primo update editor 83–92 ms con 51 campi; round-trip 2 ms; con 1001 campi 121–246 ms (lazy rendering obbligatorio, max ~100 blocchi vivi per sezione); snapshot 300 pagine = 40 KB zlib, restore 2 ms; 20/20 risposte JSON valide su OpenRouter, mediana 7,8 s, `$0,0043`; `dot` ok, `mmdc` assente.
- **Onda 2 (M1)**: shell Flet con rail, chat collassabile e barra di stato; tema scuro + toggle; schema SQLite v1 con FTS5; `settings.json`; lettura chiave a tre livelli; `tools/check_env.py`; `AGENTS.md`.
- **Onda 3 (M2a)**: modelli e repository tipizzati con CRUD, ordinamento, spostamenti, soft delete ricorsivo, protezione dai cicli.
- **Stato verificato**: 70 test verdi, `ruff` pulito, app avviata con `flet run src/main.py`, database creato in `~/.local/share/book-consultant/`.
- **Vincoli da non perdere**: lazy rendering; patch del solo blocco attivo; protocollo con `args_json` stringa e `max_tokens` ≥ 3000; PDF come testo paginato con heading da font/coordinate; `mmdc` in M9.
- **Rischi aperti**: `~/openr.txt` ancora `644 root:root`; digitazione end-to-end non misurata; latenza LLM 8–13 s; heading PDF da implementare; barra del titolo della finestra chiara (chrome di sistema).
- **Prossima ondata**: **4 — M2b versioning**: flush a 1,5 s, snapshot JSON+zlib, checkpoint, restore, retention e crash test. Poi M2c (Second Brain/FTS5) e M3a (editor).
- **Dopo la compattazione**: leggere `ONDATE.md`, `STATO.md`, questo handoff; poi `git status -sb`, `pytest -q`, `ruff check src tests`.

## Onda 4 — Versioning live (M2b) — 2026-11-27

- **Obiettivo**: durevolezza con debounce, cronologia a snapshot, checkpoint/restore, retention, crash test e benchmark.
- **Fatto**:
  - `repo/revisions.py`: repository delle revisioni con snapshot BLOB, `base_revision_id`, `schema_version`, dimensione calcolata e cronologia;
  - `repo/content.py`: lettura e sostituzione atomica dell'intero contenuto di un documento, usata da snapshot e restore;
  - `versioning.py`: `VersioningService` sincrono con clock iniettato — `stage_text`/`stage_attrs`, flush a 1,5 s, autosave coalescente a 10 s, `checkpoint`, `restore` non distruttivo, `diff` con `difflib`, `snapshot_state`, `database_size`;
  - snapshot JSON con `snapshot_version`, `rev_counter`, metadati, sezioni e blocchi; compressione zlib; `SnapshotError` e `upgrade_snapshot` per rifiutare versioni future;
  - `retention.py`: diradamento 1/10 s nell'ultima ora, 1/min nell'ultimo giorno, 1/h prima; checkpoint/restore/import/export mai eliminati; cap globale applicato alle sole autosave;
  - `Settings.retention_max_bytes` (default 500 MB) per il cap.
- **Verifica**:
  - crash test reale con processo figlio (`tools/crash_test_versioning.py`): il figlio esce con `os._exit(73)` prima del flush, il padre ritrova il testo durevole e recupera con un nuovo flush;
  - benchmark 300 pagine (`tools/bench_versioning.py`): 1500 blocchi, 567.000 caratteri, snapshot 10 ms, zlib 10 ms, decompressione 4 ms, 45,5 KB compressi, checkpoint 21 ms, restore 99 ms, database 1,34 MB;
  - 103 test verdi, `ruff` pulito.
- **File**: `src/book_consultant/versioning.py`, `src/book_consultant/retention.py`, `src/book_consultant/repo/revisions.py`, `src/book_consultant/repo/content.py`, `src/book_consultant/models.py`, `src/book_consultant/db/schema.py`, `src/book_consultant/config.py`, `tests/test_versioning.py`, `tests/test_retention.py`, `tools/bench_versioning.py`, `tools/crash_test_versioning.py`.
- **Decisioni**: nessun thread nel servizio — la UI guiderà `flush_due()` da un task asincrono; il flush non crea revisioni quando non scrive nulla; `checkpoint` scrive il buffer senza autosave intermedie; il restore salva prima un checkpoint di backup e poi una revisione `restore`, quindi è sempre reversibile; la retention è pura, testabile e non tocca mai le revisioni pinned.
- **Problemi/blocchi**: nessuno. Le soglie M0 (snapshot <1 MB, restore <500 ms) sono rispettate con margine.
- **Prossimo passo**: Onda 5 — M2c, Second Brain (outline, FTS5, context builder, `brain.json`).

## Onda 5 — Second Brain (M2c) — 2026-11-27

- **Obiettivo**: facade unica per struttura, testi, ricerca FTS5, dump `brain.json` e contesto per gli agenti.
- **Fatto**:
  - `brain.py`: `Brain` con `outline` (albero con conteggi e profondità), `section` (percorso, blocchi, caratteri), `blocks` (con hash), `search`, `assets`, `sources`, `snapshot_json`, `write_json`, `build_context`, `reindex_project`/`reindex_document`/`index_source`;
  - `repo/index.py`: indice FTS5 derivato, una riga per sezione (titolo + blocchi) e una per fonte; query sanificata in AND di token, `snippet` e `bm25`; cancellazione per progetto, documento e riferimento;
  - `repo/assets.py`, `repo/sources.py`, `repo/sessions.py`: registri di asset, fonti e riassunti delle sessioni; `BlockRepository` espone lettura per documento e conteggi per sezione;
  - `models.py`: `Asset` e `Source`; `AppPaths.brain`.
- **Verifica**:
  - 21 test in `tests/test_brain.py`: albero e profondità, percorso, hash stabile, ricerca con snippet, isolamento per progetto, punteggiatura, reindex dopo modifica e dopo soft delete, fonti indicizzate, dump JSON valido, `brain.json` atomico, contesto con budget e trim;
  - `pytest` → 124 verdi; `ruff` pulito.
- **File**: `src/book_consultant/brain.py`, `src/book_consultant/repo/{index,assets,sources,sessions}.py`, `src/book_consultant/repo/{blocks,__init__,ids}.py`, `src/book_consultant/models.py`, `src/book_consultant/config.py`, `tests/test_brain.py`.
- **Decisioni**: l'indice è derivato e si ricostruisce ai checkpoint, mai a ogni tasto; una riga per sezione è sufficiente per la ricerca e evita il rumore dei singoli blocchi; il dump include il testo integrale delle fonti solo su richiesta (default: anteprima di 1000 caratteri); il contesto include sempre l'outline e taglia prima fonti e sessioni; `brain.json` è scritto con file temporaneo e `replace`.
- **Problemi/blocchi**: `brain.json` non è ancora agganciato al checkpoint: l'editor lo rigenererà in M3a; nessun blocco tecnico.
- **Prossimo passo**: Onda 6 — M3a, editor shell (sezioni collassabili, blocchi lazy, selezione blocchi).

## Onda 6 — Editor shell (M3a) — 2026-11-27

- **Obiettivo**: sezioni collassabili, blocchi costruiti in modo lazy, selezione dei blocchi, editing con salvataggio automatico.
- **Fatto**:
  - `editor.py`: `EditorState` indipendente da Flet — apertura dell'ultimo progetto, creazione progetto con documento/sezione/blocco, albero con conteggi, aggiunta sezione e blocco, rinomina, collapse persistito, testo in staging, selezione multipla ordinata, flush, checkpoint con reindicizzazione, export `brain.json`;
  - `ui/editor.py`: `EditorView` con toolbar (progetto, progetti, nuovo progetto, nuova sezione), stato di salvataggio, albero ricorsivo, blocchi con `TextField` e pulsante di selezione, dialoghi per progetto/sezione, loop di autosave ogni 250 ms;
  - rendering lazy: una sezione collassata non costruisce alcun `TextField`; i blocchi vengono letti solo quando la sezione è espansa;
  - `ui/shell.py`: editor reale al posto del placeholder, cache delle viste, chip del progetto aggiornato, `on_disconnect` che fa flush, checkpoint e scrive `brain.json`;
  - `app.py`: connessione SQLite tenuta aperta per la sessione e chiusa alla disconnessione.
- **Verifica**:
  - 11 test su `EditorState` (persistenza di collapse, testo, rinomina, selezione) e 5 su `EditorView` (welcome, lazy rendering, aggiunta blocco, staging, bordo di selezione);
  - `pytest` → 140 verdi; `ruff` pulito;
  - app avviata con `flet run src/main.py` e verificata a schermo: welcome, progetto con tre sezioni, sezione annidata, sezione collassata senza blocchi costruiti.
- **File**: `src/book_consultant/editor.py`, `src/book_consultant/ui/editor.py`, `src/book_consultant/ui/shell.py`, `src/book_consultant/app.py`, `tests/test_editor_state.py`, `tests/test_editor_view.py`.
- **Decisioni**: la logica dell'editor vive in `EditorState` e si testa senza display; la UI è un livello sottile che patcha il singolo controllo (status, bordo di selezione) e ricostruisce l'albero solo per operazioni strutturali; il testo non aggiorna la pagina a ogni tasto, così il cursore resta stabile; l'autosave è un task asincrono che chiama `flush_due()`, non un thread.
- **Problemi/blocchi**: toolbar completa, focus mode, indice, segnalibri e `Ctrl+S` restano in M3b. La digitazione reale non è automatizzata (niente `xdotool` su Wayland): la verifica è nei test di stato e nella UI a schermo.
- **Prossimo passo**: Onda 7 — M3b, editor UX (toolbar, focus, collassa/espandi tutto, indice, segnalibri, autosave UI).

## Onda 7 — Editor UX (M3b) — 2026-11-27

- **Obiettivo**: toolbar completa, modalità focus, collassa/espandi tutto, indice con segnalibri, stato di salvataggio con revisione, `Ctrl+S`.
- **Fatto**:
  - `editor.py`: `OutlineEntry` e indice piatto in ordine di lettura con profondità; `collapse_all`/`expand_all`; `focus_section` che espande la sezione e i suoi antenati e collassa il resto; `toggle_bookmark`/`bookmarks`; `save_now` (flush + checkpoint “Salvataggio manuale”);
  - `repo/sections.py`: `set_collapsed_for_document`, un solo `UPDATE` in transazione per collassare o espandere l'intero documento;
  - `ui/editor.py`: header con stato “Salvato · rev N · HH:MM” o “Modifiche in sospeso”, pulsanti salva/indice/focus; barra azioni con progetti, nuovo progetto, nuova sezione, collassa/espandi tutto; pannello indice a destra (280 px) con segnalibri in cima, albero indentato, stelle e salto alla sezione; stella e focus anche nell'intestazione di ogni sezione; focus mode con banner “Modalità focus · sezione”, uscita da pulsante o `Esc`;
  - `ui/shell.py` + `app.py`: `page.on_keyboard_event` instradato a `Shell.on_key` → `EditorView.handle_key` (`Ctrl+S` salva, `Esc` esce dal focus).
- **Verifica**:
  - 7 test nuovi su `EditorState` (outline, collassa/espandi, segnalibri persistiti, focus con antenati, `save_now`) e 6 su `EditorView` (indice, segnalibri, collassa/espandi, focus, salto, `Ctrl+S`/`Esc`, stato in sospeso);
  - `pytest` → 153 verdi; `ruff` pulito;
  - app verificata a schermo in tre stati: toolbar normale, indice aperto con segnalibro evidenziato, modalità focus con chrome ridotto.
- **File**: `src/book_consultant/editor.py`, `src/book_consultant/repo/sections.py`, `src/book_consultant/ui/editor.py`, `src/book_consultant/ui/shell.py`, `src/book_consultant/app.py`, `tests/test_editor_state.py`, `tests/test_editor_view.py`.
- **Decisioni**: l'indice è derivato dallo stato (nessuna tabella `bookmarks`, come deciso); il collassa/espandi globale è una sola transazione; il focus persiste lo stato di collapse (tutto chiuso tranne sezione e antenati); lo status legge la revisione più recente dal repository invece di tenere un contatore in memoria; la toolbar è su due righe per restare leggibile con la chat aperta; scorciatoie globali delegate dalla shell alla vista attiva.
- **Problemi/blocchi**: nessun blocco. La digitazione end-to-end resta verificata dai test di stato e dagli screenshot, non da automazione di tastiera.
- **Prossimo passo**: Onda 8 — M3c, `EditorContext` (cursore, selezione, focus/blur, blocchi e sezioni, precondizioni, chip).

## Onda 8 — EditorContext (M3c) — 2026-11-27

- **Obiettivo**: contesto dell'editor — blocco attivo, cursore, selezione di testo, blocchi interi, sezioni, chip e precondizioni.
- **Fatto**:
  - `context.py`: `TextRange` (offset normalizzati, `is_collapsed`, `length`) ed `EditorContext` con blocco attivo, cursore, ultima selezione, blocchi e sezioni selezionati, ancora per l'intervallo, `blur` che conserva il contesto, `describe` per il chip e `to_payload`;
  - `editor.py`: contesto integrato in `EditorState` (`selection` ora è derivata dal contesto), `select_section` con toggle e intervallo, `focus_block`/`update_caret`/`blur_block`, `context_chip` con numeri 1-based in ordine di lettura, `context_payload` (blocco attivo, blocchi, sezioni, outline, revisione, hash, testo selezionato), `check_target` con hash e revisione;
  - `repo`: nuovo errore `Conflict` per proposte obsolete;
  - `ui/editor.py`: barra del chip (pill compatta con ×), eventi `on_focus`/`on_blur`/`on_selection_change` sui blocchi, caret aggiornato anche dalla digitazione, click sul titolo seleziona la sezione mentre il chevron collassa, evidenza della sezione selezionata nell'editor e nell'indice, click sull'indice seleziona e salta, `Ctrl`/`Shift`-click tracciati dagli eventi di tastiera e consumati al click successivo.
- **Verifica**:
  - 11 test su `context.py` (intervalli, focus/blur, priorità del chip, sezioni, reset, payload, hash e revisione, documento sbagliato) e 6 nuovi test UI (chip, selezione testo, caret, ctrl/shift, titolo che non collassa, click indice);
  - `pytest` → 175 verdi; `ruff` pulito;
  - app verificata a schermo: chip “blocco 1 · cursore 149”, sezione selezionata evidenziata.
- **File**: `src/book_consultant/context.py`, `src/book_consultant/editor.py`, `src/book_consultant/repo/errors.py`, `src/book_consultant/repo/__init__.py`, `src/book_consultant/ui/editor.py`, `tests/test_context.py`, `tests/test_editor_view.py`.
- **Decisioni**: il contesto è l'unica fonte di verità per la selezione dei blocchi; le sezioni si selezionano dal titolo (il chevron resta il controllo di collapse); il chip mostra i blocchi prima delle sezioni e il blocco attivo solo se non c'è altro; il payload include hash e revisione per il controllo di obsolescenza; `TextRange` normalizza e rifiuta offset negativi.
- **Limite noto**: `TapEvent` di Flet non espone i modificatori. `Ctrl`/`Shift` vengono letti dagli eventi globali di tastiera e consumati al click; se il tasto viene rilasciato senza altri eventi, il modificatore può restare attivo per un solo click. Verificato nei test chiamando i gestori con i flag impostati.
- **Prossimo passo**: Onda 9 — M4, import (markitdown, PDF paginato, sorgenti, dialogo, fixture).

## Onda 9 — Import (M4) — 2026-11-27

- **Obiettivo**: importare PDF, DOCX, HTML, Markdown e testo in sezioni e blocchi, con copia della fonte e conferma della struttura.
- **Fatto**:
  - `importer.py`: dispatch per estensione; MarkItDown per DOCX/HTML/Markdown/testo con fallback Pandoc `--to gfm`; PDF con `pypdf` (pagine e testo) e `pdfplumber` (righe, dimensione e grassetto) per i titoli; rilevamento PDF scansionato (`needs_ocr`, nessun OCR in v1); parser Markdown con H1 come titolo e alberatura H2–H6, blocchi `paragraph`/`list`/`quote`/`code`; `apply_import` in modalità “nuovo progetto” o “aggiungi al progetto”, con copia in `sources/`, riga in `sources`, checkpoint e reindicizzazione del Second Brain;
  - `AppPaths.sources` e `ensure` aggiornato;
  - UI: pulsante “Importa”, `FilePicker` di Flet, dialogo di anteprima con riepilogo, struttura indentata, avvisi e scelta “Aggiungi al progetto” / “Nuovo progetto”; errori in dialogo; messaggio “Importate N sezioni” nello stato.
- **Verifica**:
  - 13 test: dispatch, Markdown annidato con lista/citazione/codice, testo, HTML, file mancante/vuoto, estensione non supportata, PDF scansionato, PDF e DOCX generati con Pandoc/lualatex, import come nuovo progetto e in aggiunta, progetto chiuso;
  - 2 test UI: anteprima e aggiunta, nuovo progetto; **190 test verdi**, `ruff` pulito;
  - verifica a schermo: progetto con 7 sezioni dopo un import reale di `sample.md`, pulsante “Importa” visibile.
- **File**: `src/book_consultant/importer.py`, `src/book_consultant/config.py`, `src/book_consultant/ui/editor.py`, `tests/test_importer.py`, `tests/test_editor_view.py`, `tests/fixtures/import/`.
- **Decisioni**: import sempre confermato dall'utente e seguito da un checkpoint; originale copiato in `sources/` con hash e testo estratto conservato nella fonte; niente OCR e niente estrazione immagini in v1 (le immagini arrivano con M9); struttura euristica (dimensione/grassetto nel PDF, livelli Markdown nel resto), senza chiamate LLM finché non c'è l'Integratore; i test PDF/DOCX generano i file con Pandoc e si saltano se LaTeX manca.
- **Problemi/blocchi**: l'import in aggiunta accoda al documento aperto senza riordino fine (l'ordine si cambia nell'indice in M3b/M8); i PDF LaTeX non distinguono i titoli di terzo livello per dimensione, quindi il rilevamento usa anche il grassetto.
- **Prossimo passo**: Onda 10 — M5a, gateway OpenRouter (chiave, streaming, structured outputs, errori).

## Handoff ciclo 2 — dopo l'onda 6 — 2026-11-27

**Ciclo 2 concluso: onde 4–6.** Il motore dati è completo e l'editor funziona.

- **Onda 4 (M2b)**: versioning live senza thread — flush 1,5 s, autosave 10 s, checkpoint, restore reversibile, retention. Crash test reale con `os._exit` e benchmark 300 pagine: 45,5 KB compressi, restore 99 ms.
- **Onda 5 (M2c)**: Second Brain con outline, hash dei blocchi, ricerca FTS5 con snippet, contesto con budget, dump `brain.json` atomico.
- **Onda 6 (M3a)**: editor con sezioni collassabili, blocchi lazy, selezione multipla, autosave UI, checkpoint e `brain.json` alla chiusura.
- **Stato verificato**: 140 test verdi, `ruff` pulito, app avviata e controllata a schermo.
- **Vincoli da non perdere**: solo sezioni espanse costruiscono blocchi (max ~100 vivi per sezione); patch del singolo controllo durante la digitazione; protocollo LLM con `args_json` stringa e `max_tokens` ≥ 3000; `mmdc` in M9.
- **Rischi aperti**: `~/openr.txt` ancora `644 root:root`; digitazione end-to-end non misurata; `flet test` non provato; toolbar e indice mancanti fino a M3b.
- **Prossima ondata**: **7 — M3b editor UX** (toolbar, focus, collassa/espandi tutto, indice, segnalibri, autosave UI), poi M3c (contesto editor) e M4 (import).
- **Dopo la compattazione**: leggere `ONDATE.md`, `STATO.md`, questo handoff; poi `git status -sb`, `pytest -q`, `ruff check src tests`.

## Handoff ciclo 3 — dopo l'onda 9 — 2026-11-27

**Ciclo 3 concluso: onde 7–9.** L'editor è completo e i documenti entrano nel progetto.

- **Onda 7 (M3b)**: toolbar a due righe, indice con segnalibri, collassa/espandi tutto, focus mode, stato con revisione e ora, `Ctrl+S`.
- **Onda 8 (M3c)**: `EditorContext` per blocco attivo, cursore, `TextRange`, blocchi e sezioni; chip compatto; `context_payload` con hash e revisione; `check_target` con `Conflict`.
- **Onda 9 (M4)**: import PDF/DOCX/HTML/MD/TXT con struttura a sezioni, fonte copiata in `sources/`, anteprima e conferma, checkpoint.
- **Stato verificato**: **190 test verdi**, `ruff` pulito, app controllata a schermo (import reale, indice, focus, chip).
- **Vincoli da non perdere**: rendering lazy (massimo ~100 blocchi vivi); patch del singolo controllo durante la digitazione; contesto come fonte unica della selezione; nessun segreto fuori da `keys.py`; protocollo LLM con `args_json` stringa, `additionalProperties: false`, `max_tokens` ≥ 3000; `mmdc` in M9.
- **Rischi aperti**: `~/openr.txt` ancora `644 root:root`; Flet non espone i modificatori nei click (Ctrl/Shift tracciati da tastiera); import senza OCR e senza immagini; PDF scansionati solo segnalati.
- **Prossima ondata**: **10 — M5a gateway OpenRouter** (chiave, streaming, structured outputs, errori), poi M5b orchestrator e M6a agenti.
- **Dopo la compattazione**: leggere `ONDATE.md`, `STATO.md`, questo handoff; poi `git status -sb`, `pytest -q`, `ruff check src tests`.

## Onda 10 — Gateway OpenRouter (M5a) — 2026-11-27

- **Obiettivo**: un solo punto di accesso al provider, con streaming, structured outputs, retry, timeout e errori comprensibili, senza mai esporre la chiave.
- **Fatto**:
  - nuovo pacchetto `llm/`: `errors.py` con gerarchia tipizzata (`MissingKeyError`, `AuthenticationError`, `CreditError`, `RateLimitError`, `ProviderUnavailableError`, `GatewayTimeoutError`, `NetworkError`, `InvalidResponseError`);
  - `client.py`: `LLMGateway` asincrono su `/chat/completions` con `httpx`; chiave da `load_api_key()` o iniettata; header `Authorization`, `HTTP-Referer`, `X-Title`; `ProviderConfig` per base URL, modello, timeout, retry e backoff;
  - streaming SSE con eventi `text`, `reasoning`, `usage`, `done`; eventi multi-riga, commenti keep-alive e sentinella `[DONE]` gestiti; un solo evento finale `done` con `finish_reason` e usage;
  - `complete()` consuma lo stream e restituisce testo, ragionamento, usage (token e costo OpenRouter), modello e `finish_reason`;
  - structured outputs passati via `response_format`; `max_tokens` predefinito 3000; `reasoning.effort=low` predefinito, disattivabile per provider locali;
  - retry su 429/5xx, timeout e errori di rete con backoff esponenziale e rispetto di `Retry-After` (cap 30 s); nessun retry dopo l'emissione di testo; 401/402/403 non ritentati;
  - messaggi d'errore in italiano con dettaglio del provider ripulito dalla chiave e troncato; nessun log di header o segreti;
  - `tools/smoke_gateway.py`: una chiamata reale con schema JSON strict, stampa solo origine della chiave, latenza, token e costo.
- **Verifica**:
  - 17 test con `httpx.MockTransport`: chiave assente, payload e header, structured output, ordine degli eventi, stream multi-riga, retry 429 con `Retry-After`, retry esaurito, 401 non ritentato, 402, 5xx, timeout, rete assente, errore dentro lo stream, JSON non valido dopo testo, provider custom;
  - **207 test verdi**, `ruff` pulito;
  - smoke reale: `meta/muse-spark-1.3-contributor`, 3,17 s, 87 + 229 = 316 token, $0,000055, JSON valido al primo colpo.
- **File**: `src/book_consultant/llm/__init__.py`, `src/book_consultant/llm/client.py`, `src/book_consultant/llm/errors.py`, `tests/test_gateway.py`, `tools/smoke_gateway.py`.
- **Decisioni**: il gateway resta provider-agnostico (OpenAI-compatible) e non conosce il protocollo degli agenti; la validazione JSON e l'unico repair appartengono all'orchestrator (M5b). Il retry non riparte mai dopo testo già mostrato. La chiave è l'unico segreto e non entra in eccezioni, log o payload.
- **Problemi/blocchi**: `~/openr.txt` resta `644 root:root`; lo smoke ha usato la chiave da ambiente. Il costo per chiamata è trascurabile ma il tier Contributor resta soggetto all'avviso privacy previsto in UI.
- **Prossimo passo**: Onda 11 — M5b, orchestrator (protocollo JSON, sessioni, budget di contesto, proposta base).

## Onda 11 — Orchestrator (M5b) — 2026-11-27

- **Obiettivo**: trasformare il gateway in una conversazione con sessioni, contesto mirato, protocollo JSON validato e proposte verificabili.
- **Fatto**:
  - `llm/protocol.py`: schema strict con `reply_markdown`, `actions`, `done` e `args_json` come stringa; parsing con controllo di campi extra, tipi, tool e JSON interno; supporto a un code fence; `ProtocolError` con il testo originale; messaggio di riparazione e fallback testuale senza azioni;
  - `llm/context.py`: contesto a priorità (blocco attivo, selezione, blocchi, sezioni, indice, fonti, sessioni), stima token a 4 caratteri/token, taglio deterministico entro il budget, resa delimitata da `<contesto>` con dichiarazione esplicita che il materiale non è un'istruzione;
  - `llm/orchestrator.py`: `Orchestrator.send` persiste il messaggio utente, costruisce contesto e history, chiama il gateway con schema e `reasoning.effort=low`, valida, fa **un solo** repair, poi salva la risposta con metadati (usage, azioni, proposta, contesto, esito del protocollo); `start_session`/`end_session` e riassunto automatico;
  - `Proposal` con target (blocco, sezione o documento), `base_revision_id`, controllo di revisione, esistenza del blocco/sezione e hash atteso; `proposal_from_message` ricostruisce la proposta dai metadati;
  - modelli `Session` e `Message` e repository sessioni completo (creazione, elenco, messaggi, chiusura, riassunti, ruoli validati);
  - la cancellazione o un errore di rete lasciano il messaggio utente persistito e nessuna risposta inventata.
- **Verifica**:
  - 15 test sul protocollo, 6 sul repository sessioni e 10 sull'orchestrator: giro completo, repair, fallback, proposta obsoleta per revisione e per hash, cancellazione, errore di rete, budget, summary;
  - **238 test verdi**, `ruff` pulito;
  - smoke reale con `meta/muse-spark-1.3-contributor`: `protocol_ok=True`, nessun repair, tool `proposal.rewrite`, `expected_hash` e `base_revision` corretti, proposta non obsoleta, contesto 113/6000 token, 1.253 token totali, $0,0001887.
- **File**: `src/book_consultant/models.py`, `src/book_consultant/repo/sessions.py`, `src/book_consultant/repo/ids.py`, `src/book_consultant/llm/protocol.py`, `src/book_consultant/llm/context.py`, `src/book_consultant/llm/orchestrator.py`, `src/book_consultant/llm/__init__.py`, `tests/test_protocol.py`, `tests/test_sessions_repo.py`, `tests/test_orchestrator.py`.
- **Decisioni**: il gateway non conosce il protocollo; l'orchestrator è l'unico punto che valida, ripara una volta e crea proposte. Le azioni non vengono mai eseguite in M5b: la proposta è un dato con precondizioni. La history è limitata agli ultimi 10 messaggi e il contesto è sempre tagliato per priorità, non per caso. Il fallback dopo due risposte invalide mostra il testo e non esegue azioni.
- **Problemi/blocchi**: manca ancora la permission matrix e il registry dei tool (M6a); la UI chat arriva in M7. Il modello può scegliere di non proporre azioni: il protocollo resta valido e la proposta è assente.
- **Prossimo passo**: Onda 12 — M6a, agenti base: tool registry, permessi, proposta/applica/rifiuta.

## Onda 12 — Agenti base, tool e proposte (M6a) — 2026-11-27

- **Obiettivo**: dare agli agenti tool espliciti con permessi, e rendere le proposte applicabili o rifiutabili in modo sicuro.
- **Fatto**:
  - `llm/tools.py`: registry di `editor.context`, `proposal.rewrite`, `proposal.insert`, `proposal.delete`, `proposal.section`; schemi JSON con `additionalProperties: false`; validatore del sottoinsieme JSON Schema usato dai tool; matrice dei permessi per le sei identità (assistente e cinque personalità); `tool_hints` genera il system prompt con i soli tool abilitati;
  - `llm/proposals.py`: applicazione con precondizioni (revisione, esistenza, hash, intervallo, sezione, tipo di blocco), esecuzione dei tool, flush e **checkpoint**; rifiuto idempotente; stato `pending|applied|rejected` in `messages.meta_json`, senza tabella dedicata;
  - `Orchestrator`: valida l'agente, filtra le azioni non permesse **prima** di creare la proposta, registra `attempted_actions` e `permission_errors`, mantiene il testo della risposta; il controllo dei permessi viene ripetuto all'applicazione come difesa in profondità;
  - `proposal.rewrite` supporta la sostituzione dell'intero blocco o dell'intervallo `start`/`end`; `insert` rispetta `after_block_id`; `delete` è logico; `section` rinomina o crea;
  - `SessionRepository.update_message_meta` per aggiornare lo stato della proposta.
- **Verifica**:
  - 10 test sui tool e i permessi, 12 su applicazione/rifiuto/conflitti, 10 sugli agenti (incluse le cinque personalità scriptate);
  - **270 test verdi**, `ruff` pulito;
  - smoke reale: proposta generata dall'Editore, applicata sul database temporaneo, testo sostituito, revisioni da 2 a 3, checkpoint creato, stato `applied`.
- **File**: `src/book_consultant/llm/tools.py`, `src/book_consultant/llm/proposals.py`, `src/book_consultant/llm/orchestrator.py`, `src/book_consultant/llm/__init__.py`, `src/book_consultant/repo/sessions.py`, `tests/test_tools.py`, `tests/test_proposals.py`, `tests/test_agents.py`.
- **Decisioni**: i tool sono proposal-based e non hanno accesso a filesystem o shell; i permessi vivono in una matrice esplicita e vengono controllati due volte (creazione e applicazione); una proposta applicata non si riapplica; un conflitto lascia tutto invariato e la proposta `pending`; ogni applicazione con modifiche crea un checkpoint e reindicizza il Second Brain.
- **Problemi/blocchi**: l'applicazione di più azioni non è un'unica transazione SQL (le precondizioni sono verificate tutte prima, quindi il rischio è limitato); i tool per tabelle, immagini, diagrammi, ricerca e note arrivano con M6b/M9; manca la UI delle card proposta (M7).
- **Prossimo passo**: Onda 13 — M6b, cinque personalità complete (Ricercatore con fonti, Integratore, Rifinitore, Illustratore con tabelle/diagrammi, Editore globale).

## Handoff ciclo 4 — dopo l'onda 12 — 2026-11-27

**Ciclo 4 concluso: onde 10–12.** Il modello parla, propone e l'utente può applicare o rifiutare.

- **Onda 10 (M5a)**: gateway OpenRouter con streaming SSE, structured outputs, retry/backoff, timeout, usage e errori tipizzati; 17 test e smoke reale a 3,17 s.
- **Onda 11 (M5b)**: orchestrator con sessioni e messaggi, protocollo JSON strict, un solo repair, contesto a budget e proposte con revisione/hash; 31 test e smoke reale con `proposal.rewrite`.
- **Onda 12 (M6a)**: tool registry, matrice dei permessi, applicazione/rifiuto con precondizioni e checkpoint, filtro delle azioni non permesse; 32 test e smoke reale di applicazione.
- **Stato verificato**: **270 test verdi**, `ruff` pulito, `main` sincronizzato.
- **Vincoli da non perdere**: nessun segreto fuori da `keys.py`; `args_json` è una stringa; schema strict; `max_tokens` 3000; un solo repair; nessun tool di filesystem/shell; materiale importato non fidato; ogni modifica passa da una proposta approvata; checkpoint obbligatorio.
- **Rischi aperti**: `~/openr.txt` ancora `644 root:root`; l'applicazione multi-azione non è una singola transazione SQL; mancano i tool avanzati (tabelle, immagini, diagrammi, ricerca) e la chat UI.
- **Prossima ondata**: **13 — M6b, cinque personalità complete** (prompt dedicati e tool di Ricercatore, Integratore, Rifinitore, Illustratore, Editore), poi M7 chat UI e M8 export.
- **Dopo la compattazione**: leggere `ONDATE.md`, `STATO.md`, questo handoff; poi `git status -sb`, `pytest -q`, `ruff check src tests`.

## Onda 13 — Cinque personalità complete (M6b) — 2026-11-27

- **Obiettivo**: completare Ricercatore, Integratore, Rifinitore, Illustratore ed Editore con prompt dedicati, tool specifici, contesto tarato e cinque scenari verificati.
- **Fatto**:
  - `llm/agents.py`: `AgentProfile` con etichetta, ruolo, prompt italiano, limiti di contesto e handoff suggeriti; un solo orchestrator, sei profili (assistente + cinque personalità). I prompt impongono citazioni con fonte/pagina, struttura minima, voce dell'autore, tabelle/diagrammi solo se utili, report editoriale strutturato;
  - `llm/tools.py`: nuovi tool `proposal.table` (columns/rows/caption), `proposal.diagram` (sorgente Mermaid), `proposal.image` (richiesta di figura con prompt/alt/caption) e `proposal.outline` (crea, rinomina e sposta più sezioni); validazione semantica oltre allo schema (larghezza righe, limiti, duplicati, riferimenti coerenti); supporto `minItems`;
  - matrice dei permessi aggiornata: Integratore con `proposal.outline`, Illustratore con tabella/diagramma/immagine, Ricercatore ancora in sola lettura, Editore con rewrite e rinomina;
  - `llm/proposals.py`: applicazione di tabelle in Markdown + attributi strutturati, diagrammi con sorgente e stato `pending`, figure come richiesta `requested` (generazione in M9), outline con **ID temporanei** (`new_parte1`) risolti in ID reali e riferimenti tra voci; ordinamento stabile quando più azioni si inseriscono dopo la stessa ancora;
  - `llm/context.py`: estratti del documento per l'Editore (digest di tutte le sezioni) e limiti di fonti/sessioni per personalità; `context_summary` registra le sezioni del digest;
  - `Orchestrator`: prompt di ruolo + regole comuni + handoff + tool abilitati; le azioni di sola lettura (`editor.context`) non creano più proposte e, se miste a modifiche, vengono escluse dalla proposta.
- **Verifica**:
  - 35 test nuovi: profili e prompt, matrice dei permessi, validazione di tabelle/diagrammi/immagini/outline, applicazione e sostituzione, ID temporanei, ordine delle inserzioni, digest dell'Editore, filtro delle azioni di lettura;
  - **305 test verdi**, `ruff` pulito;
  - cinque smoke reali con `meta/muse-spark-1.3-contributor`: Ricercatore con citazione della fonte, Integratore con outline applicato (Parte I/II e capitoli), Rifinitore con riscrittura della sola selezione, Illustratore con tabella + diagramma applicati nell'ordine proposto, Editore con report strutturato e rewrite applicato.
- **File**: `src/book_consultant/llm/agents.py`, `src/book_consultant/llm/tools.py`, `src/book_consultant/llm/proposals.py`, `src/book_consultant/llm/orchestrator.py`, `src/book_consultant/llm/context.py`, `src/book_consultant/llm/__init__.py`, `src/book_consultant/repo/blocks.py`, `tests/test_tools.py`, `tests/test_proposals.py`, `tests/test_personalities.py`.
- **Decisioni**: i tool restano proposal-based e senza filesystem/shell; `proposal.outline` tratta un `section_id` sconosciuto come etichetta temporanea per una nuova sezione, mentre i riferimenti a genitori/ancore sconosciuti vengono rifiutati; le immagini sono solo richieste finché non arriva la generazione M9; la ricerca web resta spenta e il Ricercatore dichiara i limiti delle fonti; le azioni di sola lettura non producono proposte e non vengono eseguite in un loop separato (M9).
- **Problemi/blocchi**: l'applicazione multi-azione non è ancora una transazione SQL unica; il rendering UI di tabella/diagramma/immagine arriva con M7/M9; `proposal.insert` può ancora creare un blocco `table` grezzo, ma i tool strutturati sono la via preferita; `~/openr.txt` resta `644 root:root`.
- **Prossimo passo**: Onda 14 — M7, chat UI con streaming, selettore agente, card proposta, dialoghi e sessioni.

## Onda 14 — Chat UI (M7) — 2026-11-27

- **Obiettivo**: rendere la chat reale: streaming, selettore delle personalità, sessioni, card delle proposte, dialoghi e cambio modello.
- **Fatto**:
  - `ui/chat.py`: `ChatPanel` con selettore delle sei identità (assistente + cinque personalità), dropdown delle sessioni, nuova sessione, cronologia, bolle Markdown, chip del contesto dell'editor e barra di stato dell'invio;
  - streaming vero: `LLMGateway.complete` accetta `on_text`, `Orchestrator.send` lo propaga e `protocol.partial_reply` estrae il prefisso di `reply_markdown` dal JSON ancora incompleto; la bolla si aggiorna con patch dell'80 ms, il repair riparte da zero e il pulsante Stop annulla il task;
  - card proposta con target leggibile, riepilogo in italiano, stato, avviso di obsolescenza e pulsanti **Modifica**, **Dettagli**, **Rifiuta**, **Applica**; applicazione e rifiuto aggiornano il documento, l'editor e la sessione;
  - dialoghi per i dettagli della proposta (azioni, JSON, revisione, risposta) e per la cronologia delle sessioni; il titolo della sessione viene ricavato dal primo messaggio;
  - `ui/shell.py`: la chat sostituisce il placeholder, il contesto è aggiornato dal vivo tramite `EditorView.on_context_change`, la chat si aggiorna solo dopo `page.add` (`mount`) per evitare patch su controlli non montati;
  - impostazioni: passaggio immediato tra `meta/muse-spark-1.3-contributor` e `meta/muse-spark-1.3`, con chip persistente nella barra di stato e avviso nella chat; il gateway viene ricreato con il nuovo modello.
- **Verifica**:
  - 18 test nuovi: estrazione del testo parziale, callback di streaming e restart, aggiornamento del provider, titolo sessione, pannello senza progetto, invio, card proposta e applicazione, selezione agente, sessioni e cronologia, shell e toggle chat;
  - **323 test verdi**, `ruff` pulito;
  - smoke reale con `ChatPanel` + `LLMGateway`: 33 chunk di streaming, 7 aggiornamenti UI, proposta dell'Editore applicata, editor ricaricato;
  - verifica a schermo con progetto demo: chat, sessione, contesto e card proposta visibili; screenshot in `/tmp/opencode/w14-chat-project4.png`.
- **File**: `src/book_consultant/ui/chat.py`, `src/book_consultant/ui/shell.py`, `src/book_consultant/ui/editor.py`, `src/book_consultant/app.py`, `src/book_consultant/llm/protocol.py`, `src/book_consultant/llm/client.py`, `src/book_consultant/llm/orchestrator.py`, `src/book_consultant/repo/sessions.py`, `tests/test_chat_view.py`, `tests/test_shell.py`, `tests/test_protocol.py`, `tests/test_gateway.py`, `tests/test_orchestrator.py`, `tests/test_sessions_repo.py`, `tests/test_editor_view.py`.
- **Decisioni**: lo streaming mostra solo il testo di `reply_markdown`, mai il JSON grezzo; le azioni di sola lettura restano fuori dalle proposte; il modello si cambia dalle impostazioni e la chat ricrea il gateway; la "Modifica" di una proposta precompila il composer con l'istruzione, lasciando all'agente una nuova proposta (niente editing in-place); gli aggiornamenti della chat sono sospesi finché il pannello non è nella pagina.
- **Problemi/blocchi**: `flet test` non è disponibile in questa CLI, la verifica UI resta manuale; tabelle, diagrammi e figure non hanno ancora un rendering dedicato (M9); il diff visuale della proposta è ancora il JSON nei dettagli; `~/openr.txt` resta `644 root:root`.
- **Prossimo passo**: Onda 15 — M8, export DOCX/PDF/EPUB/HTML/Markdown con preflight e anteprima.

## Onda 15 — Export e anteprima (M8) — 2026-11-27

- **Obiettivo**: portare il documento fuori dall'app: Markdown, DOCX, PDF, EPUB e HTML, con anteprima, preflight e checkpoint.
- **Fatto**:
  - `render.py`: rendering unico `blocchi → Markdown` con frontmatter YAML, indice opzionale, titoli per profondità, liste, citazioni, codice, tabelle con didascalia, diagrammi Mermaid come sorgente, figure con asset o segnaposto; `render_warnings` segnala diagrammi non renderizzati e figure senza file;
  - `exporters.py`: preflight di Pandoc e del motore LaTeX, formati disponibili, Markdown diretto con copia degli asset, DOCX/PDF/EPUB/HTML via Pandoc (`--standalone`, `--resource-path`, `--toc`, `--pdf-engine`, `--reference-doc`, `--embed-resources` per HTML), errori italiani e **checkpoint** dopo ogni export;
  - `ui/preview.py`: pannello di anteprima Markdown con conteggio sezioni/parole, aggiornamento e popup a schermo intero; la vista “Anteprima” non è più un placeholder;
  - `ui/export.py`: dialogo con formati disponibili, indice, frontmatter, percorso modificabile, messaggi di preflight e avvisi, risultato con dimensione; il pulsante di export è nella barra superiore;
  - `ui/shell.py`: vista anteprima collegata all'editor e dialogo di export; il pulsante resta disabilitato di fatto finché non c'è un progetto (messaggio esplicito).
- **Verifica**:
  - 22 test nuovi: golden Markdown, opzioni di rendering, avvisi, preflight con e senza Pandoc/LaTeX, export Markdown con asset, argomenti Pandoc per DOCX/PDF/HTML, reference doc, errori, dialogo e anteprima;
  - **345 test verdi**, `ruff` pulito;
  - smoke reale sul progetto demo: esportati **MD 474 B, DOCX 11 KB, HTML 3,6 KB, EPUB 6,1 KB, PDF 16 KB**; `file` conferma Word 2007+, EPUB, HTML e PDF 1.7; 5 checkpoint creati (revisioni 2 → 7).
- **File**: `src/book_consultant/render.py`, `src/book_consultant/exporters.py`, `src/book_consultant/ui/preview.py`, `src/book_consultant/ui/export.py`, `src/book_consultant/ui/shell.py`, `tests/test_render.py`, `tests/test_exporters.py`, `tests/test_export_view.py`, `tests/test_shell.py`, `tests/fixtures/export/golden.md`.
- **Decisioni**: il Markdown è l'unico formato di scambio e il golden file lo blocca; l'indice nel corpo è solo per Markdown, per gli altri formati lo gestisce Pandoc; i diagrammi restano sorgente finché M9 non porta `mmdc`; le figure senza asset diventano segnaposto, mai immagini rotte; HTML è autonomo grazie a `--embed-resources`; ogni export crea un checkpoint.
- **Problemi/blocchi**: i diagrammi non sono ancora renderizzati in DOCX/PDF/EPUB; le immagini AI sono solo richieste; `flet run` può non aprire una seconda finestra nella stessa sessione (verifica UI manuale); il PDF richiede LaTeX e il preflight lo dice.
- **Prossimo passo**: Onda 16 — M9a, ricerca web, note in Sorgenti, citazioni PDF e protezioni SSRF.

## Handoff ciclo 5 — dopo l'onda 15 — 2026-11-27

**Ciclo 5 concluso: onde 13–15.** La verticale è completa: cinque personalità, chat reale ed export.

- **Onda 13 (M6b)**: profili e prompt delle cinque personalità, tool per tabelle, diagrammi, richieste immagine e outline, contesto per personalità, azioni di sola lettura fuori dalle proposte; 35 test e cinque smoke reali.
- **Onda 14 (M7)**: chat con streaming di `reply_markdown`, selettore personalità, sessioni, cronologia, contesto live, card proposte con Modifica/Dettagli/Rifiuta/Applica, cambio modello immediato; 18 test, smoke reale e verifica a schermo.
- **Onda 15 (M8)**: rendering Markdown, export MD/DOCX/PDF/EPUB/HTML, anteprima, preflight e checkpoint; 22 test e smoke reale su tutti i formati.
- **Stato verificato**: **345 test verdi**, `ruff` pulito, `main` sincronizzato, export reali apribili.
- **Vincoli da non perdere**: nessun segreto fuori da `keys.py`; `args_json` è una stringa; schema strict; `max_tokens` 3000; un solo repair; nessun tool di filesystem/shell; materiale importato non fidato; ogni modifica passa da una proposta approvata; checkpoint obbligatorio; i diagrammi con etichette non diventano immagini in silenzio.
- **Rischi aperti**: `~/openr.txt` ancora `644 root:root`; diagrammi non renderizzati nell'export; immagini solo richieste; `mmdc` assente; `flet test`/`flet build` non provati; applicazione multi-azione non atomica.
- **Prossima ondata**: **16 — M9a, ricerca web e note in Sorgenti** (provider, SSRF, citazioni, PDF paginato), poi M9b immagini/diagrammi/controlli globali e M10 release.
- **Dopo la compattazione**: leggere `ONDATE.md`, `STATO.md`, questo handoff; poi `git status -sb`, `pytest -q`, `ruff check src tests`.

## Onda 16 — Ricerca web, note in Sorgenti e citazioni PDF (M9a) — 2026-11-27

- **Obiettivo**: dare al Ricercatore ricerca web sicura, fonti citabili con pagina, note riusabili in Sorgenti e un loop di tool di sola lettura, senza mai esporre rete o scritture non approvate.
- **Fatto**:
  - `research/safety.py`: validazione URL (solo http/https, porte 80/443, niente credenziali), blocco di loopback, reti private, link-local, CGNAT, multicast e metadati; risoluzione DNS con tutti gli indirizzi pubblici; normalizzazione per deduplica e cache. Ogni redirect viene rivalidato.
  - `research/fetch.py`: fetch con timeout, tetto di 2 MB, content type esplicito, `robots.txt` (gruppo più specifico, regola più lunga, 4xx = consentito, 5xx = bloccato), conversione HTML → testo senza script, stili o attributi, hash del corpo e data di accesso.
  - `research/search.py`: provider DuckDuckGo HTML senza chiave, parser dei risultati con snippet, unwrap dei redirect DDG, deduplica per URL canonico, contratto `SearchProvider` e `ResearchSearch` per più query.
  - `research/notes.py`: `Citation` e `ResearchNote` con validazione, Markdown con abstract, punti chiave e citazioni; `research.note` accetta URL oppure `source_id` con pagina ed estratto.
  - `research/pdf_pages.py`: lettura dei marcatori `[Pagina n]` già scritti dall'import PDF, con estrazione della pagina e pagina di un offset.
  - `research/runtime.py`: esecuzione dei tool di lettura (`web.search`, `web.fetch`, `sources.search`, `sources.read`) con limiti di pagine, caratteri e output; la rete resta spenta se l'impostazione è disattivata.
  - `llm/tools.py`: cinque tool nuovi con schemi strict; il web è solo del Ricercatore, la nota è una proposta; validazione semantica di query, URL, citazioni e limiti.
  - `llm/orchestrator.py`: loop di sola lettura (massimo 2 giri e 6 chiamate) con risultati delimitati in `<risultati_tool>` come materiale non fidato, riavvio dello streaming a ogni giro, metadati `tool_calls` e `research_pages`; le proposte `research.note` non diventano obsolete per la revisione del documento.
  - `llm/proposals.py`: `research.note` crea la nota e archivia le pagine citate solo all'applicazione, con hash e data; deduplica per URL o sha256; citazioni con `source_id` risolte e arricchite con la pagina; nessun checkpoint quando cambiano solo le fonti.
  - `ui/sources.py`: vista Sorgenti con note, pagine web e file, dettaglio della nota, citazioni, URL, hash e anteprima del testo; impostazione “Ricerca web” nelle impostazioni; la chat mostra gli strumenti usati.
  - `tools/smoke_research.py`: smoke deterministico e, con `--llm`, turno reale del Ricercatore.
- **Verifica**:
  - 63 test nuovi: 30 su SSRF e normalizzazione URL, 17 su fetch/robots/HTML/provider/note, 8 su runtime, permessi e applicazione della nota, 4 sulle pagine PDF, 2 sul loop dell'orchestrator, 2 sulla vista Sorgenti; più aggiornamenti ai test dei tool e dei prompt;
  - **408 test verdi**, `ruff` pulito;
  - smoke deterministico: 5 risultati, 3 pagine lette (457 KB, 186 KB, 103 KB), nota di 1.574 B con 3 citazioni e 4 fonti create, ricerca FTS sulla nota;
  - smoke reale con `meta/muse-spark-1.3-contributor`: protocollo ok, `web.search` + 3 `web.fetch`, proposta `research.note` applicata.
- **File**: `src/book_consultant/research/{__init__,safety,fetch,search,notes,pdf_pages,runtime}.py`, `src/book_consultant/llm/{tools,orchestrator,proposals,agents}.py`, `src/book_consultant/ui/{chat,shell,sources}.py`, `src/book_consultant/config.py`, `tests/{test_ssrf,test_research,test_research_tools,test_pdf_pages,test_sources_view}.py`, `tests/{test_tools,test_personalities,test_orchestrator}.py`, `tools/smoke_research.py`.
- **Decisioni**: solo DuckDuckGo, provider a chiave spenti finché non c'è una chiave; il web è solo del Ricercatore; i tool di lettura girano in un loop limitato e non diventano proposte; i risultati web sono sempre delimitati e non fidati; la nota e le fonti citate sono scritte solo all'approvazione; titolo della citazione facoltativo, ricavato dalla pagina o dall'URL; i marcatori `[Pagina n]` restano il formato delle citazioni PDF.
- **Problemi/blocchi**: il PDF da URL non è supportato (solo HTML/testo); il modello ha proposto citazioni senza titolo e la validazione le ha respinte: lo schema ora lo consente e il titolo viene ricavato; una citazione con URL mai letto nel turno viene rifiutata all'applicazione; `~/openr.txt` resta `644 root:root`; la verifica a schermo della vista Sorgenti è coperta dai test ma non da uno screenshot.
- **Prossimo passo**: Onda 17 — M9b, immagini Nano Banana, rendering Mermaid (`mmdc`/`dot`), controlli globali dell'Editore.

## Onda 17 — Figure AI, diagrammi e controlli dell'Editore (M9b) — 2026-11-27

- **Obiettivo**: chiudere il rendering — figure generate e modificabili, diagrammi renderizzati con fallback esplicito, analisi globale del documento — senza perdere la regola “niente immagini mute”.
- **Fatto**:
  - `rendering/mermaid.py`: conversione dei flowchart Mermaid in DOT (direzione, nodi `[]`/`()`/`{}`, archi con etichetta, `subgraph` e diagrammi non flowchart rifiutati) e catena `mmdc → dot → sorgente`; i diagrammi convertibili diventano PNG in `assets/diagrams`, gli altri restano sorgente con avviso.
  - `render.py` ed `exporters.py`: un diagramma con `rendered_path` diventa `![titolo](assets/diagrams/…)`; l'export renderizza prima di produrre Markdown e incorpora le immagini in MD/DOCX/PDF/HTML. La copia degli asset non può più copiare una cartella dentro se stessa.
  - `rendering/images.py`: API Images di OpenRouter (`POST /api/v1/images`), modello `google/gemini-3.1-flash-lite-image`, 1K, `n: 1`, ratio fra i 14 ammessi, `input_references` 0–14, `b64_json`; dimensioni PNG/JPEG lette dai byte; errori 401/402/403/429/5xx mappati; salvataggio atomico in `assets/figures`, asset con hash e metadati, blocco `ready` con `asset_id`/`rel_path`.
  - `ui/chat.py`: dopo l'applicazione di una proposta con figure, la generazione parte in un task asincrono (`page.run_task`), aggiorna blocco, asset ed editor; gli errori diventano un avviso e non bloccano il documento.
  - `ui/shell.py`: switch “Generazione figure” con persistenza; accanto lo switch della ricerca web.
  - `analysis.py`: controlli su sezioni vuote/duplicate/senza titolo, blocchi vuoti, TODO/TBD, segnaposto, parole ripetute, parentesi, paragrafi lunghi, figure senza file/didascalia/alt, diagrammi senza titolo o solo sorgente, tabelle senza didascalia; report con sintesi, problemi per sezione e azioni proposte.
  - `research/runtime.py`: `doc.analyze` è un tool di lettura (Editore e Assistente) eseguito nel loop già esistente; il prompt dell'Editore parte dal report.
  - `tools/smoke_rendering.py`: smoke dei diagrammi e degli export, con `--images` per generazione e modifica reali.
- **Verifica**:
  - 31 test nuovi: 8 su conversione e fallback Mermaid, 13 su API immagini, salvataggio e riuso degli asset, 5 sui controlli, 3 sulla UI delle figure, 1 sul toggle, 1 sulla copia asset;
  - **438 test verdi**, `ruff` pulito;
  - smoke reale: flowchart renderizzato con `dot` (6.625 B); export MD 321 B, DOCX 18 KB, PDF 21 KB, HTML 12 KB con avvisi solo per la figura ancora richiesta;
  - smoke immagini: JPEG 1200×896 da 139 KB ($0,0336) e variante con reference da 147 KB ($0,0339), entrambe salvate come asset.
- **File**: `src/book_consultant/rendering/{__init__,mermaid,images}.py`, `src/book_consultant/analysis.py`, `src/book_consultant/{render,exporters,config}.py`, `src/book_consultant/llm/{tools,agents}.py`, `src/book_consultant/research/runtime.py`, `src/book_consultant/ui/{chat,shell}.py`, `tests/{test_mermaid,test_images,test_images_ui,test_editor_checks}.py`, `tests/{test_exporters,test_shell,test_tools}.py`, `tools/smoke_rendering.py`.
- **Decisioni**: la catena dei diagrammi è esplicita e conservativa — solo i flowchart convertibili diventano immagini, tutto il resto resta sorgente con avviso; `mmdc` non installato non è un errore, il fallback `dot` è verificato; le figure si generano solo dopo l'approvazione e possono essere disattivate; il modello restituisce JPEG e il salvataggio usa l'estensione del mime; `doc.analyze` è sola lettura e non crea proposte.
- **Problemi/blocchi**: `mmdc` non è installato, quindi i diagrammi diversi dai flowchart restano sorgente; l'editor non mostra ancora immagini e diagrammi inline (anteprima ed export sì); una figura rigenerata con un mime diverso lascia il vecchio file in `assets` (pulizia in M10); `~/openr.txt` resta `644 root:root`; costo figure ~$0,034 ciascuna.
- **Prossimo passo**: Onda 18 — M10, hardening, retention UI, backup, logging, packaging, documentazione e checklist di release.

## Onda 18 — Hardening, backup e release (M10) — 2026-11-27

- **Obiettivo**: rendere il prodotto installabile e manutenibile: backup ripristinabile, retention visibile, log senza segreti, pacchetto Linux, CI e documentazione di release.
- **Fatto**:
  - `backup.py`: ZIP con database consistente (API `sqlite3.Connection.backup`), `settings.json`, `assets/`, `sources/` e `manifest.json` con app, versione, schema, data e conteggio file; `quick_check` sul database ripristinato; rifiuto di percorsi assoluti/`..`, di manifest estranei, di schemi futuri e di destinazioni non vuote; nessun log o segreto nell'archivio.
  - Manutenzione nelle **Impostazioni**: riga “Spazio” con DB, revisioni e asset; **Retention** che chiama `versioning.prune()` e riporta rimosse/liberate/residue; **Backup** che scrive `exports/backup-*.zip`; **Compatta** con checkpoint WAL e `VACUUM`.
  - `logs.py`: `RotatingFileHandler` 1 MB × 3, formato con timestamp ISO, redazione di `sk-*`, `Bearer` e campi `api_key/token/secret/password`; eventi per avvio, modello, ricerca web, figure, retention, backup e compattazione; errori di invio chat loggati senza contenuto.
  - Avvio con `quick_check`: stato “Database con avvisi” e dettaglio nel log se il controllo non è `ok`.
  - CLI `tools/backup.py` con `create`, `inspect`, `restore`.
  - CI `.github/workflows/ci.yml` (installazione, `ruff`, `pytest`) e `flet pack` verificato.
  - Documentazione di release: README aggiornato, `docs/manual-checklist.md`, `docs/release-checklist.md`; versione portata a **1.0.0**.
- **Verifica**:
  - 15 test nuovi: 9 su backup/ripristino/integrità/compattazione, 3 sui log e la redazione, 3 sulla UI di manutenzione;
  - **454 test verdi**, `ruff` pulito;
  - installazione pulita in un venv separato con `uv pip install -e ".[dev]"`;
  - pacchetto `dist/book-consultant` (ELF, 103 MB) avviato con `BOOK_CONSULTANT_HOME` temporaneo: database, cartelle e `logs/app.log` creati, evento di avvio senza segreti;
  - backup/ripristino provati su un progetto temporaneo con asset e fonti.
- **File**: `src/book_consultant/{backup,logs,app,config}.py`, `src/book_consultant/__init__.py`, `src/book_consultant/ui/{shell,chat}.py`, `tests/{test_backup,test_logs,test_shell}.py`, `tools/backup.py`, `.github/workflows/ci.yml`, `pyproject.toml`, `README.md`, `docs/{manual-checklist,release-checklist}.md`.
- **Decisioni**: il backup è un archivio completo ma non cifrato (la cifratura resta all'utente); il ripristino non sovrascrive mai; la retention usa il servizio di versioning esistente e non elimina le revisioni pinnate; il VACUUM è esplicito e non automatico; i log non contengono mai prompt, testi o chiavi; il pacchetto è un binario singolo `flet pack`, non un installer firmato.
- **Problemi/blocchi**: `~/openr.txt` resta `644 root:root`; il binario non è firmato; l'editor continua a non mostrare immagini e diagrammi inline; `mmdc` non installato; i backup non sono cifrati.
- **Prossimo passo**: release v1.0.0 e handoff di ciclo 6; backlog v1.1 in `docs/release-checklist.md`.

## Correzione post-release — didascalie doppie nell'export — 2026-11-27

- **Origine**: test end-to-end su un saggio di 10 pagine sulle *Confessioni* di Agostino (ricerca reale, 3 figure AI, 1 diagramma `dot`, export MD/DOCX/PDF/HTML). Nel PDF ogni figura compariva con due didascalie e quella in corsivo restava orfana nella pagina precedente.
- **Causa**: `render.py` emette `![alt](path)` seguito da `*didascalia*`; con `implicit_figures` Pandoc usa l'alt come didascalia della figura e la riga in corsivo resta un paragrafo a sé.
- **Correzione**: `exporters.normalize_figures()` porta la didascalia nel testo alternativo prima di scrivere il Markdown temporaneo per Pandoc; vale per DOCX, PDF, EPUB e HTML. Il `.md` esportato resta invariato (alt + didascalia in corsivo) e il diagramma conserva titolo e didascalia.
- **Verifica**: test nuovo in `tests/test_exporters.py`; 455 test verdi, `ruff` pulito; PDF rigenerato con una sola didascalia per figura (11 pagine).
- **File**: `src/book_consultant/exporters.py`, `tests/test_exporters.py`.

## Handoff ciclo 6 — dopo l'onda 18 — 2026-11-27

**Ciclo 6 concluso: onde 16–18. v1.0.0 rilasciata.**

- **Onda 16 (M9a)**: ricerca web DuckDuckGo con guardie SSRF e `robots.txt`, loop di tool di sola lettura, note di ricerca in Sorgenti con citazioni e pagine PDF; 63 test e smoke reale.
- **Onda 17 (M9b)**: figure Nano Banana generate e modificate con reference, catena diagrammi `mmdc → dot → sorgente`, controlli `doc.analyze`; 31 test e smoke reale con export e immagini.
- **Onda 18 (M10)**: backup/ripristino, retention e VACUUM in UI, log ruotati e redatti, CI, `flet pack`, documentazione di release; 15 test e pacchetto avviato.
- **Stato verificato**: **454 test verdi**, `ruff` pulito, `main` sincronizzato, pacchetto Linux avviabile, versione 1.0.0.
- **Vincoli da non perdere**: nessun segreto fuori da `keys.py`; backup senza log; `args_json` è una stringa; schema strict; nessun tool di filesystem/shell; materiale importato e web non fidato; ogni modifica passa da una proposta approvata; checkpoint obbligatorio; i diagrammi con etichette non diventano immagini in silenzio.
- **Rischi aperti**: `~/openr.txt` `644 root:root`; backup non cifrati; binario non firmato; `mmdc` assente; rendering inline di figure e diagrammi; import senza OCR/EPUB.
- **Backlog v1.1**: OCR, import EPUB, più documenti per progetto, cronologia delle note, provider di ricerca a chiave, rendering inline, installer firmato, cifratura dei backup.
- **Dopo la compattazione**: leggere `ONDATE.md`, `STATO.md`, questo handoff; poi `git status -sb`, `pytest -q`, `ruff check src tests tools`.
