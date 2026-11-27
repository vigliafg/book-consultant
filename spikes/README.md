# Spike M0

Script usa-e-getta dell'onda 1. Non sono codice applicativo: misurano l'architettura prima di costruirla. I risultati sono in [`docs/plans/spike-report.md`](../docs/plans/spike-report.md).

| Script | Cosa misura |
|---|---|
| `snapshot_bench.py` | Documento sintetico 300 pagine: JSON+zlib, restore, SQLite |
| `import_probe.py` | `markitdown` + `pypdf` su PDF/DOCX reali |
| `llm_protocol_probe.py` | 20 risposte JSON su OpenRouter con structured outputs |
| `diagram_probe.py` | Graphviz `dot`, `mmdc`, Node, Chrome |
| `editor_probe.py` | Rendering 20 sezioni × 50 blocchi, patch, round-trip |
| `assets_probe.py` | Markdown con immagine, dialog scrollabile, selezione |
| `run_editor_probe.sh` | Avvia `editor_probe.py` e stampa il JSON |

```bash
source .venv/bin/activate

python -m spikes.snapshot_bench
python -m spikes.import_probe file1.pdf file2.pdf file3.docx
python -m spikes.llm_protocol_probe --calls 20
python -m spikes.diagram_probe
./spikes/run_editor_probe.sh realistic
./spikes/run_editor_probe.sh worst

flet run spikes/assets_probe.py            # PROBE_DIALOG=1 apre il dialog
```

I risultati di esecuzione finiscono in `spikes/results/` (ignorata da git: può contenere testo di documenti personali). `spikes/assets/figura.png` è un asset sintetico per la prova Markdown.

La latenza di digitazione end-to-end non è automatizzata: `xdotool` non è affidabile su Wayland e rischia di scrivere in altre finestre. Va misurata a mano in M3.
