"""Batch-inference queue: hand queued pages to an offline batch run and bring the results back.

  python -m techdoc_api.batch status
  python -m techdoc_api.batch export DEST            # outbox images of waiting tasks -> DEST (+ manifest.json)
  python -m techdoc_api.batch import RUN_OUTPUT --label "techdoc-13-batch-reconstruction v1"

``automation/batch_bridge.py`` wraps export -> private Kaggle dataset -> batch notebooks -> import.
Only content hashes leave the server (files are named ``<sha256[:32]>.<ext>``); file names, task ids
and client data do not.  Uses the same TECHDOC_* settings as the API, so run it with the API's
environment.  Results are copied as produced by the run; the worker validates them (schema + assets)
before a task is completed, so a broken import fails visibly instead of being shown.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

from ml_engine.providers import copy_result_tree

from .config import Settings
from .db import DB
from .storage import LocalStorage

IMAGE_EXT = (".png", ".jpg")


def _open(s: Settings) -> tuple[DB, LocalStorage]:
    return DB(s.db_url or s.data_dir / "techdoc.sqlite3"), LocalStorage(s.data_dir)


def export(s: Settings, dest: Path) -> dict:
    """Copy the outbox images of all waiting tasks into ``dest`` (previous images there are removed)."""
    db, st = _open(s)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for old in dest.iterdir():
        if old.suffix.lower() in IMAGE_EXT:
            old.unlink()
    keys, missing = [], []
    for key in sorted({w["batch_key"] for w in db.batch_waiting()}):
        src = st.batch_outbox_file(key)
        if src is None or src.suffix.lower() not in IMAGE_EXT:
            missing.append(key)
            continue
        shutil.copyfile(src, dest / src.name)
        keys.append(key)
    digest = hashlib.sha256("\n".join(keys).encode()).hexdigest()
    manifest = {"created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "keys": keys,
                "digest": digest, "note": "page images named by content hash; no file names or user data"}
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    return {**manifest, "missing_outbox_files": missing}


def import_run(s: Settings, run_output: Path, label: str) -> dict:
    """Copy ``<run_output>/**/mvp/<key>/`` of waiting keys into the imports area and release those tasks."""
    db, st = _open(s)
    waiting = {w["batch_key"] for w in db.batch_waiting()}
    found = {p.parent.name: p.parent for p in Path(run_output).rglob("mvp/*/result.json")}
    keys = sorted(k for k in found if k in waiting)
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", label).strip("-")[:80] or "run"
    dst_run = st.batch_root / "imports" / slug
    for k in keys:
        dst = dst_run / "mvp" / k
        shutil.rmtree(dst, ignore_errors=True)
        copy_result_tree(found[k], dst)
    info = {"label": label, "imported_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "keys": keys, "source": str(Path(run_output))}
    if keys:
        dst_run.mkdir(parents=True, exist_ok=True)
        (dst_run / "IMPORT_INFO.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8", newline="\n")
    released = db.batch_mark_ready(keys, {"imported_from": label})
    return {**info, "released_tasks": len(released), "not_waiting": sorted(set(found) - waiting)}


def status(s: Settings) -> dict:
    db, st = _open(s)
    waiting = db.batch_waiting()
    return {"batch_queue_enabled": s.batch_queue, "waiting_tasks": len(waiting),
            "waiting_inputs": len({w["batch_key"] for w in waiting}),
            "imports": sorted(p.name for p in (st.batch_root / "imports").glob("*") if p.is_dir())}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m techdoc_api.batch", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    e = sub.add_parser("export")
    e.add_argument("dest", type=Path)
    i = sub.add_parser("import")
    i.add_argument("run_output", type=Path)
    i.add_argument("--label", required=True)
    a = ap.parse_args(argv)
    s = Settings()
    out = (status(s) if a.cmd == "status" else export(s, a.dest) if a.cmd == "export"
           else import_run(s, a.run_output, a.label))
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
