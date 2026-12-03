"""Leased worker: takes one queued task at a time and runs it through the first eligible provider.

Outcomes
  completed / partial  - provider produced a schema-valid result (status from the document itself)
  awaiting_batch       - no live provider is available and no precomputed result exists for this
                         exact image; it is NOT faked: the task states that a batch run is required
  failed               - provider error (category recorded); retried via lease expiry up to max_attempts
Run standalone:  python -m techdoc_api.worker
"""
from __future__ import annotations

import logging
import os
import socket
import threading
import time
import uuid

from ml_engine import (BatchArtifactProvider, InferenceProvider, LocalProvider, NotInBatchIndex, ProviderUnavailable,
                       RemoteProvider, select_provider)

from .config import Settings
from .db import DB
from .storage import LocalStorage

log = logging.getLogger("techdoc.worker")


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
            out.append(BatchArtifactProvider(s.batch_run_dir, s.batch_input_dirs, s.batch_label))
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

    def process_one(self) -> bool:
        task = self.db.lease_next(self.owner, self.s.lease_sec, self.s.max_attempts)
        if task is None:
            return False
        tid = task["id"]
        hb_stop = threading.Event()

        def heartbeat():
            while not hb_stop.wait(max(5, self.s.lease_sec // 3)):
                self.db.heartbeat(tid, self.owner, self.s.lease_sec)
        hb = threading.Thread(target=heartbeat, daemon=True)
        hb.start()
        try:
            self._run(task)
        finally:
            hb_stop.set()
        return True

    def _run(self, task: dict) -> None:
        tid = task["id"]
        image = self.storage.upload_path(task["image_path"])
        out_dir = self.storage.result_dir(tid)
        reasons: list[str] = []
        res = provider = None
        remaining = list(self.providers)
        while remaining:
            provider = select_provider(remaining, task["image_sha256"])
            if provider is None:
                break
            remaining = remaining[remaining.index(provider) + 1:]
            self.storage.clear_result(tid)
            try:
                res = provider.run(image, out_dir, tid)
                break
            except (ProviderUnavailable, NotInBatchIndex) as e:  # e.g. engines fail to load: try the next provider
                reasons.append(f"{provider.name}: {e}")
                provider = None
            except Exception as e:  # inference/validation error: record, never fabricate a result
                log.exception("task %s failed", tid)
                self.storage.clear_result(tid)
                self.db.finish(tid, self.owner, "failed", provider=provider.name, error_category="inference_error",
                               error_message=f"{type(e).__name__}: {str(e)[:400]}")
                return
        if res is None:
            reasons += [f"{p.name}: {p.status().reason}" for p in self.providers
                        if not any(r.startswith(p.name + ":") for r in reasons)]
            self.db.finish(tid, self.owner, "awaiting_batch", error_category="no_live_provider",
                           error_message="No live inference provider is available and no precomputed result exists for "
                                         f"this image; it needs a batch run. ({'; '.join(reasons) or 'no providers configured'})"[:900])
            return
        self.db.add_assets(tid, asset_items(res.doc))
        status = res.doc["status"] if res.doc["status"] in ("completed", "partial", "failed") else "partial"
        self.db.finish(tid, self.owner, status, provider=provider.name, live=res.provenance.live)

    def loop(self, idle_sec: float = 1.0) -> None:
        while not self._stop.is_set():
            try:
                busy = self.process_one()
            except Exception:
                log.exception("worker iteration failed")
                busy = False
            if not busy:
                self._stop.wait(idle_sec)

    def stop(self) -> None:
        self._stop.set()


def main():
    logging.basicConfig(level=logging.INFO)
    s = Settings()
    Worker(s, DB(s.data_dir / "techdoc.sqlite3"), LocalStorage(s.data_dir)).loop()


if __name__ == "__main__":
    main()
