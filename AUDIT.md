# Phase 0 audit — 2026-12-04

## Environment (verified)
| item | finding |
|---|---|
| Python (local) | 3.12.2; pydantic 2.12, pytest 9, PIL 11, matplotlib 3.9, PyMuPDF 1.28, torch 2.8 CPU |
| GPU (local) | RTX 3050 Laptop 4 GB — **no models are loaded locally**; all inference runs on Kaggle |
| Git | repo did not exist → initialised; baseline commit `e0b3448` holds the untouched prototype |
| Kaggle CLI | 2.2.5. `kaggle.exe`/`pip.exe` launcher shims are **blocked by Windows Application Control**; the same package runs as `python -m kaggle` (no policy change made). Auth verified by listing own kernels; credentials never printed |
| Kaggle CLI quirk | `datasets create -p data/x` / `kernels push -p kernels/x` on Windows build broken temp paths → always run with the folder as cwd and `-p .` |
| Kaggle runtime | **Python 3.13** (from first run log). paddlepaddle 3.2.2 has cp313 wheels (CPU + cu126); IndicTransToolkit 1.1.1 has cp313 wheels |
| Accelerator | `--accelerator NvidiaTeslaT4` (CLI help). The T4 ×2 runtime does not split one model across GPUs automatically; we use a single device |
| IndicTrans2 access | `ai4bharat/indictrans2-en-indic-dist-200M` (and 1B) are MIT-licensed but **gated (auto-approve)** on HF → Kaggle Secret `HF_TOKEN` required. Only unofficial mirrors exist on Kaggle Models (not used) |

## Version decisions (sources: official repos, see research notes in PROGRESS.md)
| component | prototype | now | reason |
|---|---|---|---|
| paddlepaddle | 3.2.0 | **3.2.2** | 3.3.0/3.3.1 have an open CPU oneDNN/PIR crash (Paddle#77340); 3.2.2 is the maintainer-recommended workaround |
| paddleocr[doc-parser] | 3.3.0 | **3.8.0** | same PP-StructureV3 YAML/result schema; adds overlap-overflow patch |
| formula model | PP-FormulaNet-L (forced) | **PP-FormulaNet_plus-L** (pipeline default) | stronger successor; forcing the older model was a regression |
| layout model | default | default **PP-DocLayout_plus-L** | PP-DocLayoutV2 belongs to PaddleOCR-VL, not PP-StructureV3 |
| transformers | 4.48.3 | **4.53.2** | ≥4.54 breaks the remote IndicTrans2 code (`past_key_values` NoneType, IndicTrans2#128); 4.53.2 is the maintainer's pin |
| IndicTransToolkit | unpinned | **1.1.1** | reproducibility |
| KaTeX | 0.16.22 CDN, no SRI | 0.16.22 CDN **with verified SRI** + vendored copy | CDN bytes checked equal to the npm tarball before hashing |

## Defects found in the prototype notebooks
### 01 parser
1. Forced `PP-FormulaNet-L` instead of the higher-accuracy default `PP-FormulaNet_plus-L`.
2. `formula_number` blocks were emitted as separate *text* blocks ("(1)" sent to the translator, detached from its equation). → now attached as `equation_number`.
3. Caption label `figure_table_chart_title` (PP-DocLayout_plus-L) not recognised → captions not linked to figures.
4. `overall_ocr_res` ignored → **no missing-content detection**. Now every OCR line not covered by an emitted block is reported.
5. No duplicate-region, blank-crop or degenerate-bbox checks; crops without padding (clipped glyph edges).
6. `layout_sec/ocr_sec/math_ocr_sec` hard-coded null although PaddleX has an official benchmark hook (`PADDLE_PDX_PIPELINE_BENCHMARK`).
7. Smoke page drew `F = m × a` as plain text in a sans font → does not exercise formula recognition; single page; no ground truth → no measurable accuracy.
8. No schema validation of `parsed.json`.

### 02 / 03 translation + reconstruction
1. Whole paragraphs sent to a sentence-level NMT model (no sentence segmentation); long inputs split blindly at the word midpoint.
2. Every bare number masked with a URL placeholder → many placeholders per sentence, raising loss risk; "Figure 1" masked whole so "Figure" stays English.
3. `translate()` raises on any protected-span mismatch → whole block lost instead of deterministic fallback.
4. No number-preservation, repetition (hallucination), length-ratio, untranslated-English or terminology checks.
5. Translation code duplicated verbatim in 02 and 03 (fixes would diverge).
6. HTML used KaTeX auto-render over the whole body with `$` delimiters (Hindi text with a literal `$` breaks), no SRI, no CSP; `assert` on a missing asset aborted the whole document.
7. Gated checkpoint requires the secret in *every* notebook.

### 04 review
1. Formula match = whitespace-stripped string equality only; CER only on manually annotated blocks; no reading-order or figure-retention metric; no schema re-validation.

## Security / integrity risks
* `trust_remote_code=True` executes model-repo Python → the exact HF commit SHA is recorded in every result (`model_versions.translation.revision`) and notebook 03 loads the snapshot verified by 02, never a moving `main`.
* Secrets: token read only inside Kaggle via `UserSecretsClient`, deleted after use, never logged; snapshot download means only notebook 02 needs the secret.
* All Kaggle notebooks and the samples dataset are created **private** (`is_private: true`, `datasets create` default).

## Prioritised backlog (status in PROGRESS.md)
1. Shared `techdoc` package + generated notebooks (single source of truth) — P0
2. Strict schema + integrity checks — P0
3. Ground-truth evaluation set (synthetic, exact) — P0; real openly-licensed pages — P1
4. Orchestrator with state, log classification, bounded retries — P0
5. Parser on Kaggle CPU; translation validation on T4 — P0
6. Reconstruction + review on real parser output — P0
7. KaTeX render validity, offline viewer, final package — P1
8. Secondary-model fallback (only if measured failures justify) — P2
