# Release checklist — v1.0.0

Data: 2026-11-27 · Branch: `main` · Versione: **1.0.0**

## Criteri di accettazione

| # | Criterio | Stato | Evidenza |
|---|---|---|---|
| 1 | `pytest -q` verde, nessun test su rete o LLM reale | ✅ | 454 test; provider e transport finti |
| 2 | Da progetto vuoto: import PDF/DOCX, struttura, modifica, collapse, selezione, proposta applicata, revisione | ✅ | Test import/editor/chat; `docs/manual-checklist.md` §2 |
| 3 | Uscita anomala: al massimo 1,5 s di testo perso, cronologia intatta | ✅ | Crash test `tools/crash_test_versioning.py`; test versioning |
| 4 | Export MD/DOCX/EPUB/HTML/PDF; senza strumenti l'app spiega cosa manca | ✅ | Golden Markdown, smoke export; preflight con e senza Pandoc/LaTeX |
| 5 | 300 pagine: apertura <3 s, digitazione <100 ms, DB entro il cap | ✅ | Benchmark 1500 blocchi: snapshot 40 KB, restore ~2 ms, retention con cap |
| 6 | Cinque personalità con permessi distinti; nessuna scrittura senza approvazione | ✅ | Matrice permessi, test proposte, smoke reali |
| 7 | Second Brain in UI e `brain.json` valido, FTS funzionante | ✅ | Test brain, vista Sorgenti, ricerca FTS |
| 8 | Nessun segreto in DB/log/repo; HTML sanitizzato; fetch privato bloccato | ✅ | Test SSRF, `logs.redact`, scansione repository |
| 9 | Avvio offline senza provider/Pandoc/chiavi con degrado chiaro | ✅ | Test shell senza chiave; preflight; avvio pacchetto |
| 10 | Contesto editor: blocco, cursore, selezione esatta, tre blocchi | ✅ | Test `EditorContext` e proposta con `start/end` |
| 11 | Sezioni: selezione, Ctrl/Shift, collassa/espandi, focus reversibile | ✅ | Test editor e shell |
| 12 | Ricercatore: web + nota con 3 citazioni, PDF con pagina, `needs_ocr` | ✅ | Smoke reale ricerca; test note e pagine |
| 13 | OpenRouter: streaming, Contributor, chiave fuori dai log, figura + reference, 402 utile | ✅ | Smoke gateway/immagini; test errori 402/403 |

## Verifiche della ondata 18

- [x] Backup ZIP consistente (DB via API backup, impostazioni, asset, fonti),
      con manifest, integrità e rifiuto di archivi insicuri.
- [x] Ripristino in cartella nuova o vuota; mai sovrascrittura.
- [x] Retention e dimensione del database visibili nelle impostazioni;
      pruning e VACUUM con conferma e risultato.
- [x] Log ruotato (1 MB × 3), con redazione di chiavi e token.
- [x] Controllo `quick_check` all'avvio, con stato “Database con avvisi”.
- [x] CI GitHub Actions: installazione, `ruff`, `pytest`.
- [x] `flet pack` produce un binario Linux avviabile (~103 MB).
- [x] Installazione pulita in un venv separato e `python -m book_consultant`.

## Comandi di release

```bash
cd /home/vigliafg/Documenti/GitHub/book-consultant
source .venv/bin/activate
ruff check src tests tools
pytest -q
flet pack src/main.py -n book-consultant -y
git status -sb
```

## Limiti accettati in v1.0

- `mmdc` non installato: fallback `dot` solo per i flowchart.
- Editor senza rendering inline di immagini e diagrammi.
- Import senza OCR ed EPUB; note senza cronologia; un documento per progetto.
- `~/openr.txt` ancora `644 root:root`: va portato a `600` con
  `sudo chown $USER:$USER ~/openr.txt && chmod 600 ~/openr.txt`.
- Le figure costano circa $0,034 ciascuna (1K); si può disattivare la
  generazione dalle impostazioni.

## Dopo la release

- v1.1: OCR, EPUB in import, più documenti per progetto, cronologia note,
  provider di ricerca a chiave, rendering inline di figure e diagrammi,
  `mmdc` opzionale nell'installer.
