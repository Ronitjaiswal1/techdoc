# %% [markdown]
# # 03 — MVP reconstruction (parser output → Hindi document)
# Generated from `notebooks/src/03_mvp_reconstruction.py` — edit the source, not this notebook.
#
# Inputs (attached automatically via kernel metadata):
# * notebook 01 output — `parsed/<doc_id>/parsed.json` + crops (real parser output, never re-simulated);
# * notebook 02 output — verified IndicTrans2 snapshot + measured best placeholder style;
# * `techdoc-samples` dataset — ground truth for evaluation where available.
#
# Output: `mvp/<doc_id>/{result.json, document.md, document.html, original.png, assets/}` + `mvp/summary.json`.

# %%
# {{CONFIG}}

# %%
import subprocess, sys, time
tc = CONFIG["translation"]
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                       f"transformers=={tc['transformers_version']}",
                       f"IndicTransToolkit=={tc['indictranstoolkit_version']}", "sentencepiece", "sacremoses"])

# %%
# {{TECHDOC_PACKAGE}}

# %%
import json, platform, resource, shutil
from pathlib import Path
import torch
from techdoc import metrics, protect, reconstruct, schema
from techdoc.translation import IndicTrans2Translator, translate_document

ROOT = Path("/kaggle/working") if Path("/kaggle").exists() else Path.cwd()
INP = Path("/kaggle/input")
OUT = ROOT / "mvp"; OUT.mkdir(exist_ok=True)

parsed = sorted(INP.rglob("parsed/*/parsed.json"))
assert parsed, "no parsed docs found under /kaggle/input (attach notebook 01 output)"
snap = [p.parent for p in INP.rglob("SNAPSHOT_INFO.json")]
smoke = sorted(INP.rglob("translation_smoke.json"))
style = tc["placeholder_style"]
if smoke:
    style = json.loads(smoke[0].read_text(encoding="utf-8"))["recommended_style"]
print(len(parsed), "parsed docs | snapshot:", snap[:1], "| placeholder style:", style)

if snap:
    model_src, token = str(snap[0]), None
    model_rev = json.loads((snap[0] / "SNAPSHOT_INFO.json").read_text())["sha"]
else:  # fallback: direct download with the secret
    from kaggle_secrets import UserSecretsClient
    model_src, token, model_rev = tc["model"], UserSecretsClient().get_secret(tc["hf_secret_name"]), None
tr = IndicTrans2Translator(model_src, token=token, num_beams=tc["num_beams"], batch_size=tc["batch_size"],
                           max_input_tokens=tc["max_input_tokens"], max_new_tokens=tc["max_new_tokens"])
token = None
DATA = Path(protect.__file__).parent / "data"
glossary = {k: v for k, v in json.loads((DATA / "glossary_hi.json").read_text(encoding="utf-8")).items() if not k.startswith("_")}
gts = {p.name[:-len(".gt.json")]: p for p in INP.rglob("*.gt.json")}
refs = {p.name[:-len(".ref.json")]: p for p in INP.rglob("*.ref.json")}
print("translator ready", tr.device, f"{tr.init_sec:.1f}s | GT available for", sorted(gts))

# %%
def math_preservation(doc):
    """Recognised inline math must appear verbatim in the Hindi text (100% target)."""
    total = kept = 0
    for b in doc["blocks"]:
        if b["type"] != "text" or b.get("translated_text") is None:
            continue
        for s in protect.find_protected(b["source_text"]):
            if s.kind == "math":
                total += 1
                kept += s.text in b["translated_text"]
    return kept, total

summary = {"model": tc["model"], "model_revision": model_rev, "placeholder_style": style, "device": tr.device,
           "translation_model_init_sec": tr.init_sec, "docs": []}
for pj in parsed:
    src = pj.parent
    doc_id = src.name
    d = OUT / doc_id
    rec = {"doc_id": doc_id}
    try:
        shutil.copytree(src, d, dirs_exist_ok=True, ignore=shutil.ignore_patterns("benchmark", "raw.json"))
        doc = json.loads(pj.read_text(encoding="utf-8"))
        schema.validate_document(doc)  # contract check on the handoff
        t = time.perf_counter()
        details = translate_document(doc, tr.translate_batch, glossary=glossary, placeholder_style=style)
        doc["metrics"]["translation_sec"] = time.perf_counter() - t
        doc["metrics"]["translation_model_init_sec"] = tr.init_sec
        for b in doc["blocks"]:
            if b["type"] == "equation" and b["latex"] and not metrics.braces_balanced(b["latex"]):
                b["warnings"].append("unbalanced braces in recognised LaTeX; inspect crop")
            if b["type"] == "text" and b.get("translated_text") is None:
                b["warnings"].append("translation unavailable; English source shown")
        doc["model_versions"]["translation"] = {"model": tc["model"], "revision": model_rev,
                                                "placeholder_style": style, "num_beams": tc["num_beams"]}
        doc["stage"] = "reconstructed"
        t = time.perf_counter()
        doc["status"] = schema.decide_status(doc)
        info = reconstruct.write_outputs(doc, d, sri=CONFIG["katex"]["sri"])
        doc["metrics"]["reconstruction_sec"] = time.perf_counter() - t
        if info["missing_assets"]:
            doc["warnings"].append(f"missing assets: {info['missing_assets']}")
            doc["status"] = "failed"
        m = doc["metrics"]
        parts = [m.get("preprocessing_sec"), m.get("parse_combined_sec"), m["translation_sec"], m["reconstruction_sec"]]
        m["total_latency_sec"] = sum(x for x in parts if x is not None)
        m["timing_notes"] = list(m.get("timing_notes", [])) + [
            "total_latency_sec = preprocessing + parse + translation + reconstruction; excludes model init, installs, "
            "downloads, queueing and the transfer between notebooks"]
        schema.validate_document(doc)
        # re-render now that the final status/metrics are set
        reconstruct.write_outputs(doc, d, sri=CONFIG["katex"]["sri"])
        (d / "result.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        (d / "translation_checks.json").write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
        review = [{"block_id": b["block_id"], "type": b["type"], "source_text": b.get("source_text"),
                   "translated_text": b.get("translated_text"), "latex": b.get("latex"),
                   "hindi_adequacy_1_to_5": None, "terminology_ok": None, "reading_order_ok": None,
                   "formula_correct": None, "figure_correct": None, "notes": None} for b in doc["blocks"]]
        (d / "review_template.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
        kept, total = math_preservation(doc)
        methods = [b.get("translation_method") for b in doc["blocks"] if b["type"] == "text"]
        rec.update(status=doc["status"], blocks=len(doc["blocks"]),
                   warnings=len(doc["warnings"]) + sum(len(b["warnings"]) for b in doc["blocks"]),
                   math_spans_preserved=kept, math_spans_total=total,
                   methods={k: methods.count(k) for k in set(methods)},
                   number_issue_blocks=sum(bool(v.get("numbers_missing")) for v in details.values()),
                   metrics={k: m.get(k) for k in ("total_latency_sec", "parse_combined_sec", "translation_sec",
                                                  "reconstruction_sec", "layout_sec", "ocr_sec", "math_ocr_sec")})
        if doc_id in gts:
            rec["eval"] = metrics.evaluate_page(json.loads(gts[doc_id].read_text(encoding="utf-8")), doc)
        if doc_id in refs:
            rec["eval_ref"] = metrics.word_recall_precision(json.loads(refs[doc_id].read_text(encoding="utf-8"))["words"], doc)
        print(doc_id, doc["status"], f"math {kept}/{total}", rec["methods"], f"{m['translation_sec']:.1f}s")
    except Exception as e:
        import traceback
        rec.update(status="failed", error=f"{type(e).__name__}: {e}", traceback=traceback.format_exc()[-3000:])
        print(doc_id, "FAILED", rec["error"])
    summary["docs"].append(rec)

summary["peak_gpu_mem_mb"] = round(torch.cuda.max_memory_allocated() / 2**20, 1) if torch.cuda.is_available() else None
summary["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
k = sum(r.get("math_spans_preserved", 0) for r in summary["docs"]); n = sum(r.get("math_spans_total", 0) for r in summary["docs"])
summary["math_preservation_rate"] = k / n if n else None
summary["math_preservation_n"] = n
ev = [r["eval"] for r in summary["docs"] if r.get("eval")]
if ev:
    summary["eval_aggregate"] = metrics.aggregate(ev)
(OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({k: v for k, v in summary.items() if k != "docs"}, ensure_ascii=False, indent=1))
assert any(r["status"] in ("completed", "partial") for r in summary["docs"]), "RECONSTRUCTION_FAILED for every document"

# %%
shutil.make_archive(str(ROOT / "mvp"), "zip", ROOT, "mvp")
from IPython.display import Markdown, display
first = next(r["doc_id"] for r in summary["docs"] if r["status"] != "failed")
display(Markdown((OUT / first / "document.md").read_text(encoding="utf-8")))
