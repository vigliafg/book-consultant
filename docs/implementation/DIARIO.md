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

## Handoff ciclo 1 — dopo l'onda 3 — _vuoto_

## Handoff ciclo 2 — dopo l'onda 6 — _vuoto_

## Handoff ciclo 3 — dopo l'onda 9 — _vuoto_

## Handoff ciclo 4 — dopo l'onda 12 — _vuoto_

## Handoff ciclo 5 — dopo l'onda 15 — _vuoto_

## Handoff ciclo 6 — dopo l'onda 18 — _vuoto_
