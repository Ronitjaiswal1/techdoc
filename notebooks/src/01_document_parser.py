# %% [markdown]
# # 01 — Document parser (PP-StructureV3)
# Generated from `notebooks/src/01_document_parser.py` by `automation/build_kernels.py` — edit the source, not this notebook.
#
# * Input: every page image in the attached private dataset `techdoc-samples` (falls back to built-in synthetic pages).
# * Parser: PaddleOCR 3.8.0 PP-StructureV3 defaults — PP-DocLayout_plus-L layout, PP-OCRv5 server det/rec, PP-FormulaNet_plus-L formulas.
# * Logic: `techdoc.pipeline.parse_page` (the same code the application uses).
# * Output: `parsed/<doc_id>/{parsed.json, raw.json, original.png, layout.png, assets/}` + `parsed/manifest.json` + evaluation where references exist.

# %%
# {{CONFIG}}

# %%
import json, platform, subprocess, sys, time
from pathlib import Path
ROOT = Path("/kaggle/working") if Path("/kaggle").exists() else Path.cwd()
OUT = ROOT / "parsed"; OUT.mkdir(parents=True, exist_ok=True)
pp = CONFIG["parser"]

def sh(cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return (r.stdout + r.stderr).strip()

gpu = sh("nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader")
HAS_GPU = "MiB" in gpu
# a kernel configured with a GPU (configs/pipeline.json kernels.<stage>.gpu) always uses it
USE_GPU = HAS_GPU and (pp.get("use_gpu_if_available", False) or CONFIG["kernels"][KERNEL_STAGE].get("gpu", False))
print("python", platform.python_version(), "| GPU:", gpu if HAS_GPU else "none", "| USE_GPU:", USE_GPU)

# %%
t_install = time.perf_counter()
if USE_GPU:
    # wheels cached by kernel techdoc-10 (attached input): local install instead of the slow Paddle index (485 s)
    cache = sorted({w.parent for w in Path("/kaggle/input").rglob(f"paddlepaddle_gpu-{pp['paddle_version']}-*.whl")})
    if cache:
        cmd = [sys.executable, "-m", "pip", "install", "-q", "--no-index", "--find-links", str(cache[0]),
               f"paddlepaddle-gpu=={pp['paddle_version']}"]
    else:
        cmd = [sys.executable, "-m", "pip", "install", "-q", f"paddlepaddle-gpu=={pp['paddle_version']}", "-i", pp["paddle_gpu_index"]]
    print("paddlepaddle-gpu from", cache[0] if cache else pp["paddle_gpu_index"])
else:
    cmd = [sys.executable, "-m", "pip", "install", "-q", f"paddlepaddle=={pp['paddle_version']}"]
subprocess.check_call(cmd)
if USE_GPU:
    # Paddle's CUDA wheels replace NCCL with a version the preinstalled torch was not built against
    # (batch_parser v2: "libtorch_cuda.so: undefined symbol: ncclCommWindowDeregister"), and paddlex imports torch
    # indirectly (modelscope). The parser does not use torch, so it is removed from this session only.
    subprocess.check_call([sys.executable, "-m", "pip", "uninstall", "-y", "-q", "torch", "torchvision", "torchaudio"])
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", f"paddleocr[doc-parser]=={pp['paddleocr_version']}"])
print(f"install {time.perf_counter() - t_install:.0f}s")

# %%
# {{TECHDOC_PACKAGE}}

# %%
import os, resource
os.environ.setdefault("PADDLE_PDX_MODEL_SOURCE", pp.get("model_source", "huggingface"))
from techdoc import metrics, pipeline
DEVICE = "gpu:0" if USE_GPU else "cpu"
engine, versions, init_sec, bench = pipeline.create_parser(DEVICE, pp.get("model_overrides"))
versions["gpu"] = gpu if HAS_GPU else None
print(versions, f"init {init_sec:.1f}s", "| benchmark hook:", bench is not None)

# %%
def find_inputs():
    imgs = []
    if Path("/kaggle/input").exists():
        for ext in ("*.png", "*.jpg", "*.jpeg", "*.webp", "*.PNG", "*.JPG"):
            imgs += [p for p in Path("/kaggle/input").rglob(ext) if "/assets/" not in p.as_posix()]
    imgs = sorted(set(imgs))
    if not imgs:  # self-contained fallback
        from techdoc import synthetic
        imgs = synthetic.generate(ROOT / "synthetic_inputs")
    only = pp.get("only_docs")
    return [p for p in imgs if not only or p.stem in only]

inputs = find_inputs()
print(len(inputs), "input page(s):", [p.name for p in inputs])

manifest = {"versions": versions, "model_init_sec": init_sec, "docs": []}
for src in inputs:
    try:
        doc, rec = pipeline.parse_page(engine, src, OUT / src.stem, versions=versions, init_sec=init_sec, bench=bench,
                                       min_long_side=pp.get("min_long_side", 1400),
                                       order_strategy=pp.get("order_strategy", "parser"))
        print(src.stem, "OK", rec["blocks"], "blocks", f"{rec['parse_sec']:.1f}s", "warnings:", rec["warnings"],
              {k: rec.get("eval", {}).get(k) for k in ("cer_page", "formula_exact_match", "reading_order_pairwise")},
              rec.get("eval_ref"))
    except Exception as e:
        import traceback
        rec = {"doc_id": src.stem, "status": "failed", "error": f"{type(e).__name__}: {e}",
               "traceback": traceback.format_exc()[-3000:]}
        print(src.stem, "FAILED", rec["error"])
    manifest["docs"].append(rec)

manifest["peak_rss_mb"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
evals = [r["eval"] for r in manifest["docs"] if r.get("eval")]
if evals:
    manifest["eval_aggregate"] = metrics.aggregate(evals)
(OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
print(json.dumps(manifest.get("eval_aggregate"), indent=1))
assert any(r["status"] == "ok" for r in manifest["docs"]), "no page parsed successfully"

# %%
import shutil
shutil.make_archive(str(ROOT / "parsed"), "zip", ROOT, "parsed")
