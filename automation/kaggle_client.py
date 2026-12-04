"""Thin wrapper over the *official* Kaggle CLI (v2.x), invoked as ``python -m kaggle``.

Only commands verified against ``kaggle kernels --help`` of the installed CLI are used:
push (-p, --accelerator, -t), status, logs, output (-p, -o, -q), list --mine.
Credentials are never read or printed here; the CLI resolves them itself.

Note: the CLI is run with the kernel/dataset folder as *cwd* and ``-p .`` because
CLI 2.2.5 on Windows builds broken temp paths from relative paths containing '/'.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

TERMINAL = {"COMPLETE", "ERROR", "CANCEL_ACKNOWLEDGED", "CANCELLED"}


class KaggleCLIError(RuntimeError):
    pass


def _run(args: list[str], cwd: Path | None = None, timeout: int = 600) -> str:
    r = subprocess.run([sys.executable, "-m", "kaggle", *args], cwd=cwd, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout)
    out = (r.stdout or "") + (r.stderr or "")
    if r.returncode != 0:
        raise KaggleCLIError(f"kaggle {' '.join(args[:2])} failed ({r.returncode}): {out[-800:]}")
    return out


def version() -> str:
    return _run(["--version"]).strip()


def whoami_kernels(limit: int = 5) -> str:
    return _run(["kernels", "list", "--mine", "--page-size", str(limit)])


def push(kernel_dir: Path, accelerator: str | None = None, timeout_sec: int | None = None) -> int | None:
    args = ["kernels", "push", "-p", "."]
    if accelerator:
        args += ["--accelerator", accelerator]
    if timeout_sec:
        args += ["-t", str(timeout_sec)]
    out = _run(args, cwd=kernel_dir)
    m = re.search(r"Kernel version (\d+) successfully pushed", out)
    if not m:
        raise KaggleCLIError("push did not confirm a version: " + out[-500:])
    return int(m.group(1))


def status(slug: str) -> str:
    out = _run(["kernels", "status", slug])
    m = re.search(r"KernelWorkerStatus\.([A-Z_]+)", out) or re.search(r'status "?([a-zA-Z_]+)"?', out)
    return m.group(1).upper() if m else "UNKNOWN"


def logs(slug: str) -> str:
    try:
        return _run(["kernels", "logs", slug], timeout=300)
    except KaggleCLIError as e:
        return f"<logs unavailable: {e}>"


def output(slug: str, dest: Path, pattern: str | None = None) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    _run(["kernels", "output", slug, "-p", str(dest.resolve()), "-o", "-q",
          *(["--file-pattern", pattern] if pattern else [])], timeout=1800)
    return [p for p in dest.rglob("*") if p.is_file()]


def dataset_version(folder: Path, message: str) -> str:
    return _run(["datasets", "version", "-p", ".", "-m", message, "-r", "skip"], cwd=folder, timeout=1800)


def dataset_create(folder: Path) -> str:
    """Create a dataset from ``folder`` (dataset-metadata.json inside). Kaggle datasets are private
    unless --public is passed; it never is here."""
    return _run(["datasets", "create", "-p", ".", "-r", "skip"], cwd=folder, timeout=1800)


def dataset_status(ref: str) -> str:
    return _run(["datasets", "status", ref], timeout=120).strip().splitlines()[-1].strip().lower()


def dataset_exists(ref: str) -> bool:
    try:
        dataset_status(ref)
        return True
    except KaggleCLIError:
        return False
