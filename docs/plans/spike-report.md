# Report spike tecnico M0 — Onda 1

**Data**: 2026-11-27
**Macchina**: Linux (KDE, Wayland con XWayland), Python 3.12.13, Flet 1.1.4, Flutter 3.47.9 riportato da Flet.
**Script**: `spikes/` (usa-e-getta, non fanno parte dell'app).
**Esito complessivo**: **GO**, con cinque decisioni vincolanti per le ondate successive.

---

## 1. Editor a blocchi: 20 sezioni × 50 blocchi

Due configurazioni, misurate con `spikes/editor_probe.py`:

| Metrica | Realistico (1 sezione espansa, 51 campi) | Peggiore (20 sezioni espansa, 1001 campi) | Soglia |
|---|---:|---:|---:|
| Costruzione albero Python | 47–55 ms | 191–204 ms | — |
| `main` → primo `page.update()` | 83–92 ms | 247–255 ms | < 300 ms ✅ |
| Patch di un blocco (mediana) | 0,18 ms | 0,09 ms | < 100 ms ✅ |
| Round-trip `focus()` client | 1,99–2,63 ms | **121–246 ms** | < 100 ms ❌ |
| Espansione di una sezione (+50 blocchi) | 16–29 ms | — | — |
| Primo frame percepito (client pronto) | ~2,2–2,6 s | ~2,4–2,8 s | — |

**Lettura**: il collo di bottiglia non è Python né il patch: è il numero di controlli vivi nel client. Con 51 campi l'interazione è immediata (~2 ms di round-trip); con 1001 campi il client satura e il round-trip supera la soglia di digitazione (121–246 ms). Il primo frame è dominato dall'avvio del client Flutter (~1,5–2 s), non dall'albero dei controlli.

**Decisioni**:

1. **Rendering lazy obbligatorio**: si costruiscono solo i blocchi delle sezioni espanse. Una sezione collassata è un controllo leggero con titolo e conteggio blocchi.
2. **Tetto ai blocchi renderizzati per sezione**: oltre ~100 blocchi visibili si virtualizza o si pagina (“mostra altri 50”). 1000 campi simultanei sono esclusi.
3. Il patch per blocco è economico: si aggiorna **solo il controllo attivo**, mai l'intera sezione a ogni tasto.

**Limite della misura**: la latenza end-to-end di digitazione non è stata misurata con input sintetico. `xdotool` su Wayland/XWayland non è affidabile e rischia di scrivere in altre finestre; l'automazione è stata rimossa. Il round-trip `focus()` è il proxy usato. Va rifinita con una misura manuale in M3, quando l'editor esiste.

## 2. Markdown, immagini, dialog, selezione

`spikes/assets_probe.py`, verificato a schermo (screenshot `/tmp/opencode/assets_probe*.png`):

| Funzione | Esito |
|---|---|
| `ft.Markdown` con heading, grassetto, corsivo, codice, link | ✅ |
| Immagine `figura.png` da `assets_dir` | ✅ caricata e ridimensionata |
| Tabelle GFM | ✅ |
| Blocco codice con sorgente Mermaid | ✅ mostrato come testo (atteso: manca il renderer) |
| `AlertDialog` con 200 righe, scroll | ✅ |
| `TextField.selection` programmatica + `on_selection_change` | ✅ evento con `selected_text` e `selection` |
| Chiusura/dialog con azione | ✅ |

Nota: la selezione è per campo. La selezione di testo **attraverso blocchi diversi** non è supportata da Flet; resta valida la selezione di blocchi interi (intervallo di blocchi), come previsto dal piano.

## 3. Snapshot di un documento di 300 pagine

`spikes/snapshot_bench.py`, documento sintetico con 30 sezioni, 930 blocchi (paragrafi, tabelle, immagini):

| Metrica | Valore | Soglia |
|---|---:|---:|
| JSON non compresso | 302.912 byte (296 KB) | — |
| zlib livello 6 | **41.117 byte (40 KB)** | < 1 MB ✅ |
| Rapporto di compressione | 7,4× | — |
| Codifica (JSON+zlib, mediana) | 15,1 ms | — |
| Decodifica (zlib+JSON, mediana) | 1,8 ms | — |
| Scrittura/lettura BLOB SQLite (WAL) | 0,03 ms lettura, 1,7 ms decodifica | < 500 ms ✅ |

**Decisione**: snapshot JSON+zlib nel BLOB SQLite è la scelta giusta; nessun bisogno di formati binari custom. Con 300 pagine la revisione pesa ~40 KB: la retention può permettersi centinaia di revisioni. Test automatici in `tests/test_snapshot_bench.py` (5 test verdi).

## 4. Import: `markitdown` + `pypdf`

Tre documenti reali (due PDF scientifici, un DOCX di ~33.000 caratteri):

| Documento | Tempo | Caratteri | Parole | Heading markdown | Tabelle markdown |
|---|---:|---:|---:|---:|---:|
| PDF A (7 pagine) | 1,5 s | 31.095 | 4.381 | 0 | 0 |
| PDF B (11 pagine) | 6,4 s | 66.460 | 9.991 | 0 | 39 |
| DOCX | 0,37 s | 32.865 | 4.436 | **16** | 6 |

- **PDF**: estrazione testo ottima (4.200–5.700 caratteri/pagina, 0 pagine vuote, nessun OCR necessario). Ma `markitdown` **non produce heading**: il testo arriva piatto. L'euristica “riga corta in maiuscolo / numerata” ha prodotto 6 candidati su 7 pagine (accettabile) e **125 su 11 pagine** (inaccettabile: sovra-rilevamento).
- **DOCX**: mammoth produce heading e tabelle markdown correttamente. Import DOCX pronto.
- Un terzo DOCX di prova conteneva solo un'immagine di copertina: 0 caratteri. Non è un bug; l'import deve segnalare “documento senza testo estraibile”.

**Decisioni**:

1. M4 importa i PDF come **testo paginato** con citazioni di pagina, senza fingere una struttura che non c'è.
2. Il rilevamento heading dei PDF usa i **font/coordinate** (`pdfplumber` o `pdfminer.six` layout), non euristiche su maiuscole; se non è affidabile, il PDF entra come testo piatto e l'Integratore propone la struttura.
3. I PDF scansionati restano marcati `needs_ocr`; nessun OCR in v1.
4. DOCX via mammoth (già in `markitdown[docx]`); nessuna dipendenza aggiuntiva.

## 5. Protocollo JSON su OpenRouter

`spikes/llm_protocol_probe.py`, 20 richieste reali a `meta/muse-spark-1.3-contributor` con structured outputs:

| Metrica | Valore | Soglia |
|---|---:|---:|
| HTTP 200 | 20/20 | — |
| JSON valido al primo colpo | **20/20 (100%)** | ≥ 90% ✅ |
| Latenza mediana | 7,8 s | — |
| Latenza p95 | 13,3 s | — |
| Token totali | 25.208 | — |
| Token di reasoning (mediana) | 553 per risposta | — |
| Costo totale delle 20 chiamate | **$0,0043** | — |

Due scoperte operative:

1. **Lo schema strict di Meta richiede `additionalProperties: false` su ogni oggetto.** Un oggetto libero `args: {}` viene rifiutato con HTTP 400 (`'additionalProperties' is required to be supplied and to be false`). Soluzione adottata: `actions[].args_json` è una **stringa** JSON, validata e deserializzata dall'app. Il protocollo diventa:
   ```json
   {"reply_markdown": "…", "actions": [{"tool": "proposal.rewrite", "args_json": "{\"section_id\":\"s1\"}"}], "done": true}
   ```
2. **È un modello di reasoning.** Con `max_tokens: 700` tutti i token sono finiti nel reasoning (698) e `content` è tornato `null` con `finish_reason: length`. Servono `max_tokens` ≥ 3000 e `reasoning.effort: "low"` per le operazioni routinarie; il budget contesto deve includere i token di reasoning.

**Decisioni**:

1. Protocollo con `args_json` stringa; schema strict; validazione applicativa e un solo repair.
2. `max_tokens` 3000 di default, `reasoning.effort` configurabile (`low` per riformulazioni, `medium/high` per l'Editore).
3. Streaming obbligatorio in chat: 8–13 s senza streaming sono inaccettabili; la UI mostra il ragionamento in modo sintetico e il testo appena arriva.
4. Costo trascurabile ($0,0002 per risposta media): il budget non è un vincolo, la latenza sì.

## 6. Diagrammi

| Motore | Stato | Misura |
|---|---|---|
| Graphviz `dot` 14.1.2 | presente | SVG in 33,6 ms, 4.236 byte, SVG valido |
| `mmdc` | assente | — |
| Node / npm / npx | presenti (v24.18.0, via nvm) | — |
| Chrome | `/usr/bin/google-chrome` | — |

**Decisione**: `dot` è un fallback valido e immediato. `mmdc` resta il primario e va installato in M9 (`npm install --prefix ~/.local/share/book-consultant/tools @mermaid-js/mermaid-cli`) con Chrome di sistema. Fino ad allora i blocchi Mermaid si mostrano come sorgente, senza degradare a immagine.

---

## Go / no-go

**GO.** Nessuna soglia critica è violata nelle condizioni realistiche; l'unica failure (round-trip con 1001 campi) conferma la scelta di progetto già prevista: rendering lazy e tetto ai blocchi.

### Vincoli che passano alle ondate successive

| # | Decisione | Onda |
|---|---|---|
| 1 | Solo sezioni espanse renderizzate; max ~100 blocchi vivi per sezione | 6 (M3a) |
| 2 | Patch del solo blocco attivo; nessun rebuild di sezione per tasto | 6–7 |
| 3 | Snapshot JSON+zlib in SQLite; retention a centinaia di revisioni | 4 (M2b) |
| 4 | PDF = testo paginato + heading da font/coordinate; DOCX via mammoth | 9 (M4) |
| 5 | Protocollo `args_json` stringa, schema strict, `max_tokens` 3000, streaming | 10–11 (M5) |
| 6 | `mmdc` da installare in M9; `dot` già disponibile | 17 (M9b) |

### Rischi residui

- **Latenza del modello**: 8–13 s per risposta. Mitigazione: streaming, indicatore di attività, richieste piccole e contesto mirato. Da rivalutare dopo M5 con prompt reali.
- **Heading PDF**: senza font/coordinate la struttura è piatta. Mitigazione: `pdfplumber` in M4 e proposta di struttura dell'Integratore.
- **Digitazione non misurata end-to-end**: da verificare manualmente in M3 con l'editor reale.
- **Avvio client ~2 s**: accettabile per un'app desktop; non è first paint dell'editor.
