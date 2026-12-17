#!/usr/bin/env bash
# Start the two local GPU model servers inside WSL (run after setup_wsl.sh):
#   wsl -d Ubuntu -- bash /mnt/d/technical-document-ai/technical_mvp/deploy/local/start_wsl.sh
# parser on 127.0.0.1:8101, translator (the endpoint the API calls) on 127.0.0.1:8102.
# With networkingMode=mirrored in %USERPROFILE%\.wslconfig, Windows reaches them on 127.0.0.1 too.
# Logs: ~/techdoc-logs/.  Stop: bash .../stop_wsl.sh
set -euo pipefail
REPO=/mnt/d/technical-document-ai/technical_mvp
VENVS=$HOME/techdoc-venvs
LOGS=$HOME/techdoc-logs
mkdir -p "$LOGS"
cd "$REPO/deploy/local"
export PYTHONPATH=$REPO/src PADDLE_PDX_MODEL_SOURCE=huggingface
# WSL's GPU driver libraries (libcuda.so*) live here; Paddle looks for libcuda.so on the library path
export LD_LIBRARY_PATH=/usr/lib/wsl/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
TOKEN_FILE=$REPO/var/local_remote_token.txt
[ -f "$TOKEN_FILE" ] && export TECHDOC_REMOTE_TOKEN=$(cat "$TOKEN_FILE")

nohup "$VENVS/parser/bin/python" -m uvicorn parser_server:app --host 127.0.0.1 --port 8101 > "$LOGS/parser.log" 2>&1 &
echo $! > "$LOGS/parser.pid"
nohup "$VENVS/translator/bin/python" -m uvicorn translator_server:app --host 127.0.0.1 --port 8102 > "$LOGS/translator.log" 2>&1 &
echo $! > "$LOGS/translator.pid"

echo "loading models (first start can take a few minutes)..."
for i in $(seq 1 120); do
  if curl -sf http://127.0.0.1:8101/health >/dev/null && curl -sf -H "Authorization: Bearer ${TECHDOC_REMOTE_TOKEN:-}" \
       http://127.0.0.1:8102/health | grep -q '"ok"'; then
    echo "model servers ready"; /usr/lib/wsl/lib/nvidia-smi --query-gpu=memory.used,memory.total --format=csv; exit 0
  fi
  sleep 5
done
echo "not ready after 10 min -- see $LOGS/parser.log and $LOGS/translator.log"; exit 1
