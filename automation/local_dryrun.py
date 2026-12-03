"""Integration dry run of the reconstruction path on REAL parser output with a MOCK translator.

Purpose: catch contract/integration bugs locally before spending Kaggle GPU time.
The mock output is never reported as a translation result (written under runs/dryrun/).

  python automation/local_dryrun.py runs/parser/v2/output
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from techdoc import metrics  # noqa: E402
from techdoc.pipeline import finalize_document  # noqa: E402


def reconstruct_missing(doc, d):
    from techdoc import reconstruct
    return reconstruct.missing_assets(doc, d)


def mock(batch):
    return ["[MOCK-हिंदी] " + s for s in batch]


def main(parser_out: Path):
    cfg = json.loads((ROOT / "configs/pipeline.json").read_text())
    out = ROOT / "runs" / "dryrun"
    shutil.rmtree(out, ignore_errors=True)
    gts = {p.name[:-len(".gt.json")]: p for p in (ROOT / "samples").rglob("*.gt.json")}
    rows = []
    for pj in sorted(parser_out.rglob("parsed/*/parsed.json")):
        d = out / pj.parent.name
        shutil.copytree(pj.parent, d, ignore=shutil.ignore_patterns("benchmark", "raw.json"))
        doc = json.loads(pj.read_text(encoding="utf-8"))
        doc, _, rec = finalize_document(doc, mock, d, translation_meta={"model": "MOCK (dry run, not a translation)"},
                                        sri=cfg["katex"]["sri"])
        info = {"missing_assets": reconstruct_missing(doc, d)}
        row = {"doc": d.name, "status": doc["status"], "blocks": len(doc["blocks"]), "missing_assets": info["missing_assets"],
               "spanwise": sum(b.get("translation_method") == "spanwise" for b in doc["blocks"]),
               "failed": sum(b.get("translation_method") == "failed" for b in doc["blocks"])}
        if d.name in gts:
            ev = metrics.evaluate_page(json.loads(gts[d.name].read_text(encoding="utf-8")), doc)
            row.update({k: ev[k] for k in ("cer_page", "formula_exact_match", "reading_order_pairwise", "figure_retention", "block_recall")})
        rows.append(row)
    kx = subprocess.run(["node", str(ROOT / "automation/katex_check.js"), *map(str, out.rglob("result.json"))],
                        capture_output=True, text=True)
    katex = json.loads(kx.stdout) if kx.returncode == 0 else {"error": kx.stderr[-500:]}
    print(json.dumps({"docs": rows, "katex": {Path(k).parent.name: {kk: v[kk] for kk in ("total", "ok")} for k, v in katex.items()}
                      if "error" not in katex else katex}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
