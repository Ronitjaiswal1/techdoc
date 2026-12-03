"""SQLite task store with leases.

A worker *leases* a task (status=running, lease_owner, lease_expires) in a single atomic UPDATE;
a crashed worker's lease expires and the task becomes leasable again, up to ``max_attempts``.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import threading
import uuid
from pathlib import Path
from typing import Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  status TEXT NOT NULL,              -- queued|running|completed|partial|failed|awaiting_batch
  stage TEXT,                        -- uploaded|processing|done
  filename TEXT, content_type TEXT, image_sha256 TEXT NOT NULL, image_path TEXT NOT NULL,
  provider TEXT, live INTEGER,       -- provenance of the result (live=0 for batch artifacts)
  error_category TEXT, error_message TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  lease_owner TEXT, lease_expires REAL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, finished_at TEXT
);
CREATE INDEX IF NOT EXISTS tasks_status ON tasks(status, created_at);
CREATE TABLE IF NOT EXISTS assets (
  id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id), rel_path TEXT NOT NULL, kind TEXT
);
CREATE INDEX IF NOT EXISTS assets_task ON assets(task_id);
"""

TERMINAL = ("completed", "partial", "failed", "awaiting_batch")


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def now_ts() -> float:
    return dt.datetime.now(dt.timezone.utc).timestamp()


class DB:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30, isolation_level=None)  # autocommit; explicit BEGIN below
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA foreign_keys=ON")
            self._local.c = c
        return c

    def ping(self) -> bool:
        return self._conn().execute("SELECT 1").fetchone()[0] == 1

    # -- tasks --
    def create_task(self, *, filename: str, content_type: str, sha256: str, image_path: str, task_id: Optional[str] = None) -> str:
        tid = task_id or uuid.uuid4().hex
        t = now_iso()
        self._conn().execute(
            "INSERT INTO tasks(id,status,stage,filename,content_type,image_sha256,image_path,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)", (tid, "queued", "uploaded", filename, content_type, sha256, image_path, t, t))
        return tid

    def get(self, tid: str) -> Optional[dict]:
        r = self._conn().execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
        return dict(r) if r else None

    def lease_next(self, owner: str, lease_sec: int, max_attempts: int) -> Optional[dict]:
        c = self._conn()
        c.execute("BEGIN IMMEDIATE")
        try:
            # expired leases past the attempt budget are failed, never retried forever
            c.execute("UPDATE tasks SET status='failed', error_category='lease_expired', "
                      "error_message='worker lease expired too many times', lease_owner=NULL, updated_at=?, finished_at=? "
                      "WHERE status='running' AND lease_expires < ? AND attempts >= ?",
                      (now_iso(), now_iso(), now_ts(), max_attempts))
            r = c.execute("SELECT id FROM tasks WHERE status='queued' OR (status='running' AND lease_expires < ?) "
                          "ORDER BY created_at LIMIT 1", (now_ts(),)).fetchone()
            if r is None:
                c.execute("COMMIT")
                return None
            c.execute("UPDATE tasks SET status='running', stage='processing', lease_owner=?, lease_expires=?, "
                      "attempts=attempts+1, updated_at=? WHERE id=?", (owner, now_ts() + lease_sec, now_iso(), r["id"]))
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise
        return self.get(r["id"])

    def heartbeat(self, tid: str, owner: str, lease_sec: int) -> bool:
        cur = self._conn().execute("UPDATE tasks SET lease_expires=?, updated_at=? WHERE id=? AND lease_owner=? AND status='running'",
                                   (now_ts() + lease_sec, now_iso(), tid, owner))
        return cur.rowcount == 1

    def finish(self, tid: str, owner: str, status: str, *, provider: Optional[str] = None, live: Optional[bool] = None,
               error_category: Optional[str] = None, error_message: Optional[str] = None) -> bool:
        assert status in TERMINAL
        cur = self._conn().execute(
            "UPDATE tasks SET status=?, stage='done', provider=?, live=?, error_category=?, error_message=?, "
            "lease_owner=NULL, lease_expires=NULL, updated_at=?, finished_at=? WHERE id=? AND lease_owner=?",
            (status, provider, None if live is None else int(live), error_category, error_message, now_iso(), now_iso(), tid, owner))
        return cur.rowcount == 1  # False: lease was lost (another worker owns it now)

    def requeue(self, tid: str, owner: str, error_message: str) -> None:
        self._conn().execute("UPDATE tasks SET status='queued', lease_owner=NULL, lease_expires=NULL, error_message=?, "
                             "updated_at=? WHERE id=? AND lease_owner=?", (error_message, now_iso(), tid, owner))

    # -- assets --
    def add_assets(self, tid: str, items: list[tuple[str, str]]) -> dict[str, str]:
        c = self._conn()
        out = {}
        c.execute("BEGIN")
        c.execute("DELETE FROM assets WHERE task_id=?", (tid,))
        for rel, kind in items:
            aid = uuid.uuid4().hex
            c.execute("INSERT INTO assets(id,task_id,rel_path,kind) VALUES (?,?,?,?)", (aid, tid, rel, kind))
            out[rel] = aid
        c.execute("COMMIT")
        return out

    def assets_for(self, tid: str) -> dict[str, str]:
        return {r["rel_path"]: r["id"] for r in self._conn().execute("SELECT id, rel_path FROM assets WHERE task_id=?", (tid,))}

    def asset(self, aid: str) -> Optional[dict]:
        r = self._conn().execute("SELECT * FROM assets WHERE id=?", (aid,)).fetchone()
        return dict(r) if r else None

    def counts(self) -> dict:
        return {r["status"]: r["n"] for r in self._conn().execute("SELECT status, COUNT(*) n FROM tasks GROUP BY status")}


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False)
