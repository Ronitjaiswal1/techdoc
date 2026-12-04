"""Storage adapter.  Only a local-filesystem implementation exists; the interface is what the API
and worker use, so an object-store adapter can replace it without touching them."""
from __future__ import annotations

import io
import shutil
import zipfile
from pathlib import Path
from typing import Protocol


class Storage(Protocol):
    def save_upload(self, task_id: str, data: bytes, ext: str) -> str: ...
    def delete_task(self, task_id: str, upload_ref: str | None) -> None: ...
    def upload_path(self, ref: str) -> Path: ...
    def result_dir(self, task_id: str) -> Path: ...
    def resolve_result_file(self, task_id: str, rel: str) -> Path: ...
    def zip_results(self, task_id: str) -> bytes: ...
    def writable(self) -> bool: ...


class LocalStorage:
    """Layout:  uploads/ (inputs)  ·  results/<task>/ (outputs)  ·  tmp/ (intermediate, cleaned)."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        for d in ("uploads", "results", "tmp"):
            (self.root / d).mkdir(parents=True, exist_ok=True)

    def save_upload(self, task_id: str, data: bytes, ext: str) -> str:
        assert task_id.isalnum() and ext in ("png", "jpg")
        ref = f"uploads/{task_id}.{ext}"
        tmp = self.root / (ref + ".part")
        tmp.write_bytes(data)
        tmp.replace(self.root / ref)
        return ref

    def upload_path(self, ref: str) -> Path:
        return self._inside(self.root / ref)

    def result_dir(self, task_id: str) -> Path:
        assert task_id.isalnum()
        return self.root / "results" / task_id

    def resolve_result_file(self, task_id: str, rel: str) -> Path:
        """Path of a file inside a task's result directory; refuses traversal outside it."""
        base = self.result_dir(task_id).resolve()
        p = (base / rel).resolve()
        if not p.is_relative_to(base) or not p.is_file():
            raise FileNotFoundError(rel)
        return p

    def zip_results(self, task_id: str) -> bytes:
        base = self.result_dir(task_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(base.rglob("*")):
                if p.is_file() and not p.is_symlink():
                    z.write(p, p.relative_to(base).as_posix())
        return buf.getvalue()

    def delete_task(self, task_id: str, upload_ref: str | None) -> None:
        self.clear_result(task_id)
        if upload_ref:
            try:
                self.upload_path(upload_ref).unlink(missing_ok=True)
            except FileNotFoundError:
                pass

    def clear_result(self, task_id: str) -> None:
        shutil.rmtree(self.result_dir(task_id), ignore_errors=True)

    # -- batch-inference queue (outbox -> private Kaggle dataset; imports <- Kaggle run output) --
    @property
    def batch_root(self) -> Path:
        return self.root / "batch"

    def batch_enqueue(self, image: Path, key: str) -> Path:
        """Copy an upload into the outbox as ``<key>.<ext>`` (no user file name leaves the server)."""
        assert len(key) == 32 and key.isalnum()
        out = self.batch_root / "outbox"
        out.mkdir(parents=True, exist_ok=True)
        dst = out / f"{key}{Path(image).suffix.lower()}"
        if not dst.exists():
            tmp = dst.with_suffix(dst.suffix + ".part")
            shutil.copyfile(image, tmp)
            tmp.replace(dst)
        return dst

    def batch_outbox_file(self, key: str) -> Path | None:
        return next(iter(sorted((self.batch_root / "outbox").glob(f"{key}.*"))), None)

    def batch_prune(self, key: str) -> None:
        """Remove every batch copy of an input (outbox image + imported results)."""
        assert len(key) == 32 and key.isalnum()
        for p in (self.batch_root / "outbox").glob(f"{key}.*"):
            p.unlink(missing_ok=True)
        for d in (self.batch_root / "imports").glob(f"*/mvp/{key}"):
            shutil.rmtree(d, ignore_errors=True)

    def writable(self) -> bool:
        probe = self.root / ".write_probe"
        try:
            probe.write_text("ok")
            probe.unlink()
            return True
        except OSError:
            return False

    def _inside(self, p: Path) -> Path:
        p = p.resolve()
        if not p.is_relative_to(self.root):
            raise FileNotFoundError(str(p))
        return p
