# %% [markdown]
# # 10 — PaddlePaddle GPU wheel cache (batch mode)
# Generated from `notebooks/src/10_paddle_gpu_wheels.py` — edit the source, not this notebook.
#
# Downloads `paddlepaddle-gpu` and its CUDA dependencies once from the official Paddle index and keeps them as this
# kernel's private output. The GPU batch parser (`techdoc-11`) attaches that output and installs from local disk:
# measured, installing from the Paddle index inside the parser took 485 s (CPU wheel: 38 s), which dominated a
# demo-sized batch. No GPU needed here. Apache-2.0 wheels, kept private, unmodified.

# %%
# {{CONFIG}}

# %%
import hashlib, json, platform, subprocess, sys, time
from pathlib import Path

pp = CONFIG["parser"]
OUT = Path("/kaggle/working/wheels") if Path("/kaggle").exists() else Path.cwd() / "wheels"
OUT.mkdir(parents=True, exist_ok=True)
t = time.perf_counter()
subprocess.check_call([sys.executable, "-m", "pip", "download", "-q", "-d", str(OUT),
                       f"paddlepaddle-gpu=={pp['paddle_version']}", "-i", pp["paddle_gpu_index"]])
sec = time.perf_counter() - t
files = sorted(OUT.glob("*.whl"))
assert any(f.name.startswith(f"paddlepaddle_gpu-{pp['paddle_version']}-") for f in files), "paddlepaddle-gpu wheel missing"
manifest = {"python": platform.python_version(), "paddle_version": pp["paddle_version"], "index": pp["paddle_gpu_index"],
            "download_sec": round(sec, 1), "total_mb": round(sum(f.stat().st_size for f in files) / 2**20, 1),
            "wheels": [{"name": f.name, "mb": round(f.stat().st_size / 2**20, 1),
                        "sha256": hashlib.sha256(f.read_bytes()).hexdigest()} for f in files]}
(OUT / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
print(f"{len(files)} wheels, {manifest['total_mb']} MB, downloaded in {sec:.0f}s")
