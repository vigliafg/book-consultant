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

## Handoff ciclo 1 — dopo l'onda 3 — _vuoto_

## Handoff ciclo 2 — dopo l'onda 6 — _vuoto_

## Handoff ciclo 3 — dopo l'onda 9 — _vuoto_

## Handoff ciclo 4 — dopo l'onda 12 — _vuoto_

## Handoff ciclo 5 — dopo l'onda 15 — _vuoto_

## Handoff ciclo 6 — dopo l'onda 18 — _vuoto_
