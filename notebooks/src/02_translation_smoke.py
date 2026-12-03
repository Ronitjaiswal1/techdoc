# %% [markdown]
# # 02 — Translation validation (IndicTrans2 en→hi)
# Generated from `notebooks/src/02_translation_smoke.py` — edit the source, not this notebook.
#
# Validation lane for the canonical `techdoc.translation` / `techdoc.protect` modules (the very same code that notebook 03 uses).
# 1. Baseline: raw model on an original technical test set (no protection) — does it corrupt math/numbers?
# 2. Each placeholder style (`url`, `bracket`, `token`) — placeholder survival, protected-span loss, number preservation.
# 3. Recommends the style with the highest masked-path rate **and** zero protected loss.
# Requires the Kaggle Secret `HF_TOKEN` (read token of an account that accepted the gated checkpoint) attached to this notebook.

# %%
# {{CONFIG}}

# %%
import subprocess, sys, time
tc = CONFIG["translation"]
t0 = time.perf_counter()
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                       f"transformers=={tc['transformers_version']}",
                       f"IndicTransToolkit=={tc['indictranstoolkit_version']}", "sentencepiece", "sacremoses"])
print(f"install {time.perf_counter() - t0:.0f}s")

# %%
# {{TECHDOC_PACKAGE}}

# %%
import json, os, platform, resource
from pathlib import Path
import torch, transformers
from techdoc import protect
from techdoc.translation import IndicTrans2Translator

ROOT = Path("/kaggle/working") if Path("/kaggle").exists() else Path.cwd()
OUT = ROOT / "translation"; OUT.mkdir(exist_ok=True)

# Model source, in order of preference:
#  1. an attached private dataset with SNAPSHOT_INFO.json (no secret needed);
#  2. the gated HF repo via the Kaggle Secret HF_TOKEN -> snapshot exported to this notebook's
#     private output so notebook 03 loads it through kernel_sources without any secret.
snaps = [p.parent for p in Path("/kaggle/input").rglob("SNAPSHOT_INFO.json")]
if snaps:
    SNAP = snaps[0]
else:
    try:
        from kaggle_secrets import UserSecretsClient
        TOKEN = UserSecretsClient().get_secret("HF_TOKEN")
    except Exception as e:
        raise RuntimeError(f"KAGGLE_SECRET_MISSING: could not read secret 'HF_TOKEN' ({type(e).__name__}); "
                           "attach it via Add-ons > Secrets, or attach the private model dataset") from None
    from huggingface_hub import HfApi, snapshot_download
    SNAP = ROOT / "model_snapshot"
    sha = HfApi().model_info(tc["model"], token=TOKEN).sha
    snapshot_download(tc["model"], revision=sha, local_dir=str(SNAP), token=TOKEN,
                      allow_patterns=["*.json", "*.py", "*.safetensors", "model.SRC", "model.TGT", "LICENSE", "README.md"])
    del TOKEN
    import shutil as _sh
    _sh.rmtree(SNAP / ".cache", ignore_errors=True)
    (SNAP / "SNAPSHOT_INFO.json").write_text(json.dumps({"repo": tc["model"], "sha": sha}), encoding="utf-8", newline="\n")
model_sha = json.loads((SNAP / "SNAPSHOT_INFO.json").read_text())["sha"]
print("model snapshot", SNAP, model_sha, sorted(p.name for p in SNAP.iterdir()))
tr = IndicTrans2Translator(str(SNAP), num_beams=tc["num_beams"], batch_size=tc["batch_size"],
                           max_input_tokens=tc["max_input_tokens"], max_new_tokens=tc["max_new_tokens"])
env = {"python": platform.python_version(), "torch": torch.__version__, "transformers": transformers.__version__,
       "device": tr.device, "fp16": tr.fp16, "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
       "model": tc["model"], "model_revision": model_sha, "init_sec": round(tr.init_sec, 2)}
print(env)

# %%
DATA = Path(protect.__file__).parent / "data"
tests = json.loads((DATA / "translation_testset.json").read_text(encoding="utf-8"))
glossary = {k: v for k, v in json.loads((DATA / "glossary_hi.json").read_text(encoding="utf-8")).items() if not k.startswith("_")}

# 1. baseline (no protection): how often does the raw model alter protected content?
t = time.perf_counter()
raw_out = tr.translate_batch([x["text"] for x in tests])
baseline_sec = time.perf_counter() - t
baseline = []
for x, y in zip(tests, raw_out):
    spans = protect.find_protected(x["text"])
    w, checks = protect.verify_translation(x["text"], y, spans, glossary)
    baseline.append({"id": x["id"], "source": x["text"], "hindi": y, "warnings": w, "checks": checks})
    print(x["id"], "|", y)

# %%
# 2. protection styles
styles = {}
for style in ["url", "bracket", "token"]:
    rows, t = [], time.perf_counter()
    for x in tests:
        r = protect.translate_text(x["text"], tr.translate_batch, style=style, glossary=glossary)
        rows.append({"id": x["id"], "source": x["text"], "hindi": r.text, "method": r.method,
                     "warnings": r.warnings, "checks": r.checks})
    sec = time.perf_counter() - t
    prot_total = sum(r["checks"].get("protected_total", 0) for r in rows)
    styles[style] = {
        "seconds": round(sec, 2),
        "masked_rate": sum(r["method"] in ("masked", "copied") for r in rows) / len(rows),
        "spanwise": sum(r["method"] == "spanwise" for r in rows),
        "failed": sum(r["method"] == "failed" for r in rows),
        "protected_total": prot_total,
        "protected_lost": sum(r["checks"].get("protected_lost", 0) for r in rows),
        "number_issues": sum(bool(r["checks"].get("numbers_missing")) for r in rows),
        "rows_with_warnings": sum(bool(r["warnings"]) for r in rows),
        "rows": rows,
    }
    print(style, {k: v for k, v in styles[style].items() if k != "rows"})

def score(s):
    return (s["failed"] == 0, s["protected_lost"] == 0, s["masked_rate"], -s["number_issues"], -s["rows_with_warnings"])
best = max(styles, key=lambda k: score(styles[k]))
print("recommended placeholder style:", best)

# %%
# 3. determinism of the recommended style (beam search should be deterministic)
again = [protect.translate_text(x["text"], tr.translate_batch, style=best, glossary=glossary).text for x in tests]
deterministic = all(a == r["hindi"] for a, r in zip(again, styles[best]["rows"]))

base_summary = {
    "protected_lost": sum(b["checks"]["protected_lost"] for b in baseline),
    "protected_total": sum(b["checks"]["protected_total"] for b in baseline),
    "number_issues": sum(bool(b["checks"]["numbers_missing"]) for b in baseline),
    "seconds": round(baseline_sec, 2),
}
report = {
    "env": env, "n_sentences": len(tests), "baseline_unprotected": base_summary,
    "styles": {k: {kk: vv for kk, vv in v.items() if kk != "rows"} for k, v in styles.items()},
    "recommended_style": best, "deterministic": deterministic,
    "peak_gpu_mem_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1) if torch.cuda.is_available() else None,
    "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    "note": "Automatic checks only (preservation, script, length, repetition, glossary). Hindi adequacy requires human review: see review_template.json.",
}
(OUT / "translation_smoke.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
(OUT / "translation_rows.json").write_text(json.dumps({"baseline": baseline, **{k: v["rows"] for k, v in styles.items()}},
                                                     ensure_ascii=False, indent=2), encoding="utf-8")
review = [{"id": r["id"], "source": r["source"], "hindi": r["hindi"], "adequacy_1_to_5": None, "fluency_1_to_5": None,
           "terminology_ok": None, "notes": None} for r in styles[best]["rows"]]
(OUT / "review_template.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
print(json.dumps(report, ensure_ascii=False, indent=1))
assert styles[best]["failed"] == 0, "translation failures"
assert styles[best]["protected_lost"] == 0, "protected content lost even with best style"
