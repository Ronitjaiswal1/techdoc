"""Local GPU translation + reconstruction for the WSL setup; the endpoint the API's RemoteProvider calls.
Runs in the torch venv only (GPU Paddle and torch cannot share a process: NCCL clash).

GET  /health      -> {"status": "ok", ...}   (checks the parser server too)
POST /v1/process  multipart ``file`` -> application/zip with result.json and every asset it references
Flow: page -> parser server (/parse) -> techdoc.pipeline.finalize_document here -> zip.
"""
from __future__ import annotations

import hmac
import io
import json
import os
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response

ROOT = Path(__file__).resolve().parents[2]
CONFIG = json.loads((ROOT / "configs" / "pipeline.json").read_text(encoding="utf-8"))
TC = CONFIG["translation"]
MODEL_DIR = Path(os.environ.get("TECHDOC_MODEL_DIR", ROOT / "data" / "indictrans2-en-indic-dist-200m"))
PARSER_URL = os.environ.get("TECHDOC_PARSER_URL", "http://127.0.0.1:8101")
TOKEN = os.environ.get("TECHDOC_REMOTE_TOKEN")  # optional; the API sends it as a bearer token
MAX_BYTES = 15 * 2**20

from techdoc import pipeline  # noqa: E402
from techdoc.translation import IndicTrans2Translator, prefetching_batch  # noqa: E402

info = json.loads((MODEL_DIR / "SNAPSHOT_INFO.json").read_text(encoding="utf-8"))
# Live-demo speed knobs.  The pipeline config (5 beams) is what the Kaggle measurements used; fewer beams
# decode faster at a small quality cost.  BATCH is sentences per GPU call (whole page is batched at once).
BEAMS = int(os.environ.get("TECHDOC_NUM_BEAMS", TC.get("num_beams", 5)))
BATCH = int(os.environ.get("TECHDOC_TRANSLATE_BATCH", 16))
tr = IndicTrans2Translator(str(MODEL_DIR), num_beams=BEAMS, batch_size=BATCH,
                           max_input_tokens=TC.get("max_input_tokens", 256), max_new_tokens=TC.get("max_new_tokens", 256))
meta = {"model": info.get("repo"), "revision": info.get("sha"), "num_beams": BEAMS,
        "device": tr.device, "fp16": tr.fp16}
if os.environ.get("TECHDOC_TRACE_GENERATE"):  # diagnostics: one log line per GPU generate call
    _gen = tr._generate

    def _traced(batch):
        t = time.perf_counter()
        try:
            out = _gen(batch)
            print(f"  generate n={len(batch)} in_chars={max(map(len, batch))} out_chars={max(map(len, out))} "
                  f"{time.perf_counter() - t:.2f}s", flush=True)
            return out
        except Exception as e:
            print(f"  generate n={len(batch)} FAILED {type(e).__name__}: {str(e)[:80]} {time.perf_counter() - t:.2f}s",
                  flush=True)
            raise
    tr._generate = _traced
print(f"translator ready on {tr.device} (fp16={tr.fp16}, beams={BEAMS}, batch={BATCH}), init {tr.init_sec:.1f}s",
      flush=True)
lock = threading.Lock()
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def check(authorization: str | None):
    if TOKEN and not hmac.compare_digest((authorization or "").encode(), f"Bearer {TOKEN}".encode()):
        raise HTTPException(401, "unauthorized")


def zip_dir(d: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(d.rglob("*")):
            if f.is_file() and not f.is_symlink():
                z.write(f, f.relative_to(d).as_posix())
    return buf.getvalue()


@app.get("/health")
def health(authorization: str | None = Header(default=None)):
    check(authorization)
    try:
        parser_ok = httpx.get(f"{PARSER_URL}/health", timeout=5).json().get("status") == "ok"
    except Exception:
        parser_ok = False
    return {"status": "ok" if parser_ok else "degraded", "parser": parser_ok, "translator_device": tr.device}


@app.post("/v1/process")
def process(file: UploadFile = File(...), job_id: str = Form("local"), authorization: str | None = Header(default=None)):
    check(authorization)
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "file too large")
    t0 = time.perf_counter()
    r = httpx.post(f"{PARSER_URL}/parse", files={"file": (file.filename or "page.png", data)},
                   data={"job_id": job_id}, timeout=900)
    if r.status_code != 200:
        raise HTTPException(502, f"parser returned HTTP {r.status_code}")
    t1 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp, lock:
        out = Path(tmp) / "out"
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            z.extractall(out)  # produced by our own parser server on this machine
        doc = json.loads((out / "parsed.json").read_text(encoding="utf-8"))
        style, glossary = TC.get("placeholder_style", "url"), pipeline.load_glossary()
        batch = prefetching_batch(doc, tr.translate_batch, batch_size=BATCH, placeholder_style=style,
                                  glossary=glossary)
        pipeline.finalize_document(doc, batch, out, translation_meta=meta,
                                   placeholder_style=style, glossary=glossary, sri=CONFIG.get("katex", {}).get("sri"),
                                   init_sec=tr.init_sec)
        body = zip_dir(out)
        if tr.device == "cuda":  # hand cached GPU memory back: the parser shares this 4 GB card
            tr.torch.cuda.empty_cache()
    print(f"job {job_id}: parse+transfer {t1 - t0:.1f}s, translation {doc['metrics']['translation_sec']:.1f}s "
          f"({batch.prefetched} sentences batched), translate+reconstruct {time.perf_counter() - t1:.1f}s", flush=True)
    return Response(body, media_type="application/zip")
