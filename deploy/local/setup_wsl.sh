#!/usr/bin/env bash
# One-time setup of the local GPU model servers inside WSL Ubuntu.  Run it yourself:
#   wsl -d Ubuntu
#   bash /mnt/d/technical-document-ai/technical_mvp/deploy/local/setup_wsl.sh
# Installs (all inside WSL, nothing on Windows):
#   * apt: libgl1 libglib2.0-0 libgomp1 build-essential   (asks for your Ubuntu password)
#   * uv (Astral's official installer) + a private Python 3.12 (Ubuntu's 3.14 is too new for Paddle 3.2.2)
#   * two venvs in ~/techdoc-venvs: parser (GPU Paddle) and translator (torch) -- they cannot share one process
#   * the PP-StructureV3 model weights (~1-2 GB download into ~/.paddlex)
# Disk: roughly 10-15 GB.  Pins follow CLAUDE.md / configs/pipeline.json.
set -euo pipefail
REPO=/mnt/d/technical-document-ai/technical_mvp
VENVS=$HOME/techdoc-venvs
PADDLE_INDEX=https://www.paddlepaddle.org.cn/packages/stable/cu126/

# a stalled download fails after 120 s and is retried instead of hanging (seen: torch wheel stuck at ~34 KB/s)
export UV_HTTP_TIMEOUT=120 UV_HTTP_RETRIES=5
APT_PKGS="libgl1 libglib2.0-0 libgomp1 build-essential"
# Ubuntu 24.04+ ships GLib as libglib2.0-0t64 (libglib2.0-0 is only a virtual name there)
if dpkg -s libgl1 libgomp1 build-essential >/dev/null 2>&1 && \
   { dpkg -s libglib2.0-0 >/dev/null 2>&1 || dpkg -s libglib2.0-0t64 >/dev/null 2>&1; }; then
  echo "== apt packages already installed"
else
  echo "== apt packages (OpenCV runtime libs, compiler for IndicTransToolkit)"
  sudo apt-get update -q
  sudo apt-get install -y -q $APT_PKGS
fi

if ! command -v uv >/dev/null && [ ! -x "$HOME/.local/bin/uv" ]; then
  echo "== uv (https://docs.astral.sh/uv/getting-started/installation/)"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH=$HOME/.local/bin:$PATH
uv python install 3.12

echo "== parser venv (paddlepaddle-gpu 3.2.2 cu126 + paddleocr 3.8.0)"
[ -x "$VENVS/parser/bin/python" ] || uv venv --python 3.12 "$VENVS/parser"
VIRTUAL_ENV=$VENVS/parser uv pip install --index-url "$PADDLE_INDEX" "paddlepaddle-gpu==3.2.2"
VIRTUAL_ENV=$VENVS/parser uv pip install "paddleocr[doc-parser]==3.8.0" "pydantic>=2.6" "fastapi>=0.115" uvicorn python-multipart
# the parser never uses torch; one pulled in indirectly would clash with Paddle's NCCL
VIRTUAL_ENV=$VENVS/parser uv pip uninstall torch torchvision torchaudio 2>/dev/null || true

echo "== translator venv (torch + transformers 4.53.2 + IndicTransToolkit 1.1.1)"
[ -x "$VENVS/translator/bin/python" ] || uv venv --python 3.12 "$VENVS/translator"
VIRTUAL_ENV=$VENVS/translator uv pip install "torch==2.7.1" "transformers==4.53.2" "IndicTransToolkit==1.1.1" \
  sentencepiece sacremoses "pydantic>=2.6" pillow "fastapi>=0.115" uvicorn python-multipart httpx

echo "== download PP-StructureV3 weights"
cd "$REPO"
PADDLE_PDX_MODEL_SOURCE=huggingface PYTHONPATH=src "$VENVS/parser/bin/python" - <<'EOF'
from paddleocr import PPStructureV3
from techdoc.pipeline import PARSER_DEFAULTS
PPStructureV3(device="cpu", **PARSER_DEFAULTS)
print("parser weights ready")
EOF

echo "== GPU check"
"$VENVS/parser/bin/python" -c "import paddle; print('paddle', paddle.__version__, 'cuda:', paddle.device.is_compiled_with_cuda()); paddle.utils.run_check()"
"$VENVS/translator/bin/python" -c "import torch; print('torch', torch.__version__, 'cuda:', torch.cuda.is_available())"
echo "setup done -- next: bash $REPO/deploy/local/start_wsl.sh"
