"""Run the real PP-StructureV3 parser locally (CPU) through techdoc.pipeline.

  .venv-ml/Scripts/python.exe scripts/local_parse.py <image> [<image>...] --out runs/local_parse

Requires the isolated ML venv (paddlepaddle 3.2.2 + paddleocr[doc-parser] 3.8.0).
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from techdoc import pipeline  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("images", nargs="+")
ap.add_argument("--out", default=str(ROOT / "runs" / "local_parse"))
a = ap.parse_args()
t = time.perf_counter()
engine, versions, init_sec, bench = pipeline.create_parser("cpu")
print(f"init {init_sec:.1f}s", versions["paddle"], versions["paddleocr"], flush=True)
for img in map(Path, a.images):
    doc, rec = pipeline.parse_page(engine, img, Path(a.out) / img.stem, versions=versions, init_sec=init_sec, bench=bench)
    print(json.dumps({k: rec.get(k) for k in ("doc_id", "blocks", "warnings", "parse_sec")}),
          json.dumps({k: rec.get("eval", {}).get(k) for k in ("cer_page", "formula_display_recall", "formula_exact_match",
                                                                "reading_order_pairwise", "figure_retention")}), flush=True)
print(f"total {time.perf_counter() - t:.1f}s")
