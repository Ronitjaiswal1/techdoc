"""FastAPI application.

  uvicorn techdoc_api.app:app            (TECHDOC_* environment variables, see config.py)

Endpoints (JSON unless noted)
  POST   /api/v1/translate-image                       multipart "file" (PNG/JPEG/WEBP) -> 202 {task_id}
  POST   /api/v1/translate-pdf                         multipart "file" (PDF) -> 202 {job_id, pages[{page, task_id}]}
  GET    /api/v1/pdf-jobs/{job_id}                     per-page status of a PDF job
  GET    /api/v1/pdf-jobs/{job_id}/download            translated PDF, same layout (attachment; all pages finished)
  GET    /api/v1/status/{task_id}                       state, current stage, recorded stages, progress, attempts
  GET    /api/v1/results/{task_id}                      document + provenance + asset URLs
  GET    /api/v1/results/{task_id}/download?format=zip|json|md|html     (attachment)
  GET    /api/v1/results/{task_id}/assets/{asset_id}    file bytes
  GET    /api/v1/results/{task_id}/layout              text boxes over the page, as the translated PDF prints them
  PUT    /api/v1/results/{task_id}/blocks/{block_id}   correct one block's Hindi (kept beside the machine output)
  POST   /api/v1/tasks/{task_id}/cancel
  DELETE /api/v1/tasks/{task_id}                        delete records + files (terminal tasks)
  GET    /api/v1/tasks?ids=a,b                          summaries of the given task ids (recent documents)
  GET    /health   GET /ready

Access model (MVP, no accounts): a task id is an unguessable 128-bit capability; there is no
endpoint that enumerates tasks.  An optional shared API key (X-API-Key) can gate the whole API.
"""
from __future__ import annotations

import collections
import hashlib
import hmac
import io
import json
import logging
import re
import threading
import time
import uuid
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response

from . import __version__
from .config import Settings
from .db import DB, TERMINAL
from . import edits as edits_mod
from . import pdfjobs
from . import schemas as S
from .storage import LocalStorage
from .worker import Worker, build_providers

ID_RE = re.compile(r"^[0-9a-f]{32}$")
MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".json": "application/json",
         ".md": "text/markdown; charset=utf-8", ".html": "text/html; charset=utf-8"}
LIVE_STAGES = ["upload", "parse", "translation", "reconstruction", "validation"]
STAGE_LABELS = {"upload": "Upload", "select_provider": "Provider selection",
                "parse": "Preprocessing + layout + text OCR + formula OCR (one PP-StructureV3 pass)",
                "translation": "Translation (IndicTrans2)", "reconstruction": "Reconstruction",
                "validation": "Validation", "import": "Import batch result", "remote": "Remote inference",
                "batch_wait": "Waiting for an offline batch run (private Kaggle notebooks)"}


def sniff_image(data: bytes) -> Optional[str]:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(data) > 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


class RateLimiter:
    def __init__(self, per_min: int, max_keys: int = 10_000):
        self.per_min, self.max_keys = per_min, max_keys
        self.hits: dict[str, collections.deque] = collections.defaultdict(collections.deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            if len(self.hits) > self.max_keys:  # bounded memory: forget clients with no hit in the last minute
                for k in [k for k, q in self.hits.items() if not q or now - q[-1] > 60]:
                    del self.hits[k]
            q = self.hits[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self.per_min:
                return False
            q.append(now)
            return True


def client_address(peer: str, forwarded_for: Optional[str], trusted: list[str]) -> str:
    """The rate-limit key. X-Forwarded-For is only believed when the peer is a configured proxy, and then
    the rightmost address that is not itself a trusted proxy is used: entries to its left were supplied by
    the client and can be forged."""
    if not forwarded_for or peer not in trusted:
        return peer
    for hop in reversed([h.strip() for h in forwarded_for.split(",")]):
        if hop and hop not in trusted:
            return hop[:64]
    return peer


class BodyLimit:
    """Reject oversized request bodies before they are parsed or spooled to disk: by Content-Length when
    present, otherwise by counting the streamed bytes (413 either way).  ``per_path`` gives a different limit
    to specific paths (the PDF upload), so a larger PDF limit does not loosen the image upload's."""

    def __init__(self, app, limit: int, per_path: Optional[dict] = None):
        self.app, self.default, self.per_path = app, limit, per_path or {}

    async def _reject(self, send, limit: int) -> None:
        body = json.dumps({"detail": f"request body exceeds the {limit // 2**20} MB limit"}).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        limit = self.per_path.get(scope.get("path"), self.default)
        cl = dict(scope["headers"]).get(b"content-length")
        if cl is not None:
            try:
                n = int(cl)
            except ValueError:
                n = -1
            if n < 0 or n > limit:
                return await self._reject(send, limit)
        seen, over, replaced = 0, False, False

        async def rx():
            nonlocal seen, over
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    over = True
                    return {"type": "http.disconnect"}  # stop reading; the app's response is replaced below
            return msg

        async def tx(msg):
            nonlocal replaced
            if over:
                if not replaced and msg["type"] == "http.response.start":
                    replaced = True
                    await self._reject(send, limit)
                return
            await send(msg)

        try:
            await self.app(scope, rx, tx)
        except Exception:
            if not over:
                raise
            if not replaced:
                await self._reject(send, limit)


def strip_metadata(data: bytes, kind: str) -> bytes:
    """Lossless removal of metadata that can identify a person or device (EXIF/GPS, XMP, comments, text
    chunks) before an upload is stored or queued for an external batch run. Pixel data is untouched; a
    file without such metadata is returned byte-for-byte."""
    if kind == "png":
        drop = {b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"tIME"}
        out, i = [data[:8]], 8
        while i + 8 <= len(data):
            n = int.from_bytes(data[i:i + 4], "big")
            typ, end = data[i + 4:i + 8], i + 12 + n
            if typ not in drop:
                out.append(data[i:end])
            i = end
            if typ == b"IEND":
                break
        return b"".join(out)
    if kind == "jpg":
        # keep APP0 (JFIF) and APP14 (Adobe colour transform); drop APP1-13, APP15 (EXIF, XMP, ...) and COM
        out, i = [data[:2]], 2
        while i + 4 <= len(data) and data[i] == 0xFF:
            marker = data[i + 1]
            if marker == 0xDA:  # start of scan: the rest is image data
                out.append(data[i:])
                return b"".join(out)
            n = int.from_bytes(data[i + 2:i + 4], "big")
            seg = data[i:i + 2 + n]
            if not ((0xE1 <= marker <= 0xEF and marker != 0xEE) or marker == 0xFE):
                out.append(seg)
            i += 2 + n
        return data  # unexpected structure: leave unchanged (decoding was already verified)
    return data


def progress_of(task: dict, stages: list[dict]) -> dict:
    """Progress from recorded work only: finished stages of the plan, plus translated blocks / total."""
    cur = [s for s in stages if s["attempt"] == task["attempts"] or s["name"] in ("upload", "batch_wait")]
    names = {s["name"] for s in cur}
    plan = (["upload", "batch_wait", "import"] if "batch_wait" in names else ["upload", "import"] if "import" in names
            else ["upload", "remote"] if "remote" in names else LIVE_STAGES)
    done = {s["name"] for s in cur if s["state"] == "done"}
    units = sum(1 for n in plan if n in done)
    tr = next((s for s in cur if s["name"] == "translation"), None)
    detail = None
    if tr and tr["state"] == "running" and tr["info"].get("total"):
        units += tr["info"]["done"] / tr["info"]["total"]
        detail = {"blocks_done": tr["info"]["done"], "blocks_total": tr["info"]["total"]}
    pct = 100.0 if task["status"] in ("completed", "partial") else round(100 * units / len(plan), 1)
    return {"plan": plan, "stages_done": sorted(done & set(plan), key=plan.index), "percent": pct,
            "translation": detail,
            "basis": "share of pipeline stages finished (translation counted per text block); not a time estimate"}


def create_app(settings: Optional[Settings] = None, providers=None) -> FastAPI:
    s = settings or Settings()
    state: dict = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = DB(s.db_url or s.data_dir / "techdoc.sqlite3")
        storage = LocalStorage(s.data_dir)
        worker = Worker(s, db, storage, providers if providers is not None else build_providers(s))
        state.update(db=db, storage=storage, worker=worker, limiter=RateLimiter(s.rate_per_min),
                     pdfjobs=pdfjobs.PdfJobStore(s.data_dir), pdf_lock=threading.Lock(), pdf_building=set())
        th = None
        if s.run_worker:
            th = threading.Thread(target=worker.loop, name="techdoc-worker", daemon=True)
            th.start()
        yield
        worker.stop()
        if th:
            th.join(timeout=5)

    docs = s.enable_docs
    app = FastAPI(title="techdoc API", version=__version__, lifespan=lifespan, redoc_url=None,
                  docs_url="/api/docs" if docs else None, openapi_url="/api/openapi.json" if docs else None)
    # multipart overhead on top of the file itself
    app.add_middleware(BodyLimit, limit=s.max_upload_bytes + 64 * 1024,
                       per_path={"/api/v1/translate-pdf": s.max_pdf_bytes + 64 * 1024})
    if "*" in s.cors_origins:
        raise ValueError("TECHDOC_CORS_ORIGINS must list exact origins; '*' is not allowed")
    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_methods=["GET", "POST", "PUT", "DELETE"],
                           allow_headers=["Content-Type", "X-API-Key"], allow_credentials=False)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Cross-Origin-Resource-Policy", "cross-origin" if "/assets/" in request.url.path else "same-origin")
        if not request.url.path.startswith("/api/docs"):
            resp.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; sandbox")
        return resp

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # never leak stack traces
        return JSONResponse({"detail": "internal error"}, status_code=500)

    def auth(x_api_key: Optional[str] = Header(default=None)):
        if s.api_key and not hmac.compare_digest((x_api_key or "").encode(), s.api_key.encode()):
            raise HTTPException(401, "missing or invalid API key")

    def task_or_404(task_id: str) -> dict:
        t = state["db"].get(task_id) if ID_RE.match(task_id) else None
        if not t:
            raise HTTPException(404, "unknown task")
        return t

    def summary(t: dict) -> dict:
        return {"task_id": t["id"], "status": t["status"], "current_stage": t["current_stage"],
                "provider": t["provider"], "live": t["live"], "mode": t["mode"], "batch_state": t["batch_state"],
                "filename": t["filename"],
                "created_at": t["created_at"], "finished_at": t["finished_at"],
                "error": {"category": t["error_category"], "message": t["error_message"]} if t["error_category"] else None}

    @app.get("/health", response_model=S.HealthResponse)
    def health():
        return {"status": "ok", "version": __version__}

    @app.get("/ready", response_model=S.ReadyResponse, responses={503: {"model": S.ReadyResponse}})
    def ready():
        db_ok = False
        try:
            db_ok = state["db"].ping()
        except Exception:
            pass
        st_ok = state["storage"].writable()
        # unauthenticated: names and availability only (details hold server paths and document names), and
        # cached briefly so the endpoint cannot be used to make the server re-hash files or call out
        cached = state.get("ready_cache")
        if cached is None or time.monotonic() - cached[0] > 10:
            cached = (time.monotonic(), [{**vars(p.status()), "details": {}} for p in state["worker"].providers])
            state["ready_cache"] = cached
        provs = cached[1]
        body = {"ready": db_ok and st_ok, "database": db_ok, "storage": st_ok, "providers": provs,
                "live_inference_available": any(p["available"] and p["live"] for p in provs),
                "batch_results_available": any(p["available"] and not p["live"] for p in provs),
                "demo_results_available": any(p["available"] and p["name"] == "batch_artifact" for p in provs),
                "batch_queue_enabled": s.batch_queue,
                "worker_in_process": s.run_worker, "queue": state["db"].counts()}
        return JSONResponse(body, status_code=200 if body["ready"] else 503)

    @app.post("/api/v1/translate-image", status_code=202, dependencies=[Depends(auth)], response_model=S.UploadResponse)
    async def translate_image(request: Request, file: UploadFile = File(...)):
        client = client_address(request.client.host if request.client else "unknown",
                                request.headers.get("x-forwarded-for"), s.trusted_proxies)
        if not state["limiter"].allow(client):
            raise HTTPException(429, "too many uploads; try again in a minute")
        data = await file.read(s.max_upload_bytes + 1)
        if len(data) > s.max_upload_bytes:
            raise HTTPException(413, f"file exceeds the {s.max_upload_bytes // 2**20} MB limit")
        kind = sniff_image(data)
        if kind is None:
            raise HTTPException(415, "unsupported file: upload a PNG, JPEG or WEBP image")
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = s.max_pixels
        try:
            with Image.open(io.BytesIO(data)) as im:
                im.verify()
            with Image.open(io.BytesIO(data)) as im:
                w, h = im.size
                if w * h > s.max_pixels:
                    raise HTTPException(413, f"image has too many pixels ({w}x{h})")
                if kind == "webp":  # normalise for the parser (re-encoding also drops any metadata)
                    buf = io.BytesIO()
                    im.convert("RGB").save(buf, "PNG")
                    stored, ext = buf.getvalue(), "png"
                else:
                    stored, ext = strip_metadata(data, kind), kind
        except HTTPException:
            raise
        except Image.DecompressionBombError:
            raise HTTPException(413, "image has too many pixels")
        except Exception:
            raise HTTPException(400, "the file could not be decoded as an image")
        if min(w, h) < s.min_side:
            raise HTTPException(400, f"image too small ({w}x{h}); the shorter side must be at least {s.min_side}px")
        tid = enqueue(stored, ext, {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}[kind],
                      safe_name(file.filename), w, h, len(data))
        state["worker"].wake()
        return {"task_id": tid, "status": "queued", "status_url": f"/api/v1/status/{tid}",
                "results_url": f"/api/v1/results/{tid}"}

    def safe_name(filename: Optional[str]) -> str:
        return re.sub(r"[^\w.\- ]", "_", (filename or "upload")[:120])

    def enqueue(stored: bytes, ext: str, content_type: str, name: str, w: int, h: int, size: int) -> str:
        tid = uuid.uuid4().hex
        ref = state["storage"].save_upload(tid, stored, ext)
        state["db"].create_task(filename=name, content_type=content_type,
                                # hash of the STORED bytes: result reuse, demo matching and the batch key all
                                # hash the stored/queued file, so they must agree (WEBP is stored as PNG)
                                sha256=hashlib.sha256(stored).hexdigest(), image_path=ref, task_id=tid,
                                width=w, height=h, size_bytes=size)
        return tid

    # ------------------------------------------------------------------ multi-page PDF
    @app.post("/api/v1/translate-pdf", status_code=202, dependencies=[Depends(auth)], response_model=S.PdfUploadResponse)
    async def translate_pdf(request: Request, file: UploadFile = File(...)):
        client = client_address(request.client.host if request.client else "unknown",
                                request.headers.get("x-forwarded-for"), s.trusted_proxies)
        if not state["limiter"].allow(client):
            raise HTTPException(429, "too many uploads; try again in a minute")
        data = await file.read(s.max_pdf_bytes + 1)
        if len(data) > s.max_pdf_bytes:
            raise HTTPException(413, f"PDF exceeds the {s.max_pdf_bytes // 2**20} MB limit")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(415, "unsupported file: upload a PDF")
        import anyio
        try:  # rendering pages is CPU work: keep it off the event loop
            pages = await anyio.to_thread.run_sync(pdfjobs.split_pdf, data, s.max_pdf_pages)
        except pdfjobs.PdfError as e:
            raise HTTPException(400, str(e))
        name = safe_name(file.filename)
        stem = name[:-4] if name.lower().endswith(".pdf") else name
        listed = []
        for i, pg in enumerate(pages, 1):
            tid = enqueue(pg["png"], "png", "image/png", f"{stem} - page {i}.png", pg["width_px"], pg["height_px"],
                          len(pg["png"]))
            listed.append({"page": i, "task_id": tid, "width_pt": pg["width_pt"], "height_pt": pg["height_pt"]})
        jid = state["pdfjobs"].create(name, listed)
        state["worker"].wake()
        return {"job_id": jid, "status": "queued", "filename": name,
                "pages": [{"page": p["page"], "task_id": p["task_id"]} for p in listed],
                "status_url": f"/api/v1/pdf-jobs/{jid}", "download_url": f"/api/v1/pdf-jobs/{jid}/download"}

    def job_or_404(job_id: str) -> dict:
        job = state["pdfjobs"].get(job_id)
        if not job:
            raise HTTPException(404, "unknown PDF job")
        return job

    def build_pdf(job_id: str, job: dict):
        """Print the job's translated PDF once (pages never change after they finish) and return its path."""
        out = state["pdfjobs"].pdf_path(job_id)
        st = state["storage"]
        with state["pdf_lock"]:  # one Chrome print at a time; pages never change once finished, so cache the file
            if not out.is_file():
                sizes = [(p["width_pt"], p["height_pt"]) for p in job["pages"]]
                names = pdfjobs.page_names(sizes)
                parts = []
                for p, (w, h), n in zip(job["pages"], sizes, names):
                    t = state["db"].get(p["task_id"])
                    if t and t["status"] in ("completed", "partial"):
                        doc, _, ed, _ = result_edits(t)
                        parts.append(pdfjobs.page_html(doc, st.resolve_result_file(t["id"], "original.png"), w, h, n,
                                                       edited=set(ed)))
                    elif t:
                        reason = t["error_message"] or t["status"]
                        parts.append(pdfjobs.failed_page_html(st.upload_path(t["image_path"]), w, h, n, reason[:120]))
                try:
                    pdfjobs.print_pdf(pdfjobs.document_html(parts, sizes, job["filename"]), out)
                except Exception as e:
                    logging.getLogger("techdoc.api").error("PDF job %s: building the PDF failed: %s", job_id, e)
                    raise HTTPException(500, f"could not build the translated PDF: {type(e).__name__}")
        return out

    def prebuild_pdf(job_id: str, job: dict):
        try:
            build_pdf(job_id, job)
        except Exception:  # already logged; the download request retries the build and reports the error
            pass
        finally:
            state["pdf_building"].discard(job_id)

    @app.get("/api/v1/pdf-jobs/{job_id}", dependencies=[Depends(auth)], response_model=S.PdfJobResponse)
    def pdf_job(job_id: str):
        job = job_or_404(job_id)
        pages = []
        for p in job["pages"]:
            t = state["db"].get(p["task_id"])
            pages.append({"page": p["page"], "task_id": p["task_id"], "status": t["status"] if t else "deleted",
                          "mode": t["mode"] if t else None,
                          "error": t["error_message"] if t and t["error_category"] else None})
        finished = sum(p["status"] in TERMINAL or p["status"] == "deleted" for p in pages)
        translated = sum(p["status"] in ("completed", "partial") for p in pages)
        status = ("processing" if finished < len(pages) else "completed" if translated == len(pages)
                  else "partial" if translated else "failed")
        ready = finished == len(pages) and translated > 0
        if ready and not state["pdfjobs"].pdf_path(job_id).is_file() and job_id not in state["pdf_building"]:
            # build the translated PDF now, so the download is instant (and short-lived links don't time out)
            state["pdf_building"].add(job_id)
            threading.Thread(target=prebuild_pdf, args=(job_id, job), daemon=True).start()
        return {"job_id": job_id, "filename": job["filename"], "status": status, "pages_total": len(pages),
                "pages_finished": finished, "pages_translated": translated, "pages": pages,
                "download_ready": ready,
                "download_url": f"/api/v1/pdf-jobs/{job_id}/download"}

    @app.get("/api/v1/pdf-jobs/{job_id}/download", dependencies=[Depends(auth)])
    def pdf_download(job_id: str):
        job = job_or_404(job_id)
        info = pdf_job(job_id)
        if not info["download_ready"]:
            raise HTTPException(409, f"not ready: {info['pages_finished']}/{info['pages_total']} pages finished, "
                                     f"{info['pages_translated']} translated")
        out = build_pdf(job_id, job)
        stem = job["filename"][:-4] if job["filename"].lower().endswith(".pdf") else job["filename"]
        return FileResponse(out, media_type="application/pdf", filename=f"{stem}.hi.pdf",
                            content_disposition_type="attachment")

    @app.get("/api/v1/status/{task_id}", dependencies=[Depends(auth)], response_model=S.StatusResponse)
    def status(task_id: str):
        t = task_or_404(task_id)
        db = state["db"]
        stages = db.stages_for(task_id)
        return {**summary(t), "attempts": t["attempts"], "max_attempts": s.max_attempts,
                "cancel_requested": bool(t["cancel_requested"]), "updated_at": t["updated_at"],
                "input": {"width": t["width"], "height": t["height"], "bytes": t["size_bytes"], "content_type": t["content_type"]},
                "progress": progress_of(t, stages),
                "stages": [{"name": x["name"], "label": STAGE_LABELS.get(x["name"], x["name"]), "state": x["state"],
                            "attempt": x["attempt"], "info": x["info"], "started_at": x["started_at"],
                            "finished_at": x["finished_at"], "seconds": x["seconds"]} for x in stages],
                "attempt_history": [{k: a[k] for k in ("n", "provider", "outcome", "error_category", "error_message",
                                                       "started_at", "finished_at")} for a in db.attempts_for(task_id)]}

    def load_result(t: dict, with_edits: bool = True) -> tuple[dict, dict]:
        """The stored result; with ``with_edits`` (default) people's corrections are applied to it."""
        if t["status"] not in ("completed", "partial", "failed") or t["provider"] is None:
            raise HTTPException(409, f"no result available (status: {t['status']})")
        st = state["storage"]
        try:
            path = st.resolve_result_file(t["id"], "result.json")
            doc = json.loads(path.read_text(encoding="utf-8"))
            prov = json.loads(st.resolve_result_file(t["id"], "provenance.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise HTTPException(409, f"no result available (status: {t['status']})")
        prov.setdefault("mode", "live" if prov.get("live") else "demo")  # results stored before modes existed
        if with_edits:
            doc = edits_mod.apply(doc, edits_mod.load(path.parent))
        return doc, prov

    def result_edits(t: dict) -> tuple[dict, dict, dict[str, dict], dict[str, str | None]]:
        """(document with corrections, provenance, corrections, machine translation per block id)."""
        doc, prov = load_result(t, with_edits=False)
        machine = {b["block_id"]: b.get("translated_text") for b in doc["blocks"] if b["type"] == "text"}
        ed = {k: v for k, v in edits_mod.load(state["storage"].resolve_result_file(t["id"], "result.json").parent).items()
              if k in machine}
        return edits_mod.apply(doc, ed), prov, ed, machine

    @app.get("/api/v1/results/{task_id}", dependencies=[Depends(auth)], response_model=S.ResultResponse)
    def results(task_id: str):
        t = task_or_404(task_id)
        doc, prov, ed, machine = result_edits(t)
        assets = state["db"].assets_for(task_id)
        return {"task": summary(t), "provenance": prov, "document": doc,
                "asset_urls": {rel: f"/api/v1/results/{task_id}/assets/{aid}" for rel, aid in assets.items()},
                "edits": {k: {"text": v["text"], "machine_text": machine.get(k), "edited_at": v["edited_at"]}
                          for k, v in ed.items()}}

    @app.put("/api/v1/results/{task_id}/blocks/{block_id}", dependencies=[Depends(auth)],
             response_model=S.BlockEditResponse)
    def edit_block(task_id: str, block_id: str, body: S.BlockEditRequest):
        """Correct one text block's Hindi (``null`` = back to the machine translation).  The translated PDFs that
        contain this page are rebuilt on their next download."""
        t = task_or_404(task_id)
        doc, _ = load_result(t, with_edits=False)
        blk = next((b for b in doc["blocks"] if b["block_id"] == block_id and b["type"] == "text"), None)
        if blk is None:
            raise HTTPException(404, "unknown text block")
        text = body.translated_text
        if text is not None:
            text = text.strip()
            if text == (blk.get("translated_text") or "").strip():
                text = None  # identical to the machine translation: nothing to record
        rdir = state["storage"].resolve_result_file(task_id, "result.json").parent
        with state["pdf_lock"]:  # after any PDF build in progress, so no PDF with the old text survives
            edits_mod.save(rdir, block_id, text)
            state["pdfjobs"].invalidate_task(task_id)
        return {"block_id": block_id, "translated_text": text if text is not None else blk.get("translated_text"),
                "edited": text is not None}

    @app.get("/api/v1/results/{task_id}/layout", dependencies=[Depends(auth)], response_model=S.LayoutResponse)
    def layout(task_id: str):
        """The page as the translated PDF prints it: text boxes in page pixels over the original image."""
        t = task_or_404(task_id)
        doc, _, ed, machine = result_edits(t)
        boxes = pdfjobs.overlay_boxes(doc, set(ed))
        for bx in boxes:
            bx["machine_text"] = machine.get(bx["block_id"])
        assets = state["db"].assets_for(task_id)
        rel = doc.get("source_asset") or "original.png"
        try:
            background = pdfjobs.page_background(state["storage"].resolve_result_file(task_id, rel))
        except (FileNotFoundError, OSError):
            background = "#ffffff"
        return {"task_id": task_id, "width": doc["image_width"], "height": doc["image_height"],
                "image_url": f"/api/v1/results/{task_id}/assets/{assets[rel]}" if rel in assets else None,
                "background": background, "boxes": boxes}

    @app.get("/api/v1/results/{task_id}/download", dependencies=[Depends(auth)])
    def download(task_id: str, format: str = Query("zip", pattern="^(zip|json|md|html)$")):
        t = task_or_404(task_id)
        load_result(t)
        st = state["storage"]
        if format == "zip":
            return Response(st.zip_results(task_id), media_type="application/zip",
                            headers={"Content-Disposition": f'attachment; filename="techdoc-{task_id}.zip"'})
        rel = {"json": "result.json", "md": "document.md", "html": "document.html"}[format]
        return FileResponse(st.resolve_result_file(task_id, rel), media_type=MEDIA["." + rel.rsplit(".", 1)[1]],
                            filename=f"techdoc-{task_id}.{format}", content_disposition_type="attachment")

    @app.get("/api/v1/results/{task_id}/assets/{asset_id}", dependencies=[Depends(auth)])
    def asset(task_id: str, asset_id: str):
        a = state["db"].asset(asset_id) if ID_RE.match(asset_id) and ID_RE.match(task_id) else None
        if not a or a["task_id"] != task_id:
            raise HTTPException(404, "unknown asset")
        try:
            p = state["storage"].resolve_result_file(task_id, a["rel_path"])
        except FileNotFoundError:
            raise HTTPException(404, "asset file missing")
        headers = {"Cache-Control": "private, max-age=3600"}
        if p.suffix.lower() == ".html":
            headers["Content-Disposition"] = "attachment"
        return FileResponse(p, media_type=MEDIA.get(p.suffix.lower(), "application/octet-stream"), headers=headers)

    @app.post("/api/v1/tasks/{task_id}/cancel", dependencies=[Depends(auth)], response_model=S.CancelResponse)
    def cancel(task_id: str):
        t = task_or_404(task_id)
        r = state["db"].request_cancel(task_id)
        if r == "cancelled":
            prune_batch(t)
        return {"task_id": task_id, "result": r}

    def prune_batch(t: dict) -> None:  # a batch copy of an input lives only as long as a task references it
        if t["batch_key"] and not state["db"].batch_key_in_use(t["batch_key"], exclude=t["id"] if t else None):
            state["storage"].batch_prune(t["batch_key"])

    @app.delete("/api/v1/tasks/{task_id}", status_code=204, dependencies=[Depends(auth)])
    def delete(task_id: str):
        t = task_or_404(task_id)
        if t["status"] not in TERMINAL:
            raise HTTPException(409, "task is still active; cancel it first")
        state["storage"].delete_task(task_id, t["image_path"])
        prune_batch(t)
        state["db"].delete(task_id)
        return Response(status_code=204)

    @app.get("/api/v1/tasks", dependencies=[Depends(auth)], response_model=S.TasksResponse)
    def tasks(ids: str = Query("", max_length=33 * 50)):
        wanted = [i for i in ids.split(",") if ID_RE.match(i)][:50]
        return {"tasks": [summary(t) for t in state["db"].list_recent(wanted)]}

    app.state.settings = s
    app.state.runtime = state
    return app


def __getattr__(name):  # `uvicorn techdoc_api.app:app` builds the app lazily from the environment
    if name == "app":
        return create_app()
    raise AttributeError(name)
