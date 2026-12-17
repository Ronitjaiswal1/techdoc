"""Live GPU inference server on Modal for ``ml_engine.RemoteProvider``.

Contract (see ``RemoteProvider``):
  GET  /health      -> {"status": "ok"}           (does not start a GPU)
  POST /v1/process  multipart ``file`` -> application/zip with result.json and every asset it references

Two GPU containers, as on Kaggle: GPU Paddle and torch cannot share one process (Paddle's CUDA wheels replace
NCCL with a version torch was not built against; see notebooks/src/01_document_parser.py), so
  Parser     -- PP-StructureV3 on the GPU (techdoc.pipeline.parse_page)
  Translator -- IndicTrans2 on the GPU + reconstruction (techdoc.pipeline.finalize_document)
Both scale to zero after SCALEDOWN_SEC idle; models load once per container start (@modal.enter).

Deploy (from technical_mvp/):
  modal secret create techdoc-remote TECHDOC_REMOTE_TOKEN=<random string>
  modal deploy deploy/modal_app.py
Env at deploy time: TECHDOC_MODAL_GPU (default T4), TECHDOC_MODAL_SCALEDOWN_SEC (default 300).
"""
from __future__ import annotations

import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "configs" / "pipeline.json").read_text(encoding="utf-8"))
PP, TC = CONFIG["parser"], CONFIG["translation"]
GPU = os.environ.get("TECHDOC_MODAL_GPU", "T4")
SCALEDOWN_SEC = int(os.environ.get("TECHDOC_MODAL_SCALEDOWN_SEC", "300"))
MODEL_DIR = "/models/indictrans2"
PARSER_OPTS = dict(use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False,
                   use_table_recognition=False, use_seal_recognition=False, use_formula_recognition=True,
                   use_chart_recognition=False)  # = techdoc.pipeline.PARSER_DEFAULTS

app = modal.App("techdoc-inference")
secret = modal.Secret.from_name("techdoc-remote")


def _with_code(image: modal.Image) -> modal.Image:
    # techdoc is the single source of truth; it is copied in last so code edits rebuild only this layer
    return (image.add_local_dir(ROOT / "src" / "techdoc", "/root/techdoc", ignore=["__pycache__"])
            .add_local_file(ROOT / "configs" / "pipeline.json", "/root/configs/pipeline.json"))


parser_image = (
    modal.Image.from_registry("nvidia/cuda:12.6.3-cudnn-runtime-ubuntu22.04", add_python="3.12")
    .apt_install("libgl1", "libglib2.0-0", "libgomp1")
    .pip_install(f"paddlepaddle-gpu=={PP['paddle_version']}", index_url=PP["paddle_gpu_index"])
    .pip_install(f"paddleocr[doc-parser]=={PP['paddleocr_version']}", "pydantic>=2.6")
    # the parser does not use torch; a torch pulled in indirectly would clash with Paddle's NCCL
    .run_commands("pip uninstall -y torch torchvision torchaudio || true")
    .env({"PADDLE_PDX_MODEL_SOURCE": PP.get("model_source", "huggingface")})
    # bake the PP-StructureV3 weights into the image (download only; CPU is enough at build time)
    .run_commands("python -c \"from paddleocr import PPStructureV3; PPStructureV3(device='cpu', **"
                  + repr(PARSER_OPTS) + ")\"")
)
parser_image = _with_code(parser_image)

translator_image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("build-essential")
    .pip_install("torch==2.7.1", f"transformers=={TC['transformers_version']}",
                 f"IndicTransToolkit=={TC['indictranstoolkit_version']}", "sentencepiece", "sacremoses",
                 "pydantic>=2.6", "pillow")
    # the reviewed snapshot (SNAPSHOT_INFO.json pins the commit); the model repo is gated on the Hub
    .add_local_dir(ROOT / "data" / "indictrans2-en-indic-dist-200m", MODEL_DIR, copy=True)
)
translator_image = _with_code(translator_image)

web_image = modal.Image.debian_slim(python_version="3.12").pip_install("fastapi[standard]>=0.115",
                                                                       "python-multipart")


def _zip_dir(d: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(d.rglob("*")):
            if f.is_file() and not f.is_symlink():
                z.write(f, f.relative_to(d).as_posix())
    return buf.getvalue()


@app.cls(image=parser_image, gpu=GPU, scaledown_window=SCALEDOWN_SEC, timeout=900)
class Parser:
    @modal.enter()
    def load(self):
        from techdoc import pipeline
        self.engine, self.versions, self.init_sec, _ = pipeline.create_parser("gpu:0", PP.get("model_overrides"),
                                                                              benchmark=False)
        import subprocess
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                             capture_output=True, text=True).stdout.strip()
        self.versions["gpu"] = gpu or None

    @modal.method()
    def parse(self, image: bytes, filename: str, job_id: str) -> bytes:
        from techdoc import pipeline
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / ("input" + (Path(filename).suffix.lower() or ".png"))
            src.write_bytes(image)
            out = Path(tmp) / "out"
            pipeline.parse_page(self.engine, src, out, versions=self.versions, init_sec=self.init_sec,
                                min_long_side=PP.get("min_long_side", 1400),
                                order_strategy=PP.get("order_strategy", "parser"), task_id=job_id, gt_dir=out)
            return _zip_dir(out)


@app.cls(image=translator_image, gpu=GPU, scaledown_window=SCALEDOWN_SEC, timeout=900)
class Translator:
    @modal.enter()
    def load(self):
        from techdoc.translation import IndicTrans2Translator
        info = json.loads((Path(MODEL_DIR) / "SNAPSHOT_INFO.json").read_text(encoding="utf-8"))
        tr = IndicTrans2Translator(MODEL_DIR, num_beams=TC.get("num_beams", 5), batch_size=TC.get("batch_size", 8),
                                   max_input_tokens=TC.get("max_input_tokens", 256),
                                   max_new_tokens=TC.get("max_new_tokens", 256))
        self.translate_batch, self.init_sec = tr.translate_batch, tr.init_sec
        self.meta = {"model": info.get("repo"), "revision": info.get("sha"), "num_beams": TC.get("num_beams", 5),
                     "device": tr.device, "fp16": tr.fp16}

    @modal.method()
    def ping(self) -> bool:  # lets the web endpoint start this container while the parser runs
        return True

    @modal.method()
    def finalize(self, parsed_zip: bytes) -> bytes:
        from techdoc import pipeline
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            with zipfile.ZipFile(io.BytesIO(parsed_zip)) as z:
                z.extractall(out)  # produced by our own Parser container
            doc = json.loads((out / "parsed.json").read_text(encoding="utf-8"))
            pipeline.finalize_document(doc, self.translate_batch, out, translation_meta=self.meta,
                                       placeholder_style=TC.get("placeholder_style", "url"),
                                       glossary=pipeline.load_glossary(), sri=CONFIG.get("katex", {}).get("sri"),
                                       init_sec=self.init_sec)
            return _zip_dir(out)


@app.function(image=web_image, secrets=[secret], timeout=1200)
@modal.concurrent(max_inputs=20)
@modal.asgi_app()
def web():
    import hmac

    from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
    from fastapi.responses import Response

    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    max_bytes = 15 * 2**20  # = the API's default upload limit

    def check(authorization: str | None):
        token = os.environ["TECHDOC_REMOTE_TOKEN"]
        if not hmac.compare_digest((authorization or "").encode(), f"Bearer {token}".encode()):
            raise HTTPException(401, "unauthorized")

    @api.get("/health")
    def health(authorization: str | None = Header(default=None)):
        check(authorization)
        return {"status": "ok", "gpu": GPU}

    @api.post("/v1/process")
    async def process(file: UploadFile = File(...), job_id: str = Form("remote"),
                      authorization: str | None = Header(default=None)):
        check(authorization)
        data = await file.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise HTTPException(413, "file too large")
        translator = Translator()
        translator.ping.spawn()  # cold-start the translator in parallel with parsing
        parsed = await Parser().parse.remote.aio(data, file.filename or "page.png", job_id)
        result = await translator.finalize.remote.aio(parsed)
        return Response(result, media_type="application/zip")

    return api
