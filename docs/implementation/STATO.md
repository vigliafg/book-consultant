# Stato dell'implementazione

> Fotografia corrente. Aggiornare alla fine di ogni ondata. Per la cronologia vedi [`DIARIO.md`](DIARIO.md); per il piano [`ONDATE.md`](ONDATE.md).

## Ora

- **Fase**: pre-implementazione conclusa.
- **Ultima ondata completata**: 0 (setup).
- **Prossima ondata**: **1 — Spike tecnico M0** (nessuna feature).
- **Repository**: `https://github.com/vigliafg/book-consultant`, branch `main`.
- **Codice applicativo**: assente. Solo piano, mockup, diario e stato.

## Ambiente

- Python venv: `.venv/` con Python 3.12.13 (ignorato da git).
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
- Diagrammi: `mmdc → dot → figura AI esplicita → sorgente`.
- `flet-webview` escluso: non supporta Linux né Windows.
- Web ricerca: DuckDuckGo default, provider a chiave opzionali, attiva da M9.
- PDF: testo paginato con `pypdf`; niente OCR in v1; PDF scansionati marcati `needs_ocr`.

## Rischi aperti

| Rischio | Stato | Azione |
|---|---|---|
| `~/openr.txt` è `644 root:root` | aperto | `sudo chown $USER:$USER ~/openr.txt && chmod 600 ~/openr.txt` |
| `flet mcp` assente nella CLI 1.1.4 | noto | Non blocca; valutare un server MCP separato solo se serve |
| `mmdc` non installato | noto | Installare in M9 |
| `flet test`/`flet build` non provati | noto | Provare in M10, o prima se serve |
| Contributor: prompt/output usati da Meta | accettato | Avviso UI + switch al modello standard |
| Immagini 1K per la stampa | noto | Modello superiore per singola figura in M9 |

## Comandi

```bash
cd /home/vigliafg/Documenti/GitHub/book-consultant
source .venv/bin/activate
git status -sb
pytest -q

# smoke app (quando esisterà src/main.py)
flet run src/main.py

# ambiente
python tools/check_env.py
```

## Handoff per la compattazione

Dopo la compattazione, leggere in ordine:

1. `docs/implementation/ONDATE.md`
2. `docs/implementation/STATO.md` (questo file)
3. le ultime due voci di `docs/implementation/DIARIO.md`

Poi eseguire `git status -sb` e `pytest -q`. Se tutto è verde, annunciare: **“Riprendo dall'onda 1 — Spike tecnico M0”** e partire. Non serve rileggere tutto il piano: le decisioni sono qui e in `ONDATE.md`.
