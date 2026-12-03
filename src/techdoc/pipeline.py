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
