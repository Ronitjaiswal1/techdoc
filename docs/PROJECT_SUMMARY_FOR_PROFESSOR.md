# techdoc: English → Hindi translation of technical documents

**Project summary: what was built, why each decision was made, and what was measured**
_Status as of 17 December 2026. Every number below comes from a logged run. Anything not yet measured is marked "pending" or "not measured"._

---

## 1. Problem and goal

Technical documents such as textbooks, papers and exam sheets mix prose with equations, numbers, units, figures and
multi-column layouts. A general-purpose translator breaks them in two ways:

- it reads the page in the wrong order or loses the structure;
- it **changes the math**. For example, `[0, 1)` becomes `[0,1]`, which changes the meaning, and `kg/m³` becomes `kg/m 3`.

**Goal:** take an English page (image or PDF) and produce a Hindi version where the prose is translated but equations,
numbers, units and figures are kept exactly, and the layout is rebuilt. Outputs are JSON, Markdown, HTML with rendered
math, and a Hindi PDF.

## 2. System architecture

```
Page image / PDF
   │
   ├─ 1. Document parsing      PP-StructureV3 (PaddleOCR): layout regions, OCR text, formulas → LaTeX, reading order
   ├─ 2. Span protection       math, numbers, units, URLs, citations replaced by placeholders (own code)
   ├─ 3. Translation           IndicTrans2 English→Hindi, sentence-level, batched per page
   ├─ 4. Restore + verify      placeholders restored; every protected span and number must come back exactly
   └─ 5. Reconstruction        strict JSON schema → Markdown / HTML (KaTeX) / Hindi PDF
```

Around this ML core is an application:

- a **FastAPI backend** with a SQLite job queue (leases, heartbeats, retries);
- a **Next.js frontend** (upload, progress, side-by-side view, export);
- **two GPU model servers** (parser and translator).

The parser and translator run as separate processes because PaddlePaddle's CUDA libraries ship an NCCL version that
PyTorch was not built against (`undefined symbol: ncclCommWindowDeregister`). Separate processes talking over HTTP solve this.

## 3. Models used, and why

| Stage | Model | Why chosen |
|---|---|---|
| Layout, OCR, formulas | **PP-StructureV3** (PaddleOCR 3.8): PP-DocLayout_plus-L, PP-OCRv5, PP-FormulaNet_plus-L | One open-source pipeline that returns layout regions, text, **formulas as LaTeX** and reading order. Runs on CPU or GPU. PaddlePaddle is pinned to 3.2.2 because 3.3.x crashes on CPU. |
| Translation | **IndicTrans2 en→indic, distilled 200M** (AI4Bharat) | Built specifically for Indian languages, MIT licence. The 200M distilled version fits a free CPU and a 4 GB laptop GPU; the 1B model was not needed to start. |

No head-to-head comparison against other OCR engines or translators (Tesseract, NLLB, Google) was run. Models were
chosen for fitness to the task and the hardware, and the experiments focused on the pipeline around them and on
fine-tuning (section 6).

## 4. Main engineering contributions, and why

### 4.1 Span protection: keeping math exact
- **Problem (measured):** the raw translator altered **30 of 39** protected items (formulas, numbers, units) on a 22-sentence technical test set.
- **What was done:**
  - 11 typed patterns detect math, numbers, intervals, units, URLs, citations, code and single-letter variables.
  - Each item is replaced by a placeholder before translation.
  - Three placeholder styles were compared in an **ablation**; URL-style placeholders won.
  - If the model drops a placeholder, a deterministic fallback translates only the text *between* the protected items and re-inserts them unchanged.
  - Post-translation checks: spans, numbers, script, length ratio, repetition, glossary.
- **Why:** fine-tuning can make math errors rarer but cannot *guarantee* exactness; masking with verification can.
- **Result:** **0 of 39** lost. Across 8 full pages, **83/83** math spans came back byte-identical.

### 4.2 Reading order and layout
- The parser's reading order is cross-checked by an independent column-detection heuristic, and a warning is raised if the two disagree.
- Figures are kept as images, captions are linked to them, and equation numbers are attached to their equations.

### 4.3 Speed
On the laptop GPU:
- **Page-level batching:** all sentences on a page are collected, de-duplicated, sorted by length and translated together.
- **Dynamic decoding budget:** only sentences that were cut off are retried.
- **GPU memory release** after each page.

| | Before | After |
|---|---|---|
| Translation time, dense page | 146 s | 39 s (≈3.7× faster) |
| Dense arXiv page, end to end | 952 s (cloud CPU) | 90 s (laptop GPU) |

### 4.4 Reliability and safety
- **Strict data contract:** a Pydantic schema validates every result.
- **Fault-tolerant job queue:** a crashed worker's job is picked up again.
- **Upload validation**, and output labelled as live, batch or demo.
- About 130 unit and integration tests plus 34 browser tests.

## 5. Evaluation of the document pipeline

| What | Result | Data |
|---|---|---|
| OCR character error rate | **2.0%** | 4 synthetic pages with exact ground truth (2,586 characters) |
| OCR word error rate | 4.9% | same, 469 words |
| Held-out page CER / WER | 0.96% / 3.4% | 1 unseen synthetic page |
| Display formulas, exact LaTeX | 8/8 | synthetic |
| Reading order (pairwise) | 187/187 | synthetic, including two-column pages |
| Real arXiv pages, word recall | 91.7–98.1% | 4 CC BY 4.0 arXiv pages vs PDF text layer |
| Math preserved through translation | 83/83 | 8 pages |
| Inline single-letter math | **3/10** (weak point) | synthetic |

These evaluation sets are small. The synthetic pages are clean, so these figures are not a general accuracy claim.

## 6. Fine-tuning the translation model

### 6.1 Why fine-tune
Error analysis of the outputs showed **domain errors**: ordinary words with a mathematical sense were mistranslated.

- "mean zero" → "अर्थ शून्य" (*mean* as in "meaning")
- "Quadratic" → "चतुर्भुज" (*quadrilateral*)
- "Summing" → "सारांश" (*summary*)

Masking cannot fix these. Training on technical-domain parallel text can.

### 6.2 Data
| Dataset | Use | Licence |
|---|---|---|
| **Shiksha** (IIT Madras, 2024; [arXiv:2412.09025](https://arxiv.org/abs/2412.09025)): English→Hindi sentence pairs from human-translated **NPTEL** engineering and science lectures | training, validation, in-domain test | CC BY 4.0 |
| **FLORES-200 devtest** (Meta, standard MT benchmark) | general-domain test, to check that general translation does not get worse | CC BY-SA 4.0 |

Shiksha was published after IndicTrans2 was trained, so the base model has not seen it.

**Preparation** (`finetune/prepare_data.py`, fixed seed):
1. **Cleaning:** 288,611 raw English–Hindi training pairs. Filters: 3–80 words, script checks, length ratio 0.6–2.2, alignment score ≥ 0.75, de-duplication. Result: 248,004 pairs.
2. **Validation split:** 2,000 pairs from **14 whole lectures** removed from training. No sentence of a validation lecture is trained on, so validation measures generalisation to new lectures.
3. **Test sets:**
   - **Shiksha test:** 2,000 pairs from the official test split, whose lectures are disjoint from training. The 269 sentences that also appear in training were removed.
   - **FLORES-200 devtest:** all 1,012 sentences, unfiltered.
4. **Decontamination:** training was checked against every evaluation set (Shiksha validation and test, FLORES dev and devtest). **Final training set: 245,965 pairs.**

The test sets are never used to make any decision. Checkpoint selection and early stopping use the validation set only.

### 6.3 Training setup
- **Full fine-tuning** of all 212M parameters on a Kaggle T4 GPU (16 GB, free).
- **Optimiser:** AdamW (β 0.9/0.98), peak learning rate 5e-5, 400 warm-up steps, linear decay.
- **Regularisation:** label smoothing 0.1, dropout 0.2.
- **Precision and batching:** fp16 mixed precision; batches capped at 3,000 tokens.
- **Schedule:** up to 2 epochs, validated every 800 steps. Validation loss, perplexity and greedy chrF++ are measured on 500 sentences. Early stopping after 4 evaluations without improvement; the best checkpoint is kept.
- **Final evaluation:** beam search (5 beams), with **exactly the same code** before and after fine-tuning.
- **Metrics:**
  - chrF++ (main metric, standard for Indian languages), BLEU, spBLEU and COMET (neural metric).
  - A paired bootstrap significance test (300 resamples).
  - The project's own pipeline checks (masking survival, glossary terms), to make sure fine-tuning did not break span protection.

### 6.4 Results

**Baseline, before fine-tuning (measured on the Kaggle T4, beam 5):**

| Set | n | chrF++ | BLEU | spBLEU |
|---|---|---|---|---|
| Validation (Shiksha, 14 held-out lectures) | 2,000 | 65.30 | 46.64 | 50.14 |
| Test: Shiksha (technical) | 2,000 | 63.37 | 43.29 | 47.62 |
| Test: FLORES-200 (general) | 1,012 | 58.52 | 36.11 | 41.66 |

- Baseline validation loss: 1.064 (perplexity 2.90).
- Pipeline checks: 22/22 sentences translated on the masked path, **0/39 protected items lost**, 25/26 glossary terms correct.

**After fine-tuning** (Kaggle T4, run v3, same evaluation code and decoding as the baseline):

| Set | chrF++ base → fine-tuned | BLEU base → fine-tuned | spBLEU base → fine-tuned | Δ chrF++, paired bootstrap 95% CI |
|---|---|---|---|---|
| Validation (2,000) | 65.30 → **68.97** | 46.64 → **52.78** | 50.14 → **55.58** | (used for checkpoint selection) |
| **Test: Shiksha technical (2,000)** | 63.37 → **67.09 (+3.72)** | 43.29 → **50.23 (+6.94)** | 47.62 → **52.77** | **+3.15 to +4.12** (significant) |
| Test: FLORES-200 general (1,012) | 58.52 → 58.21 (−0.31) | 36.10 → 35.76 | 41.65 → 41.36 | −0.70 to +0.10 (not significant) |

**Training run:**
- Training took 4,000 optimizer steps (about 51 minutes on the T4, peak GPU memory 11.3 GB).
- The best validation score came at **step 800**. Validation chrF++ then stayed flat while validation loss kept falling, so early stopping ended the run and the step-800 checkpoint was kept.

| step | 0 | 800 | 1,600 | 2,400 | 3,200 | 4,000 |
|---|---|---|---|---|---|---|
| validation loss | 1.064 | 0.934 | 0.912 | 0.907 | 0.899 | 0.899 |
| validation chrF++ (greedy, 500) | 64.33 | **68.76** | 68.76 | 68.57 | 68.44 | 68.36 |

**What this means:**
1. **Technical translation improved significantly.** Fine-tuned translations are much closer to the expert translations of unseen technical lectures (+3.7 chrF++, +6.9 BLEU).
2. **General translation stayed the same:** −0.3 chrF++ on FLORES-200, within noise. There was no catastrophic forgetting.
3. **Span protection still works** with the fine-tuned model: 22/22 sentences on the masked path, 0/39 protected items lost, no number errors.
4. **The model learned the lecture *register*, not only terminology.** Shiksha comes from spoken NPTEL lectures, where English technical terms are often written phonetically in Devanagari.
   - **Fixed:** "Summing" → योग करने (was सारांश, "summary"); "array" → ऐरे (was श्रृंखला).
   - **Lecture style:** "resistor" → रेसिस्टर instead of प्रतिरोधक; "derivative" → डेरिवेटिव instead of व्युत्पन्न.
   - **Worse:** "mean zero" → मतलब शून्य (*meaning*); the base model had the correct माध्य.

   The glossary of formal textbook terms flags 2 of 26 terms instead of 1. So the fine-tuned model suits lecture-style material better, but not necessarily formal documents.
5. **COMET was not measured:** the library failed to import on Kaggle because of a protobuf version conflict.

**Decision:** the application keeps the base model for now. Switching to the fine-tuned model, or offering it as an
option, waits for a small human evaluation on real documents. Full details are in `finetune/FINETUNE_REPORT.md`.

**Engineering issues met while training, and how they were fixed:**
1. **Saving the model:** the saved model could not be reloaded. Hugging Face's `save_pretrained` drops the tied output layer, and the model's custom code cannot re-tie it. Fixed by saving every tensor explicitly; found in a CPU dry run before any GPU time was used.
2. **No GPU assigned:** the first cloud run had no GPU. Fixed by requesting a T4 explicitly, and the script now stops at once if no GPU is present.
3. **Out of GPU memory:** the second run trained about 200 steps, then ran out of memory on a batch of long sentences. The decoder's 122k-word vocabulary makes the output layer large. Fixed with **token-based batching** (at most 3,000 tokens per batch), which is standard practice in MT training.

## 7. Limitations and next steps

- Translation quality is measured only by automatic metrics against one reference; there is no human rating yet.
- Fine-tuning uses one run and one seed, with no hyperparameter search. COMET is still missing.
- Shiksha references come from spoken lectures and often write English terms phonetically. The measured gain partly reflects matching that register, which differs from formal textbook Hindi (section 6.4).
- The Shiksha test shares *courses* (not lectures) with training, so it measures new lectures on familiar subjects.
- OCR weaknesses remain: inline single-letter math (3/10), and tables are kept as images.
- **Next:**
  - human evaluation of a sample;
  - plug the fine-tuned model into the application if it improves the scores without hurting span protection;
  - collect real-page ground truth for OCR;
  - enable table recognition.

---
_Code: `technical_mvp/` (pipeline `src/techdoc`, API `src/techdoc_api`, fine-tuning `finetune/`). Detailed reports:
`reports/ML_VERIFICATION_REPORT.md`, `reports/known_ml_limitations.md`, `finetune/FINETUNE_REPORT.md`._
