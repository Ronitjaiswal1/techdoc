"""Page-level parsing pipeline shared by notebook 01 and local/application runners.

Single implementation of: preprocessing -> PP-StructureV3 inference -> block
conversion -> validation -> evaluation.  Paddle is imported lazily.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Optional

from . import layout, metrics, schema

PARSER_DEFAULTS = dict(use_doc_orientation_classify=False, use_doc_unwarping=False,
                       use_textline_orientation=False, use_table_recognition=False, use_seal_recognition=False,
                       use_formula_recognition=True, use_chart_recognition=False)


def create_parser(device: str = "cpu", overrides: Optional[dict] = None, benchmark: bool = True):
    """Returns (engine, versions, init_sec, benchmark_module_or_None)."""
    if benchmark:
        os.environ["PADDLE_PDX_PIPELINE_BENCHMARK"] = "True"  # must precede the paddleocr import
    import importlib.metadata as im
    import platform

    import paddle
    import paddleocr
    from paddleocr import PPStructureV3
    bench = None
    if benchmark:
        try:
            from paddleocr import benchmark as bench
        except Exception:
            bench = None
    opts = dict(device=device, **PARSER_DEFAULTS, **(overrides or {}))
    t = time.perf_counter()
    engine = PPStructureV3(**opts)
    init = time.perf_counter() - t
    from . import __version__
    versions = {"python": platform.python_version(), "paddle": paddle.__version__,
                "paddleocr": paddleocr.__version__, "paddlex": im.version("paddlex"), "techdoc": __version__,
                "device": device, "parser_settings": opts}
    return engine, versions, init, bench


def preprocess(path: Path, min_long_side: int = 1400):
    """EXIF normalisation + RGB; upscale small pages (OCR degrades on small text)."""
    from PIL import Image, ImageOps
    with Image.open(path) as im0:
        im1 = ImageOps.exif_transpose(im0).convert("RGB")
    scale = 1.0
    if max(im1.size) < min_long_side:
        scale = min_long_side / max(im1.size)
        im1 = im1.resize((round(im1.width * scale), round(im1.height * scale)), Image.LANCZOS)
    return im1, scale


def parse_page(engine, src: Path, out_dir: Path, *, versions: dict, init_sec: float, bench=None,
               min_long_side: int = 1400, order_strategy: str = "parser", task_id: Optional[str] = None,
               gt_dir: Optional[Path] = None) -> tuple[dict, dict]:
    """Parse one page into ``out_dir`` (parsed.json, raw.json, original.png, layout.png, assets/).

    Returns (validated document dict, run record).  Raises on inference failure.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    rec: dict = {"doc_id": src.stem, "input": src.name}
    t0 = time.perf_counter()
    img, scale = preprocess(src, min_long_side)
    img.save(out_dir / "original.png")
    prep = time.perf_counter() - t0
    if bench is not None:
        try:
            bench.reset()
        except Exception:
            pass
    t1 = time.perf_counter()
    results = list(engine.predict(str(out_dir / "original.png")))
    parse_sec = time.perf_counter() - t1
    if len(results) != 1:
        raise RuntimeError(f"expected 1 page result, got {len(results)}")
    results[0].save_to_json(str(out_dir / "raw.json"))
    raw = json.loads((out_dir / "raw.json").read_text(encoding="utf-8"))
    notes = []
    if bench is not None:
        bdir = out_dir / "benchmark"
        bdir.mkdir(exist_ok=True)
        try:
            bench.save_pipeline_data(str(bdir))
            notes.append("PaddleX benchmark CSVs saved (benchmark/); stage mapping in reports")
        except Exception as e:
            notes.append(f"benchmark save failed: {type(e).__name__}")
    blocks, warns, diag = layout.build_blocks(raw, img, out_dir, order_strategy=order_strategy)
    layout.draw_overlay(img, blocks).save(out_dir / "layout.png")
    if scale != 1:
        notes.append(f"input upscaled x{scale:.3f}; bboxes refer to original.png")
    doc = dict(task_id=task_id or f"{src.stem}-{int(time.time())}", status="processing", stage="parsed",
               image_width=img.width, image_height=img.height, source_asset="original.png",
               metrics=dict(preprocessing_sec=prep, parse_combined_sec=parse_sec, model_init_sec=init_sec,
                            layout_sec=None, ocr_sec=None, math_ocr_sec=None, timing_notes=notes),
               model_versions=versions, blocks=blocks, warnings=warns)
    schema.validate_document(doc)
    (out_dir / "parsed.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    rec.update(status="ok", blocks=len(blocks), warnings=len(warns) + sum(len(b["warnings"]) for b in blocks),
               parse_sec=round(parse_sec, 2), diag=diag, scale=scale)
    gt_dir = gt_dir or src.parent
    ref_path = gt_dir / f"{src.stem}.ref.json"
    if ref_path.is_file():
        rec["eval_ref"] = metrics.word_recall_precision(json.loads(ref_path.read_text(encoding="utf-8"))["words"], doc)
    gt_path = gt_dir / f"{src.stem}.gt.json"
    if gt_path.is_file():
        gt = json.loads(gt_path.read_text(encoding="utf-8"))
        if scale != 1:
            for b in gt["blocks"]:
                b["bbox"] = [round(v * scale) for v in b["bbox"]]
        rec["eval"] = metrics.evaluate_page(gt, doc)
    return doc, rec


# ----------------------------------------------------------------------------- translate + reconstruct
def math_preservation(doc: dict) -> tuple[int, int]:
    """Recognised inline math must appear verbatim in the Hindi text (100% target)."""
    from . import protect
    total = kept = 0
    for b in doc["blocks"]:
        if b["type"] != "text" or b.get("translated_text") is None:
            continue
        for s in protect.find_protected(b["source_text"]):
            if s.kind == "math":
                total += 1
                kept += s.text in b["translated_text"]
    return kept, total


def load_glossary() -> dict:
    p = Path(__file__).parent / "data" / "glossary_hi.json"
    return {k: v for k, v in json.loads(p.read_text(encoding="utf-8")).items() if not k.startswith("_")}


def finalize_document(doc: dict, translate_batch, out_dir: Path, *, translation_meta: dict,
                      placeholder_style: str = "url", glossary: Optional[dict] = None,
                      sri: Optional[dict] = None, init_sec: Optional[float] = None,
                      progress=None) -> tuple[dict, dict, dict]:
    """Parsed document (stage=parsed, crops already in ``out_dir``) -> translated, validated,
    reconstructed document.  Writes result.json, document.md/html, translation_checks.json and
    review_template.json into ``out_dir``.

    Returns (doc, translation check details, record).  Shared by notebook 03 and ml_engine.
    ``progress(stage, state, info)`` reports real stage boundaries (translation per text block).
    """
    def report(stage, state, **info):
        if progress:
            progress(stage, state, info)
    from . import reconstruct
    from .translation import translate_document
    schema.validate_document(doc)  # contract check on the handoff
    t = time.perf_counter()
    report("translation", "running", done=0, total=None)
    details = translate_document(doc, translate_batch, glossary=glossary, placeholder_style=placeholder_style,
                                 progress=lambda d, n: report("translation", "running", done=d, total=n))
    report("translation", "done")
    doc["metrics"]["translation_sec"] = time.perf_counter() - t
    doc["metrics"]["translation_model_init_sec"] = init_sec
    for b in doc["blocks"]:
        if b["type"] == "equation" and b["latex"] and not metrics.braces_balanced(b["latex"]):
            b["warnings"].append("unbalanced braces in recognised LaTeX; inspect crop")
        if b["type"] == "text" and b.get("translated_text") is None:
            b["warnings"].append("translation unavailable; English source shown")
    doc["model_versions"]["translation"] = dict(translation_meta, placeholder_style=placeholder_style)
    doc["stage"] = "reconstructed"
    report("reconstruction", "running")
    t = time.perf_counter()
    doc["status"] = schema.decide_status(doc)
    kw = {"sri": sri} if sri else {}
    info = reconstruct.write_outputs(doc, out_dir, **kw)
    doc["metrics"]["reconstruction_sec"] = time.perf_counter() - t
    if info["missing_assets"]:
        doc["warnings"].append(f"missing assets: {info['missing_assets']}")
        doc["status"] = "failed"
    report("reconstruction", "done")
    report("validation", "running")
    m = doc["metrics"]
    parts = [m.get("preprocessing_sec"), m.get("parse_combined_sec"), m["translation_sec"], m["reconstruction_sec"]]
    m["total_latency_sec"] = sum(x for x in parts if x is not None)
    m["timing_notes"] = list(m.get("timing_notes", [])) + [
        "total_latency_sec = preprocessing + parse + translation + reconstruction; excludes model init, installs, "
        "downloads, queueing and any transfer between stages"]
    schema.validate_document(doc)
    reconstruct.write_outputs(doc, out_dir, **kw)  # re-render with the final status/metrics
    (out_dir / "result.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "translation_checks.json").write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
    review = [{"block_id": b["block_id"], "type": b["type"], "source_text": b.get("source_text"),
               "translated_text": b.get("translated_text"), "latex": b.get("latex"),
               "hindi_adequacy_1_to_5": None, "terminology_ok": None, "reading_order_ok": None,
               "formula_correct": None, "figure_correct": None, "notes": None} for b in doc["blocks"]]
    (out_dir / "review_template.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
    kept, total = math_preservation(doc)
    report("validation", "done")
    methods = [b.get("translation_method") for b in doc["blocks"] if b["type"] == "text"]
    rec = dict(doc_id=out_dir.name, status=doc["status"], blocks=len(doc["blocks"]),
               warnings=len(doc["warnings"]) + sum(len(b["warnings"]) for b in doc["blocks"]),
               math_spans_preserved=kept, math_spans_total=total,
               methods={k: methods.count(k) for k in set(methods)},
               number_issue_blocks=sum(bool(v.get("numbers_missing")) for v in details.values()),
               metrics={k: m.get(k) for k in ("total_latency_sec", "parse_combined_sec", "translation_sec",
                                              "reconstruction_sec", "layout_sec", "ocr_sec", "math_ocr_sec")})
    return doc, details, rec
