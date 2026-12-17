#!/usr/bin/env bash
# Stop the local model servers started by start_wsl.sh (by their saved PIDs only).
LOGS=$HOME/techdoc-logs
for n in parser translator; do
  if [ -f "$LOGS/$n.pid" ]; then kill "$(cat "$LOGS/$n.pid")" 2>/dev/null && echo "stopped $n"; rm -f "$LOGS/$n.pid"; fi
done
