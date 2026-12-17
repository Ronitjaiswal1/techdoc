"""techdoc-20: fine-tune IndicTrans2 en-indic dist-200M on Shiksha (technical English->Hindi) and evaluate.

Runs on one Kaggle GPU. Order: baseline evaluation -> fine-tuning with validation-based checkpoint selection ->
evaluation of the selected checkpoint with exactly the same code -> paired bootstrap -> techdoc pipeline checks ->
optional COMET. The test sets are never used for any decision (checkpoint selection uses validation only).

Inputs (private Kaggle datasets):
  techdoc-ft-shiksha-enhi             train/valid/test_shiksha/test_flores .jsonl.gz, prep_stats.json, techdoc_pkg.zip
  techdoc-indictrans2-en-indic-dist-200m  pinned base model snapshot (HF commit 2cfd0a2, MIT)
Outputs (/kaggle/working/ft): metrics.json, train_log.jsonl, predictions_*.jsonl, pipeline_checks.json, model/ (fp16)
"""
import contextlib, gzip, json, math, os, re, random, shutil, subprocess, sys, time, zipfile
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
from pathlib import Path

CFG = {
    "seed": 13,
    "lr": 5e-5, "warmup_steps": 400, "min_lr_ratio": 0.1, "weight_decay": 0.0, "grad_clip": 1.0,
    "batch_size": 32, "grad_accum": 2,           # up to 32 pairs per micro-batch, 2 micro-batches per step
    "batch_tokens": 3000,                        # cap on pairs x longest side per micro-batch (v2 ran out of memory
                                                 # on 32 long pairs: the 122k-entry vocabulary makes logits large)
    "epochs": 2, "label_smoothing": 0.1, "max_tokens": 200,
    "eval_every": 800,                           # optimizer steps
    "val_gen_n": 500,                            # validation sentences decoded (greedy) at every eval
    "patience": 4,                               # evals without validation chrF++ gain before stopping
    "max_train_hours": 4.5,
    "beams": 5, "eval_batch": 48, "max_new_tokens": 256,
    "bootstrap": 300,
}
DRY = os.environ.get("FT_DRYRUN") == "1"   # tiny CPU smoke test of the whole script
if DRY:
    CFG.update(epochs=1, eval_every=2, val_gen_n=4, beams=2, eval_batch=4, bootstrap=5, patience=2, grad_accum=2,
               batch_size=4, warmup_steps=2)
T0 = time.time()
WORK = Path(os.environ.get("FT_WORK", "/kaggle/working/ft")); WORK.mkdir(parents=True, exist_ok=True)


def log(*a):
    print(f"[{(time.time() - T0) / 60:6.1f} min]", *a, flush=True)


if not DRY:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "transformers==4.53.2",
                           "IndicTransToolkit==1.1.1", "sentencepiece", "sacremoses", "sacrebleu==2.5.1"])
log("pip done")

import numpy as np
import torch
import sacrebleu
import transformers
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
from IndicTransToolkit.processor import IndicProcessor

random.seed(CFG["seed"]); np.random.seed(CFG["seed"]); torch.manual_seed(CFG["seed"])
INP = Path(os.environ.get("FT_INPUT", "/kaggle/input"))
DATA = next(INP.rglob("prep_stats.json")).parent  # Kaggle stores the .jsonl.gz files decompressed
SNAP = next(INP.rglob("SNAPSHOT_INFO.json")).parent
pkg = next(INP.rglob("techdoc_pkg.zip"), None)
if pkg:
    zipfile.ZipFile(pkg).extractall(WORK.parent / "pkg")
    sys.path.insert(0, str(WORK.parent / "pkg"))
else:  # Kaggle may have unpacked the zip
    sys.path.insert(0, str(next(INP.rglob("techdoc/protect.py")).parent.parent))
from techdoc import protect

dev = "cuda" if torch.cuda.is_available() else "cpu"
if dev == "cpu" and not DRY:
    subprocess.run(["nvidia-smi"])
    raise SystemExit("NO_GPU: this session has no CUDA device; push with --accelerator NvidiaTeslaT4")


def amp():
    return torch.autocast("cuda", dtype=torch.float16) if dev == "cuda" else contextlib.nullcontext()


env = {"python": sys.version.split()[0], "torch": torch.__version__, "transformers": transformers.__version__,
       "sacrebleu": sacrebleu.__version__, "gpu": torch.cuda.get_device_name(0) if dev == "cuda" else None,
       "base_model": json.loads((SNAP / "SNAPSHOT_INFO.json").read_text()), "cfg": CFG,
       "data": json.loads((DATA / "prep_stats.json").read_text())}
log(json.dumps(env)[:600])


def load(name):
    p = DATA / f"{name}.jsonl"
    f = open(p, encoding="utf-8") if p.exists() else gzip.open(DATA / f"{name}.jsonl.gz", "rt", encoding="utf-8")
    with f:
        return [json.loads(l) for l in f]


train, valid, t_shiksha, t_flores = load("train"), load("valid"), load("test_shiksha"), load("test_flores")
if DRY:
    train, valid, t_shiksha, t_flores = train[:48], valid[:8], t_shiksha[:6], t_flores[:6]
log("sizes", len(train), len(valid), len(t_shiksha), len(t_flores))

tok = AutoTokenizer.from_pretrained(str(SNAP), trust_remote_code=True)
model = AutoModelForSeq2SeqLM.from_pretrained(str(SNAP), trust_remote_code=True, torch_dtype=torch.float32).to(dev)
n_params = sum(p.numel() for p in model.parameters())
log("params", n_params)

# ---------------------------------------------------------------- evaluation helpers (same code before and after)
def translate(sents, beams, bs=None):
    bs = bs or CFG["eval_batch"]
    model.eval()
    order = sorted(range(len(sents)), key=lambda i: len(sents[i]))
    out = [None] * len(sents)
    for i in range(0, len(order), bs):
        idx = order[i:i + bs]
        ip = IndicProcessor(inference=True)  # fresh per batch: placeholder queue stays in sync
        pre = ip.preprocess_batch([sents[j] for j in idx], src_lang="eng_Latn", tgt_lang="hin_Deva")
        enc = tok(pre, truncation=True, max_length=256, padding="longest", return_tensors="pt").to(dev)
        with torch.inference_mode(), amp():
            gen = model.generate(**enc, num_beams=beams, max_new_tokens=CFG["max_new_tokens"], use_cache=True,
                                 min_length=0, num_return_sequences=1)
        dec = tok.batch_decode(gen, skip_special_tokens=True, clean_up_tokenization_spaces=True)
        for j, h in zip(idx, ip.postprocess_batch(dec, lang="hin_Deva")):
            out[j] = h
    return out


def scores(hyps, refs):
    s = {"chrf++": sacrebleu.corpus_chrf(hyps, [refs], word_order=2).score,
         "bleu": sacrebleu.corpus_bleu(hyps, [refs]).score}
    try:
        s["spbleu_flores200"] = sacrebleu.corpus_bleu(hyps, [refs], tokenize="flores200").score
    except Exception as e:  # spm model download can fail; reported as null
        s["spbleu_flores200"] = None; s["spbleu_error"] = type(e).__name__
    return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in s.items()}


# ---------------------------------------------------------------- tokenised training data
def encode(pairs):
    ip = IndicProcessor(inference=False)
    src = ip.preprocess_batch([p["en"] for p in pairs], src_lang="eng_Latn", tgt_lang="hin_Deva")
    tgt = ip.preprocess_batch([p["hi"] for p in pairs], src_lang="hin_Deva", is_target=True)
    x = tok(src, truncation=False)["input_ids"]
    y = tok(text_target=tgt, truncation=False)["input_ids"]
    keep = [(a, b) for a, b in zip(x, y) if len(a) <= CFG["max_tokens"] and len(b) <= CFG["max_tokens"]]
    return keep, len(pairs) - len(keep)


t = time.time()
tr_ids, tr_drop = [], 0
for i in range(0, len(train), 20000):
    k, d = encode(train[i:i + 20000]); tr_ids += k; tr_drop += d
va_ids, va_drop = encode(valid)
log(f"tokenised train {len(tr_ids)} (dropped {tr_drop} > {CFG['max_tokens']} tok), valid {len(va_ids)}; {time.time() - t:.0f}s")
PAD = tok.pad_token_id


def collate(batch):
    xs = [a for a, _ in batch]; ys = [b for _, b in batch]
    enc = tok.pad({"input_ids": xs}, padding="longest", return_tensors="pt")  # tokenizer's own (left) padding
    L = max(map(len, ys))
    labels = torch.full((len(ys), L), -100, dtype=torch.long)
    for i, y in enumerate(ys):
        labels[i, :len(y)] = torch.tensor(y)
    return enc["input_ids"].to(dev), enc["attention_mask"].to(dev), labels.to(dev)


def batches(ids, bs, shuffle, rng):
    idx = list(range(len(ids)))
    if shuffle:
        rng.shuffle(idx)
    # length bucketing inside chunks of 100 batches: less padding, still random
    chunk = bs * 100
    out = []
    for i in range(0, len(idx), chunk):
        c = sorted(idx[i:i + chunk], key=lambda j: max(len(ids[j][0]), len(ids[j][1])))
        cur, longest = [], 0
        for j in c:  # token budget: (pairs in batch) x (longest side) <= batch_tokens
            L = max(len(ids[j][0]), len(ids[j][1]))
            if cur and (len(cur) >= bs or (len(cur) + 1) * max(longest, L) > CFG["batch_tokens"]):
                out.append(cur); cur, longest = [], 0
            cur.append(j); longest = max(longest, L)
        if cur:
            out.append(cur)
    if shuffle:
        rng.shuffle(out)
    return out


@torch.no_grad()
def val_loss():
    model.eval()
    model.set_label_smoothing(0.0)
    tot, n = 0.0, 0
    for b in batches(va_ids, 64, False, None):
        x, m, y = collate([va_ids[j] for j in b])
        with amp():
            out = model(input_ids=x, attention_mask=m, labels=y)
        k = int((y != -100).sum()); tot += out.loss.float().item() * k; n += k
    model.set_label_smoothing(CFG["label_smoothing"])
    return tot / n


val_src = [p["en"] for p in valid[:CFG["val_gen_n"]]]
val_ref = [p["hi"] for p in valid[:CFG["val_gen_n"]]]


def val_eval(step):
    t = time.time()
    vl = val_loss()
    hy = translate(val_src, beams=1, bs=64)
    r = {"step": step, "val_loss": round(vl, 4), "val_ppl": round(math.exp(vl), 3),
         "val_chrf++_greedy": round(sacrebleu.corpus_chrf(hy, [val_ref], word_order=2).score, 2),
         "val_bleu_greedy": round(sacrebleu.corpus_bleu(hy, [val_ref]).score, 2),
         "sec": round(time.time() - t, 1), "elapsed_min": round((time.time() - T0) / 60, 1)}
    log("EVAL", r)
    return r


def full_eval(tag):
    res, preds = {}, {}
    for name, data in [("valid", valid), ("test_shiksha", t_shiksha), ("test_flores", t_flores)]:
        t = time.time()
        hy = translate([p["en"] for p in data], beams=CFG["beams"])
        res[name] = scores(hy, [p["hi"] for p in data]); res[name]["sec"] = round(time.time() - t, 1)
        res[name]["n"] = len(data)
        preds[name] = hy
        log(tag, name, res[name])
        with open(WORK / f"predictions_{tag}_{name}.jsonl", "w", encoding="utf-8") as f:
            for p, h in zip(data, hy):
                f.write(json.dumps({"en": p["en"], "ref": p["hi"], "hyp": h}, ensure_ascii=False) + "\n")
    return res, preds


# ---------------------------------------------------------------- techdoc pipeline checks (masking, glossary)
TD = Path(protect.__file__).parent / "data"
pipe_tests = json.loads((TD / "translation_testset.json").read_text(encoding="utf-8"))
if DRY:
    pipe_tests = pipe_tests[:3]
glossary = {k: v for k, v in json.loads((TD / "glossary_hi.json").read_text(encoding="utf-8")).items() if not k.startswith("_")}
PROBES = [  # sentences shaped like the known mistranslations in reports/known_ml_limitations.md (#11, #13, #15)
    "The random variable X has mean zero and variance one.",
    "Summing over all terms gives the total energy of the system.",
    "Quadratic Equations",
    "An array stores elements of the same type in contiguous memory.",
    "We translate a to 0 by a change of variables.",
    "A body of mass 5 kg moves with constant velocity.",
    "The derivative of the integral is the original function.",
    "The current through the resistor is measured with an ammeter.",
]


def tb(sents):
    return translate(sents, beams=CFG["beams"], bs=16)


def pipeline_checks():
    rows = []
    for x in pipe_tests:
        r = protect.translate_text(x["text"], tb, style="url", glossary=glossary)
        rows.append({"id": x["id"], "source": x["text"], "hindi": r.text, "method": r.method, "checks": r.checks,
                     "warnings": r.warnings})
    term_hits = term_total = 0
    for r in rows:
        low = r["source"].lower()
        for en, his in glossary.items():
            if re.search(r"\b" + re.escape(en) + r"s?\b", low):
                term_total += 1; term_hits += any(h in (r["hindi"] or "") for h in his)
    summary = {
        "n": len(rows),
        "masked_rate": round(sum(r["method"] in ("masked", "copied") for r in rows) / len(rows), 4),
        "spanwise_fallbacks": sum(r["method"] == "spanwise" for r in rows),
        "failed": sum(r["method"] == "failed" for r in rows),
        "protected_total": sum(r["checks"].get("protected_total", 0) for r in rows),
        "protected_lost": sum(r["checks"].get("protected_lost", 0) for r in rows),
        "number_issue_sentences": sum(bool(r["checks"].get("numbers_missing")) for r in rows),
        "glossary_terms_found": term_total, "glossary_terms_correct": term_hits,
        "rows_with_warnings": sum(bool(r["warnings"]) for r in rows),
    }
    pr = PROBES[:2] if DRY else PROBES
    probes = [{"en": s, "hi": h} for s, h in zip(pr, tb(pr))]
    return {"summary": summary, "rows": rows, "probes": probes}


# ---------------------------------------------------------------- 1. baseline
log("== baseline evaluation")
base_val = val_eval(0)
base_res, base_preds = full_eval("base")
base_pipe = pipeline_checks()
log("base pipeline", base_pipe["summary"])
torch.cuda.empty_cache()

# ---------------------------------------------------------------- 2. fine-tuning
model.set_label_smoothing(CFG["label_smoothing"])
opt = torch.optim.AdamW(model.parameters(), lr=CFG["lr"], weight_decay=CFG["weight_decay"], betas=(0.9, 0.98), eps=1e-8)
rng = random.Random(CFG["seed"])
steps_per_epoch = math.ceil(len(batches(tr_ids, CFG["batch_size"], True, random.Random(0))) / CFG["grad_accum"])
total = steps_per_epoch * CFG["epochs"]


def lr_at(s):
    if s < CFG["warmup_steps"]:
        return CFG["lr"] * (s + 1) / CFG["warmup_steps"]
    p = (s - CFG["warmup_steps"]) / max(1, total - CFG["warmup_steps"])
    return CFG["lr"] * (CFG["min_lr_ratio"] + (1 - CFG["min_lr_ratio"]) * max(0.0, 1 - p))


scaler = torch.amp.GradScaler("cuda", enabled=dev == "cuda")
history = [base_val]
best = {"chrf": base_val["val_chrf++_greedy"], "step": 0}
best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
bad, step, stop = 0, 0, None
tlog = open(WORK / "train_log.jsonl", "w")
log(f"== training: {len(tr_ids)} pairs, {steps_per_epoch} steps/epoch, {total} steps max")
for epoch in range(CFG["epochs"]):
    model.train()
    run_loss, run_n, t_ep = 0.0, 0, time.time()
    bl = batches(tr_ids, CFG["batch_size"], True, rng)
    for bi, b in enumerate(bl):
        x, m, y = collate([tr_ids[j] for j in b])
        with amp():
            loss = model(input_ids=x, attention_mask=m, labels=y).loss / CFG["grad_accum"]
        scaler.scale(loss).backward()
        run_loss += loss.item() * CFG["grad_accum"]; run_n += 1
        if (bi + 1) % CFG["grad_accum"]:
            continue
        for g in opt.param_groups:
            g["lr"] = lr_at(step)
        scaler.unscale_(opt)
        gn = torch.nn.utils.clip_grad_norm_(model.parameters(), CFG["grad_clip"])
        scaler.step(opt); scaler.update(); opt.zero_grad(set_to_none=True)
        step += 1
        if step % 100 == 0:
            rec = {"step": step, "epoch": epoch, "train_loss": round(run_loss / run_n, 4), "lr": lr_at(step),
                   "grad_norm": round(float(gn), 3), "scale": scaler.get_scale(),
                   "steps_per_sec": round(100 / max(1e-9, time.time() - t_ep), 2)}
            tlog.write(json.dumps(rec) + "\n"); tlog.flush()
            if step % 400 == 0:
                log("train", rec)
            run_loss, run_n, t_ep = 0.0, 0, time.time()
        if step % CFG["eval_every"] == 0:
            r = val_eval(step); r["epoch"] = epoch; history.append(r)
            if r["val_chrf++_greedy"] > best["chrf"]:
                best = {"chrf": r["val_chrf++_greedy"], "step": step}; bad = 0
                best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            else:
                bad += 1
            model.train()
            if bad >= CFG["patience"]:
                stop = "early_stopping"; break
        if (time.time() - T0) / 3600 > CFG["max_train_hours"]:
            stop = "time_budget"; break
    if stop:
        break
if not stop and step % CFG["eval_every"] == 0:
    stop = "completed_epochs"  # the last step was just evaluated
if not stop:
    r = val_eval(step); history.append(r)
    if r["val_chrf++_greedy"] > best["chrf"]:
        best = {"chrf": r["val_chrf++_greedy"], "step": step}
        best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    stop = "completed_epochs"
tlog.close()
log("training stopped:", stop, "best", best)
model.load_state_dict(best_state)
del best_state, opt
torch.cuda.empty_cache()

# ---------------------------------------------------------------- 3. evaluation of the selected checkpoint
log("== fine-tuned evaluation")
ft_res, ft_preds = full_eval("ft")
ft_pipe = pipeline_checks()
log("ft pipeline", ft_pipe["summary"])


# ---------------------------------------------------------------- 4. paired bootstrap (fine-tuned vs base)
def bootstrap(name, refs):
    rs = np.random.RandomState(CFG["seed"])
    a, b = base_preds[name], ft_preds[name]
    n, wins, deltas = len(refs), 0, []
    for _ in range(CFG["bootstrap"]):
        ix = rs.randint(0, n, n)
        R = [refs[i] for i in ix]
        d = (sacrebleu.corpus_chrf([b[i] for i in ix], [R], word_order=2).score
             - sacrebleu.corpus_chrf([a[i] for i in ix], [R], word_order=2).score)
        deltas.append(d); wins += d > 0
    deltas.sort()
    return {"metric": "chrf++", "resamples": CFG["bootstrap"], "mean_delta": round(float(np.mean(deltas)), 2),
            "ci95": [round(deltas[int(.025 * len(deltas))], 2), round(deltas[int(.975 * len(deltas)) - 1], 2)],
            "p_ft_not_better": round(1 - wins / CFG["bootstrap"], 4)}


boot = {name: bootstrap(name, [p["hi"] for p in data]) for name, data in
        [("test_shiksha", t_shiksha), ("test_flores", t_flores)]}
log("bootstrap", boot)

# ---------------------------------------------------------------- 5. save model (fp16) + metrics
MD = WORK / "model"
if MD.exists():
    shutil.rmtree(MD)
shutil.copytree(SNAP, MD, ignore=shutil.ignore_patterns("model.safetensors", ".cache", "dataset-metadata.json"))
# save_pretrained drops the tied lm_head.weight and this remote code cannot re-tie it on load, so every tensor is
# written explicitly (as in the original checkpoint), in fp16
from safetensors.torch import save_file
save_file({k: v.detach().half().contiguous().clone().cpu() for k, v in model.state_dict().items()},
          str(MD / "model.safetensors"), metadata={"format": "pt"})
model.config.torch_dtype = torch.float16
model.config.save_pretrained(str(MD))
for f in SNAP.glob("*.py"):
    shutil.copy(f, MD / f.name)
(MD / "SNAPSHOT_INFO.json").write_text(json.dumps({"base": env["base_model"], "finetuned_on": "SPRINGLab/shiksha en->hi",
                                                   "best_step": best["step"], "cfg": CFG}))
metrics = {
    "env": env, "n_params": n_params, "tokenised": {"train": len(tr_ids), "train_dropped": tr_drop, "valid": len(va_ids)},
    "training": {"stop_reason": stop, "optimizer_steps": step, "steps_per_epoch": steps_per_epoch,
                 "best_step": best["step"], "best_val_chrf++_greedy": best["chrf"],
                 "train_minutes": round((time.time() - T0) / 60, 1)},
    "validation_curve": history,
    "base": base_res, "finetuned": ft_res, "bootstrap_ft_vs_base": boot,
    "pipeline_checks": {"base": base_pipe["summary"], "finetuned": ft_pipe["summary"]},
    "peak_gpu_mem_mb": round(torch.cuda.max_memory_allocated() / 2**20) if dev == "cuda" else None,
    "note": "Test sets were not used for any decision. Checkpoint chosen by greedy validation chrF++ on Shiksha "
            "validation lectures (disjoint from training lectures).",
}
(WORK / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=1), encoding="utf-8")
(WORK / "pipeline_checks.json").write_text(json.dumps({"base": base_pipe, "finetuned": ft_pipe}, ensure_ascii=False,
                                                      indent=1), encoding="utf-8")
log("metrics saved")

# ---------------------------------------------------------------- 6. optional COMET (separate process; failure -> null)
comet_py = r'''
import json, sys
from comet import download_model, load_from_checkpoint
m = load_from_checkpoint(download_model("Unbabel/wmt22-comet-da"))
W = sys.argv[1]; out = {}
for tag in ["base", "ft"]:
    for name in ["test_shiksha", "test_flores"]:
        rows = [json.loads(l) for l in open(f"{W}/predictions_{tag}_{name}.jsonl", encoding="utf-8")]
        data = [{"src": r["en"], "mt": r["hyp"], "ref": r["ref"]} for r in rows]
        out[f"{tag}_{name}"] = round(float(m.predict(data, batch_size=64, gpus=1, progress_bar=False).system_score), 4)
        print(tag, name, out[f"{tag}_{name}"], flush=True)
json.dump(out, open(f"{W}/comet.json", "w"), indent=1)
'''
del model; torch.cuda.empty_cache()
try:
    if DRY:
        raise RuntimeError("skipped in dry run")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "unbabel-comet==2.2.6"], check=True, timeout=900)
    (WORK / "comet_run.py").write_text(comet_py)
    subprocess.run([sys.executable, str(WORK / "comet_run.py"), str(WORK)], check=True, timeout=3600)
    metrics["comet_wmt22_da"] = json.loads((WORK / "comet.json").read_text())
except Exception as e:
    metrics["comet_wmt22_da"] = None; metrics["comet_error"] = f"{type(e).__name__}: {str(e)[:300]}"
(WORK / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=1), encoding="utf-8")
log("DONE", json.dumps({"base": base_res, "ft": ft_res, "comet": metrics.get("comet_wmt22_da")}, ensure_ascii=False))
