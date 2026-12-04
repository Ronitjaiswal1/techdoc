"""Build a release archive of the committed tree, refusing anything that looks like a credential or model cache.

  python scripts/make_release.py            # -> var/release/techdoc-<version>-<commit>.zip + .sha256

Only files tracked by git at HEAD are included (`git archive`), so git-ignored material never enters it: Kaggle and
HF credentials, `.env`, `var/` (uploads, venvs), `runs/` (downloaded Kaggle outputs), model snapshots,
`frontend/node_modules` and `.next`. Before archiving, every tracked path and text file is scanned; any hit aborts.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BAD_PATH = re.compile(r"(^|/)(kaggle\.json|credentials\.json|access_token\.txt|\.env(\.[^/]*)?|id_rsa[^/]*|[^/]*\.pem|"
                      r"[^/]*\.safetensors|[^/]*\.bin|[^/]*\.pdparams|node_modules|\.next)(/|$)")
ALLOWED_PATH = {".env.example"}
SECRET = re.compile(rb"(KGAT_[0-9a-f]{16,}|hf_[A-Za-z0-9]{30,}|\"key\"\s*:\s*\"[0-9a-f]{32}\"|AKIA[0-9A-Z]{16}|"
                    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----)")
MAX_FILE = 25 * 2**20


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def main() -> int:
    if git("status", "--porcelain").strip():
        print("working tree has uncommitted changes; commit first so the archive matches a commit", file=sys.stderr)
        return 1
    files = git("ls-files", "-z").split("\0")
    problems = []
    for f in filter(None, files):
        if BAD_PATH.search(f) and f not in ALLOWED_PATH:
            problems.append(f"forbidden path: {f}")
            continue
        p = ROOT / f
        if not p.is_file():
            continue
        if p.stat().st_size > MAX_FILE:
            problems.append(f"file over {MAX_FILE // 2**20} MB (model cache?): {f}")
        elif SECRET.search(p.read_bytes()):
            problems.append(f"credential-like content: {f}")
    if problems:
        print("refusing to build the release:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    commit = git("rev-parse", "--short", "HEAD").strip()
    out = ROOT / "var" / "release" / f"techdoc-{version}-{commit}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    git("archive", "--format=zip", f"--prefix=techdoc-{version}/", "-o", str(out), "HEAD")
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    out.with_suffix(".zip.sha256").write_text(f"{digest}  {out.name}\n", encoding="utf-8", newline="\n")
    print(f"{out.relative_to(ROOT)}  {out.stat().st_size / 2**20:.1f} MB  {len([f for f in files if f])} files  sha256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
