"""Sonda del protocollo JSON su OpenRouter (20 chiamate reali).

Verifica auth, modello, structured outputs, latenza e validità del protocollo
`{"reply_markdown", "actions", "done"}`. La chiave viene letta da ambiente,
`~/openr.txt` o keyring e non viene mai stampata.

Uso:
    python -m spikes.llm_protocol_probe [--calls 20] [--model ...]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import time
from pathlib import Path
from typing import Any

import httpx

BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "meta/muse-spark-1.3-contributor"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "reply_markdown": {"type": "string"},
        "actions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "tool": {"type": "string"},
                    "args_json": {
                        "type": "string",
                        "description": "Oggetto JSON serializzato con gli argomenti del tool.",
                    },
                },
                "required": ["tool", "args_json"],
                "additionalProperties": False,
            },
        },
        "done": {"type": "boolean"},
    },
    "required": ["reply_markdown", "actions", "done"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """Sei il motore di Book Consultant, un assistente alla stesura di libri.
Rispondi SEMPRE e SOLO con un oggetto JSON conforme allo schema:
- reply_markdown: testo per l'autore, in italiano, markdown.
- actions: elenco di azioni proposte; ogni azione ha "tool" e "args_json".
  "args_json" è una STRINGA contenente un oggetto JSON con gli argomenti del tool
  (es. "{\"section_id\": \"s1\"}"), non un oggetto annidato.
  Tool disponibili: proposal.rewrite, proposal.outline, proposal.expand,
  proposal.simplify, proposal.table, proposal.diagram, research.web.
  Se non proponi modifiche, usa [].
- done: true se la richiesta è conclusa, false se attendi chiarimenti.
Non inventare citazioni. Se mancano informazioni, chiedile in reply_markdown."""

PROMPTS = [
    "Semplifica questo paragrafo: «La complessità del processo di revisione richiede una pianificazione iterativa delle attività editoriali.»",
    "Proponi una scaletta in 5 capitoli per un saggio sulla storia della stampa.",
    "Espandi questa frase in un paragrafo: «Il versioning è la memoria del libro.»",
    "Crea una tabella con 3 colonne per confrontare DOCX, PDF ed EPUB.",
    "Proponi un diagramma Mermaid che descriva il flusso import → struttura → revisione → export.",
    "Riscrivi in tono più formale: «Il capitolo fa un po' schifo, va rifatto.»",
    "Ho un testo di 40.000 parole sul Rinascimento: da dove inizio a strutturarlo?",
    "Trasforma questi appunti in una sezione ordinata: idee sparse su editoria, IA e diritti.",
    "Proponi tre titoli per un capitolo sull'impaginazione tipografica.",
    "Riduci questo estratto a tre punti elenco: «La revisione live deve essere durevole, rapida e reversibile; ogni modifica va versionata; il ripristino non deve distruggere la cronologia.»",
    "Crea una tabella di confronto tra Mermaid e Graphviz per i diagrammi di un libro tecnico.",
    "Scrivi un abstract di 150 parole per un capitolo sull'import di PDF scansionati.",
    "Semplifica e accorcia: «Al fine di consentire all'utente di poter effettuare la selezione dei blocchi, si rende necessaria l'implementazione di una barra laterale verticale.»",
    "Proponi una struttura di sezioni per un manuale pratico di 10 capitoli sulla fotografia analogica.",
    "Individua i possibili problemi di coerenza in un libro con 5 personalità AI che propongono modifiche.",
    "Scrivi una didascalia per una figura che mostra l'architettura a ondate del progetto.",
    "Proponi un esperimento per misurare la latenza di digitazione in un editor a blocchi.",
    "Riassumi in 5 righe il concetto di Second Brain applicato alla scrittura.",
    "Crea un diagramma di flusso per la gestione di una proposta accettata, rifiutata o obsoleta.",
    "Dimmi cosa manca per esportare in EPUB un libro con tabelle, immagini e diagrammi.",
]


def load_api_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if key:
        return key
    key_path = Path.home() / "openr.txt"
    if key_path.exists():
        key = key_path.read_text(encoding="utf-8").strip()
        if key:
            return key
    try:
        import keyring

        key = keyring.get_password("book-consultant", "openrouter") or ""
        if key.strip():
            return key.strip()
    except Exception:
        pass
    raise SystemExit(
        "Chiave OpenRouter assente: imposta OPENROUTER_API_KEY, ~/openr.txt o keyring."
    )


def validate_reply(payload: Any) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not isinstance(payload, dict):
        return False, ["risposta non è un oggetto JSON"]
    for field in ("reply_markdown", "actions", "done"):
        if field not in payload:
            errors.append(f"campo mancante: {field}")
    if "reply_markdown" in payload and not isinstance(payload["reply_markdown"], str):
        errors.append("reply_markdown non è stringa")
    if "done" in payload and not isinstance(payload["done"], bool):
        errors.append("done non è booleano")
    actions = payload.get("actions")
    if actions is not None:
        if not isinstance(actions, list):
            errors.append("actions non è lista")
        else:
            for index, action in enumerate(actions):
                if not isinstance(action, dict):
                    errors.append(f"azione {index} non è oggetto")
                    continue
                if not isinstance(action.get("tool"), str):
                    errors.append(f"azione {index}: tool non stringa")
                args_json = action.get("args_json")
                if not isinstance(args_json, str):
                    errors.append(f"azione {index}: args_json non stringa")
                else:
                    try:
                        parsed = json.loads(args_json)
                    except json.JSONDecodeError:
                        errors.append(f"azione {index}: args_json non è JSON valido")
                    else:
                        if not isinstance(parsed, dict):
                            errors.append(f"azione {index}: args_json non è un oggetto")
    return not errors, errors


async def one_call(
    client: httpx.AsyncClient, key: str, model: str, prompt: str, index: int
) -> dict[str, Any]:
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "max_tokens": 3000,
        "reasoning": {"effort": "low"},
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "assistant_reply", "strict": True, "schema": SCHEMA},
        },
    }
    t0 = time.perf_counter()
    try:
        response = await client.post(
            f"{BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json=body,
        )
        latency_ms = (time.perf_counter() - t0) * 1000
        record: dict[str, Any] = {
            "index": index,
            "status": response.status_code,
            "latency_ms": round(latency_ms, 1),
        }
        if response.status_code != 200:
            record["error"] = response.text[:300]
            return record
        data = response.json()
        content = data["choices"][0]["message"].get("content")
        usage = data.get("usage", {})
        record["usage"] = {
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get(
                "reasoning_tokens"
            ),
            "total_tokens": usage.get("total_tokens"),
            "cost": usage.get("cost"),
        }
        if not content:
            record["valid"] = False
            record["error"] = (
                "content vuoto (finish_reason="
                f"{data['choices'][0].get('finish_reason')}, "
                "probabile esaurimento token nel reasoning)"
            )
            return record
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as exc:
            record["valid"] = False
            record["error"] = f"JSON non parsabile: {exc}"
            record["raw_preview"] = content[:200]
            return record
        valid, errors = validate_reply(payload)
        record["valid"] = valid
        record["schema_errors"] = errors
        record["actions"] = len(payload.get("actions", [])) if isinstance(payload, dict) else 0
        return record
    except Exception as exc:  # pragma: no cover - rete
        return {
            "index": index,
            "status": None,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "error": f"{type(exc).__name__}: {exc}",
        }


async def run(calls: int, model: str, concurrency: int) -> dict[str, Any]:
    key = load_api_key()
    prompts = (PROMPTS * ((calls // len(PROMPTS)) + 1))[:calls]
    semaphore = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(timeout=120.0) as client:

        async def guarded(index: int, prompt: str) -> dict[str, Any]:
            async with semaphore:
                return await one_call(client, key, model, prompt, index)

        results = await asyncio.gather(
            *(guarded(i, p) for i, p in enumerate(prompts, start=1))
        )

    ok = [r for r in results if r.get("status") == 200]
    valid = [r for r in ok if r.get("valid")]
    latencies = [r["latency_ms"] for r in ok]
    total_tokens = sum((r.get("usage") or {}).get("total_tokens") or 0 for r in ok)
    return {
        "model": model,
        "calls": len(results),
        "http_ok": len(ok),
        "valid_first_try": len(valid),
        "validity_rate": round(len(valid) / max(1, len(results)), 3),
        "latency_ms_median": round(statistics.median(latencies), 1) if latencies else None,
        "latency_ms_p95": (
            round(sorted(latencies)[max(0, int(len(latencies) * 0.95) - 1)], 1)
            if latencies
            else None
        ),
        "total_tokens": total_tokens,
        "threshold_met": len(valid) / max(1, len(results)) >= 0.9,
        "failures": [r for r in results if not r.get("valid")],
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calls", type=int, default=20)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    report = asyncio.run(run(args.calls, args.model, args.concurrency))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
