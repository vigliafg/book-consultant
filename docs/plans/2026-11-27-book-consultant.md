# Book Consultant — Assistente alla costruzione di documenti e libri

## Sintesi esecutiva (bozza 1)

- **Cosa è**: app desktop local-first per scrivere un libro con cinque agenti AI specializzati, un editor a sezioni collassabili e un Second Brain sempre interrogabile.
- **Stack**: Python 3.14 + Flet 1.1.4; SQLite (WAL, FTS5) per progetto; Markdown come unico formato di testo; Pandoc per l'export; `markitdown` per l'import.
- **Provider AI**: OpenRouter, modello `meta/muse-spark-1.3-contributor` (1M contesto, tool calling, structured outputs) e immagini `google/gemini-3.1-flash-lite-image` (Nano Banana 2 Lite); chiave da `~/openr.txt` o ambiente; avviso Contributor.
- **Personalità**: Ricercatore (web, note nelle sorgenti, PDF paginati), Integratore (struttura), Rifinitore (semplifica/dettaglia/espande), Illustratore (tabelle, immagini, diagrammi), Editore (coerenza e versione finale). Un solo orchestrator, prompt e permessi distinti.
- **Flusso**: import → anteprima struttura → sezioni → scrittura/rifinitura → illustrazione → anteprima → export DOCX/PDF/EPUB/MD/HTML.
- **Versioning**: contenuto durevole in ≤1,5 s, revisioni automatiche ogni 10 s, checkpoint su import/AI/export, restore non distruttivo, retention con cap.
- **Sicurezza**: proposte sempre approvate dall'utente, `base_revision` contro modifiche concorrenti, web off finché SSRF/sanitizzazione non sono testati.
- **UI**: topbar, rail verticale, pannello Indice/Sorgenti/Sessioni, editor centrale, dock Chat/Anteprima/Brain con chat collassabile; anteprima come pannello + popup full-screen; popup in-app (niente finestre OS in v1). Tema scuro di default.
- **Percorso**: M0 spike → M1 fondamenta → M2 versioning/brain → M3 editor → M4 import → M5 LLM → M6 agenti → M7 chat → M8 export → M9 agenti avanzati → M10 release.
- **Vincolo principale**: Flet non ha multi-window maturo e `flet-webview` non supporta Linux né Windows; l'editor Markdown a blocchi è una scelta deliberata, non un WYSIWYG.
- **Diagrammi**: Mermaid + `mmdc` (offline, SVG/PNG); fallback Graphviz `dot`; figure generate con AI solo su scelta esplicita, mai come sostituto automatico di un diagramma con etichette.
- **Contesto editor**: cursore e selezione live (`TextField.selection`, `on_selection_change`), blocco attivo, offset e blocchi selezionati; il contesto viene congelato nel messaggio e usato dalle proposte con `target` + `base_revision`.
- **Sezioni**: selezione singola/multipla, collapse/expand individuale e globale, “Focus sezione” non distruttivo; stato `collapsed` persistito.
- **Mockup**: `docs/mockups/ui-mockup.html` (apribile nel browser) mostra l'aspetto generale semplificato.

- **Richiesta (verbatim, messaggio 1)**:

  > lo scopo del progetto è fare un assistente alla costruzione di documenti e libri che aiuti l'autore a strutturare in maniera corretta il documento/libro. l'interfaccia prevede un chatbot (con personalità multiple) che interagice con l'utente. ua finestra di lavoro del docuemto o del libro e una finestra di anteprima. alla finestra di lavoro che deve avere le funzioni di editor comuni deve essere associata ua bottoniera verticale laterale che consente all'utente di selesionare blocchi di testo (su cui il chatbot lavorerà), inserire immagini (create o fatte creare al chatbot), inserire tabelle (create e modificabili dal chatbot), inserire diagrammi (creati dal chatbot o importati dall'esterno.). nella finestra di lavoro il testo deve ssere visualizzabile attraverso sezioni collassabvili e espandibili in modo che si possa lavorare su una sola sezione alla volta se necessario. il testo deve essere sempre versionato live. come lara caratteristica tutta la struttura del testo e dei documenti che vengono dati al chatbot corrispondere a ua struttrura sendobrain sempre dispobili a richiesta dell'utente. il workflow è quello di dare al chatbot i documenti o i testi pda dare per fornire la base iniziale e consentire al chatbot di creare una struttura di testo su cui lavorare nella finestra diu lavoro, in seguito l'utente collabora col chatbot per indicargli di semplificare/dettagliare sezioni del documento/libro, creare(modificare immagini/tabelle diagrammi  correlate al testo. alla finestra di lavoro va correlata una finistra dell'indice/segnalibri del documento. la finestra di preview va attivata a richiesta dell'utente. il chatbor deve avere allegata una finestra dove mettere i documenti correlati al progetto in una sezione progetto, la lista cronoologica delle sessioni.

- **Richiesta (verbatim, messaggio 2)**:

  > entra in modalità concilio per dettagliare e completare questo piano. se possibile il progetto dovrebbe utilizzare Flet 1.0 o superiori e il chatbot deve avere un aspetto moderno e elegante. il chatbot parlerà con l'utente attrraverso una finetra di chat ma sarà anche in grado di parlare all'utente mostrandogli testi, immagini, diagrammi attraverso opportune finestra popup esterne alla finestra di chat rincipale. il chatbor sarà basato su 5 diverse personalità: 1) il ricercatore che cerca informazioni utili su web e legge/studia i documenti imporrtati 2) l'integratore produce e rivede in continuazione la struttira del documento 3) il rifinitore (semplifica/dettaglie/espande sezioni del documento) 4)l'illustratore si occupa di tutta la parte iconografica del libro creando/modificando tabelle, imagini e diagrammi 5) l'editore  analizza l'intero dicumento per portelo alla versione finale. dettaglia il piano con il concilio

- **Obiettivo**: app desktop local-first in Flet 1.1.x (Python 3.14) in cui un autore importa materiale, costruisce un albero di sezioni, scrive a blocchi con l'aiuto di cinque personalità AI (Ricercatore, Integratore, Rifinitore, Illustratore, Editore), con versioning live, Second Brain sempre consultabile, indice/segnalibri, anteprima a richiesta ed export DOCX/PDF/EPUB/Markdown/HTML.
- **Criteri di successo**:
  1. Creare un progetto, importare PDF/DOCX/MD/TXT/HTML e ottenere un albero di sezioni modificabile, con anteprima della struttura prima dell'import.
  2. Editor a sezioni collassabili con barra verticale (selezione blocchi, immagine, tabella, diagramma), indice/segnalibri, anteprima a richiesta.
  3. Chat con cinque personalità, streaming, popup in-app per testi, immagini, tabelle, diagrammi e diff.
  4. Ogni modifica è durevole in ≤1,5 s e versionata; ogni revisione è ripristinabile senza distruggere la cronologia.
  5. Second Brain sempre interrogabile (outline, sezioni, blocchi, fonti, note) e ispezionabile/esportabile dall'utente.
  6. Export DOCX/PDF/EPUB/MD/HTML con immagini, tabelle e diagrammi; l'app resta avviabile senza Pandoc/LaTeX.
  7. Test automatici verdi su modello, versioning, brain, protocollo agenti, import/export e sicurezza; smoke test UI con `flet test` (opzionale, richiede Flutter SDK).
- **Non-obiettivi (v1.0)**:
  - collaborazione multiutente o cloud sync;
  - mobile e web come target di prima classe;
  - WYSIWYG completo (l'editor è Markdown a blocchi, con toolbar);
  - OCR di PDF scansionati;
  - embeddings vettoriali e RAG con chunking;
  - import EPUB (solo export);
  - finestre OS separate (`MultiView` rimandato);
  - anteprima PDF impaginata (l'anteprima è Markdown/HTML renderizzato);
  - selezione carattere per carattere attraverso più blocchi (v1: selezione nel blocco + blocchi interi; modalità “sorgente sezione” opzionale);
  - plugin, più documenti primari per progetto;
  - function calling nativo come requisito (il protocollo è JSON interno).
- **Assunzioni**:
  - "sendobrain" = **Second Brain**: livello di conoscenza sempre disponibile (albero sezioni + testi + asset + fonti + note + riassunti sessioni), ispezionabile in UI e serializzabile in JSON.
  - "finestra popup esterna alla chat" = **dialog/overlay in-app** (`page.show_dialog`); Flet non ha multi-window maturo (`MultiView` documentato "TBD").
  - Un progetto = un documento/libro primario; un'autrice/un autore singolo.
  - UI in italiano, codice e identificatori in inglese.
  - LLM provider-agnostico OpenAI-compatible; default **OpenRouter** con `meta/muse-spark-1.3-contributor`; Ollama resta opzionale/offline; l'app è usabile anche senza LLM (solo editor/import/export).
  - Immagini: **OpenRouter** `google/gemini-3.1-flash-lite-image` (Nano Banana 2 Lite), 1K, con editing via reference image.
  - Chiave OpenRouter: `OPENROUTER_API_KEY` da ambiente, altrimenti `~/openr.txt`, altrimenti keyring; mai in DB, log o repository.
  - Piattaforma primaria Linux (ambiente di sviluppo); Windows/macOS best-effort fino a M10.

## Vincoli dal repository

- La directory `/home/vigliafg/Documenti/GitHub/book-consultant` è **vuota** (verificata il 2026-11-27): non esiste codice, test, `AGENTS.md` locale né `docs/`.
- `/home/vigliafg/Documenti/GitHub/AGENTS.md:1-24` riguarda i repository **Noesis PDF Reader Lite** (sync desktop→engine) e **non si applica** a questo progetto. Va creato un `AGENTS.md` locale con regole proprie; nessuna modifica ai repo fratelli.
- `markitdown` è disponibile in locale ed è **MIT**: `/home/vigliafg/Documenti/GitHub/markitdown/packages/markitdown/pyproject.toml:10-11`, con convertitori PDF/DOCX/HTML/EPUB/TXT in `packages/markitdown/src/markitdown/converters/` e API `convert_local` in `_markitdown.py:325`. Va usato come dipendenza (PyPI o path), non copiato.
- Ambiente: Python 3.14.4; Flet 1.1.4 (PyPI, 2026-11-26, richiede ≥3.10); `flet-code-editor`, `flet-webview`, `flet-charts`, `flet-color-pickers` 1.1.4; Pandoc 3.7.0.2; `pdflatex` e `lualatex`; Node 24.18; SQLite 3.46.1 con FTS5 funzionante; `pytest`, `numpy`, `Pillow` presenti. Mancano `httpx`, `keyring`, `nh3`, `pypdf`, `trafilatura`, `ddgs`.
- Flet: `ft.Markdown` è nel core con `MarkdownExtensionSet.GITHUB_WEB`, tabelle e `on_selection_change` (docs.flet.dev/controls/markdown); `page.show_dialog`/`pop_dialog` e `AlertDialog` (docs.flet.dev/controls/page); `FilePicker` con `pick_files`/`save_file`/`get_directory_path` (docs.flet.dev/services/filepicker); `ExpansionTile` con `maintain_state` e `on_change`; `CodeEditor` via `flet-code-editor`.
- **`flet-webview` non supporta Linux né Windows** (docs.flet.dev/controls/webview: Windows ❌, macOS ✅, Linux ❌, iOS/Android/Web ✅): non può essere la base del rendering diagrammi su questa macchina.
- Asset Flet: `assets_dir` è **una sola directory**, anche assoluta (docs.flet.dev/cookbook/assets). I file di progetto vanno copiati in `assets/projects/<project_id>/…` sotto la directory asset attiva.
- UI test: Flet 1.x supporta `flet test` (pytest + `FletTestApp`, find by key, screenshot) ma richiede Flutter SDK e build prerequisites; **Flutter non è installato** in questo ambiente → test UI opt-in, non gate della CI base.
- `markitdown` converte PDF con `pdfminer.six`/`pdfplumber` (extras `pdf`, `docx`, `epub`): la qualità dell'estrazione PDF va misurata (M0), non assunta.

## Stato attuale

Progetto greenfield. Non esiste nulla da estendere: tutte le scelte di struttura sono nuove. Gli unici elementi riusabili sono esterni: `markitdown` (import), `pandoc`/LaTeX (export), `pytest` (test), SQLite FTS5 (Second Brain). Non ci sono pattern Flet nel workspace: il rischio UI va ridotto con uno spike esplicito prima di costruire l'editor.

## Decisioni chiuse

### Motore diagrammi (approvato 2026-11-27)

Catena di rendering, in ordine di preferenza:

1. **Mermaid + `mmdc`** — primario, offline. Il blocco conserva il sorgente Mermaid; `rendering/mermaid.py` produce SVG (anteprima/HTML/EPUB) e PNG 2× (DOCX/PDF). `mmdc` è installato da `tools/setup_diagrams.py` in una cartella dati, usa Chrome di sistema via `puppeteer-config.json` e `PUPPETEER_SKIP_DOWNLOAD=1`; `securityLevel: "strict"`, timeout, cache per hash del sorgente. Non è un requisito d'avvio.
2. **Graphviz `dot`** — fallback strutturale, offline. Il pacchetto Python `graphviz` è solo un wrapper: serve il binario `dot` (presente: 14.1.2). Utile per flowchart, alberi e reti quando `mmdc` manca o fallisce. Per il sottoinsieme Mermaid `flowchart/graph` si converte il sorgente in DOT; per mindmap e timeline non è adatto (si passa allo step successivo). Stile allineato al tema del libro.
3. **Figura AI** — fallback illustrativo, **sempre esplicito**. Serve per figure concettuali o artistiche, non per diagrammi con etichette precise: l'immagine generata non è modificabile e il testo dentro l'immagine è inaffidabile. È un blocco `image` con ruolo `figure`, non un `diagram`; si salvano prompt stilistico, provider/modello, seed, risoluzione, caption e alt. Richiede revisione umana. Mai automatica.
4. **Sorgente + `mermaid.live`** — ultima istanza. Il diagramma resta modificabile come testo; la UI mostra il sorgente e un link per il rendering esterno. L'export avvisa e propone: installa il motore, converti in Graphviz, genera una figura o esporta senza diagrammi.

Regole:
- un diagramma strutturale con etichette **non** viene mai degradato in silenzio a immagine;
- `diagram` (vettoriale, modificabile, con sorgente) e `image` con ruolo `figure` (raster/vettoriale, non modificabile strutturalmente) sono entità distinte nel modello;
- se il renderer manca, l'app resta usabile e il blocco resta editabile;
- lo stesso renderer serve anteprima, editor del diagramma ed export.

Aggiornamento alla decisione del Concilio: il fallback non è più solo `mermaid.ink`; la catena è `mmdc → dot → figura AI esplicita → sorgente`.

## Approccio proposto

### 1. Local-first, un database per progetto

Ogni progetto è una cartella in `~/.local/share/book-consultant/projects/<slug>/` con:

```
project.db          SQLite (WAL) — struttura, testi, revisioni, sessioni
sources/            originali importati (copiati, con hash)
assets/             immagini, diagrammi, tabelle esportabili (content-addressed)
exports/            output generati
brain.json          specchio leggibile del Second Brain (rigenerato ai checkpoint)
```

Il database è l'unica fonte di verità; `brain.json` e gli export sono **mirror in sola lettura**. Questo evita la doppia verità dei file Markdown su disco e mantiene transazioni e restore atomici.

### 2. Modello a blocchi con albero di sezioni

La struttura del documento è un albero di `sections` (parent/order/collapsed/bookmarked) con `blocks` tipizzati (`paragraph`, `heading`, `list`, `quote`, `table`, `image`, `diagram`, `code`). I blocchi contengono Markdown o JSON strutturato (tabelle), non HTML. L'ordine è un intero per livello; il riordino è una riscrittura degli `order_index` in transazione.

Il testo è sempre Markdown: un solo formato per editor, brain, LLM ed export. Niente HTML interno.

### 3. Versioning live con semantica esplicita

Due livelli distinti, per non confondere "contenuto durevole" e "cronologia":

- **Durevolezza**: ogni modifica aggiorna lo stato in memoria; un flush con debounce di **1,5 s** scrive i blocchi in SQLite (transazione). Un crash perde al massimo 1,5 s di digitazione.
- **Cronologia**: una revisione `autosave` viene creata al massimo ogni **10 s** durante la scrittura, con coalescenza; `checkpoint` a import completato, applicazione di una proposta AI, export e `Ctrl+S`; `restore` crea una **nuova** revisione (mai distruttivo).
- Ogni snapshot è JSON compresso zlib con `schema_version`, `rev_counter` e metadati; il diff è calcolato al volo con `difflib`.
- **Retention**: tutte le `checkpoint` sono conservate; le `autosave` vengono diradate (1/10 s nell'ultima ora, 1/min nell'ultimo giorno, 1/h prima) con cap configurabile (default 500 MB). Indicatore dimensione DB in Impostazioni.
- **Asset e revisioni**: gli asset sono immutabili e content-addressed (`sha256`); le revisioni li referenziano per ID. Nessun GC di asset referenziati; la pulizia è manuale e mostra l'impatto.
- **Conflitti**: ogni proposta AI porta `base_revision` e l'hash dei blocchi target; all'accettazione, se il documento è cambiato, l'app mostra un conflitto 3-way e non applica nulla automaticamente.
- **Migrazioni**: `PRAGMA user_version` per lo schema SQLite; `schema_version` dentro ogni snapshot con funzione di upgrade e fixture di snapshot vecchi.

### 4. Second Brain

Facade unica, sempre disponibile, usata sia dagli agenti sia dalla UI:

```
outline(document_id, depth)      albero con ID, titoli, conteggi
section(section_id)              testo e metadati di una sezione
blocks(block_ids)                blocchi selezionati, con hash
search(project_id, query, k)     FTS5 su sezioni e fonti (nessun embedding)
assets(project_id)               registro asset con caption/alt/prompt
sources(project_id)              fonti importate/note web, con stato
snapshot_json(project_id)        dump completo ispezionabile/esportabile
```

Il context builder include sempre l'outline compresso, la sezione/blocchi selezionati, estratti di fonti pertinenti (FTS o testo integrale troncato) e i riassunti delle sessioni precedenti, con budget token per provider. Per documenti grandi l'outline è gerarchico: livelli 1–2 sempre, livelli profondi su richiesta.

Niente `source_chunks`, niente tabella `notes`: le note di ricerca sono `sources` con `kind='research'|'web'|'file'`. FTS5 su sezioni e fonti è ~20 righe di schema e copre "sempre disponibile a richiesta" senza macchina RAG.

### 5. Agenti proposal-based

Cinque personalità condividono **un solo orchestrator** e un protocollo JSON; cambiano system prompt, tool abilitati e stile. Nessun agente scrive direttamente: produce una **proposta** (`outline`, `rewrite`, `insert`, `table`, `image`, `diagram`, `global`) che l'utente accetta, rifiuta o modifica. L'accettazione applica in transazione e crea un checkpoint.

| Agente | Ruolo | Tool (v1) |
|---|---|---|
| Ricercatore | studia fonti importate; con web abilitato cerca, legge PDF e cita | `brain.*`, `sources.read/search`, `web.search/fetch`, `source.import`, `research.note.create` |
| Integratore | crea e rivede la struttura | `brain.outline/read`, `proposal.outline`, `proposal.insert` |
| Rifinitore | semplifica, dettaglia, espande | `brain.read`, `proposal.rewrite`, `proposal.split/merge` |
| Illustratore | tabelle, immagini, diagrammi | `brain.assets`, `proposal.table/diagram/image`, `asset.update` |
| Editore | analisi globale, coerenza, versione finale | `brain.*`, `doc.analyze`, `proposal.global` |

Regole: un solo agente attivo per turno; handoff suggerito dall'agente ma deciso dall'utente; `web.*` disabilitato finché il modulo ricerca non è completo e testato; nessun tool di filesystem/shell esposto al modello; contenuti importati e web trattati come **materiale non fidato** (delimitati, mai eseguiti come istruzioni); proposte con precondizioni di revisione.

### 5.1 Ricercatore: web, sorgenti e PDF

Il Ricercatore è una personalità dello stesso orchestrator, non un processo separato. Deve poter:

1. **Cercare sul web** (M9): query multiple, DuckDuckGo di default e Tavily/Brave/Serper opzionali; deduplica; citazioni con URL, titolo, data e snippet; fetch con protezioni SSRF, timeout e limiti; nessun crawling oltre le pagine scelte; rispetto di robots e paywall.
2. **Leggere le fonti del progetto**: PDF/DOCX/HTML/MD/TXT importati; ricerca FTS; estrazione di citazioni; per i PDF, marcatori di pagina.
3. **Creare una nota di ricerca**: `sources.kind='research'` con titolo, abstract, punti chiave, citazioni (URL/pagina), query, data, modello e link alle fonti grezze. La creazione è una proposta `research.note` con anteprima; l'utente accetta o modifica; la nota appare in Sorgenti ed è contesto per tutti gli agenti.
4. **Importare un PDF** da file o URL: copia in `sources/`, hash, estrazione per pagina (`<!-- page: n -->`), stato `ready|needs_ocr|failed`; i PDF scansionati sono marcati `needs_ocr` (nessun OCR in v1); limiti di dimensione e pagine.
5. **Citare**: ogni fatto o estratto porta URL e, per i PDF, pagina; se la fonte manca, l'agente lo dichiara. Nessuna citazione inventata.

Politica di scrittura: la nota e le fonti citate vengono salvate solo dopo l'accettazione della proposta; le fonti grezze citate sono archiviate come `sources` (`kind='web'|'file'`) con hash e data di accesso, così la nota resta verificabile. Le note sono editabili; la cronologia delle note è v1.1.

PDF: `pypdf` per estrazione pagina per pagina e metadati; `markitdown` resta il convertitore per DOCX/HTML/TXT. Tabelle e layout sono best-effort; niente OCR. Un PDF senza testo viene marcato `needs_ocr` e l'agente propone di importare una versione testuale.

### 6. Gateway LLM provider-agnostico

Client OpenAI-compatible su `/chat/completions` con streaming SSE, timeout, retry/backoff su 429/5xx, cancellazione e conteggio token. Default: **OpenRouter** (`https://openrouter.ai/api/v1`) con `meta/muse-spark-1.3-contributor` (1M di contesto, input testo/immagine/video/file, output testo, tool calling e structured outputs). Provider alternativi: Ollama locale, OpenAI, Gemini via endpoint compatibile, endpoint custom.

Auth e privacy: la chiave è letta da `OPENROUTER_API_KEY`, altrimenti da `~/openr.txt`, altrimenti dal keyring; viene inviata solo nell'header `Authorization`, mai loggata. Il tier **Contributor** dichiara che prompt e output possono essere usati per migliorare i prodotti Meta: l'app lo mostra come avviso persistente e permette di passare a `meta/muse-spark-1.3` (non-contributor) senza cambiare codice. Errori 402/403/429/502 gestiti con messaggio e retry ove appropriato.

Protocollo di risposta:

```json
{"reply_markdown": "…", "actions": [{"tool": "proposal.rewrite", "args": {}}], "done": true}
```

Con OpenRouter si impone lo schema con `response_format`/structured outputs; la risposta viene comunque validata e, per i provider che non supportano lo structured output, c'è **un** retry di riparazione che rimanda l'errore al modello. Se fallisce, la risposta viene mostrata come testo e nessuna azione viene eseguita. Il tool calling nativo è supportato dal modello ma resta un'adapter opzionale: il protocollo JSON è la fonte di verità.

### 7. UI Flet

Shell a cinque zone:

```
┌ Topbar: progetto · stato salvataggio/revisione · undo · anteprima · impostazioni ┐
│ Rail │ Pannello sinistro      │ Editor centrale           │ Dock destro          │
│ 48px │ Indice|Sorgenti|Sessioni│ sezioni collassabili      │ Chat|Anteprima|Brain │
└ Status bar: parole · caratteri · agente · connessione · revisione ──────────────┘
```

- **Rail verticale**: seleziona blocco, immagine, tabella, diagramma, ricerca, segnalibro, Second Brain, cronologia, anteprima.
- **Editor**: `ExpansionTile`/accordion con stato `collapsed` persistito; rendering lazy delle sole sezioni espanse; ogni blocco ha un editor Markdown inline (`TextField` multilinea, `CodeEditor` per il blocco in focus) e una toolbar (grassetto, corsivo, heading, liste, quote, link, tabella, immagine, diagramma) che opera sulla selezione; "focus sezione" per lavorare su una sola sezione.
- **Selezione blocchi**: click e shift-click, evidenziazione, chip di contesto nel composer, invio all'agente con i block ID.
- **Chat**: bolle con avatar/colore per personalità, Markdown, streaming con flush ogni ~80 ms, indicatore "sta pensando", stop, card proposta con anteprima/diff e pulsanti Applica/Rifiuta/Modifica, citazioni con URL, allegati; pulsante per collassare il dock e riaprirlo.
- **Popup** (`page.show_dialog`): editor tabella a griglia, editor diagramma (sorgente Mermaid + anteprima), editor immagine (prompt/anteprima/alt/caption), revisione diff, anteprima full-screen, cronologia versioni, impostazioni provider.
- **Tema**: Material 3, design token in `theme.py` (colori, tipografia, raggi 12 px, spaziature, palette per agente), font bundlato, dark/light, animazioni contenute. La base è in M1; la rifinitura estetica in M10.
- **Nessuna finestra OS separata** in v1: `MultiView` è documentato "TBD" e multi-window non è maturo. L'anteprima è un pannello agganciabile + dialog full-screen.

### 7.1 Contesto editor live (cursore e selezione)

L'agente non deve indovinare dove intervenire: l'app mantiene un `EditorContext` aggiornato a ogni movimento del cursore/selezione e lo congela quando l'utente invia un messaggio. Contenuto:

```json
{
  "document_id": "doc-1",
  "revision": 128,
  "active_section": {"id": "sec-2", "title": "La voce narrante"},
  "active_block": {"id": "blk-42", "type": "paragraph", "order": 3, "hash": "…"},
  "caret": 137,
  "selection": {"start": 120, "end": 180, "text": "…", "direction": "forward"},
  "selected_blocks": [{"id": "blk-42", "order": 3, "text": "…"}],
  "before": "…200 caratteri prima…",
  "after": "…200 caratteri dopo…"
}
```

- **Dentro un blocco**: `TextField.selection` (`TextSelection` con `base_offset`, `extent_offset`, `start`, `end`, `get_selected_text`) e l'evento `on_selection_change`; `CodeEditor` espone gli stessi dati in focus mode.
- **Focus/blur**: `on_focus`/`on_blur` conservano il blocco attivo e l'ultima selezione quando l'utente clicca la chat; il contesto non si perde.
- **Selezione di blocchi**: click e shift-click selezionano blocchi interi; il contesto contiene ID, ordine e testo, non un unico intervallo di caratteri.
- **Tabelle/immagini/diagrammi**: il target è il blocco, con riferimento opzionale a cella o a campo (`caption`, `alt`).
- **Limite dichiarato**: con `TextField` separati non esiste una selezione carattere-per-carattere attraverso più blocchi. La v1 supporta selezione nel blocco + selezione di blocchi interi. Per offset continui su una sezione si può aggiungere la modalità "sorgente sezione" (un solo editor con il Markdown della sezione).
- **Uso da parte dell'agente**: il contesto è allegato al messaggio e disponibile via tool `editor.context`; ogni proposta porta `target` (blocco, tipo di intervento, `start`/`end` o `before`/`after`), `base_revision` e hash del blocco.
- **Applicazione**: sostituzione dell'intervallo selezionato, inserimento al cursore, inserimento prima/dopo blocco, sostituzione blocco/sezione. Se revisione o hash non coincidono, l'app mostra un conflitto e non applica nulla.
- **UI**: la chat mostra un chip "blocco 2 · cursore 137" o "3 blocchi selezionati"; dopo l'applicazione scrolla al punto modificato e lo evidenzia.

### 7.2 Sezioni: selezione, collapse, expand

- **Selezione**: click sul titolo (nell'editor o nell'indice) seleziona la sezione come unità di lavoro e contesto; `Ctrl`/`Cmd`-click aggiunge o toglie; `Shift`-click seleziona un intervallo contiguo nell'indice. La selezione è evidenziata in entrambi i pannelli e produce il chip “sezione 2 · La voce narrante” oppure “3 sezioni selezionate”. Se ci sono blocchi selezionati, i blocchi hanno precedenza; il composer mostra entrambi i chip e l'utente può rimuoverne uno.
- **Collapse individuale**: il chevron sull'header collassa/espande; lo stato vive in `sections.collapsed` ed è persistito. Il click sul titolo seleziona, non collassa.
- **Globale**: “Collassa tutto” / “Espandi tutto” nella toolbar e nell'indice; “Collassa/Espandi selezionate” nel menu contestuale quando ci sono più sezioni selezionate.
- **Focus**: “Focus sezione” espande la sezione attiva e nasconde le altre senza modificare `collapsed`; uscendo si ripristinano gli stati precedenti.
- **Gerarchia**: collassare un padre nasconde i figli, ma i loro stati restano memorizzati; il focus su un figlio espande gli antenati.
- **Rendering**: le sezioni collassate non vengono costruite; “Espandi tutto” su documenti grandi usa virtualizzazione e chiede conferma oltre una soglia (es. 50 sezioni), per non bloccare la UI.
- **Contesto agente**: la selezione di sezione invia ID, titolo, ordine, conteggio parole e outline; il testo completo si legge via `brain.section`/`brain.blocks` e rientra nel budget token. Una riscrittura di sezione ha `target: {kind: "replace_section", section_id}`.
- **Dopo l'import**: prima sezione espansa, le altre collassate; l'utente può usare “Espandi tutto”.

### 8. Import ed export

- **Import**: un solo modulo con dispatch su `markitdown.convert_local` per PDF/DOCX/HTML/MD/TXT; fallback Pandoc per DOCX/HTML con `--extract-media` per estrarre immagini; euristica heading→sezioni; anteprima della struttura con conferma; copia dell'originale in `sources/` con hash; nessun import EPUB.
- **Export**: un solo renderer `blocks → Markdown` (YAML frontmatter, TOC opzionale), poi Pandoc per DOCX (reference doc), PDF (`lualatex`), EPUB, HTML; MD diretto. Asset copiati in una cartella temporanea e URL riscritti. Preflight di Pandoc/LaTeX con messaggi chiari; PDF disabilitato se manca `lualatex`, l'app parte comunque. Ogni export crea un checkpoint.
- **Diagrammi**: blocco `diagram` con sorgente Mermaid; rendering `mmdc` (SVG per anteprima/HTML/EPUB, PNG 2× per DOCX/PDF) con cache e `securityLevel: "strict"`; fallback **Graphviz `dot`** per flowchart/alberi (conversione del sottoinsieme Mermaid); poi **figura AI esplicita**; infine sorgente + `mermaid.live`. `flet-webview` scartato: non supporta Linux né Windows.
- **Figure**: blocco `image` con ruolo `figure` per immagini generate o importate; prompt stilistico dettagliato, provider/modello, seed, risoluzione, caption e alt; non è modificabile strutturalmente e non sostituisce mai in automatico un diagramma con etichette.
- **Immagini**: OpenRouter Images API (`POST /api/v1/images`) con `google/gemini-3.1-flash-lite-image` (Nano Banana 2 Lite); `resolution: "1K"`, `aspect_ratio`, `n: 1`, `response_format: "b64_json"`, editing con `input_references` (0–14 immagini). Le immagini sono salvate subito in `assets/` con prompt, seed, modello, risoluzione e usage; gli URL firmati (24 h) non sono mai l'unica copia. Il Lite arriva a 1K: per figure destinate alla stampa si può scegliere per singola immagine un modello superiore (Nano Banana 2.1, fino a 4K). Se la chiave manca, generazione disabilitata con messaggio.
- **Tabelle**: JSON strutturato (colonne, righe, caption, stile), editor a griglia, export come tabella Markdown/Pandoc.

### 9. Sicurezza e robustezza

- Chiavi in keyring (`book-consultant`), mai in DB/log/repo; mascheramento in UI. Ordine di lettura: `OPENROUTER_API_KEY` → `~/openr.txt` → keyring; il file deve essere dell'utente e `0600`, non viene copiato nel progetto e l'header `Authorization` è redatto nei log e negli errori.
- Privacy: il tier Contributor di Muse Spark dichiara che prompt e output possono essere usati per migliorare i prodotti Meta; l'app mostra un avviso persistente, salva il consenso e permette di passare a `meta/muse-spark-1.3` senza modifiche al codice.
- Sanitizzazione HTML con `nh3` prima di qualsiasi rendering di contenuti importati; Markdown renderizzato senza script.
- `web.fetch`: solo http/https, blocco loopback/private/link-local/metadata IP, ricontrollo dopo redirect (max 2), timeout 15 s, max 5 MB, content-type allowlist; test dedicati.
- Prompt injection: fonti e pagine web in blocchi delimitati con istruzione esplicita di non eseguirne le istruzioni; tool per agente; nessun accesso a shell/filesystem.
- SQL parametrizzato; path asset derivati da hash, mai da input libero; DB con permessi 0600.
- Logging strutturato senza segreti; errori UI con azione ("riprova", "apri impostazioni").

### 10. Prestazioni

Solo le sezioni espanse vengono costruite; aggiornamenti scoped sul controllo; streaming throttled; scritture DB batch; FTS aggiornato per blocco/sezione, non ricostruito. Benchmark obbligatorio su un documento sintetico di 300 pagine (M0/M2). Se il rendering supera le soglie, fallback deciso in M0: modalità "una sezione alla volta" con virtualizzazione dei blocchi.

## Modello dati (schema sintetico)

```
projects(id, name, author, created_at, updated_at, settings_json)
documents(id, project_id, title, rev_counter, metadata_json)
sections(id, document_id, parent_id, order_index, title, collapsed, bookmarked, deleted, updated_at)
blocks(id, document_id, section_id, order_index, type, text, attrs_json, deleted, updated_at)
assets(id, project_id, kind, sha256, rel_path, mime, width, height, caption, alt, prompt, origin, created_at)
revisions(id, document_id, created_at, actor, kind, base_revision_id, schema_version, snapshot BLOB, summary)
sources(id, project_id, kind[file|web|research], title, origin_path, stored_path, sha256, mime, status, extracted_text, metadata_json, created_at, updated_at)
sessions(id, project_id, title, started_at, ended_at, summary, last_agent)
messages(id, session_id, role, agent, content, meta_json, created_at)   -- proposte in meta_json
brain_index(FTS5: ref_kind, ref_id, text)                               -- sezioni + fonti
```

Nessuna tabella `proposals` (stato in `messages.meta_json`), nessuna `notes` (sorgenti di tipo nota), nessuna `source_chunks`, nessun `migrations.py` (schema + `user_version`).

## Passi

1. **M0 — Spike tecnico (gate)** — file: `spikes/*.py`, `docs/plans/spike-report.md`
   - Misure: rendering 20 sezioni × 50 blocchi (first paint e digitazione), `TextField.selection`/toolbar, Markdown con immagini da `assets_dir`, dialog scrollabili, snapshot 300 pagine (zlib, restore, dimensione), `markitdown` su 3 PDF/DOCX reali, 20 risposte JSON su OpenRouter (`meta/muse-spark-1.3-contributor`) con verifica auth/modello, installazione `mmdc`.
   - Go/no-go: first paint <300 ms, digitazione <100 ms nella sezione attiva, snapshot 300 pp <1 MB, restore <500 ms, ≥90% JSON validi al primo colpo (se la chiave OpenRouter è disponibile), estrazione accettabile su 2/3 documenti.
   - Fallback: modalità "una sezione alla volta"; schema azioni più compatto; `mmdc` solo export, non preview.
   - Verifica: numeri registrati nel report. Rischio: alto. **S**
2. **M1 — Scaffolding, DB, tema, shell** — file: `pyproject.toml`, `src/main.py`, `src/book_consultant/{app,config,theme,db,repository}.py`, `src/book_consultant/schema.sql`, `AGENTS.md`, `README.md`, `tools/check_env.py`, `tests/test_db.py`
   - Dipendenze: `flet[all]>=1.1.4`, `flet-code-editor`, `httpx`, `markitdown[pdf,docx]`, `pypdf`, `nh3`, `keyring`, `pytest`, `pytest-asyncio`.
   - Layout Flet standard: `src/main.py` (entry), `src/book_consultant/` (pacchetto), `src/assets/` (font/icone bundlate), `tests/` fratello di `src/`; `pyproject.toml` con `pythonpath = ["src"]` e `asyncio_mode = "auto"` per `flet test`.
   - Shell con topbar, rail, pannello sinistro a tab, editor placeholder, dock destro, status bar; tema Material 3 con token e palette agenti; `ft.run(main, assets_dir=<cartella dati>/assets)` con bootstrap che copia i font bundlati; `PRAGMA user_version`.
   - Verifica: `python -m book_consultant` apre la shell; `pytest tests/test_db.py`; `tools/check_env.py` riporta Pandoc/LaTeX/Node/OpenRouter (senza stampare la chiave). Rischio: basso. **S/M**
3. **M2 — Modello, versioning, Second Brain** — file: `models.py`, `versioning.py`, `brain.py`, `repository.py`, `tests/{test_versioning,test_brain,test_retention,test_snapshot_migration}.py`
   - CRUD tipizzato, flush 1,5 s, revisioni coalescenti, checkpoint/restore, retention e cap, snapshot versionati, FTS5, `brain.json`, budget contesto.
   - Verifica: crash simulato durante la finestra di coalescenza; restore dopo migrazione di snapshot; benchmark 300 pagine; ricerca FTS. Rischio: medio-alto (integrità dati). **M**
4. **M3 — Editor UI** — file: `ui/layout.py`, `ui/rail.py`, `ui/editor/{section_view,block_view,toolbar,focus_mode}.py`, `ui/panels/index.py`, `ui/components/*`, `selection.py`, `services/document_service.py`
   - Accordion persistente, blocchi lazy, toolbar sulla selezione, evidenziazione blocchi, indice con riordino/segnalibri, indicatore salvataggio/revisione, focus sezione; selezione sezione singola/multipla, “Collassa tutto”/“Espandi tutto”, tracciamento `EditorContext` (caret/selezione, focus/blur, block range).
   - Verifica: test servizi; smoke `flet test` (se Flutter SDK disponibile); checklist manuale (`docs/manual-checklist.md`). Rischio: alto (mitigato da M0). **L**
5. **M4 — Import** — file: `importers.py`, `services/import_service.py`, `ui/dialogs/import_dialog.py`, `tests/test_importers.py`, fixture
   - markitdown + fallback Pandoc/media, heading→sezioni, anteprima struttura, copia originale con hash, stato fonte, file mancante/ricollegamento; PDF con `pypdf` pagina per pagina e marcatori `<!-- page: n -->`; scansionati marcati `needs_ocr`.
   - Verifica: 3 documenti reali, round-trip struttura, documenti senza heading. Rischio: qualità estrazione. **S/M**
6. **M5 — Gateway LLM e orchestrator** — file: `llm/{client,providers,protocol,context,orchestrator}.py`, `services/chat_service.py`, `tests/{fakes,test_protocol,test_orchestrator}.py`
   - OpenRouter default (`meta/muse-spark-1.3-contributor`), caricamento chiave da env/file/keyring, streaming, retry, cancel, timeout, budget token, structured outputs + validazione JSON e repair singolo, gestione 402/403/429, sessioni/messaggi, proposta con `target`, `base_revision` e hash.
   - Verifica: fake provider; JSON malformato; 429/402; cancellazione; proposta obsoleta; chiave assente o non valida; nessun segreto nei log. Rischio: medio. **M**
7. **M6 — Cinque agenti e proposte** — file: `llm/agents.py`, `llm/tools.py`, `llm/prompts/*.md`, `services/proposal_service.py`, `tests/{test_agents,test_permissions}.py`
   - Permission matrix, tool schema (incluso `editor.context`), proposte con target a offset/blocco, handoff suggerito, delimitazione materiale non fidato, conflitti.
   - Verifica: conversazioni scriptate per ogni personalità con fake LLM; applica/rifiuta; conflitto di revisione. Rischio: medio-alto (qualità prompt). **L**
8. **M7 — Chat UI, popup, sessioni** — file: `ui/panels/{chat,sessions}.py`, `ui/components/{message,proposal_card,agent_chip,composer}.py`, `ui/dialogs/{diff,table,diagram,image,preview}.py`, `ui/events.py`
   - Streaming, selettore agente, composer con allegati/selezione, chip di contesto con blocco/cursore/selezione, card proposte, dialog, lista sessioni cronologica, event bus.
   - Verifica: `flet test` smoke (messaggio fake, accetta proposta, apre dialog) + checklist. Rischio: alto (UX/performance). **L**
9. **M8 — Export e anteprima** — file: `render.py`, `exporters.py`, `services/export_service.py`, `ui/dialogs/export.py`, `ui/panels/preview.py`, `tests/test_export.py`, golden fixture
   - `blocks→Markdown`, Pandoc DOCX/PDF/EPUB/HTML, opzioni, asset, checkpoint, preflight e degrado senza Pandoc/LaTeX.
   - Verifica: export di tutti i formati e apertura; assenza Pandoc/LaTeX; golden Markdown. Rischio: dipendenze esterne. **M**
10. **M9 — Agenti avanzati: ricerca web, note, immagini, diagrammi, editing globale** — file: `research/{search,fetch,notes}.py`, `importers/pdf_pages.py`, `rendering/{mermaid,images}.py`, aggiornamenti prompt, `tests/{test_ssrf,test_research,test_pdf_pages,test_mermaid,test_images,test_editor_checks}.py`
    - Provider di ricerca con fallback senza chiave, fetch con protezioni SSRF, cache e citazioni; nota di ricerca salvata in `sources` con anteprima/approvazione; PDF paginato con citazioni; catena diagrammi `mmdc → dot → figura AI esplicita → sorgente`; immagini via OpenRouter Images API (`google/gemini-3.1-flash-lite-image`, 1K, `input_references` 0–14, `b64_json`, salvataggio immediato in `assets/`); controlli di coerenza dell'Editore.
    - Verifica: test SSRF (localhost, IP privati, redirect, metadata), HTML ostile, provider fake, nota di ricerca con 3 citazioni, PDF testuale con pagina, PDF scansionato `needs_ocr`, `mmdc` assente con fallback `dot`, conversione flowchart→DOT, immagine generata e modificata con reference, 402/403, figura AI con metadati, report editoriale su fixture. Rischio: medio-alto (sicurezza). **L**
11. **M10 — Hardening, packaging, documentazione** — file: `tools/{check_env,backup}.py`, `docs/*`, `AGENTS.md`, configurazione build, `tests/test_backup.py`
    - Retention e dimensione DB in UI, logging, keyring, backup/export progetto, crash recovery, `flet build`/`flet pack`, CI, checklist finale.
    - Verifica: installazione pulita, avvio offline e senza Pandoc, crash/restart, pacchetto Linux. Rischio: medio. **M**

**Totale: XL.** La verticale utilizzabile si raggiunge a M8 (import → struttura → editor → chat → export con tutte e cinque le personalità, di cui Ricercatore/Illustratore in versione base); M9 completa ricerca web, immagini AI, diagrammi renderizzati e analisi globale; M10 è la release.

## Alternative considerate

- **Solo Markdown su disco + git per il versioning**: scartata. Sposta la complessità (struttura, collapse, asset, sessioni) in un lato-DB senza togliere gli snapshot; git come dipendenza runtime è peggio. Restano i mirror `brain.json`/export per trasparenza.
- **Op-log a eventi invece di snapshot**: scartata. Snapshot compressi + retention sono più semplici e più facili da verificare; il diff a volo basta. Il costo (crescita DB) è misurato e limitato.
- **WYSIWYG con editor incastonato (TipTap/ProseMirror)**: scartata in v1. Richiede WebView (non disponibile su Linux), due fonti di verità e sincronizzazione complessa. L'editor Markdown a blocchi con toolbar copre le funzioni comuni dichiarate.
- **Finestre OS separate per anteprima/chat**: scartata in v1. `MultiView` è "TBD" e multi-window non è maturo; dialog e pannelli agganciabili sono affidabili.
- **RAG con chunking ed embeddings**: scartata in v1. Per un libro e una decina di fonti, outline + sezione selezionata + FTS bastano; gli embeddings si aggiungono quando il bisogno è dimostrato.
- **Function calling nativo**: scartata come requisito. I modelli locali sono inaffidabili; il protocollo JSON con un repair è più prevedibile. L'adattatore nativo resta un'opzione futura.
- **Mermaid via `flet-webview`**: scartata per assenza di supporto Linux e Windows; catena `mmdc → dot → figura AI esplicita → sorgente`.

## Riconciliazione del Concilio

| # | rilievo | chi | severità | decisione | motivo |
|---|---------|-----|----------|-----------|--------|
| 1 | Scope XL: 5 agenti + 6 import + 5 export + FTS + web in v1 | GLM | BLOCKER | **accettato** | Fasi esplicite: verticale utilizzabile a M8, agenti avanzati a M9, release a M10. Le cinque personalità restano nel prodotto; cambia l'ordine, non il perimetro. |
| 2 | `importers/` riscritti a mano mentre `markitdown` è MIT e già presente | GLM | BLOCKER | **accettato** | Un modulo `importers.py` su `markitdown.convert_local` + euristica heading; Pandoc solo per media/fallback. Eliminati `pypdf` e 5 file. |
| 3 | Import EPUB non richiesto | GLM, Luna | MAJOR/MINOR | **accettato** | Import EPUB → v1.1; resta l'export EPUB. |
| 4 | `source_chunks` + FTS5 + `notes` = RAG non richiesto | GLM | MAJOR | **accettato con modifica** | Eliminati chunking, embeddings e tabella `notes`; resta un FTS5 minimo su sezioni+fonti (~20 righe) perché il Second Brain deve essere interrogabile. Note = `sources.kind='note'`. |
| 5 | Ricerca web e relativo hardening rimandati | GLM | MAJOR | **accettato in parte** | Il Ricercatore legge le fonti già a M6; `web.search/fetch` arrivano a M9 con test di sicurezza **prima** dell'abilitazione. Non esce dal piano: è richiesto esplicitamente. |
| 6 | Mermaid via `flet-webview` invece di Node | GLM | MAJOR | **rifiutato** | `flet-webview` non supporta Linux (docs.flet.dev/controls/webview): inaccettabile sulla piattaforma di sviluppo. Adottato `mmdc` opzionale + fallback `mermaid.ink` + sorgente visibile; nessun Node obbligatorio all'avvio. |
| 7 | Doppio renderer Markdown+HTML | GLM | MAJOR | **accettato** | Un solo `render.py` blocks→Markdown; HTML via Pandoc. |
| 8 | `proposals` come tabella + service dedicato | GLM | MINOR | **accettato** | Proposte in `messages.meta_json`, stato persistito; niente tabella/service. |
| 9 | Tabella `bookmarks` separata | GLM | MINOR | **accettato** | `sections.bookmarked` + filtro nell'indice. |
| 10 | `migrations.py` prematuro | GLM, Luna | MINOR/MAJOR | **accettato** | `schema.sql` + `PRAGMA user_version`; `schema_version` dentro gli snapshot con upgrade e fixture. |
| 11 | 6 repository + 6 service = 12 moduli | GLM | MINOR | **accettato in parte** | `db.py` + un `repository.py` + quattro service (document, import, chat, export). La separazione per entità si reintroduce solo se serve. |
| 12 | Tema/font in M0 rimandabili | GLM | MINOR | **accettato in parte** | Base Material 3 + palette agenti in M1 (requisito "moderno ed elegante"); rifinitura in M10. Non si rimanda tutto. |
| 13 | Proposte AI obsolete rispetto a modifiche concorrenti | Luna | MAJOR | **accettato** | `base_revision` + hash dei blocchi target; conflitto 3-way e blocco dell'applicazione; test dedicato. |
| 14 | Fetch web esposto prima di SSRF/sanitizzazione | Luna | MAJOR | **accettato** | `web.*` disabilitato fino a M9; SSRF (loopback/private/metadata, redirect, DNS), limiti, timeout, sanitizzazione, test. Aggiunta difesa da prompt injection. |
| 15 | "Versionato live" senza garanzia temporale | Luna | MAJOR | **accettato** | Contenuto durevole ≤1,5 s; cronologia ≤10 s; stati UI distinti; test di crash/chiusura. |
| 16 | Crescita illimitata delle revisioni | Luna | MAJOR | **accettato** | Retention a diradamento + cap 500 MB configurabile + benchmark e indicatore dimensione. |
| 17 | Formato snapshot non versionato | Luna | MAJOR | **accettato** | `schema_version` per snapshot, upgrade, fixture di revisioni vecchie. |
| 18 | Pandoc/LaTeX non gestiti come dipendenze esterne | Luna | MAJOR | **accettato** | Preflight, avvio senza, PDF disabilitato con messaggio, DOCX/EPUB/HTML con solo Pandoc, documentazione. |
| 19 | Editor non prototipato e test UI dati per impossibili | Luna | MAJOR | **accettato** | M0 con misure go/no-go; `flet test` esiste (pytest + FletTestApp) ma richiede Flutter SDK assente → test UI opt-in, non gate. |
| 20 | Ownership dei sorgenti importati ambigua | Luna | MINOR | **accettato** | Copia in `sources/` con hash; stato "mancante" e ricollegamento; test di spostamento progetto. |
| 21 | Asset e revisioni: rischio di riferimenti rotti | planner | — | **accettato** | Asset immutabili content-addressed; nessun GC di asset referenziati; pulizia manuale con impatto. |
| 22 | Prompt injection da documenti/web | planner | — | **accettato** | Materiale non fidato delimitato, nessun tool pericoloso, sanitizzazione, proposta sempre approvata. |

**Esito**: 22 rilievi chiusi — 21 accettati (di cui 4 con modifica), 1 rifiutato con evidenza (Mermaid/WebView), 2 aggiunte del planner. Nessun BLOCKER ignorato.

**Decisione successiva (2026-11-27)**: la catena diagrammi del rilievo #6 è stata estesa a `mmdc → Graphviz dot → figura AI esplicita → sorgente`, con la distinzione tra blocco `diagram` (modificabile, vettoriale) e blocco `figure` (immagine, non modificabile). Vedi «Decisioni chiuse».

## Verdetto dei critici

- **Luna**: `APPROVE_WITH_CHANGES` — «direzione sensata, ma vanno precisati i conflitti sulle proposte, la garanzia di versioning, i confini di sicurezza e la validazione anticipata dell'editor». Nessun blocker; 7 major (proposte obsolete, sicurezza, durabilità, crescita revisioni, snapshot, dipendenze esterne, editor), 2 minor (sorgenti, EPUB).
- **GLM**: `APPROVE_WITH_CHANGES` — «architettura solida e scelte tecniche difendibili, ma scope XL non tagliato: con markitdown per l'import, un solo renderer Markdown, 2 agenti in v1 e FTS/notes/web-search rimandati, il piano perde ~40% senza toccare il flusso richiesto». 2 blocker (scope, riuso markitdown), 5 major, 5 minor.

## Rischi e mitigazioni

| Rischio | Impatto | Mitigazione |
|---|---|---|
| Flet 1.1 giovane: performance rendering, API in evoluzione | Alto | M0 con soglie go/no-go; fallback "una sezione alla volta"; pin della versione; niente API non documentate |
| Editor Markdown a blocchi non all'altezza delle "funzioni comuni" | Alto | Toolbar + scorciatoie + focus sezione; WYSIWYG esplicitamente fuori scope; verifica con autori reali in M3 |
| Perdita dati o revisioni ambigue | Alto | Flush 1,5 s, checkpoint, restore non distruttivo, test crash, backup progetto in M10 |
| Proposte apply su stato cambiato | Medio | `base_revision` + hash + conflitto 3-way; nessuna scrittura automatica |
| Qualità import PDF | Medio | Misura in M0; fallback Pandoc/media per DOCX/HTML; nessuna promessa di struttura perfetta; OCR fuori scope |
| Prompt injection da fonti/web | Alto | Delimitazione, sanitizzazione, tool minimi, web off fino a M9, web fetch con allowlist e test |
| Ricerca web: copyright, paywall, qualità delle fonti | Medio | Solo estratti citati con URL/data, nessuna redistribuzione integrale, rispetto robots/paywall, revisione umana della nota |
| PDF scansionati senza testo | Medio | Stato `needs_ocr`, messaggio esplicito, nessun OCR in v1; proposta di importare una versione testuale |
| Privacy: tier Contributor usa prompt/output per migliorare i prodotti Meta | Alto | Scelta esplicita dell'utente; avviso persistente, consenso salvato, switch a `meta/muse-spark-1.3`; niente dati sensibili se non accettato |
| Immagini 1K per la stampa | Medio | Lite come default; per singola figura modello Nano Banana 2.1 (2K/4K); avviso qualità nell'export |
| Credito/rate limit OpenRouter | Medio | 402/403/429 gestiti, retry/backoff, usage mostrato, messaggio con link al credito |
| Chiave in `~/openr.txt` con permessi `644 root:root` | Alto | `chown $USER:$USER` + `chmod 600`, lettura sola, import in keyring, redazione log; nessuna copia nel progetto |
| Dipendenze esterne (Pandoc, LaTeX, Node, Graphviz) | Medio | Preflight, degrado controllato, app avviabile senza; documentazione dei requisiti; PDF opzionale; catena diagrammi con fallback |
| Motore diagrammi assente o rendering fallito | Medio | Catena `mmdc → dot → figura AI esplicita → sorgente`; cache per hash; timeout; messaggio con azione; export avvisa e non produce immagini rotte |
| Selezione carattere per carattere attraverso più blocchi non disponibile con `TextField` separati | Basso | v1: selezione nel blocco + blocchi interi; contesto esplicito e proposte con target; modalità “sorgente sezione” opzionale per offset continui |
| “Espandi tutto” su un libro molto grande | Medio | Rendering lazy e virtualizzato; soglia con conferma oltre 50 sezioni; benchmark M0/M2 |
| Crescita DB revisioni | Medio | Retention a diradamento, cap, indicatore, benchmark |
| Variabilità del modello sul protocollo JSON | Medio | Structured outputs, schema compatto, un repair, fallback a testo, test con fake e con OpenRouter |
| Packaging multipiattaforma | Medio | Linux primario; M10 con build/pack e test su installazione pulita; Windows/macOS best-effort |

## Test e verifica

```bash
# setup
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python tools/check_env.py

# test base (senza rete e senza LLM)
pytest -q

# test UI opt-in (richiede Flutter SDK; assente ora)
flet test -- -q

# avvio desktop
flet run src/main.py
```

Copertura minima:

- **Modello/DB**: CRUD, transazioni, `user_version`, indici, FTS5.
- **Versioning**: flush 1,5 s, coalescenza 10 s, checkpoint, restore, retention, snapshot versionati, crash simulato, documento 300 pagine.
- **Brain**: outline, sezioni, blocchi, ricerca, budget token, dump JSON.
- **Protocollo/LLM**: streaming fake, JSON malformato + repair, 429/retry, timeout, cancel, proposta obsoleta, permission matrix.
- **Import**: PDF/DOCX/MD/TXT/HTML con fixture; documento senza heading; fonte mancante; media.
- **Export**: golden Markdown; DOCX/EPUB/HTML con Pandoc; PDF con LaTeX; degrado senza strumenti; asset.
- **Sicurezza**: SSRF (localhost, 127.0.0.1, 169.254.169.254, `[::1]`, redirect a privato), HTML ostile, path traversal, segreti assenti dai log.
- **UI**: checklist manuale versionata; smoke `flet test` con chiavi sui controlli (se l'ambiente lo consente).
- **Manuale**: `docs/manual-checklist.md` con flusso completo autrice (import → struttura → rifinitura → illustrazione → export).

## Criteri di accettazione

1. `pytest -q` verde; nessun test dipendente dalla rete o da un LLM reale.
2. Da progetto vuoto: import di un PDF e di un DOCX, anteprima struttura, creazione sezioni, modifica, collapse persistente, selezione blocco, richiesta al Rifinitore, proposta applicata, revisione visibile e ripristinabile.
3. Uscita anomala durante la digitazione: al riavvio si perde al massimo 1,5 s di testo; la cronologia mostra le revisioni precedenti.
4. Export DOCX, EPUB, HTML e Markdown aperti senza errori; PDF prodotto con `lualatex`; senza Pandoc/LaTeX l'app parte e spiega cosa manca.
5. Documento sintetico da 300 pagine: apertura <3 s, digitazione <100 ms, salvataggio <300 ms, DB entro il cap dopo la retention.
6. Cinque personalità selezionabili, con permessi distinti; il Ricercatore cita le fonti; l'Illustratore produce tabella e diagramma; l'Editore produce un report; nessun agente scrive senza approvazione.
7. Second Brain ispezionabile in UI e `brain.json` valido; ricerca FTS funzionante.
8. Nessun segreto in DB, log o repository; HTML importato sanitizzato; fetch web bloccato verso host privati.
9. L'app si avvia offline, senza provider LLM, senza Pandoc e senza chiavi API, con messaggi di degrado chiari.
10. Contesto editor: con il cursore nel blocco 2 alla posizione 137 il chip mostra “blocco 2 · cursore 137”; selezionando 60 caratteri e chiedendo una riscrittura, la proposta sostituisce esattamente quei caratteri; selezionando 3 blocchi, l'agente riceve i tre testi e l'ordine; un'immagine inserita al cursore compare in quella posizione.
11. Sezioni: selezionando una sezione il chip mostra il titolo; con Ctrl/Shift si selezionano più sezioni; “Collassa tutto” chiude tutte, “Espandi tutto” le apre; “Focus sezione” isola la sezione attiva e, disattivato, ripristina gli stati precedenti; la selezione di una sezione resta valida anche se la sezione è collassata.
12. Ricercatore: cerca sul web, salva una nota di ricerca in Sorgenti con almeno 3 citazioni, la nota è riusabile come contesto; un PDF testuale risponde con citazione di pagina; un PDF scansionato viene marcato `needs_ocr` senza bloccare l'app.
13. OpenRouter: il modello base risponde in streaming con structured output; l'avviso Contributor è visibile e il consenso salvato; la chiave non compare nei log; un'immagine viene generata e poi modificata con una reference; un 402 mostra un messaggio utile senza perdere il lavoro.

## Decisioni chiuse (2026-11-27)

Le precedenti domande aperte sono state decise una per una:

| # | Tema | Decisione |
|---|---|---|
| 1 | Ordine di release | **Prima la verticale**, poi M9: M0–M8 editor/import/agenti centrali/chat/export; M9 Ricercatore web, Illustratore immagini, Editore globale. Tutte e cinque le personalità restano in v1.0. |
| 2 | Documenti per progetto | **Un documento primario per progetto**; libro e appendici sono sezioni. Più documenti in v1.1. |
| 3 | Popup e finestre | **Popup in-app + pannello**: dialog Flet per immagini, tabelle, diagrammi e diff; anteprima in pannello agganciabile. Niente finestre OS in v1. |
| 4 | Lingua UI | **Solo italiano in v1**, testi centralizzati in `i18n.py`; traduzione in v1.1. |
| 5 | Export PDF | **Preflight**: DOCX/EPUB/HTML sempre; PDF disponibile se `lualatex` c'è, altrimenti disabilitato con istruzioni. Nessun fallback HTML→PDF in v1. |
| 6 | Piattaforme | **Linux primario**, Windows/macOS best-effort fino a M10. |
| 7 | Immagini AI | **OpenRouter** `google/gemini-3.1-flash-lite-image` (Nano Banana 2 Lite), 1K, editing con reference; attivo se la chiave c'è, disattivabile. |
| 8 | Ricerca web | **DuckDuckGo senza chiave** come default; Tavily/Brave/Serper opzionali se c'è una chiave. |
| 9 | Proporzioni layout | **Indice 280 px, editor variabile, chat 404 px**, come nel mockup. |
| 10 | Chat | **Fissa ma collassabile**: sempre a destra, con pulsante per chiuderla e recuperare spazio. |
| 11 | Anteprima | **Pannello + popup full-screen**: pannello per il controllo rapido, popup per la lettura completa. |
| 12 | Tema | **Scuro di default**, chiaro disponibile. |
| 13 | LLM base | **OpenRouter** `meta/muse-spark-1.3-contributor` (1M contesto, tool calling, structured outputs). Tier Contributor accettato per tutto: prompt e output possono essere usati per migliorare i prodotti Meta; avviso UI e switch a `meta/muse-spark-1.3`. |
| 14 | Modello immagini | **OpenRouter** `google/gemini-3.1-flash-lite-image` (Nano Banana 2 Lite): 1K, aspect ratio, `input_references` 0–14, `n: 1`. |
| 15 | Chiave API | `OPENROUTER_API_KEY` da ambiente, altrimenti `~/openr.txt`, altrimenti keyring; mai in DB/log/repo. Il file attuale è `644 root:root`: va reso dell'utente e `600` (`sudo chown $USER:$USER ~/openr.txt && chmod 600 ~/openr.txt`). |

Nessuna domanda bloccante residua. Le uniche decisioni rimandate sono esplicitamente elencate nei non-obiettivi (import EPUB, embedding, OCR, multi-window, PDF senza LaTeX).

---

*Piano redatto il 2026-11-27. Repository di riferimento: `/home/vigliafg/Documenti/GitHub/book-consultant`. Nessuna implementazione è stata eseguita: questo documento è il risultato della modalità Concilio.*
