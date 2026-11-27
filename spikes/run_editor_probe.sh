#!/usr/bin/env bash
# Esegue lo spike editor e stampa il risultato JSON.
# La digitazione reale non è automatizzata: xdotool non è affidabile con
# Wayland/XWayland e rischia di scrivere in altre applicazioni.
set -u

cd "$(dirname "$0")/.."
source .venv/bin/activate

MODE="${1:-realistic}"
export PROBE_MODE="$MODE"
export PROBE_RESULT="spikes/results/editor_${MODE}.json"
export PROBE_TYPING_WAIT="${PROBE_TYPING_WAIT:-2}"
rm -f "$PROBE_RESULT"

LOG="/tmp/opencode/editor_probe_${MODE}.log"
mkdir -p /tmp/opencode

export GDK_BACKEND=x11
pkill -x flet 2>/dev/null || true
sleep 0.5

flet run spikes/editor_probe.py > "$LOG" 2>&1 &
PID=$!

for _ in $(seq 1 90); do
  [ -f "$PROBE_RESULT" ] && break
  sleep 0.5
done

kill "$PID" 2>/dev/null || true
pkill -x flet 2>/dev/null || true

if [ -f "$PROBE_RESULT" ]; then
  cat "$PROBE_RESULT"
else
  echo "nessun risultato; log:"
  tail -20 "$LOG"
  exit 1
fi
