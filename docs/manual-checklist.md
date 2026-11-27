# Manuale e checklist di accettazione

Flusso completo dell'autrice, con i controlli da fare a mano. I test
automatici coprono il motore; qui si verifica il prodotto.

## 0. Installazione pulita

```bash
cd /home/vigliafg/Documenti/GitHub/book-consultant
uv venv --python 3.12 /tmp/opencode/bc-clean
source /tmp/opencode/bc-clean/bin/activate
uv pip install -e ".[dev]"
python tools/check_env.py
pytest -q
```

- [ ] L'installazione non chiede chiavi e non tocca i dati reali.
- [ ] `pytest -q` è verde senza display, rete o chiavi.
- [ ] `python -m book_consultant` e `flet run src/main.py` aprono la finestra.

## 1. Avvio offline e senza strumenti esterni

Con `BOOK_CONSULTANT_HOME` su una cartella temporanea, senza chiave
OpenRouter, senza Pandoc e senza LaTeX:

- [ ] L'app si apre e mostra un progetto vuoto o l'ultimo progetto.
- [ ] Un export DOCX/PDF spiega cosa manca e lascia disponibile il Markdown.
- [ ] La chat, senza chiave, mostra un messaggio utile e non perde il lavoro.
- [ ] La ricerca web disattivata risponde “ricerca web disattivata”.

## 2. Verticale editoriale

- [ ] Crea un progetto e rinomina il capitolo.
- [ ] Importa un PDF e un DOCX: la struttura proposta è sensata, la fonte
      compare in **Sorgenti** con hash e stato.
- [ ] Modifica il testo, collassa una sezione, riapri l'app: il collapse resta.
- [ ] Cursore nel blocco 2 a 137: il chip mostra blocco e offset.
- [ ] Seleziona 60 caratteri e chiedi al Rifinitore: la proposta sostituisce
      esattamente quei caratteri; **Applica** aggiorna l'editor.
- [ ] “Collassa tutto”/“Espandi tutto” e “Focus sezione” funzionano e si
      ripristinano.
- [ ] Ctrl+S crea un checkpoint e lo stato mostra revisione e ora.

## 3. Agenti

- [ ] Le cinque personalità sono selezionabili e il cambio è immediato.
- [ ] Il Ricercatore cita le fonti con pagina per i PDF.
- [ ] Con la ricerca web attiva: cerca, legge una pagina, propone una nota con
      almeno 3 citazioni; la nota appare in **Sorgenti** solo dopo **Applica**.
- [ ] L'Illustratore propone tabella e diagramma; il diagramma viene
      renderizzato con `dot` (o resta sorgente con avviso).
- [ ] L'Illustratore propone una figura: dopo **Applica** la figura viene
      generata e salvata in `assets/figures`.
- [ ] L'Editore usa `doc.analyze` e il report elenca problemi con gravità.
- [ ] Nessun agente scrive senza approvazione; una proposta obsoleta è bloccata.

## 4. Export e anteprima

- [ ] Markdown con frontmatter, indice e figure.
- [ ] DOCX, EPUB, HTML e PDF si aprono senza errori; il diagramma è incluso.
- [ ] Senza Pandoc/LaTeX i formati mancanti sono disabilitati e spiegati.
- [ ] Ogni export crea un checkpoint visibile nella cronologia.

## 5. Dati, sicurezza, manutenzione

- [ ] Uscita anomala durante la digitazione: al riavvio si perdono al massimo
      1,5 s di testo e la cronologia è intatta.
- [ ] **Impostazioni → Backup** crea un `.zip` in `exports/`; il ripristino su
      una cartella vuota riapre il progetto.
- [ ] **Impostazioni → Retention** dirada le autosave e dice quante ne restano.
- [ ] **Impostazioni → Compatta** riduce il database senza perdere revisioni.
- [ ] La chiave non compare in `logs/app.log`; il log ruota a 1 MB × 3.
- [ ] Un URL `http://127.0.0.1` viene rifiutato dal fetch web.
- [ ] `brain.json` è valido e la ricerca FTS trova sezione e nota.

## 6. Pacchetto Linux

```bash
source .venv/bin/activate
flet pack src/main.py -n book-consultant -y
BOOK_CONSULTANT_HOME=/tmp/opencode/dist-home ./dist/book-consultant
```

- [ ] `dist/book-consultant` esiste ed è eseguibile (ELF, ~103 MB).
- [ ] Parte con un HOME temporaneo, crea database, log e cartelle dati.
- [ ] `logs/app.log` contiene l'evento di avvio e nessun segreto.

## 7. Release

- [ ] `ruff check src tests tools` pulito.
- [ ] `pytest -q` verde.
- [ ] Versione `1.0.0` in `config.py`, `__init__.py`, `pyproject.toml`.
- [ ] `main` allineato a `origin/main` e `STATO.md` aggiornato.

## Limiti noti di v1.0

- `mmdc` non installato: solo i flowchart vengono convertiti con `dot`.
- L'editor non mostra immagini e diagrammi inline (anteprima ed export sì).
- Import senza OCR e senza EPUB; i PDF scansionati sono marcati `needs_ocr`.
- Un documento primario per progetto; più documenti in v1.1.
- `~/openr.txt` deve essere `600` (oggi è `644 root:root`).
