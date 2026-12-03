# %% [markdown]
# # 01 — Document parser (PP-StructureV3)
# Generated from `notebooks/src/01_document_parser.py` by `automation/build_kernels.py` — edit the source, not this notebook.
#
# * Input: every page image in the attached private dataset `techdoc-samples` (falls back to built-in synthetic pages).
# * Parser: PaddleOCR 3.8.0 PP-StructureV3 defaults — PP-DocLayout_plus-L layout, PP-OCRv5 server det/rec, PP-FormulaNet_plus-L formulas.
# * Output: `parsed/<doc_id>/{parsed.json, raw.json, original.png, layout.png, assets/}` + `parsed/manifest.json` + parser-only evaluation when ground truth exists.
# * No fabricated values: anything not measured is `null` with a note.

# %%
# {{CONFIG}}

# %%
import json, os, platform, subprocess, sys, time
from pathlib import Path
ROOT = Path("/kaggle/working") if Path("/kaggle").exists() else Path.cwd()
OUT = ROOT / "parsed"; OUT.mkdir(parents=True, exist_ok=True)

def sh(cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return (r.stdout + r.stderr).strip()

gpu = sh("nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader")
HAS_GPU = "MiB" in gpu
USE_GPU = HAS_GPU and CONFIG["parser"].get("use_gpu_if_available", False)
print("python", platform.python_version(), "| GPU:", gpu if HAS_GPU else "none", "| USE_GPU:", USE_GPU)

# %%
t_install = time.perf_counter()
pp = CONFIG["parser"]
if USE_GPU:
    cmd = [sys.executable, "-m", "pip", "install", "-q", f"paddlepaddle-gpu=={pp['paddle_version']}",
           "-i", pp["paddle_gpu_index"]]
else:
    cmd = [sys.executable, "-m", "pip", "install", "-q", f"paddlepaddle=={pp['paddle_version']}"]
subprocess.check_call(cmd)
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", f"paddleocr[doc-parser]=={pp['paddleocr_version']}"])
print(f"install {time.perf_counter() - t_install:.0f}s")

# %%
# {{TECHDOC_PACKAGE}}

# %%
os.environ.setdefault("PADDLE_PDX_MODEL_SOURCE", pp.get("model_source", "huggingface"))
os.environ["PADDLE_PDX_PIPELINE_BENCHMARK"] = "True"   # official per-stage timing hook
import resource
import paddle
from PIL import Image, ImageOps
from paddleocr import PPStructureV3
try:
    from paddleocr import benchmark
except Exception as e:  # timing becomes null, documented
    benchmark = None
    print("benchmark hook unavailable:", e)

import techdoc
from techdoc import layout, metrics, schema

if USE_GPU:
    assert paddle.device.is_compiled_with_cuda(), "GPU Paddle wheel not active"
DEVICE = "gpu:0" if USE_GPU else "cpu"
opts = dict(device=DEVICE, use_doc_orientation_classify=False, use_doc_unwarping=False,
            use_textline_orientation=False, use_table_recognition=False, use_seal_recognition=False,
            use_formula_recognition=True, use_chart_recognition=False, **pp.get("model_overrides", {}))
t = time.perf_counter()
engine = PPStructureV3(**opts)
init_sec = time.perf_counter() - t
import paddleocr, importlib.metadata as im
versions = {"python": platform.python_version(), "paddle": paddle.__version__,
            "paddleocr": paddleocr.__version__, "paddlex": im.version("paddlex"), "techdoc": techdoc.__version__,
            "device": DEVICE, "gpu": gpu if HAS_GPU else None, "parser_settings": opts}
print(versions, f"init {init_sec:.1f}s")

# %%
def find_inputs():
    roots = [Path("/kaggle/input")] if Path("/kaggle/input").exists() else []
    imgs = []
    for r in roots:
        for ext in ("*.png", "*.jpg", "*.jpeg", "*.webp", "*.PNG", "*.JPG"):
            imgs += [p for p in r.rglob(ext) if "/assets/" not in p.as_posix()]
    imgs = sorted(set(imgs))
    if not imgs:  # self-contained fallback
        from techdoc import synthetic
        imgs = synthetic.generate(ROOT / "synthetic_inputs")
    only = CONFIG["parser"].get("only_docs")
    if only:
        imgs = [p for p in imgs if p.stem in only]
    return imgs

def preprocess(path: Path):
    """EXIF normalisation + RGB; upscale small pages (OCR degrades below ~1000px)."""
    im0 = Image.open(path)
    im1 = ImageOps.exif_transpose(im0).convert("RGB")
    scale = 1.0
    min_side = CONFIG["parser"].get("min_long_side", 1400)
    if max(im1.size) < min_side:
        scale = min_side / max(im1.size)
        im1 = im1.resize((round(im1.width * scale), round(im1.height * scale)), Image.LANCZOS)
    return im1, scale

def stage_times(bench_dir: Path):
    """Map PaddleX benchmark rows to contract stages. Returns (dict, notes)."""
    import csv
    notes, out = [], {"layout_sec": None, "ocr_sec": None, "math_ocr_sec": None}
    files = list(bench_dir.glob("*.csv"))
    if not files:
        return out, ["benchmark CSV not produced; stage timings null"]
    rows = []
    for f in files:
        with open(f, newline="") as fh:
            rows += [dict(r, _file=f.name) for r in csv.DictReader(fh)]
    return out, [f"benchmark rows captured: {len(rows)} (mapped locally)"]

inputs = find_inputs()
print(len(inputs), "input page(s):", [p.name for p in inputs])

# %%
manifest = {"versions": versions, "model_init_sec": init_sec, "docs": []}
for src in inputs:
    doc_id = src.stem
    d = OUT / doc_id; d.mkdir(parents=True, exist_ok=True)
    rec = {"doc_id": doc_id, "input": src.name}
    try:
        t0 = time.perf_counter()
        img, scale = preprocess(src)
        img.save(d / "original.png")
        prep = time.perf_counter() - t0
        if benchmark is not None:
            benchmark.reset()
        t1 = time.perf_counter()
        results = list(engine.predict(str(d / "original.png")))
        parse_sec = time.perf_counter() - t1
        if len(results) != 1:
            raise RuntimeError(f"expected 1 page result, got {len(results)}")
        r = results[0]
        r.save_to_json(str(d / "raw.json"))
        raw = json.loads((d / "raw.json").read_text(encoding="utf-8")) if (d / "raw.json").is_file() else r.json
        if benchmark is not None:
            bdir = d / "benchmark"; bdir.mkdir(exist_ok=True)
            try:
                benchmark.save_pipeline_data(str(bdir))
            except Exception as e:
                print("benchmark save failed:", e)
        blocks, warns, diag = layout.build_blocks(raw, img, d, order_strategy=CONFIG["parser"].get("order_strategy", "parser"))
        layout.draw_overlay(img, blocks).save(d / "layout.png")
        st, notes = stage_times(d / "benchmark")
        doc = dict(task_id=f"{doc_id}-{int(time.time())}", status="processing", stage="parsed",
                   image_width=img.width, image_height=img.height, source_asset="original.png",
                   metrics=dict(preprocessing_sec=prep, parse_combined_sec=parse_sec, model_init_sec=init_sec,
                                timing_notes=notes + ([f"input upscaled x{scale:.3f}"] if scale != 1 else []), **st),
                   model_versions=versions, blocks=blocks, warnings=warns)
        schema.validate_document(doc)
        (d / "parsed.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        rec.update(status="ok", blocks=len(blocks), warnings=len(warns) + sum(len(b["warnings"]) for b in blocks),
                   parse_sec=round(parse_sec, 2), diag=diag)
        ref_path = src.parent / f"{doc_id}.ref.json"
        if ref_path.is_file():  # real page: approximate PDF text-layer reference
            rec["eval_ref"] = metrics.word_recall_precision(json.loads(ref_path.read_text(encoding="utf-8"))["words"], doc)
        gt_path = src.parent / f"{doc_id}.gt.json"
        if gt_path.is_file():
            gt = json.loads(gt_path.read_text(encoding="utf-8"))
            if scale != 1:
                for b in gt["blocks"]:
                    b["bbox"] = [round(v * scale) for v in b["bbox"]]
            ev = metrics.evaluate_page(gt, doc)
            (d / "eval_parser.json").write_text(json.dumps(ev, indent=2), encoding="utf-8")
            rec["eval"] = ev
        print(doc_id, "OK", rec["blocks"], "blocks", f"{parse_sec:.1f}s", "warnings:", rec["warnings"])
    except Exception as e:
        import traceback
        rec.update(status="failed", error=f"{type(e).__name__}: {e}", traceback=traceback.format_exc()[-3000:])
        print(doc_id, "FAILED", rec["error"])
    manifest["docs"].append(rec)

manifest["peak_rss_mb"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
evals = [r["eval"] for r in manifest["docs"] if r.get("eval")]
if evals:
    manifest["eval_aggregate"] = metrics.aggregate(evals)
(OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(manifest.get("eval_aggregate"), indent=1))
ok = [r for r in manifest["docs"] if r["status"] == "ok"]
assert ok, "no page parsed successfully"

# %%
import shutil
shutil.make_archive(str(ROOT / "parsed"), "zip", ROOT, "parsed")
for r in manifest["docs"]:
    print(r["doc_id"], r["status"], {k: r.get("eval", {}).get(k) for k in ("cer_page", "formula_exact_match", "reading_order_pairwise", "figure_retention")})
