#!/usr/bin/env python3
"""Controlla l'ambiente di Book Consultant.

Uso:
    python tools/check_env.py
    python tools/check_env.py --json
    python tools/check_env.py --strict
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from book_consultant.env_check import (  # noqa: E402
    as_json,
    collect_environment,
    format_table,
    hard_failures,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="output JSON")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="esce con errore anche per le dipendenze opzionali mancanti",
    )
    args = parser.parse_args()

    checks = collect_environment()
    if args.json:
        print(json.dumps(as_json(checks), ensure_ascii=False, indent=2))
    else:
        print(format_table(checks))

    fatal = hard_failures(checks)
    if fatal:
        return 2
    if args.strict and any(check.status != "ok" for check in checks):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
