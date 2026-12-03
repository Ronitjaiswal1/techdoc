# Known ML limitations (evidence-based)

Each item cites the run that exposed it. "Mitigated" means a check/fallback exists; it does not mean solved.

## Parsing (PP-StructureV3, paddleocr 3.8.0)
1. **Inline single-letter variables are usually not recognised as math.** Synthetic inline-math exact recall 3/10 (parser v5):
   `$a$`, `$s$`, `$m$`, `$v$` come out as plain letters. *Mitigated:* isolated single-letter variables are protected from
   translation (`protect.py`, kind `variable`); they still render as text, not KaTeX.
2. **Unit expressions are sometimes emitted as inline LaTeX** (`2$\mathrm{m/s^{2}}$`, `g = 9.8 m/s²` → math). Content is
   preserved, but a math-masked CER counts it as missing text: syn_exam_physics strict CER 3.18% where the only true OCR
   error is `[3marks]` (missing space).
3. **CPU latency on formula-dense real pages is high:** 765 s (arxiv_cs_rank_p5), 372 s (arxiv_math_bernoulli_p5) on Kaggle
   CPU, vs 52–114 s on synthetic pages. GPU parsing not yet measured (Kaggle GPU sessions were unavailable: batch-GPU
   session limit).
4. **Peak RAM ≈ 6.6 GB** for the parser process on Kaggle CPU (parser v5 manifest) — too large for small hosted tiers.
5. **Text inside figures/diagrams** (axis labels, node labels, matrices drawn in figures) is not translated; figures are
   preserved as images. Such OCR lines are reported as "not covered by any block" (arxiv_cs_rank_p5: 9 lines).
6. **Tables** are kept as image crops only (V1 scope); table recognition is disabled.
7. **Reading order** relies on PP-StructureV3's xycut ordering; the independent column heuristic is a cross-check only.
   On the real pages it agreed fully except arxiv_math_bernoulli_p5 (0.99), which needs human confirmation.
8. **Real-page accuracy is measured only approximately** (word recall 91.7–98.1% vs the PDF text layer; math in the text
   layer is garbled, so CER and formula EM on real pages are *pending human annotation*).

## Translation (IndicTrans2 en-indic dist-200M @ 2cfd0a2)
9. **Unprotected, the model corrupts math and units** (30/36 protected spans altered in the baseline). Protection is
   therefore mandatory; with `url` placeholders 0/36 were lost on the test set.
10. **Fluency/adequacy is unmeasured** — automatic checks cover preservation, script, length ratio, repetition and a small
    glossary only. Example needing review: t07 "द्रव्यमान के निकाय की गतिज ऊर्जा $m$ गति $v$ के साथ चलती है …" (meaning
    distorted around the protected variables). Human review template: `translation/review_template.json`.
11. **Terminology varies** (e.g. "array" → "श्रृंखला" instead of सरणी/ऐरे, flagged by the glossary check).
12. **Compound units** were initially unprotected (`kg/m³` → `kg/m 3`); fixed in commit "Protect compound units" — the
    fix is unit-tested but not yet re-measured on Kaggle.

## Platform
13. Kaggle batch runs on this account did not receive Kaggle Secrets until the secret label was corrected by the user;
    the model is now snapshotted (pinned SHA) into notebook 02's private output and consumed by 03 without secrets.
14. Local laptop inference is blocked by Windows Application Control (pandas DLL in the ML venv); no bypass attempted.
