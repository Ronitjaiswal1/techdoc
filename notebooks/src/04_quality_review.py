# %% [markdown]
# # 04 — Quality review (CPU)
# Generated from `notebooks/src/04_quality_review.py` — edit the source, not this notebook.
#
# Independent re-validation of notebook 03 output: schema, asset integrity, warning taxonomy, measured metrics vs
# the MVP targets, and human-review metrics **only** where filled review files exist (`*review_filled*.json` in an
# attached private dataset).  Unmeasured targets are reported as `pending`, never as met.

# %%
# {{CONFIG}}

# %%
# {{TECHDOC_PACKAGE}}

# %%
import json, re
from collections import Counter
from pathlib import Path
from techdoc import metrics, reconstruct, schema

ROOT = Path("/kaggle/working") if Path("/kaggle").exists() else Path.cwd()
INP = Path("/kaggle/input")
OUT = ROOT / "review"; OUT.mkdir(exist_ok=True)
results = sorted(INP.rglob("mvp/*/result.json"))
assert results, "no result.json found (attach notebook 03 output)"
gts = {p.name[:-len(".gt.json")]: p for p in INP.rglob("*.gt.json")}
reviews = {}
for p in INP.rglob("*review_filled*.json"):
    for r in json.loads(p.read_text(encoding="utf-8")):
        reviews.setdefault(p.parent.name, []).append(r)

def warn_category(w):
    for cat, rx in [("missing_content", "not covered|missing"), ("reading_order", "reading-order"),
                    ("placeholder_fallback", "span-wise|placeholder"), ("numbers", "number"),
                    ("untranslated", "untranslated|English word"), ("terminology", "terminology"),
                    ("ocr_confidence", "confidence"), ("formula", "formula|LaTeX|braces"),
                    ("table_image", "table preserved"), ("length_ratio", "length ratio"),
                    ("hallucination", "repeated"), ("duplicate", "duplicate")]:
        if re.search(rx, w, re.I):
            return cat
    return "other"

pages, cats, schema_ok = [], Counter(), 0
for rp in results:
    d = rp.parent
    doc = json.loads(rp.read_text(encoding="utf-8"))
    row = {"doc_id": d.name, "status": doc["status"]}
    try:
        schema.validate_document(doc); schema_ok += 1; row["schema_valid"] = True
    except Exception as e:
        row["schema_valid"] = False; row["schema_error"] = str(e)[:300]
    row["missing_assets"] = reconstruct.missing_assets(doc, d)
    row["html_present"] = (d / "document.html").is_file()
    html = (d / "document.html").read_text(encoding="utf-8") if row["html_present"] else ""
    row["html_math_nodes"] = html.count("data-latex=")
    ws = doc["warnings"] + [w for b in doc["blocks"] for w in b["warnings"]]
    row["warning_categories"] = Counter(warn_category(w) for w in ws)
    cats.update(row["warning_categories"])
    row["blocks"] = Counter(b["type"] for b in doc["blocks"])
    row["methods"] = Counter(b.get("translation_method") for b in doc["blocks"] if b["type"] == "text")
    if d.name in gts:
        row["eval"] = metrics.evaluate_page(json.loads(gts[d.name].read_text(encoding="utf-8")), doc)
    pages.append(row)

agg = metrics.aggregate([p["eval"] for p in pages if p.get("eval")])
summary = next(iter(INP.rglob("mvp/summary.json")), None)
summary = json.loads(summary.read_text(encoding="utf-8")) if summary else {}

def target(name, value, n, op, thr):
    if value is None or not n:
        return {"metric": name, "value": None, "n": n, "target": f"{op} {thr}", "verdict": "pending (not measured)"}
    ok = value <= thr if op == "<=" else value >= thr
    return {"metric": name, "value": round(value, 4), "n": n, "target": f"{op} {thr}", "verdict": "met" if ok else "NOT met"}

targets = [
    target("CER (page-level, synthetic GT)", agg.get("cer_page"), agg.get("cer_page__n"), "<=", 0.03),
    target("CER (matched blocks)", agg.get("cer_matched"), agg.get("cer_matched__n"), "<=", 0.03),
    target("Formula normalized exact match", agg.get("formula_exact_match"), agg.get("formula_exact_match__n"), ">=", 0.85),
    target("Reading order (pairwise)", agg.get("reading_order_pairwise"), agg.get("reading_order_pairwise__n"), ">=", 0.95),
    target("Figure retention", agg.get("figure_retention"), agg.get("figure_retention__n"), ">=", 0.95),
    target("Math preservation after recognition", summary.get("math_preservation_rate"), summary.get("math_preservation_n"), ">=", 1.0),
    target("Schema validity", schema_ok / len(pages), len(pages), ">=", 1.0),
]
human = {}
for doc_id, rows in reviews.items():
    ad = [r["hindi_adequacy_1_to_5"] for r in rows if r.get("hindi_adequacy_1_to_5") is not None]
    human[doc_id] = {"adequacy_mean": sum(ad) / len(ad) if ad else None, "n": len(ad)}
targets.append({"metric": "Human Hindi adequacy (1-5)", "value": human or None, "n": sum(h["n"] for h in human.values()),
                "target": "review", "verdict": "measured" if human else "pending (no filled review files attached)"})

report = {"pages": pages, "aggregate_eval": agg, "targets": targets, "warning_categories": cats,
          "reconstruction_summary": {k: v for k, v in summary.items() if k != "docs"},
          "caveat": "Automatic metrics on synthetic pages measure the pipeline on clean renders with exact ground truth; "
                    "they are not a substitute for evaluation on real held-out documents."}
(OUT / "quality_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=dict), encoding="utf-8", newline="\n")
lines = ["# Quality report", "", "| metric | value | n | target | verdict |", "|---|---|---|---|---|"]
lines += [f"| {t['metric']} | {t['value']} | {t['n']} | {t['target']} | {t['verdict']} |" for t in targets]
lines += ["", "## Pages", "", "| doc | status | schema | missing assets | cer_page | formula EM | order | figures |", "|---|---|---|---|---|---|---|---|"]
for p in pages:
    e = p.get("eval", {})
    f = lambda k: "—" if e.get(k) is None else f"{e[k]:.3f}"
    lines.append(f"| {p['doc_id']} | {p['status']} | {p['schema_valid']} | {len(p['missing_assets'])} | {f('cer_page')} | "
                 f"{f('formula_exact_match')} | {f('reading_order_pairwise')} | {f('figure_retention')} |")
lines += ["", "## Warning categories", ""] + [f"- {k}: {v}" for k, v in cats.most_common()]
(OUT / "quality_report.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
print("\n".join(lines))
