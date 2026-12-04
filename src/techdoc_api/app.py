"""FastAPI application.

  uvicorn techdoc_api.app:app            (TECHDOC_* environment variables, see config.py)

Endpoints (JSON unless noted)
  POST   /api/v1/translate-image                       multipart "file" (PNG/JPEG/WEBP) -> 202 {task_id}
  GET    /api/v1/status/{task_id}                       state, current stage, recorded stages, progress, attempts
  GET    /api/v1/results/{task_id}                      document + provenance + asset URLs
  GET    /api/v1/results/{task_id}/download?format=zip|json|md|html     (attachment)
  GET    /api/v1/results/{task_id}/assets/{asset_id}    file bytes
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
import io
import json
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
    def __init__(self, per_min: int):
        self.per_min = per_min
        self.hits: dict[str, collections.deque] = collections.defaultdict(collections.deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self.per_min:
                return False
            q.append(now)
            return True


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
        state.update(db=db, storage=storage, worker=worker, limiter=RateLimiter(s.rate_per_min))
        th = None
        if s.run_worker:
            th = threading.Thread(target=worker.loop, name="techdoc-worker", daemon=True)
            th.start()
        yield
        worker.stop()
        if th:
            th.join(timeout=5)

    app = FastAPI(title="techdoc API", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
    if "*" in s.cors_origins:
        raise ValueError("TECHDOC_CORS_ORIGINS must list exact origins; '*' is not allowed")
    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_methods=["GET", "POST", "DELETE"],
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
        if s.api_key and x_api_key != s.api_key:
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
        provs = [vars(p.status()) for p in state["worker"].providers]
        body = {"ready": db_ok and st_ok, "database": db_ok, "storage": st_ok, "providers": provs,
                "live_inference_available": any(p["available"] and p["live"] for p in provs),
                "batch_results_available": any(p["available"] and not p["live"] for p in provs),
                "demo_results_available": any(p["available"] and p["name"] == "batch_artifact" for p in provs),
                "batch_queue_enabled": s.batch_queue,
                "worker_in_process": s.run_worker, "queue": state["db"].counts()}
        return JSONResponse(body, status_code=200 if body["ready"] else 503)

    @app.post("/api/v1/translate-image", status_code=202, dependencies=[Depends(auth)], response_model=S.UploadResponse)
    async def translate_image(request: Request, file: UploadFile = File(...)):
        client = request.client.host if request.client else "unknown"
        fwd = request.headers.get("x-forwarded-for")
        if fwd and client in s.trusted_proxies:  # only a configured proxy may name the real client
            client = fwd.split(",")[0].strip()[:64] or client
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
                if kind == "webp":  # normalise for the parser; the hash stays that of the uploaded bytes
                    buf = io.BytesIO()
                    im.convert("RGB").save(buf, "PNG")
                    stored, ext = buf.getvalue(), "png"
                else:
                    stored, ext = data, kind
        except HTTPException:
            raise
        except Image.DecompressionBombError:
            raise HTTPException(413, "image has too many pixels")
        except Exception:
            raise HTTPException(400, "the file could not be decoded as an image")
        if min(w, h) < s.min_side:
            raise HTTPException(400, f"image too small ({w}x{h}); the shorter side must be at least {s.min_side}px")
        tid = uuid.uuid4().hex
        ref = state["storage"].save_upload(tid, stored, ext)
        name = re.sub(r"[^\w.\- ]", "_", (file.filename or "upload")[:120])
        state["db"].create_task(filename=name, content_type={"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}[kind],
                                sha256=hashlib.sha256(data).hexdigest(), image_path=ref, task_id=tid,
                                width=w, height=h, size_bytes=len(data))
        return {"task_id": tid, "status": "queued", "status_url": f"/api/v1/status/{tid}",
                "results_url": f"/api/v1/results/{tid}"}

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

    def load_result(t: dict) -> tuple[dict, dict]:
        if t["status"] not in ("completed", "partial", "failed") or t["provider"] is None:
            raise HTTPException(409, f"no result available (status: {t['status']})")
        st = state["storage"]
        try:
            doc = json.loads(st.resolve_result_file(t["id"], "result.json").read_text(encoding="utf-8"))
            prov = json.loads(st.resolve_result_file(t["id"], "provenance.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise HTTPException(409, f"no result available (status: {t['status']})")
        prov.setdefault("mode", "live" if prov.get("live") else "demo")  # results stored before modes existed
        return doc, prov

    @app.get("/api/v1/results/{task_id}", dependencies=[Depends(auth)], response_model=S.ResultResponse)
    def results(task_id: str):
        t = task_or_404(task_id)
        doc, prov = load_result(t)
        assets = state["db"].assets_for(task_id)
        return {"task": summary(t), "provenance": prov, "document": doc,
                "asset_urls": {rel: f"/api/v1/results/{task_id}/assets/{aid}" for rel, aid in assets.items()}}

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
