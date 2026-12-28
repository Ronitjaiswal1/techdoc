"""Copy recorded pipeline results into pages-demo/recorded/ for the static GitHub Pages viewer and CI e2e.

The viewer replays REAL outputs: the v2 Kaggle-CPU batch run of the full pipeline
(PP-StructureV3 -> masked IndicTrans2 dist-200M -> reconstruction). Nothing is generated here;
files are copied byte for byte, and only openly licensed pages (CC BY 4.0 arXiv + synthetic) are included.

    python scripts/export_pages_demo.py [--run runs/reconstruction/v2/output/mvp]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "pages-demo" / "recorded"

PAGES = {
    "syn_math_calculus": ("Synthetic · calculus notes", "synthetic page generated for this project"),
    "syn_physics_newton": ("Synthetic · Newton's laws", "synthetic page generated for this project"),
    "syn_exam_physics": ("Synthetic · physics exam sheet", "synthetic page generated for this project"),
    "syn_cs_two_column": ("Synthetic · two-column CS page", "synthetic page generated for this project"),
    "arxiv_math_bernoulli_p5": ("arXiv · Bernoulli energy (math)", "arXiv:2612.03754 p.5, CC BY 4.0"),
    "arxiv_cs_rank_p5": ("arXiv · rank manipulation (CS)", "arXiv:2612.04355 p.5, CC BY 4.0"),
    "arxiv_physics_2col_eq_p3": ("arXiv · Shaderous, two-column (physics)", "arXiv:2611.31162 p.3, CC BY 4.0"),
    "arxiv_physics_2col_fig_p5": ("arXiv · Shaderous, figure page (physics)", "arXiv:2611.31162 p.5, CC BY 4.0"),
}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="runs/reconstruction/v2/output/mvp")
    args = ap.parse_args()
    run = ROOT / args.run
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    index = []
    for pid, (label, licence) in PAGES.items():
        src = run / pid
        result = json.loads((src / "result.json").read_text(encoding="utf-8"))
        dst = OUT / pid
        (dst / "assets").mkdir(parents=True)
        # result.json, the page, the layout overlay and every block crop. document.html/.md are not copied:
        # the app re-renders them from result.json (BatchArtifactProvider), and the viewer does not use them.
        for name in ("result.json", "original.png", "layout.png"):
            shutil.copyfile(src / name, dst / name)
        for b in result["blocks"]:
            if b.get("source_asset"):
                shutil.copyfile(src / b["source_asset"], dst / b["source_asset"])
        index.append({
            "id": pid, "label": label, "licence": licence, "status": result["status"],
            "blocks": len(result["blocks"]), "device": result["model_versions"].get("device"),
            "result_sha256": sha256(dst / "result.json"),
        })
    (OUT / "index.json").write_text(json.dumps({
        "run": args.run.replace("\\", "/"),
        "description": "Recorded Kaggle-CPU batch run (v2) of the full pipeline. Not live inference.",
        "pages": index,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"exported {len(index)} pages to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
