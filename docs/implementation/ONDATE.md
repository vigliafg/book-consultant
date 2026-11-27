# Implementazione a ondate

Il piano completo resta in [`docs/plans/2026-11-27-book-consultant.md`](../plans/2026-11-27-book-consultant.md). Questo documento definisce **come** lo implementiamo: 18 ondate raggruppate in 6 cicli da 3. Ogni ciclo termina con un **handoff** e una **compattazione del contesto**.

## Regole

1. **Una ondata = un risultato verificabile.** Non si passa alla successiva finché i test e la verifica dell'ondata non sono verdi.
2. **Ogni ondata finisce con**: codice, test, aggiornamento di [`DIARIO.md`](DIARIO.md) e [`STATO.md`](STATO.md), commit e push.
3. **Ogni 3 ondate**: handoff, stop, compattazione del contesto da parte dell'utente; poi si riparte leggendo `ONDATE.md`, `STATO.md` e le ultime voci del diario.
4. **Nessun segreto** in codice, test, diario o repository. La chiave OpenRouter resta in `~/openr.txt` o nel keyring.
5. **Le ondate non si accavallano.** Se una ondata è troppo grande, si divide in `Na`/`Nb` senza cambiare i confini dei cicli.
6. **Il diario è cronologico**, lo stato è la fotografia corrente. In caso di dubbio, vince `STATO.md`.

## Mappa delle ondate

| # | Ciclo | Milestone | Obiettivo | Verifica principale | Dipende da |
|---|---|---|---|---|---|
| 1 | 1 | M0 | Spike tecnico: editor 20×50, asset Markdown, snapshot 300 pp, import probe, protocollo JSON, `mmdc` | Report con numeri e go/no-go | — |
| 2 | 1 | M1 | Scaffolding: `pyproject.toml`, shell Flet, tema, schema SQLite, repository, `check_env`, `AGENTS.md` | App si apre, test schema verdi | 1 |
| 3 | 1 | M2a | Modello dati + repository tipizzato + test CRUD | Test modello/DB verdi | 2 |
| 4 | 2 | M2b | Versioning: flush 1,5 s, snapshot zlib, checkpoint, restore, retention | Crash test + restore + benchmark | 3 |
| 5 | 2 | M2c | Second Brain: outline, FTS5, context builder, `brain.json` | Ricerca e dump JSON validi | 4 |
| 6 | 2 | M3a | Editor shell: sezioni collassabili, blocchi lazy, selezione blocchi | Editing e collapse persistenti | 5 |
| 7 | 3 | M3b | Editor UX: toolbar, focus, collassa/espandi tutto, indice, segnalibri, autosave UI | Checklist UI + test servizi | 6 |
| 8 | 3 | M3c | `EditorContext`: cursore, selezione, focus/blur, blocchi/sezioni, precondizioni | Test contesto e chip UI | 7 |
| 9 | 3 | M4 | Import: markitdown, PDF paginato, sorgenti, dialogo, fixture | 3 documenti reali + test | 8 |
| 10 | 4 | M5a | Gateway OpenRouter: chiave, streaming, structured outputs, errori | Fake provider + smoke OpenRouter | 9 |
| 11 | 4 | M5b | Orchestrator: protocollo JSON, sessioni, budget contesto, proposta base | Test protocollo + proposta obsoleta | 10 |
| 12 | 4 | M6a | Agenti base: tool registry, permessi, proposta/applica/rifiuta | Conversazioni scriptate | 11 |
| 13 | 5 | M6b | Cinque personalità: Ricercatore (fonti), Integratore, Rifinitore, Illustratore (tabelle/diagrammi), Editore | Matrice permessi + 5 scenari | 12 |
| 14 | 5 | M7 | Chat UI: streaming, selettore agente, card proposte, popup, sessioni | `flet test` smoke + checklist | 13 |
| 15 | 5 | M8 | Export: blocks→MD, DOCX/PDF/EPUB/HTML, preflight, anteprima | Golden file + apertura output | 14 |
| 16 | 6 | M9a | Ricerca web, note in Sorgenti, citazioni PDF, SSRF | Test sicurezza + nota con 3 citazioni | 15 |
| 17 | 6 | M9b | Immagini Nano Banana, Mermaid `mmdc`/`dot`, controlli globali Editore | Generazione + editing + fallback | 16 |
| 18 | 6 | M10 | Hardening: retention UI, backup, logging, packaging, documentazione | Installazione pulita + checklist finale | 17 |

**Totale: 18 ondate, 6 cicli.** Le ondate 1–15 portano alla verticale completa; 16–18 completano ricerca/immagini e release.

**Avanzamento**: onda 1 (M0) completata il 2026-11-27 — vedi [`spike-report.md`](../plans/spike-report.md). Prossima: onda 2 (M1).

## Handoff e compattazione

Alla fine delle ondate **3, 6, 9, 12, 15, 18**:

1. Aggiornare `STATO.md` con: ultima ondata completata, test, file toccati, decisioni, rischi aperti, prossima ondata.
2. Aggiungere al `DIARIO.md` una voce **“Handoff ciclo N”** con un riepilogo di massimo una pagina.
3. Commit e push.
4. Messaggio all'utente: `Ciclo N completo. Pronto per la compattazione.`
5. Stop. Dopo la compattazione si riparte leggendo, in quest'ordine: `ONDATE.md`, `STATO.md`, le ultime due voci del diario; poi `git status`, `pytest -q`, e si annuncia la prossima ondata.

## Ripresa dopo la compattazione

La prima azione dopo la compattazione non è scrivere codice, ma:

```bash
cd /home/vigliafg/Documenti/GitHub/book-consultant
source .venv/bin/activate
git status -sb
pytest -q
```

Poi si legge `STATO.md` e si conferma all'utente: “Riprendo dall'onda N: <obiettivo>”. Se il repository non è pulito o i test non sono verdi, si risolve prima di iniziare.

## Criteri di blocco

- Test rossi o regressione: stop, fix prima di proseguire.
- Decisione architetturale non prevista: stop, chiedere all'utente.
- Dipendenza esterna mancante (Pandoc, LaTeX, Chrome, credito OpenRouter): stop, riportare e proporre alternative.
- Rischio di perdita dati: stop immediato, il versioning viene prima delle feature.

## Prima ondata (dettaglio)

**Onda 1 — Spike tecnico (M0).** Non produce l'app, produce le misure che ci dicono se l'architettura regge.

- editor: 20 sezioni × 50 blocchi, first paint e latenza di digitazione;
- Markdown con immagini da `assets_dir`;
- dialog scrollabili e selezione `TextField`/`CodeEditor`;
- snapshot di un documento di 300 pagine: dimensione compressa, restore, DB;
- `markitdown` su 3 PDF/DOCX reali, qualità heading;
- 20 risposte JSON su `meta/muse-spark-1.3-contributor` con structured outputs;
- rendering Mermaid: `mmdc` se disponibile, `dot` come fallback;
- report in `docs/plans/spike-report.md` con go/no-go.

Soglie: first paint <300 ms, digitazione <100 ms, snapshot <1 MB, restore <500 ms, ≥90% JSON validi al primo colpo, estrazione accettabile su 2/3 documenti.

Se una soglia non è rispettata, l'onda 1 non è “fallita”: produce una decisione motivata (es. modalità “una sezione alla volta”) da registrare nel diario prima dell'onda 2.
