# Final report: techdoc English → Hindi technical document MVP

_2026-12-04._

**Release:** a **batch-processing MVP for private use**. Every claim below links to a recorded run, a generated
report or a test.

## 1. What was delivered

| area | delivered |
|---|---|
| ML core (G1) | PP-StructureV3 parsing (layout, OCR, formula LaTeX, figures, reading order) and IndicTrans2 dist-200M translation with math, number, unit and citation protection. Reconstruction to JSON, Markdown and HTML (KaTeX, CSP + SRI). Runs as private Kaggle CPU notebooks, driven by an orchestrator with a retry policy. |
| Inference providers (Phase 2) | Local and Remote (live), BatchImport (batch), BatchArtifact (demo). Provenance on every result. |
| Backend (G2) | FastAPI with an SQLite/Alembic task queue with leases, retention, cancel and delete, assets and downloads. Batch-inference queue plus CLI. |
| Frontend (G3) | Next.js 16 with 7 screens: workspace with a bbox overlay and two-way block mapping, Hindi or bilingual view, KaTeX, quality review, export, recent. Light and dark, desktop and mobile, axe-clean. |
| Integration (5) | Live, batch and demo modes are explicit everywhere. Runtime API proxy, secure CORS default, and a real UI → Kaggle → import flow. |
| QA (6) | Generated test report: unit tests, recorded real-model regressions, API, batch, security and e2e. |
| Security (7) | Independent review; all medium findings fixed; dependencies upgraded (69 advisories closed); metadata stripping. |
| Performance (8) | Measured latency, memory, failure rates and cost; one measured bottleneck fixed. |
| Deployment (9) | Docker images and compose, verified including from a fresh clone. Docs. Local CI workflow. |
| Commercial (10) | Assessment and license registry. |

## 2. Evidence

**Accuracy** (reports/ML_VERIFICATION_REPORT.md, tests/test_recorded_ml.py):

| measure | result |
|---|---|
| Synthetic pages with exact ground truth: CER | 2.0% (2,586 characters) |
| Synthetic: display-formula recall / exact match | 8/8 / 8/8 |
| Synthetic: reading order (pairs) | 187/187 |
| Synthetic: figures | 4/4 |
| Held-out page, batch mode: CER / WER | 0.96% / 3.4% |
| Held-out: display formulas exact | 2/2 |
| Held-out: reading order (pairs) | 28/28 |
| Held-out: inline math | **0/1** |
| Real arXiv pages: word recall / precision vs. the PDF text layer | 91.7–98.1% / 96.2–99.3% |
| Math kept through translation | 83/83 spans; 0/39 protected spans lost with masking vs. 30/39 without |

**Real end-to-end flow:**
- The held-out page was uploaded in the web UI.
- Kaggle `techdoc-11-batch-parser` v1 and `techdoc-13-batch-reconstruction` v1 ran and verified.
- The result was imported and shown as **Batch inference — not live**, 606 s after upload.

**Tests:** reports/TEST_REPORT.md, generated from JUnit and Playwright JSON.
- pytest: 122 passed, 2 skipped. The skips are the symlink test, which needs a privilege, and the torch engine,
  which is not installed.
- frontend typecheck and lint: pass.
- Playwright: 34/34 (Chrome, 1440×900 and Pixel 7).

**Security:** reports/SECURITY_REVIEW.md.
- 0 blocker or high findings.
- 3 medium and 8 low fixed with tests; 1 low accepted.
- pip-audit (backend pins) and npm audit: clean.

**Performance:** reports/PERFORMANCE_REPORT.md.
- 76–953 s per page on Kaggle CPU; the parser takes 61% of the time.
- Peak memory 6.6 GB.
- Model init 35 s + 38 s.
- 0 transient Kaggle failures.
- Serving: 0.6 s median from upload to completed (was 1.5 s).

**Deployment:** docs/DEPLOYMENT.md. `docker compose up --build` was verified from this tree and from a fresh clone,
along with persistence, the split worker and the size limit.

## 3. What is NOT delivered or verified

- **Live inference.** No host available here can run the roughly 7–8 GB ML stack:
  - the laptop has a 4 GB GPU and Windows App Control blocks the ML stack;
  - no free host has enough RAM;
  - Kaggle is not a server.
  The Local provider is tested only with injected engines.
- **Hindi adequacy and fluency are unmeasured** and need human review. Reading the rendered pages found meaning
  errors that no check detects.
- **"Completed" does not mean correct:** the held-out page finished with 0 warnings and two defects (limitations #20–22).
- **Not verified:**
  - real-page CER and formula exact match (no human ground truth)
  - GPU speed
  - PostgreSQL
  - browsers other than Chrome
  - OS-level CVEs in the base images
  - IndicTransToolkit's license and the PaddleOCR sub-model weight licenses
- **Not done**, because each needs your approval:
  - public deployment
  - any paid resource
  - pushing to a remote
  - enabling CI (the workflow file exists locally only)
  - choosing a license for this code

## 4. Known limitations (summary; full list with evidence in reports/known_ml_limitations.md)

1. Inline single-letter math is often read as text (3/10). It can then be transliterated (`t_{1/2}` → "टी1/2").
2. Ordinary words with a mathematical sense are mistranslated ("mean zero", "quadratic"), and citation names are
   transliterated.
3. Dense real pages are slow on CPU (up to 953 s), and batch mode adds about 4 minutes of job overhead per run.
4. Text inside figures is not translated, and tables are kept as images.
5. transformers 4.53.2 (required by IndicTrans2's code) has 13 advisories. This is mitigated by pinning and by
   loading a single reviewed snapshot.
6. Private use only: no accounts, so the stack is bound to 127.0.0.1.

## 5. Release archive

`python scripts/make_release.py` builds `var/release/techdoc-<version>-<commit>.zip` from committed files only.
- It refuses any path or content that looks like a credential, `.env`, a key or a model cache.
- It is built from the commit that contains this report; the file name and SHA-256 are printed and written next to
  the archive.

## 6. Recommended next steps (each needs a decision)

1. Measure the pipeline on a free Kaggle T4 GPU, to get a real GPU speed-up figure.
2. Human review of 20–30 annotated pages from the target domain, to measure Hindi adequacy and real-page accuracy.
3. Decide on live inference. The cheapest verified private option is paid (about $31/month,
   HOSTING_FEASIBILITY.md); a B2B pilot can stay in batch mode.
4. Choose a code license. Add authentication before any shared deployment.
