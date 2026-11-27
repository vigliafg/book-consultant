# Stato dell'implementazione

> Fotografia corrente. Aggiornare alla fine di ogni ondata. Per la cronologia vedi [`DIARIO.md`](DIARIO.md); per il piano [`ONDATE.md`](ONDATE.md).

## Ora

- **Fase**: implementazione, ciclo 6.
- **Ultima ondata completata**: 18 (M10, hardening, backup, logging, packaging e release).
- **Prossima ondata**: nessuna — **v1.0.0 rilasciata**; il backlog v1.1 è in fondo al [release checklist](../release-checklist.md).
- **Repository**: `https://github.com/vigliafg/book-consultant`, branch `main`.
- **Codice applicativo**: shell Flet, database SQLite, repository tipizzati, versioning live, Second Brain, editor completo (indice, segnalibri, focus, contesto, chip), import di PDF/DOCX/HTML/MD/TXT con fonti, gateway OpenRouter, orchestrator con sessioni/protocollo/budget, cinque personalità con prompt e tool dedicati, tabelle/diagrammi/richieste immagine, outline, applicazione/rifiuto delle proposte, chat con streaming/sessioni/card, export MD/DOCX/PDF/EPUB/HTML con anteprima, ricerca web DuckDuckGo con guardie SSRF, note di ricerca in Sorgenti e citazioni con pagina, figure generate via API Images, diagrammi renderizzati con `mmdc`/`dot`, controlli editoriali `doc.analyze`, backup ZIP con ripristino, retention e compattazione in UI, log ruotati e redatti, CI e pacchetto Linux.
- **Report**: [`docs/plans/spike-report.md`](../plans/spike-report.md) — esito GO con sei vincoli.
- **Ciclo 5**: chiuso, handoff in [`DIARIO.md`](DIARIO.md).
- **Ciclo 6**: chiuso (onde 16–18), handoff in [`DIARIO.md`](DIARIO.md).
- **Ciclo 4**: chiuso, handoff in [`DIARIO.md`](DIARIO.md).
- **Report**: [`docs/plans/spike-report.md`](../plans/spike-report.md) — esito GO con sei vincoli.
- **Ciclo 3**: chiuso, handoff in [`DIARIO.md`](DIARIO.md).

## Ambiente

- Python venv: `.venv/` con Python 3.12.13 (ignorato da git).
- Pacchetto: installato in editable (`uv pip install -e . --no-deps`); comando `book-consultant` disponibile; versione 1.0.0; `pyinstaller` presente per `flet pack`.
- Dati runtime: `~/.local/share/book-consultant/` (`BOOK_CONSULTANT_HOME` per override).
- Flet: 1.1.4 (SDK, CLI, desktop, web); `flet-code-editor` 1.1.4.
- Flutter: riportato da `flet --version` come 3.47.9; binario `flutter` non nel PATH; `flet test`/`flet build` non provati.
- `flet doctor`: nessun problema segnalato.
- Smoke test: `flet run` apre la finestra correttamente.
- Altro: `markitdown` 0.1.9, `pypdf` 7.2.0, `nh3` 0.3.8, `keyring` 25.7.0, `httpx` 0.29.0, `pytest` 9.2.0, `pytest-asyncio` 1.5.0.
- MCP Flet: **non disponibile** nella CLI 1.1.4 (`flet mcp` non è un comando valido).
- Mermaid: `mmdc` non installato; Node 24 e Chrome presenti; Graphviz `dot` 14.1.2 presente.
- Pandoc 3.7.0.2; `pdflatex` e `lualatex` presenti.

## Provider AI

- Base: OpenRouter `meta/muse-spark-1.3-contributor` — 1.048.576 token di contesto; tool calling e structured outputs.
- Immagini: OpenRouter `google/gemini-3.1-flash-lite-image` (Nano Banana 2 Lite) — 1K; `input_references` 0–14; `n: 1`.
- Chiave: `OPENROUTER_API_KEY` → `~/openr.txt` → keyring. Mai in DB/log/repo.
- Privacy: tier Contributor accettato dall'utente; prompt/output possono essere usati per migliorare i prodotti Meta. Avviso persistente e switch a `meta/muse-spark-1.3` previsti.

## Decisioni consolidate

- 18 ondate, 6 cicli; stop e compattazione dopo le ondate 3, 6, 9, 12, 15, 18.
- Un documento primario per progetto; UI italiana; tema scuro; chat collassabile; anteprima pannello + popup.
- Un solo database SQLite per installazione; `project_id` discrimina; schema versionato con `PRAGMA user_version`.
- Impostazioni applicative in `settings.json` (scrittura atomica); impostazioni di progetto in `projects.settings_json`.
- Tema scuro predefinito con palette in `ui/theme.py`; toggle chiaro/scuro persistito.
- Repository come unico accesso al DB, modelli immutabili, ID prefissati, cancellazioni logiche, indici sempre normalizzati, controllo dei cicli nei repository.
- Versioning senza thread: flush a 1,5 s, autosave ogni 10 s, checkpoint espliciti, restore sempre reversibile (backup + nuova revisione), retention pura con cap sulle sole autosave.
- Snapshot JSON+zlib con `snapshot_version` indipendente da `SCHEMA_VERSION`; le revisioni conservano `base_revision_id` e `summary`.
- Second Brain come facade unica (`brain.py`): l'indice FTS5 è derivato e si ricostruisce ai checkpoint; il contesto è sempre composto da outline, selezione, fonti e riassunti, con budget di token.
- Editor separato in `EditorState` (testabile, senza Flet) e `EditorView` (sottile): rendering lazy, patch del singolo controllo, autosave asincrono che chiama `flush_due()`.
- Indice, segnalibri e focus sono derivati dallo stato dell'editor: `sections.collapsed` e `sections.bookmarked` persistono, nessuna tabella separata; collassa/espandi tutto è una sola transazione; `Ctrl+S` fa flush + checkpoint.
- `EditorContext` è la fonte unica della selezione: blocco attivo, cursore, `TextRange`, blocchi e sezioni; il chip deriva dal contesto, il payload per gli agenti include revisione e hash e `check_target` rifiuta proposte obsolete (`Conflict`).
- Import senza LLM: dispatch per estensione, MarkItDown con fallback Pandoc, PDF con `pypdf` + `pdfplumber` (dimensione/grassetto per i titoli), copia dell'originale in `sources/` con hash, checkpoint finale. Niente OCR né immagini in v1.
- Gateway LLM unico e provider-agnostico (`llm/client.py`): streaming SSE, structured outputs via `response_format`, `max_tokens` 3000, `reasoning.effort=low`, retry su 429/5xx/rete solo prima del testo, timeout, usage con costo. La chiave arriva solo da `keys.load_api_key()` o injection nei test e viene ripulita da ogni messaggio.
- Il protocollo degli agenti (validazione JSON, un repair, proposte) resta fuori dal gateway e vive nell'orchestrator (M5b).
- Orchestrator unico punto di conversazione: sessioni e messaggi tipizzati, history limitata, contesto a priorità con budget, schema strict, un solo repair e fallback testuale senza azioni. Le proposte portano target, `base_revision_id` e `expected_hash`, con controllo di obsolescenza; non vengono eseguite in M5b.
- Agenti proposal-based: tool registry con schemi strict e matrice di permessi; i tool non permessi vengono filtrati alla creazione e bloccati di nuovo all'applicazione. Nessun accesso a filesystem o shell.
- Proposte senza tabella dedicata: stato `pending|applied|rejected` in `messages.meta_json`; l'applicazione verifica tutte le precondizioni, esegue i tool, crea un checkpoint e reindicizza; il rifiuto non tocca il documento.
- Cinque personalità complete: `llm/agents.py` contiene ruolo, prompt italiano, limiti di contesto e handoff; un solo orchestrator cambia prompt e tool. Le azioni di sola lettura (`editor.context`) non creano proposte e vengono escluse da quelle miste.
- Tool avanzati proposal-based: `proposal.table` (dati strutturati + Markdown), `proposal.diagram` (sorgente Mermaid), `proposal.image` (richiesta di figura, generazione in M9), `proposal.outline` (crea/rinomina/sposta sezioni). Gli ID temporanei di `proposal.outline` vengono risolti in ID reali; i riferimenti sconosciuti sono rifiutati. L'ordine delle inserzioni dopo la stessa ancora è stabile.
- Contesto per personalità: limiti di fonti/sessioni e, per l'Editore, un estratto di tutte le sezioni entro il budget; il materiale resta delimitato e non fidato.
- Chat UI separata in `ui/chat.py` (`ChatPanel`) e collegata all'editor: streaming di `reply_markdown` estratto dal JSON parziale, patch ogni ~80 ms, stop del task, selettore delle personalità, sessioni, card proposte con Modifica/Dettagli/Rifiuta/Applica e dialoghi.
- Il cambio modello è immediato dalle impostazioni: `meta/muse-spark-1.3-contributor` ↔ `meta/muse-spark-1.3`, con avviso persistente e gateway ricreato. La chat aggiorna la pagina solo dopo `mount()`, per non inviare patch a controlli non ancora montati.
- Export a imbuto unico: `render.py` produce Markdown (frontmatter, indice, tabelle, diagrammi come sorgente, figure con asset o segnaposto); `exporters.py` fa preflight di Pandoc/LaTeX, esporta MD diretto o via Pandoc, copia gli asset e crea un checkpoint. HTML è autonomo con `--embed-resources`; PDF richiede `lualatex`/`pdflatex`.
- Anteprima come vista dedicata (`ui/preview.py`) e dialogo di export (`ui/export.py`); i formati non disponibili sono esclusi dal menu e spiegati, non falliscono a sorpresa.
- Ricerca web solo per il Ricercatore: `web.search`/`web.fetch` sono tool di sola lettura eseguiti in un loop limitato (2 giri, 6 chiamate) prima della risposta finale; i risultati rientrano nel prompt delimitati come materiale non fidato. Guardie SSRF e `robots.txt` sono sempre attive; i provider a chiave restano spenti.
- Note di ricerca senza tabella dedicata: `sources.kind='research'` con Markdown e citazioni nei metadata; le pagine citate diventano `sources` (`kind='web'`) solo all'approvazione, con hash, data e testo archiviato. Una citazione senza titolo usa il titolo della pagina o l'URL.
- Diagrammi con catena esplicita `mmdc → dot → sorgente`: i flowchart convertibili diventano PNG in `assets/diagrams` e l'export li incorpora; tutto il resto resta sorgente Mermaid con avviso, mai un'immagine muta.
- Figure via API Images: generazione solo dopo l'approvazione della proposta, salvataggio immediato in `assets/figures` con asset, hash e dimensioni; la modifica usa `input_references` con gli asset già presenti. Lo switch “Generazione figure” evita la spesa.
- Controlli editoriali in `analysis.py`: funzioni pure più il tool di sola lettura `doc.analyze` per Editore e Assistente; il report ha gravità, sezione, blocco ed estratto, e le azioni proposte sono derivate dai codici trovati.

### Risultati del ciclo 1

- Primo update editor (51 campi): 83–92 ms; round-trip 2 ms. Con 1001 campi: 121–246 ms → rendering lazy obbligatorio.
- Snapshot 300 pagine: 40 KB zlib, restore ~2 ms.
- OpenRouter: 20/20 JSON validi, mediana 7,8 s, $0,0043 per 20 chiamate, 553 token di reasoning.
- Test: 70 verdi; `ruff` pulito; app avviata con `flet run src/main.py`.
- Diagrammi: `mmdc → dot → figura AI esplicita → sorgente`.
- `flet-webview` escluso: non supporta Linux né Windows.
- Web ricerca: DuckDuckGo default, provider a chiave opzionali, attiva da M9.
- PDF: testo paginato con `pypdf`; niente OCR in v1; PDF scansionati marcati `needs_ocr`.

### Risultati dell'onda 4 (versioning)

- Crash test reale: processo figlio terminato con `os._exit(73)` prima del flush; testo durevole intatto, recupero con un nuovo flush.
- Benchmark 300 pagine: 1500 blocchi, 567.000 caratteri; snapshot in memoria 10 ms, zlib 10 ms, decompressione 4 ms, 45,5 KB compressi; checkpoint 21 ms; restore 99 ms; database 1,34 MB.
- 103 test verdi (inclusi `test_versioning` e `test_retention`); `ruff` pulito.

### Risultati dell'onda 5 (Second Brain)

- 21 test dedicati: outline e profondità, percorso e hash dei blocchi, ricerca FTS5 con snippet, isolamento per progetto, reindex dopo modifiche e soft delete.
- `snapshot_json` valido e `brain.json` scritto in modo atomico; contesto con budget e trim verificati.
- 124 test verdi; `ruff` pulito.

### Risultati dell'onda 6 (editor shell)

- `EditorState` coperto da 11 test e `EditorView` da 5: collapse persistente, testo durevole, rinomina, selezione, lazy rendering.
- Verifica a schermo di welcome, progetto con tre sezioni, sezione annidata e sezione collassata senza blocchi costruiti.
- 140 test verdi; `ruff` pulito.

### Risultati dell'onda 7 (editor UX)

- Indice piatto con profondità, collassa/espandi tutto in transazione, segnalibri persistiti, focus che espande gli antenati e collassa il resto.
- `save_now` (Ctrl+S) fa flush e checkpoint; lo stato mostra “Salvato · rev N · HH:MM” oppure “Modifiche in sospeso”.
- 7 test nuovi su `EditorState` e 6 su `EditorView`; 153 test verdi; `ruff` pulito.
- Verifica a schermo di toolbar, indice con segnalibri e modalità focus.

### Risultati dell'onda 8 (contesto editor)

- `EditorContext` testabile senza Flet: focus/blur conserva blocco e selezione, priorità del chip blocchi → sezioni → blocco attivo, sezioni con toggle e intervallo.
- `context_payload` include blocco attivo, blocchi e sezioni selezionati, outline, revisione, hash e testo selezionato; `check_target` solleva `Conflict` su hash o revisione diversi.
- 11 test sul contesto e 6 test UI nuovi; 175 test verdi; `ruff` pulito.
- Limite noto: Flet non espone i modificatori nei click; `Ctrl`/`Shift` sono tracciati dagli eventi di tastiera e consumati al click.

### Risultati dell'onda 9 (import)

- `importer.py` legge PDF/DOCX/HTML/MD/TXT e propone sezioni annidate; PDF con titoli da dimensione/grassetto, scansioni marcate `needs_ocr`.
- Import come nuovo progetto o in aggiunta: fonte copiata in `sources/` con hash, testo estratto, checkpoint e indice aggiornato.
- 13 test sul motore e 2 sull'anteprima/UI; **190 test verdi**; `ruff` pulito.
- Verifica a schermo con un import reale: progetto con 7 sezioni e pulsante “Importa”.

### Risultati dell'onda 10 (gateway OpenRouter)

- `LLMGateway` con streaming SSE, structured outputs, `max_tokens` 3000, reasoning basso, usage e costo.
- Errori tipizzati per chiave assente, 401, 402, 403, 429, 5xx, timeout, rete e stream corrotto; dettagli ripuliti dalla chiave.
- Retry con backoff e `Retry-After` solo prima di mostrare testo; nessun retry su errori di autenticazione o credito.
- 17 test con provider finto; **207 test verdi**; `ruff` pulito.
- Smoke reale: 3,17 s, 316 token, $0,000055, JSON strict valido al primo colpo.

### Risultati dell'onda 11 (orchestrator)

- Protocollo JSON strict con `args_json` stringa, un solo repair e fallback senza azioni.
- Contesto a priorità con budget: blocco attivo e selezione prima, poi indice, fonti e sessioni; materiale delimitato come non fidato.
- Sessioni e messaggi persistiti; proposta con target, revisione e hash, marcata obsoleta se il documento cambia.
- 31 test nuovi; **238 test verdi**; `ruff` pulito.
- Smoke reale: `protocol_ok`, tool `proposal.rewrite`, proposta valida, 1.253 token, $0,0001887.

### Risultati dell'onda 12 (agenti e proposte)

- Tool registry con schemi strict e matrice di permessi per assistente e cinque personalità.
- Applicazione e rifiuto delle proposte con stato in `messages.meta_json`, precondizioni, checkpoint e reindicizzazione.
- Azioni non permesse filtrate dall'orchestrator e bloccate di nuovo all'applicazione.
- 32 test nuovi; **270 test verdi**; `ruff` pulito.
- Smoke reale: proposta dell'Editore applicata, testo sostituito, revisioni 2 → 3, stato `applied`.

### Risultati dell'onda 13 (cinque personalità)

- Profili dedicati con prompt, contesto e handoff; matrice dei permessi estesa a outline, tabelle, diagrammi e richieste immagine.
- Applicazione di tabelle Markdown, diagrammi Mermaid, richieste figura e outline con ID temporanei; ordinamento stabile delle inserzioni correlate.
- Digest del documento per l'Editore; azioni di sola lettura filtrate dalle proposte.
- 35 test nuovi; **305 test verdi**; `ruff` pulito.
- Cinque smoke reali: citazioni del Ricercatore, outline dell'Integratore, selezione del Rifinitore, tabella+diagramma dell'Illustratore, report+rewrite dell'Editore.

### Risultati dell'onda 14 (chat UI)

- `ChatPanel` con streaming del testo, selettore personalità, sessioni, cronologia, contesto live e card proposte.
- `partial_reply` estrae il Markdown dal JSON incompleto; il gateway e l'orchestrator propagano `on_text`; il repair riparte da zero.
- Applicazione e rifiuto dalla card aggiornano documento, revisione, editor e sessione; il cambio modello è immediato.
- 18 test nuovi; **323 test verdi**; `ruff` pulito.
- Smoke reale: 33 chunk, 7 aggiornamenti UI, proposta applicata; verifica a schermo con progetto demo.

### Risultati dell'onda 15 (export e anteprima)

- `render.py` con golden Markdown, frontmatter, indice, tabelle, diagrammi come sorgente e figure con asset o segnaposto.
- `exporters.py` con preflight, MD diretto, DOCX/PDF/EPUB/HTML via Pandoc, copia asset e checkpoint.
- Anteprima dedicata e dialogo di export; il pulsante è nella barra superiore.
- 22 test nuovi; **345 test verdi**; `ruff` pulito.
- Smoke reale: MD 474 B, DOCX 11 KB, HTML 3,6 KB, EPUB 6,1 KB, PDF 16 KB; `file` conferma i formati; revisioni 2 → 7.

### Risultati dell'onda 16 (ricerca web e note)

- `research/safety.py`: solo http/https su porte 80/443, niente credenziali, blocco di loopback, reti private, link-local, CGNAT e metadati; ogni redirect rivalidato; DNS con tutti gli indirizzi pubblici.
- `research/fetch.py`: fetch con timeout, tetto di 2 MB, content type esplicito, `robots.txt` rispettato, HTML ridotto a testo (niente script/stili/attributi) e hash del corpo.
- `research/search.py`: DuckDuckGo HTML senza chiave, deduplica per URL canonico, contratto `SearchProvider` per Tavily/Brave/Serper (spenti).
- `research/notes.py` e `research/pdf_pages.py`: note con abstract, punti chiave e citazioni (URL o fonte con pagina), lettura dei marcatori `[Pagina n]` già prodotti dall'import PDF.
- Tool `web.search`, `web.fetch`, `sources.search`, `sources.read`, `research.note`: i primi quattro sono di sola lettura ed eseguiti in un loop massimo di 2 giri e 6 chiamate; la nota è una proposta e viene scritta solo dopo l'approvazione. Solo il Ricercatore ha accesso al web.
- Vista **Sorgenti**: note, pagine web e file, con dettaglio della nota, citazioni e provenienza; si aggiorna alla navigazione.
- 63 test nuovi; **408 test verdi**; `ruff` pulito.
- Smoke reale: 5 risultati DuckDuckGo, 3 pagine lette (457 KB, 186 KB, 103 KB), nota con 3 citazioni e 4 fonti create; turno reale del Ricercatore con `web.search` + 3 `web.fetch`, protocollo ok e proposta `research.note` applicata.

### Risultati dell'onda 17 (figure, diagrammi, controlli)

- `rendering/mermaid.py`: catena `mmdc → dot → sorgente`; conversione dei flowchart Mermaid in DOT (nodi, forme, direzione, archi etichettati), timeout e nessun fallback silenzioso. I diagrammi convertibili diventano PNG in `assets/diagrams` e l'export li incorpora; gli altri restano sorgente con avviso.
- `rendering/images.py`: API Images di OpenRouter (`/api/v1/images`), modello `google/gemini-3.1-flash-lite-image`, 1K, `n: 1`, `input_references` 0–14, `b64_json`; errori 401/402/403/429/5xx mappati; figure salvate in `assets/figures` con asset, sha256, dimensioni e metadati; modifica con immagini di riferimento.
- Applicazione delle proposte immagine: il blocco nasce `requested`, la chat genera la figura in un task asincrono e aggiorna blocco, asset ed editor; lo switch “Generazione figure” disattiva la spesa.
- `analysis.py` + tool `doc.analyze`: controlli su sezioni vuote e duplicate, segnaposto TODO, parole ripetute, parentesi, paragrafi lunghi, figure senza file/didascalia/alt, diagrammi senza titolo e tabelle senza didascalia; report in Markdown con gravità e riferimenti.
- Export: i diagrammi renderizzati entrano in MD/DOCX/PDF/HTML; la copia degli asset non può più copiare una cartella dentro se stessa.
- 31 test nuovi; **439 test verdi**; `ruff` pulito.
- Smoke reale: flowchart 6.625 B con `dot`; export MD 321 B, DOCX 18 KB, PDF 21 KB, HTML 12 KB senza avvisi sui diagrammi; figura AI 1200×896 JPEG (139 KB, $0,0336) e variante con reference (147 KB, $0,0339).

### Risultati dell'onda 18 (release)

- `backup.py`: archivio ZIP con database copiato via API di backup SQLite, impostazioni, asset, fonti e manifest (versione, schema, data); integrità `quick_check`, ripristino solo in cartella nuova o vuota, rifiuto di percorsi insicuri e schemi futuri.
- Manutenzione in **Impostazioni**: spazio occupato (DB, revisioni, asset), **Retention** con risultato, **Backup** in `exports/` e **Compatta** (checkpoint WAL + `VACUUM`).
- `logs.py`: log ruotato 1 MB × 3 in `logs/app.log`, con redazione di chiavi, token e `Bearer`; avvio, cambio modello, ricerca web, figure, retention e backup sono registrati senza contenuti sensibili.
- Avvio con `PRAGMA quick_check`: se il database è sospetto lo stato passa a “Database con avvisi” e il dettaglio va nel log.
- CI GitHub Actions (installazione, `ruff`, `pytest`) e `flet pack` verificato: binario Linux di 103 MB che parte con un HOME temporaneo e crea DB, log e cartelle dati.
- Documentazione: `README.md`, [`docs/manual-checklist.md`](../manual-checklist.md) e [`docs/release-checklist.md`](../release-checklist.md).
- 15 test nuovi; **454 test verdi**; `ruff` pulito.
- Verifica: installazione pulita in un venv separato; pacchetto avviato; backup e ripristino provati su un progetto reale temporaneo.

### Da M0 (vincolanti)

- Solo sezioni espanse renderizzate; al massimo ~100 blocchi vivi per sezione.
- Patch del solo blocco attivo, mai rebuild della sezione a ogni tasto.
- Snapshot JSON+zlib in BLOB SQLite; retention ampia (40 KB per 300 pagine).
- Import PDF: heading da font/coordinate (`pdfplumber`/`pdfminer.six`); altrimenti testo piatto + struttura proposta dall'Integratore. DOCX via mammoth.
- Protocollo LLM: `actions[].args_json` è una stringa JSON; schema strict con `additionalProperties: false` ovunque; `max_tokens` 3000; `reasoning.effort=low` di default; streaming obbligatorio.
- Misure M0: primo update 83–92 ms con 51 campi, round-trip 2 ms, 121–246 ms con 1001 campi; snapshot 40 KB; 20/20 JSON validi, mediana 7,8 s, $0,0043 per 20 chiamate.

## Rischi aperti

| Rischio | Stato | Azione |
|---|---|---|
| `~/openr.txt` è `644 root:root` | aperto | `sudo chown $USER:$USER ~/openr.txt && chmod 600 ~/openr.txt` |
| `flet mcp` assente nella CLI 1.1.4 | noto | Non blocca; valutare un server MCP separato solo se serve |
| `mmdc` non installato | noto | Fallback `dot` per i flowchart; gli altri diagrammi restano sorgente finché `mmdc` non c'è |
| `flet test`/`flet build` non provati | noto | Provare in M10, o prima se serve |
| Contributor: prompt/output usati da Meta | accettato | Avviso UI + switch al modello standard |
| Immagini 1K per la stampa | noto | Il modello è 1K; per una figura di copertina serve un modello superiore |
| Latenza LLM 8–13 s | mitigato | Streaming, indicatore attività, contesto mirato; smoke M5a a 3,17 s su risposta breve |
| Variabilità del modello sul protocollo JSON | mitigato | Schema strict, un repair, fallback testuale; smoke M5b con azione e hash corretti |
| Proposta applicata su testo cambiato | mitigato | `expected_hash` + `base_revision`; la proposta è marcata obsoleta prima di M6 |
| Applicazione multi-azione non atomica | noto | Tutte le precondizioni sono verificate prima; valutare una transazione unica in M6b/M10 |
| Costo delle figure | mitigato | Circa $0,034 per figura 1K; la generazione parte solo dopo l'approvazione e lo switch nelle impostazioni la disattiva |
| Azioni di lettura non eseguite in un loop | noto | `editor.context` viene filtrato e il contesto utile è già nel prompt; loop di tool in M9 |
| `proposal.outline` tratta un ID sconosciuto come nuova sezione | noto | Gli ID temporanei sono risolti; genitori/ancore sconosciuti sono rifiutati; la proposta va approvata |
| L'editor non mostra immagini e diagrammi inline | noto | Anteprima ed export sì; il blocco resta testo/sorgente finché M10 non porta il rendering dedicato |
| Diagrammi non convertibili in DOT | noto | Restano sorgente con avviso esplicito; nessuna immagine rotta |
| Provider di ricerca a chiave non implementati | noto | Interfaccia `SearchProvider` pronta; Tavily/Brave/Serper arrivano solo se serviranno |
| PDF da URL non supportato | noto | Il fetch accetta HTML e testo; i PDF si importano da file |
| Citazione web non letta | mitigato | La proposta è rifiutata se l'URL non è stato aperto nel turno e non è già una fonte approvata |
| Citazione senza titolo | mitigato | Il titolo è ricavato dalla pagina o dall'URL al momento dell'applicazione |
| DNS rebinding tra validazione e connessione | noto | La risoluzione è controllata prima della richiesta; una difesa completa richiede il pinning dell'IP nel transport |
| Backup non cifrato | noto | Il ZIP è leggibile: va conservato in un luogo sicuro o cifrato esternamente |
| Pacchetto Linux non firmato | noto | Binario PyInstaller da 103 MB; firma e installer in v1.1 |
| Vista Sorgenti verificata con test e a schermo | chiuso | Controllo manuale nella checklist; `flet build` non serve, `flet pack` verificato |
| PDF dipende da LaTeX | mitigato | Preflight: PDF disabilitato senza `lualatex`/`pdflatex`, gli altri formati restano |
| `flet test` non disponibile nella CLI 1.1.4 | noto | Verifica UI manuale con screenshot; `flet build` in M10 |
| "Modifica" di una proposta precompila il composer | noto | L'agente produce una nuova proposta; l'editing in-place arriva se serve |
| Heading PDF inaffidabili | mitigato | `pdfplumber` con dimensione/grassetto in M4; fallback testo piatto + Integratore |
| Import senza OCR | noto | PDF scansionati marcati `needs_ocr`, nessun OCR in v1 |
| Import senza immagini | noto | DOCX/HTML: solo testo in M4; immagini estratte in M9 |
| Digitazione end-to-end non misurata | noto | Misura manuale in M3 sull'editor reale |

## Comandi

```bash
cd /home/vigliafg/Documenti/GitHub/book-consultant
source .venv/bin/activate
git status -sb
pytest -q
ruff check src tests

# smoke app (quando esisterà src/main.py)
flet run src/main.py

# spike M0 (riproducibili)
./spikes/run_editor_probe.sh realistic
python -m spikes.snapshot_bench
python -m spikes.diagram_probe

# versioning
python tools/bench_versioning.py
python tools/crash_test_versioning.py

# ambiente
python tools/check_env.py

# smoke gateway (una chiamata reale, senza stampare la chiave)
python tools/smoke_gateway.py
python tools/smoke_gateway.py --standard   # modello non-Contributor

# smoke ricerca web: DuckDuckGo, fetch, nota con citazioni
python tools/smoke_research.py
python tools/smoke_research.py --llm       # anche un turno reale del Ricercatore

# smoke rendering: diagrammi con dot, export, figure AI
python tools/smoke_rendering.py
python tools/smoke_rendering.py --images   # genera e modifica una figura (a pagamento)

# backup, ispezione e ripristino
python tools/backup.py create
python tools/backup.py inspect backup.zip
python tools/backup.py restore backup.zip /tmp/opencode/ripristino

# pacchetto Linux
flet pack src/main.py -n book-consultant -y
```

## Handoff per la compattazione

Dopo la compattazione, leggere in ordine:

1. `docs/implementation/ONDATE.md`
2. `docs/implementation/STATO.md` (questo file)
3. le ultime due voci di `docs/implementation/DIARIO.md`

Poi eseguire `git status -sb` e `pytest -q`. Se tutto è verde, annunciare: **“Riprendo dall'onda N — <obiettivo>”** e partire. Non serve rileggere tutto il piano: le decisioni sono qui e in `ONDATE.md`.
