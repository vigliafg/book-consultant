# Mockup interfaccia — Book Consultant

Mockup statico e navigabile dell'interfaccia desktop. **Non è l'app reale**: serve a validare layout, gerarchia visiva e flusso prima di scrivere il codice Flet.

## Aprire il mockup

Apri `ui-mockup.html` nel browser (doppio clic, oppure trascinalo in una scheda). È un file unico, senza dipendenze esterne.

La tela è fissa **1440×900** e viene scalata per entrare nella finestra, così il layout resta quello progettato anche su schermi piccoli.

## Cosa si può provare

- Selezionare una sezione cliccando il titolo (barra oro a sinistra); collassare/espandere con il chevron.
- Usare **⊟ Collassa tutto**, **⊞ Espandi tutto** e **Focus sezione** nella toolbar.
- Passare tra **Indice**, **Sorgenti**, **Sessioni**.
- Selezionare un blocco (evidenziazione oro) e usare la barra di contesto in basso.
- Cambiare personalità nella chat (Ricercatore, Integratore, Rifinitore, Illustratore, Editore).
- Passare tra i dock **Chat / Anteprima / Brain** in alto a destra.
- Aprire l'**Anteprima** dal dock (pannello) o dal pulsante in topbar (popup full-screen).
- Collassare il dock con **»** e riaprirlo con **‹ Chat**.
- Applicare o rifiutare la proposta di riscrittura.
- Alternare tema scuro/chiaro con l'icona sole in alto a destra.

## Schermate

- `ui-mockup-overview-dark.jpg` — vista generale, tema scuro.
- `ui-mockup-overview-light.jpg` — vista generale, tema chiaro.
- `ui-mockup-dock-preview.jpg` — anteprima nel dock destro.
- `ui-mockup-dock-brain.jpg` — Second Brain (JSON) nel dock destro.
- `ui-mockup-chat-collapsed.jpg` — dock chiuso, editor a tutta larghezza.
- `ui-mockup-preview-page.jpg` — popup anteprima pagina impaginata.
- `ui-mockup-popup-diagram.jpg` — popup diagramma (sorgente Mermaid).

## Rapporto con il piano

Il mockup anticipa le scelte di `docs/plans/2026-11-27-book-consultant.md`:

- rail verticale con selezione blocchi, immagini, tabelle, diagrammi;
- pannello sinistro Indice/Sorgenti/Sessioni;
- editor a sezioni collassabili con stato di salvataggio e revisione;
- chat a cinque personalità con proposte da approvare;
- popup in-app per anteprima, immagini e diagrammi (non finestre OS separate).

Le schermate sono solo di riferimento: colori, spaziature e contenuti verranno rifiniti in M3/M7/M10.
