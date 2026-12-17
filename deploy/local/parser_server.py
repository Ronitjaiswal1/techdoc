"""Local GPU page parser (PP-StructureV3) for the WSL setup.  Runs in the Paddle venv only.

POST /parse  multipart ``file`` (+ ``job_id``) -> application/zip of the parsed page directory
(parsed.json, raw.json, original.png, layout.png, assets/).  Listens on 127.0.0.1 only.
Started by deploy/local/start_wsl.sh; the translator server calls it.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import threading
import zipfile
from pathlib import Path

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import Response

ROOT = Path(__file__).resolve().parents[2]
PP = json.loads((ROOT / "configs" / "pipeline.json").read_text(encoding="utf-8"))["parser"]
DEVICE = os.environ.get("TECHDOC_PARSER_DEVICE", "gpu:0")
os.environ.setdefault("PADDLE_PDX_MODEL_SOURCE", PP.get("model_source", "huggingface"))
os.environ.setdefault("FLAGS_allocator_strategy", "auto_growth")  # take GPU memory as needed (4 GB card)

from techdoc import pipeline  # noqa: E402  (after the env vars above)

engine, versions, init_sec, _ = pipeline.create_parser(DEVICE, PP.get("model_overrides"), benchmark=False)
gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                     capture_output=True, text=True).stdout.strip()
versions["gpu"] = gpu or None
print(f"parser ready on {DEVICE} ({gpu or 'no GPU'}), init {init_sec:.1f}s", flush=True)
lock = threading.Lock()  # one page at a time on a 4 GB GPU
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def zip_dir(d: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(d.rglob("*")):
            if f.is_file() and not f.is_symlink():
                z.write(f, f.relative_to(d).as_posix())
    return buf.getvalue()


@app.get("/health")
def health():
    return {"status": "ok", "device": DEVICE, "gpu": gpu}


@app.post("/parse")
def parse(file: UploadFile = File(...), job_id: str = Form("local")):
    with tempfile.TemporaryDirectory() as tmp, lock:
        src = Path(tmp) / ("input" + (Path(file.filename or "").suffix.lower() or ".png"))
        src.write_bytes(file.file.read())
        out = Path(tmp) / "out"
        pipeline.parse_page(engine, src, out, versions=versions, init_sec=init_sec,
                            min_long_side=PP.get("min_long_side", 1400), order_strategy=PP.get("order_strategy", "parser"),
                            task_id=job_id, gt_dir=out)
        body = zip_dir(out)
    try:  # hand cached GPU memory back: the translator shares this 4 GB card, and a full card makes the
        import paddle  # Windows driver spill CUDA memory to system RAM, which is many times slower
        paddle.device.cuda.empty_cache()
    except Exception:
        pass
    return Response(body, media_type="application/zip")
