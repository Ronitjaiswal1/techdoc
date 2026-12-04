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
12. **Unprotected numbers were altered on real pages** (reconstruction v1): `[0, 1)` → `[0,1]` (half-open interval
    closed — meaning changed), `[8, 4.2]` → `[8,2]`, `2.3` → `2. 3`, `4.3, 4.4` → `4.3,4`; compound units `kg/m³` →
    `kg/m 3` (translation run). *Mitigated:* intervals, decimals/section numbers and compound units are now protected;
    reconstruction v2: 0 protected-span losses and 0 number-issue blocks on the 8 pages. Other numeric forms not yet
    covered by a pattern remain at risk; the number check flags them.
13. **Mathematical sense of ordinary words is lost** (read on the rendered v2 page arxiv_math_bernoulli_p5): "mean zero" →
    "अर्थ शून्य"/"मतलब शून्य" (mean = meaning), "Summing" → "सारांश" (summary), "translate a to 0" → "अनुवादित करें"
    (language translation). No automatic check detects this; only human review does.
    Also the heading "Quadratic Equations" → "चतुर्भुज समीकरण" (*quadrilateral* equations) on syn_math_calculus,
    while the body correctly uses द्विघात; found while reviewing the G3 browser screenshots. A soft glossary entry
    (quadratic → द्विघात) now flags this in future runs; the stored v2 result is unchanged and is shown as-is.
14. **Names in citations are translated or transliterated** (v1/v2 arxiv_physics_2col_eq_p3): "J. M. Stone" →
    "जे. एम. पत्थर" (stone). Author–year citations without brackets are not protected.
15. **Span-wise fallback reads poorly**: when the model drops a placeholder (4/79 text blocks in v2), segments between
    protected spans are translated in isolation, e.g. "mass 5 kg" → "जनसमूह … 5 kg" (crowd). Flagged per block.
16. **OCR run-together text is not repaired** ("4.HYDRODYNAMICS" copied untranslated; "is.Following" garbled).
17. **Equation numbers sometimes become separate text blocks** ("(3)", "(4)" above their formula on
    arxiv_math_bernoulli_p5) instead of attaching to the equation.

## Translation checker (fixed defect, kept for the record)
- Reconstruction v1 reported 18 "protected content lost" warnings that were all false (substring counting of
  single-letter variables); corrected checker re-applied to v1 output: 0/55 variables, 0/83 math, 0/12 quantities lost.

## Platform
18. Kaggle batch runs on this account did not receive Kaggle Secrets until the secret label was corrected by the user;
    the model is now snapshotted (pinned SHA) into notebook 02's private output and consumed by 03 without secrets.
19. Local laptop inference is blocked by Windows Application Control (pandas DLL in the ML venv); no bypass attempted.

## Held-out page in batch mode (2026-12-04, `techdoc-13-batch-reconstruction` v1, page `syn_chem_kinetics`)
Measured against exact ground truth: CER 0.96% (521 chars), WER 3.4%, blocks 8/8, display formulas exact 2/2,
reading order 28/28 pairs, figure 1/1, inline math **0/1**.
20. **"Completed" does not mean correct.** The page finished `completed` with 0 warnings and still contains two
    defects that no automatic check detected (#21, #22). Status reflects detected problems only; human review is
    still required before relying on a page.
21. **OCR run-together "0.25per"** (GT "0.25 per"): the space was lost in OCR; the token passes the number check
    because "0.25" is preserved.
22. **Inline math read as plain text, then transliterated**: `$t_{1/2}$` was recognised as the text "t1/2" (not as
    math), so it was not protected and the translator produced "टी1/2". Same root cause as limitation #1 (low inline-math
    recall, 3/10 on the synthetic set).

## Security-related (reports/SECURITY_REVIEW.md)
23. **transformers 4.53.2 has 13 published advisories** (malicious checkpoints / conversion scripts / remote repos).
    The pin is required by IndicTrans2's remote code (>= 4.54 breaks it). Mitigated: one model only, from a private
    snapshot of the reviewed commit; Hub downloads pinned to `revision=2cfd0a2…`; no training or conversion code.
24. **Batch mode is slow by design**: about 10 minutes from upload to result for one page (about 4 min Kaggle job
    overhead + 80 s model init + inference); the UI says so while waiting.
