#!/bin/bash
# Günlük çalışma (launchd her sabah 09:00'da çağırır). Kullanım: scripts/run_daily.sh [snapshot]
cd "$(dirname "$0")/.." || exit 1
MODE="${1:-run}"
LOCK="/tmp/futbol-ajan-$MODE.lock"
if ! mkdir "$LOCK" 2>/dev/null; then echo "$(date) zaten çalışıyor ($MODE)"; exit 0; fi
trap 'rmdir "$LOCK"' EXIT
# İnternet gelene kadar bekle (uykudan yeni uyanmış olabilir), en fazla 5 dk
for i in $(seq 1 30); do /usr/bin/curl -s -m 5 -o /dev/null https://www.google.com && break; sleep 10; done
echo "===== $(date '+%F %T') $MODE ====="
if [ "$MODE" = "snapshot" ]; then
  .venv/bin/python -m src.agent snapshot
else
  .venv/bin/python -m src.agent
fi
echo "===== bitti: $(date '+%T') (kod $?) ====="
