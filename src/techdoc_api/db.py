"""Durable task store (SQLAlchemy Core; SQLite for local MVP, PostgreSQL-compatible SQL).

Records: tasks (jobs + input asset + result metadata), attempts (one row per worker lease, with
outcome/error), stages (real stage boundaries reported by providers, with timings) and assets
(output files addressable by opaque id).

Claiming is a compare-and-set UPDATE (``WHERE id=:id AND <still claimable>``) checked by rowcount,
which is atomic on SQLite and PostgreSQL alike.  A crashed worker's lease expires and the task is
claimable again until ``max_attempts`` is reached; then it fails with ``lease_expired``.
Migration path to a distributed queue: see ARCHITECTURE.md (Postgres ``FOR UPDATE SKIP LOCKED``).
"""
from __future__ import annotations

import datetime as dt
import json
import uuid
from pathlib import Path
from typing import Optional

import sqlalchemy as sa

from . import migrations

STATES = ("queued", "processing", "completed", "partial", "failed", "cancelled")
TERMINAL = ("completed", "partial", "failed", "cancelled")

md = sa.MetaData()
tasks = sa.Table(
    "tasks", md,
    sa.Column("id", sa.String(32), primary_key=True),
    sa.Column("status", sa.String(16), nullable=False),
    sa.Column("current_stage", sa.String(32)),
    sa.Column("filename", sa.String(160)), sa.Column("content_type", sa.String(32)),
    sa.Column("image_sha256", sa.String(64), nullable=False), sa.Column("image_path", sa.String(255), nullable=False),
    sa.Column("width", sa.Integer), sa.Column("height", sa.Integer), sa.Column("size_bytes", sa.Integer),
    sa.Column("provider", sa.String(32)), sa.Column("live", sa.Boolean),
    sa.Column("error_category", sa.String(48)), sa.Column("error_message", sa.Text),
    sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
    sa.Column("cancel_requested", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("lease_owner", sa.String(96)), sa.Column("lease_expires", sa.Float),
    sa.Column("result_status", sa.String(16)), sa.Column("model_versions", sa.Text),
    sa.Column("created_at", sa.String(32), nullable=False), sa.Column("updated_at", sa.String(32), nullable=False),
    sa.Column("finished_at", sa.String(32)),
    sa.Column("mode", sa.String(8)), sa.Column("batch_state", sa.String(12)), sa.Column("batch_key", sa.String(32)),
    sa.Index("ix_tasks_status_created", "status", "created_at"),
    sa.Index("ix_tasks_batch_state", "batch_state"),
)
attempts = sa.Table(
    "attempts", md,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("task_id", sa.String(32), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True),
    sa.Column("n", sa.Integer, nullable=False), sa.Column("worker", sa.String(96), nullable=False),
    sa.Column("provider", sa.String(32)), sa.Column("outcome", sa.String(24)),
    sa.Column("error_category", sa.String(48)), sa.Column("error_message", sa.Text),
    sa.Column("started_at", sa.String(32), nullable=False), sa.Column("finished_at", sa.String(32)),
)
stages = sa.Table(
    "stages", md,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("task_id", sa.String(32), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True),
    sa.Column("attempt", sa.Integer, nullable=False), sa.Column("name", sa.String(32), nullable=False),
    sa.Column("state", sa.String(16), nullable=False),  # running | done
    sa.Column("info", sa.Text), sa.Column("started_at", sa.String(32), nullable=False),
    sa.Column("finished_at", sa.String(32)), sa.Column("seconds", sa.Float),
)
assets = sa.Table(
    "assets", md,
    sa.Column("id", sa.String(32), primary_key=True),
    sa.Column("task_id", sa.String(32), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True),
    sa.Column("rel_path", sa.String(255), nullable=False), sa.Column("kind", sa.String(24)),
)


def now_dt() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def now_iso() -> str:
    return now_dt().isoformat(timespec="seconds")


def now_ts() -> float:
    return now_dt().timestamp()


class DB:
    def __init__(self, url_or_path):
        url = url_or_path if isinstance(url_or_path, str) and "://" in url_or_path else None
        if url is None:
            p = Path(url_or_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            url = f"sqlite:///{p.as_posix()}"
        self.engine = sa.create_engine(url, future=True)
        if self.engine.dialect.name == "sqlite":
            @sa.event.listens_for(self.engine, "connect")
            def _pragmas(conn, _):
                c = conn.cursor()
                c.execute("PRAGMA journal_mode=WAL")
                c.execute("PRAGMA foreign_keys=ON")
                c.execute("PRAGMA busy_timeout=30000")
                c.close()
        migrations.upgrade(self.engine)

    def ping(self) -> bool:
        with self.engine.connect() as c:
            return c.execute(sa.text("SELECT 1")).scalar() == 1

    # -- tasks --
    def create_task(self, *, filename: str, content_type: str, sha256: str, image_path: str,
                    task_id: Optional[str] = None, width: Optional[int] = None, height: Optional[int] = None,
                    size_bytes: Optional[int] = None) -> str:
        tid = task_id or uuid.uuid4().hex
        t = now_iso()
        with self.engine.begin() as c:
            c.execute(tasks.insert().values(id=tid, status="queued", current_stage="upload", filename=filename,
                                            content_type=content_type, image_sha256=sha256, image_path=image_path,
                                            width=width, height=height, size_bytes=size_bytes, created_at=t, updated_at=t))
            c.execute(stages.insert().values(task_id=tid, attempt=0, name="upload", state="done",
                                             info=json.dumps({"bytes": size_bytes}), started_at=t, finished_at=t, seconds=0.0))
        return tid

    def get(self, tid: str) -> Optional[dict]:
        with self.engine.connect() as c:
            r = c.execute(sa.select(tasks).where(tasks.c.id == tid)).mappings().first()
        return dict(r) if r else None

    def list_recent(self, ids: list[str]) -> list[dict]:
        if not ids:
            return []
        with self.engine.connect() as c:
            rows = c.execute(sa.select(tasks).where(tasks.c.id.in_(ids[:100])).order_by(tasks.c.created_at.desc())).mappings()
            return [dict(r) for r in rows]

    def lease_next(self, owner: str, lease_sec: int, max_attempts: int) -> Optional[dict]:
        now = now_ts()
        with self.engine.begin() as c:
            dead = list(c.execute(sa.select(tasks.c.id).where(tasks.c.status == "processing", tasks.c.lease_expires < now,
                                                              tasks.c.attempts >= max_attempts)).scalars())
            if dead:
                c.execute(attempts.update().where(attempts.c.task_id.in_(dead), attempts.c.outcome.is_(None))
                          .values(outcome="lease_expired", error_category="lease_expired", finished_at=now_iso()))
            c.execute(tasks.update().where(tasks.c.status == "processing", tasks.c.lease_expires < now,
                                           tasks.c.attempts >= max_attempts)
                      .values(status="failed", error_category="lease_expired",
                              error_message="the worker lease expired on every attempt (worker crash or timeout)",
                              lease_owner=None, lease_expires=None, updated_at=now_iso(), finished_at=now_iso()))
        not_waiting = sa.or_(tasks.c.batch_state.is_(None), tasks.c.batch_state != "waiting")
        claimable = sa.or_(sa.and_(tasks.c.status == "queued", not_waiting),
                           sa.and_(tasks.c.status == "processing", tasks.c.lease_expires < now))
        for _ in range(5):  # lost CAS races are retried with the next candidate
            with self.engine.begin() as c:
                tid = c.execute(sa.select(tasks.c.id).where(claimable, tasks.c.cancel_requested == sa.false())
                                .order_by(tasks.c.created_at).limit(1)).scalar()
                if tid is None:
                    return None
                n = c.execute(tasks.update().where(tasks.c.id == tid, claimable)
                              .values(status="processing", lease_owner=owner, lease_expires=now + lease_sec,
                                      attempts=tasks.c.attempts + 1, updated_at=now_iso())).rowcount
                if n == 1:
                    k = c.execute(sa.select(tasks.c.attempts).where(tasks.c.id == tid)).scalar()
                    c.execute(attempts.update().where(attempts.c.task_id == tid, attempts.c.outcome.is_(None))
                              .values(outcome="lease_expired", finished_at=now_iso()))
                    c.execute(attempts.insert().values(task_id=tid, n=k, worker=owner, started_at=now_iso()))
                    break
        else:
            return None
        return self.get(tid)

    def heartbeat(self, tid: str, owner: str, lease_sec: int) -> bool:
        with self.engine.begin() as c:
            return c.execute(tasks.update().where(tasks.c.id == tid, tasks.c.lease_owner == owner,
                                                  tasks.c.status == "processing")
                             .values(lease_expires=now_ts() + lease_sec, updated_at=now_iso())).rowcount == 1

    def stage(self, tid: str, attempt: int, name: str, state: str, info: Optional[dict] = None) -> None:
        t = now_iso()
        with self.engine.begin() as c:
            row = c.execute(sa.select(stages).where(stages.c.task_id == tid, stages.c.attempt == attempt,
                                                    stages.c.name == name)).mappings().first()
            if row is None:
                c.execute(stages.insert().values(task_id=tid, attempt=attempt, name=name, state=state,
                                                 info=json.dumps(info or {}), started_at=t,
                                                 finished_at=t if state == "done" else None,
                                                 seconds=0.0 if state == "done" else None))
            else:
                vals = {"state": state, "info": json.dumps(info or {})}
                if state == "done" and row["finished_at"] is None:
                    secs = (dt.datetime.fromisoformat(t) - dt.datetime.fromisoformat(row["started_at"])).total_seconds()
                    vals.update(finished_at=t, seconds=secs)
                c.execute(stages.update().where(stages.c.id == row["id"]).values(**vals))
            c.execute(tasks.update().where(tasks.c.id == tid).values(current_stage=name, updated_at=t))

    def stages_for(self, tid: str) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(sa.select(stages).where(stages.c.task_id == tid).order_by(stages.c.id)).mappings()
            out = []
            for r in rows:
                d = dict(r)
                d["info"] = json.loads(d["info"] or "{}")
                out.append(d)
            return out

    def attempts_for(self, tid: str) -> list[dict]:
        with self.engine.connect() as c:
            return [dict(r) for r in c.execute(sa.select(attempts).where(attempts.c.task_id == tid)
                                               .order_by(attempts.c.n)).mappings()]

    def finish(self, tid: str, owner: str, status: str, *, provider: Optional[str] = None, live: Optional[bool] = None,
               error_category: Optional[str] = None, error_message: Optional[str] = None,
               result_status: Optional[str] = None, model_versions: Optional[dict] = None,
               mode: Optional[str] = None) -> bool:
        assert status in TERMINAL
        t = now_iso()
        with self.engine.begin() as c:
            n = c.execute(tasks.update().where(tasks.c.id == tid, tasks.c.lease_owner == owner)
                          .values(status=status, current_stage="done" if status in ("completed", "partial") else None,
                                  provider=provider, live=live, mode=mode,
                                  batch_state=None,
                                  error_category=error_category, error_message=error_message, result_status=result_status,
                                  model_versions=json.dumps(model_versions) if model_versions else None,
                                  lease_owner=None, lease_expires=None, updated_at=t, finished_at=t)).rowcount
            if n == 1:
                c.execute(attempts.update().where(attempts.c.task_id == tid, attempts.c.worker == owner,
                                                  attempts.c.outcome.is_(None))
                          .values(outcome=status, provider=provider, error_category=error_category,
                                  error_message=error_message, finished_at=t))
        return n == 1  # False: the lease was lost (another worker owns the task now)

    # -- batch-inference queue --
    def defer_to_batch(self, tid: str, owner: str, key: str) -> bool:
        """processing -> queued + batch_state=waiting: released by the worker, not claimable until a batch
        result for ``key`` is imported (``batch_mark_ready``).  The attempt is closed as deferred."""
        t = now_iso()
        with self.engine.begin() as c:
            n = c.execute(tasks.update().where(tasks.c.id == tid, tasks.c.lease_owner == owner)
                          .values(status="queued", batch_state="waiting", batch_key=key, current_stage="batch_wait",
                                  lease_owner=None, lease_expires=None, updated_at=t)).rowcount
            if n == 1:
                c.execute(attempts.update().where(attempts.c.task_id == tid, attempts.c.worker == owner,
                                                  attempts.c.outcome.is_(None))
                          .values(outcome="deferred_to_batch", finished_at=t))
        return n == 1

    def batch_waiting(self) -> list[dict]:
        with self.engine.connect() as c:
            return [dict(r) for r in c.execute(sa.select(tasks.c.id, tasks.c.batch_key, tasks.c.image_sha256,
                                                         tasks.c.attempts, tasks.c.created_at)
                                               .where(tasks.c.status == "queued", tasks.c.batch_state == "waiting")
                                               .order_by(tasks.c.created_at)).mappings()]

    def batch_mark_ready(self, keys: list[str], info: Optional[dict] = None) -> list[str]:
        """Waiting tasks whose input was processed by an imported batch run become claimable again."""
        ready = [w for w in self.batch_waiting() if w["batch_key"] in set(keys)]
        for w in ready:
            self.stage(w["id"], w["attempts"], "batch_wait", "done", info or {})
            with self.engine.begin() as c:
                c.execute(tasks.update().where(tasks.c.id == w["id"], tasks.c.batch_state == "waiting")
                          .values(batch_state="ready", updated_at=now_iso()))
        return [w["id"] for w in ready]

    def batch_key_in_use(self, key: str, *, exclude: Optional[str] = None) -> bool:
        q = sa.select(sa.func.count()).select_from(tasks).where(tasks.c.batch_key == key)
        if exclude:
            q = q.where(tasks.c.id != exclude)
        with self.engine.connect() as c:
            return bool(c.execute(q).scalar())

    def request_cancel(self, tid: str) -> Optional[str]:
        """queued -> cancelled immediately; processing -> flag checked by the worker at the next stage boundary."""
        t = now_iso()
        with self.engine.begin() as c:
            if c.execute(tasks.update().where(tasks.c.id == tid, tasks.c.status == "queued")
                         .values(status="cancelled", cancel_requested=True, updated_at=t, finished_at=t)).rowcount:
                return "cancelled"
            if c.execute(tasks.update().where(tasks.c.id == tid, tasks.c.status == "processing")
                         .values(cancel_requested=True, updated_at=t)).rowcount:
                return "cancel_requested"
        row = self.get(tid)
        return row["status"] if row else None

    def cancel_requested(self, tid: str) -> bool:
        with self.engine.connect() as c:
            return bool(c.execute(sa.select(tasks.c.cancel_requested).where(tasks.c.id == tid)).scalar())

    def delete(self, tid: str) -> None:
        with self.engine.begin() as c:
            for t in (assets, stages, attempts):
                c.execute(t.delete().where(t.c.task_id == tid))
            c.execute(tasks.delete().where(tasks.c.id == tid))

    def expired(self, older_than_days: float) -> list[str]:
        cutoff = (now_dt() - dt.timedelta(days=older_than_days)).isoformat(timespec="seconds")
        with self.engine.connect() as c:
            return list(c.execute(sa.select(tasks.c.id).where(tasks.c.status.in_(TERMINAL),
                                                             tasks.c.finished_at < cutoff)).scalars())

    # -- assets --
    def add_assets(self, tid: str, items: list[tuple[str, str]]) -> dict[str, str]:
        out = {}
        with self.engine.begin() as c:
            c.execute(assets.delete().where(assets.c.task_id == tid))
            for rel, kind in items:
                aid = uuid.uuid4().hex
                c.execute(assets.insert().values(id=aid, task_id=tid, rel_path=rel, kind=kind))
                out[rel] = aid
        return out

    def assets_for(self, tid: str) -> dict[str, str]:
        with self.engine.connect() as c:
            return {r.rel_path: r.id for r in c.execute(sa.select(assets.c.id, assets.c.rel_path).where(assets.c.task_id == tid))}

    def asset(self, aid: str) -> Optional[dict]:
        with self.engine.connect() as c:
            r = c.execute(sa.select(assets).where(assets.c.id == aid)).mappings().first()
        return dict(r) if r else None

    def counts(self) -> dict:
        with self.engine.connect() as c:
            return {r.status: r.n for r in c.execute(sa.select(tasks.c.status, sa.func.count().label("n")).group_by(tasks.c.status))}
