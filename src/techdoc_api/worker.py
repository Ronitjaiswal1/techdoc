"""Leased worker: claims one queued task at a time and runs it through the first eligible provider.

Outcomes
  completed / partial  provider produced a schema-valid result (status taken from the document)
  failed               actionable error recorded (category + message).  ``no_live_provider``: no live
                       inference is available here and no precomputed batch result exists for this
                       exact image -- nothing is fabricated; the image needs a batch run
  deferred to batch    (TECHDOC_BATCH_QUEUE=1) instead of ``no_live_provider``: the image is copied to the
                       outbox, the task returns to ``queued`` with batch_state=waiting and is claimed again
                       only after ``python -m techdoc_api.batch import`` brings in a batch result for it
  cancelled            user cancelled; honoured immediately when queued, else at the next real stage
                       boundary (a running PP-StructureV3 call cannot be interrupted)
Crash recovery: a lost worker's lease expires and the task is claimed again (bounded by max_attempts).
Run standalone:  python -m techdoc_api.worker
"""
from __future__ import annotations

import logging
import os
import socket
import threading
import time
import uuid

from ml_engine import (BatchArtifactProvider, BatchImportProvider, InferenceProvider, LocalProvider, NotInBatchIndex, ProviderUnavailable,
                       RemoteProvider, select_provider)

from .config import Settings
from .db import DB
from .storage import LocalStorage

log = logging.getLogger("techdoc.worker")


class TaskCancelled(Exception):
    pass


def build_providers(s: Settings) -> list[InferenceProvider]:
    cfg = s.pipeline_config
    out: list[InferenceProvider] = []
    for name in s.providers:
        name = name.strip()
        if name == "local":
            out.append(LocalProvider(s.model_dir, device=os.environ.get("TECHDOC_DEVICE", "cpu"), config=cfg))
        elif name == "remote":
            out.append(RemoteProvider(s.remote_url))
        elif name == "batch" and s.batch_run_dir:
            out.append(BatchArtifactProvider(s.batch_run_dir, s.batch_input_dirs, s.batch_label,
                                             sri=cfg.get("katex", {}).get("sri")))
    if s.batch_queue:
        out.append(BatchImportProvider(s.batch_dir, sri=cfg.get("katex", {}).get("sri")))
    return out


def asset_items(doc: dict) -> list[tuple[str, str]]:
    items = [("original.png", "original"), ("document.html", "html"), ("document.md", "markdown"),
             ("result.json", "json"), ("layout.png", "layout")]
    items += [(b["source_asset"], b["type"]) for b in doc["blocks"] if b.get("source_asset")]
    seen, out = set(), []
    for rel, kind in items:
        if rel not in seen:
            seen.add(rel)
            out.append((rel, kind))
    return out


class Worker:
    def __init__(self, s: Settings, db: DB, storage: LocalStorage, providers: list[InferenceProvider] | None = None):
        self.s, self.db, self.storage = s, db, storage
        self.providers = providers if providers is not None else build_providers(s)
        self.owner = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self._stop = threading.Event()
        self._wake = threading.Event()  # set on upload/import: no idle-poll delay
        self._last_cleanup = 0.0

    def process_one(self) -> bool:
        task = self.db.lease_next(self.owner, self.s.lease_sec, self.s.max_attempts)
        if task is None:
            return False
        tid = task["id"]
        hb_stop = threading.Event()

        def heartbeat():
            while not hb_stop.wait(max(5, self.s.lease_sec // 3)):
                self.db.heartbeat(tid, self.owner, self.s.lease_sec)
        threading.Thread(target=heartbeat, daemon=True).start()
        try:
            self._run(task)
        finally:
            hb_stop.set()
        return True

    def _run(self, task: dict) -> None:
        tid, attempt = task["id"], task["attempts"]
        image = self.storage.upload_path(task["image_path"])
        out_dir = self.storage.result_dir(tid)

        def progress(stage: str, state: str, info: dict) -> None:
            self.db.stage(tid, attempt, stage, state, info)
            if self.db.cancel_requested(tid):
                raise TaskCancelled()

        reasons: list[str] = []
        res = provider = None
        remaining = list(self.providers)
        try:
            progress("select_provider", "running", {})
            while remaining:
                provider = select_provider(remaining, task["image_sha256"])
                if provider is None:
                    break
                remaining = remaining[remaining.index(provider) + 1:]
                self.storage.clear_result(tid)
                try:
                    res = provider.run(image, out_dir, tid, progress=progress)
                    break
                except (ProviderUnavailable, NotInBatchIndex) as e:  # engines fail to load etc.: next provider
                    reasons.append(f"{provider.name}: {e}")
                    provider = None
            progress("select_provider", "done", {"provider": provider.name if provider else None})
        except TaskCancelled:
            self.storage.clear_result(tid)
            self.db.finish(tid, self.owner, "cancelled", provider=provider.name if provider else None,
                           error_category="cancelled", error_message="cancelled by user")
            return
        except Exception as e:  # inference/validation error: record it, never fabricate a result
            log.exception("task %s failed", tid)
            self.storage.clear_result(tid)
            self.db.finish(tid, self.owner, "failed", provider=provider.name if provider else None,
                           error_category="inference_error",
                           error_message=f"the model pipeline raised {type(e).__name__}; details are in the server log")
            return
        if res is None and self.s.batch_queue:
            key = task["image_sha256"][:32]
            self.storage.batch_enqueue(image, key)
            self.db.stage(tid, attempt, "batch_wait", "running",
                          {"note": "queued for an offline batch run (private Kaggle notebooks); "
                                   "results appear here when that run is imported"})
            self.db.defer_to_batch(tid, self.owner, key)
            return
        if res is None:
            reasons += [f"{p.name}: {p.status().reason}" for p in self.providers
                        if not any(r.startswith(p.name + ":") for r in reasons)]
            log.info("task %s: no provider could run it: %s", tid, "; ".join(reasons) or "no providers configured")
            tried = ", ".join(p.name for p in self.providers) or "none configured"
            self.db.finish(tid, self.owner, "failed", error_category="no_live_provider",
                           error_message=("No live inference provider is available on this server and no precomputed "
                                          "batch result exists for this exact image. It needs a batch run (Kaggle) or a "
                                          f"configured live provider. Providers tried: {tried}."))
            return
        self.db.add_assets(tid, asset_items(res.doc))
        doc_status = res.doc["status"]
        status = doc_status if doc_status in ("completed", "partial", "failed") else "partial"
        self.db.finish(tid, self.owner, status, provider=provider.name, live=res.provenance.live, mode=res.provenance.mode,
                       result_status=doc_status, model_versions=res.doc.get("model_versions"),
                       error_category="result_failed" if status == "failed" else None,
                       error_message="the pipeline produced a result marked failed; see document warnings"
                       if status == "failed" else None)

    def cleanup(self) -> int:
        """Retention: delete terminal tasks (records + files) older than ``retention_days``."""
        if self.s.retention_days <= 0:
            return 0
        n = 0
        for tid in self.db.expired(self.s.retention_days):
            t = self.db.get(tid)
            self.storage.delete_task(tid, t["image_path"] if t else None)
            self.db.delete(tid)
            if t and t["batch_key"] and not self.db.batch_key_in_use(t["batch_key"]):
                self.storage.batch_prune(t["batch_key"])
            n += 1
        return n

    def loop(self, idle_sec: float = 1.0) -> None:
        while not self._stop.is_set():
            try:
                if time.monotonic() - self._last_cleanup > 3600:
                    self._last_cleanup = time.monotonic()
                    self.cleanup()
                busy = self.process_one()
            except Exception:
                log.exception("worker iteration failed")
                busy = False
            if not busy:
                self._wake.wait(idle_sec)
                self._wake.clear()

    def wake(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()


def main():
    logging.basicConfig(level=logging.INFO)
    s = Settings()
    Worker(s, DB(s.db_url or s.data_dir / "techdoc.sqlite3"), LocalStorage(s.data_dir)).loop()


if __name__ == "__main__":
    main()
