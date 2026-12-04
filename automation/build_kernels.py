"""Generate Kaggle kernels from notebooks/src/*.py (percent format) + src/techdoc.

  python automation/build_kernels.py            # all kernels
  python automation/build_kernels.py parser     # one stage

Writes kernels/<stage>/{<slug>.ipynb, kernel-metadata.json} and a copy of the
notebook under notebooks/.  The techdoc package and configs/pipeline.json are
embedded verbatim, so every notebook runs exactly the reviewed code.  Returns the
SHA-256 of the generated notebook (used by the orchestrator to refuse resubmitting
unchanged code after a code failure).
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "src" / "techdoc"
CONFIG_PATH = ROOT / "configs" / "pipeline.json"


def load_config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def git_rev() -> str:
    try:
        rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        return rev + ("-dirty" if dirty else "")
    except Exception:
        return "unknown"


def package_cell() -> str:
    files = {}
    for p in sorted(PKG.rglob("*")):
        if p.is_file() and p.suffix in (".py", ".json") and "__pycache__" not in p.parts:
            files[p.relative_to(PKG.parent).as_posix()] = p.read_text(encoding="utf-8")
    payload = json.dumps(files, ensure_ascii=False, indent=0)
    if "'''" in payload:
        raise ValueError("package source contains ''' which would break the embedded raw string")
    return (
        f"# techdoc package — generated from src/techdoc @ {git_rev()}. DO NOT EDIT HERE.\n"
        "import json as _json, sys as _sys, importlib as _il\n"
        "from pathlib import Path as _P\n"
        f"_FILES = _json.loads(r'''{payload}''')\n"
        "_base = _P('/tmp/techdoc_pkg')\n"
        "for _rel, _src in _FILES.items():\n"
        "    _f = _base / _rel; _f.parent.mkdir(parents=True, exist_ok=True); _f.write_text(_src, encoding='utf-8')\n"
        "if str(_base) not in _sys.path: _sys.path.insert(0, str(_base))\n"
        "import techdoc; print('techdoc', techdoc.__version__, 'schema', techdoc.SCHEMA_VERSION)\n"
    )


def parse_percent(src: str) -> list[dict]:
    cells, cur, kind = [], [], None
    for line in src.splitlines():
        m = re.match(r"^# %%(?:\s*\[(\w+)\])?", line)
        if m:
            if kind is not None:
                cells.append({"kind": kind, "lines": cur})
            kind, cur = (m.group(1) or "code"), []
        else:
            cur.append(line)
    if kind is not None:
        cells.append({"kind": kind, "lines": cur})
    out = []
    for c in cells:
        lines = c["lines"]
        while lines and not lines[-1].strip():
            lines.pop()
        while lines and not lines[0].strip():
            lines.pop(0)
        if c["kind"] == "markdown":
            lines = [re.sub(r"^# ?", "", l) for l in lines]
        out.append({"kind": c["kind"], "text": "\n".join(lines)})
    return out


def to_ipynb(cells: list[dict]) -> dict:
    nb_cells = []
    for c in cells:
        src = c["text"].splitlines(keepends=True)
        if c["kind"] == "markdown":
            nb_cells.append({"cell_type": "markdown", "metadata": {}, "source": src})
        else:
            nb_cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": src})
    return {"cells": nb_cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                           "language_info": {"name": "python"}},
            "nbformat": 4, "nbformat_minor": 5}


def build(stage: str, cfg: dict | None = None) -> dict:
    cfg = cfg or load_config()
    k = cfg["kernels"][stage]
    src = (ROOT / "notebooks" / "src" / k["source"]).read_text(encoding="utf-8")
    cells = parse_percent(src)
    pkg = package_cell()
    # JSON is embedded as a string and parsed at runtime (true/false/null are not Python
    # literals — a bare json.dumps here once failed on Kaggle with NameError: false).
    cfg_json = json.dumps(cfg, indent=1, ensure_ascii=False)
    if "'''" in cfg_json:
        raise ValueError("config contains triple quotes")
    cfg_cell = ("import json as _json\nCONFIG = _json.loads(r'''" + cfg_json + "''')\n"
                "KERNEL_STAGE = " + repr(stage) + "\nCODE_REVISION = " + repr(git_rev()))
    for c in cells:
        if c["kind"] == "code":
            c["text"] = c["text"].replace("# {{TECHDOC_PACKAGE}}", pkg).replace("# {{CONFIG}}", cfg_cell)
            ast.parse(c["text"])  # syntax gate: refuse to emit a notebook that cannot parse
    nb = to_ipynb(cells)
    text = json.dumps(nb, ensure_ascii=False, indent=1)
    out_dir = ROOT / "kernels" / stage
    out_dir.mkdir(parents=True, exist_ok=True)
    owner = cfg["kaggle_owner"]
    slug = k["slug"]
    (out_dir / f"{slug}.ipynb").write_text(text, encoding="utf-8", newline="\n")
    if k.get("notebook_copy", True):  # batch kernels reuse a G1 source; keep notebooks/ the G1 version
        (ROOT / "notebooks").mkdir(exist_ok=True)
        (ROOT / "notebooks" / Path(k["source"]).with_suffix(".ipynb").name).write_text(text, encoding="utf-8", newline="\n")
    alias = {"samples": cfg["samples_dataset"], "model": cfg.get("model_dataset"), "inbox": cfg.get("batch_inbox_dataset")}
    datasets = [alias.get(d) or d for d in k.get("datasets", [])]
    meta = {
        "id": f"{owner}/{slug}", "title": slug, "code_file": f"{slug}.ipynb", "language": "python",
        "kernel_type": "notebook", "is_private": True, "enable_gpu": bool(k["gpu"]), "enable_tpu": False,
        "enable_internet": True, "dataset_sources": datasets,
        "kernel_sources": [f"{owner}/{cfg['kernels'][d]['slug']}" for d in k.get("kernels", [])],
        "competition_sources": [], "model_sources": [],
    }
    (out_dir / "kernel-metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8", newline="\n")
    digest = hashlib.sha256(text.encode()).hexdigest()
    return {"stage": stage, "path": str(out_dir), "slug": meta["id"], "sha256": digest, "revision": git_rev(),
            "gpu": meta["enable_gpu"]}


if __name__ == "__main__":
    cfg = load_config()
    stages = sys.argv[1:] or list(cfg["kernels"])
    for s in stages:
        if not (ROOT / "notebooks" / "src" / cfg["kernels"][s]["source"]).is_file():
            print("skip (no source yet):", s)
            continue
        print(json.dumps(build(s, cfg)))
