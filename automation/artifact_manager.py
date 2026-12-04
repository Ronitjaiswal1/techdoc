"""Download and verify kernel outputs.  'Success' requires artifact integrity, not just
a COMPLETE status."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _docs(root: Path, name: str) -> list[Path]:
    return sorted(root.rglob(name))


def verify(stage: str, out_dir: Path) -> dict:
    from techdoc import reconstruct, schema
    problems, info = [], {}
    stage = {"batch_parser": "parser", "batch_reconstruction": "reconstruction"}.get(stage, stage)
    if stage == "parser":
        man = next(iter(out_dir.rglob("parsed/manifest.json")), None)
        docs = _docs(out_dir, "parsed.json")
        info["docs"] = len(docs)
        if man is None:
            problems.append("parsed/manifest.json missing")
        if not docs:
            problems.append("no parsed.json produced")
        for p in docs:
            d = json.loads(p.read_text(encoding="utf-8"))
            try:
                schema.validate_document(d)
            except Exception as e:
                problems.append(f"{p.parent.name}: schema invalid: {str(e)[:200]}")
            miss = reconstruct.missing_assets(d, p.parent)
            if miss:
                problems.append(f"{p.parent.name}: missing assets {miss[:5]}")
        if man is not None:
            m = json.loads(man.read_text(encoding="utf-8"))
            failed = [r["doc_id"] for r in m["docs"] if r["status"] != "ok"]
            info["failed_docs"] = failed
            if failed:
                problems.append(f"pages failed to parse: {failed}")
    elif stage == "translation":
        rep = next(iter(out_dir.rglob("translation_smoke.json")), None)
        if rep is None:
            problems.append("translation_smoke.json missing")
        else:
            r = json.loads(rep.read_text(encoding="utf-8"))
            best = r["styles"][r["recommended_style"]]
            info.update(recommended_style=r["recommended_style"], best=best, baseline=r["baseline_unprotected"])
            if best["failed"] or best["protected_lost"]:
                problems.append("best style still loses protected content or fails")
    elif stage in ("reconstruction",):
        docs = _docs(out_dir, "result.json")
        info["docs"] = len(docs)
        if not docs:
            problems.append("no result.json produced")
        for p in docs:
            d = json.loads(p.read_text(encoding="utf-8"))
            try:
                schema.validate_document(d)
            except Exception as e:
                problems.append(f"{p.parent.name}: schema invalid: {str(e)[:200]}")
            miss = reconstruct.missing_assets(d, p.parent)
            for f in ("document.md", "document.html"):
                if not (p.parent / f).is_file():
                    miss.append(f)
            if miss:
                problems.append(f"{p.parent.name}: missing {miss[:5]}")
            untranslated = [b["block_id"] for b in d["blocks"] if b["type"] == "text" and b.get("translated_text") is None]
            if untranslated:
                problems.append(f"{p.parent.name}: untranslated blocks {untranslated[:5]}")
    elif stage == "wheel_cache":
        man = next(iter(out_dir.rglob("wheels/manifest.json")), None)
        if man is None:
            problems.append("wheels/manifest.json missing")
        else:
            m = json.loads(man.read_text(encoding="utf-8"))
            info.update(wheels=len(m["wheels"]), total_mb=m["total_mb"], download_sec=m["download_sec"])
            names = {w["name"] for w in m["wheels"]}
            if not any(n.startswith("paddlepaddle_gpu-") for n in names):
                problems.append("paddlepaddle-gpu wheel missing")
            # the wheels themselves stay on Kaggle (orchestrator.OUTPUT_PATTERN); the kernel asserted they exist and
            # the manifest records their sha256
            if any(len(w.get("sha256") or "") != 64 or "mb" not in w for w in m["wheels"]):
                problems.append("manifest entry without size/sha256")
    elif stage == "review":
        if not _docs(out_dir, "quality_report.json"):
            problems.append("quality_report.json missing")
    return {"ok": not problems, "problems": problems, "info": info}
