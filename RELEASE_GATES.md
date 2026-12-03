# Release gates

States: NOT_STARTED · IN_PROGRESS · BLOCKED · FAILED · VERIFIED_COMPLETE.
A gate is VERIFIED_COMPLETE only with linked execution evidence (Kaggle run version + downloaded artifact path,
or a test report). Notebook status "COMPLETE" alone is never evidence.

## G1 — Core ML (must pass before substantial backend/frontend work) · **VERIFIED_COMPLETE (engineering criteria), 2026-12-04**
Runs: parser `techdoc-01` v5 · translation `techdoc-02` UI run (adopted, model @ 2cfd0a2) · reconstruction `techdoc-03` v2 ·
review `techdoc-04` v1 — all Kaggle CPU, artifacts under `runs/<stage>/<version>/output`.

| # | criterion | state | evidence |
|---|---|---|---|
| 1 | synthetic page, real end-to-end inference (parse → translate → reconstruct) | VERIFIED_COMPLETE | 4 synthetic GT pages through 01 v5 → 03 v2 (real IndicTrans2, no mocks) |
| 2 | ≥3 real technical pages processed | VERIFIED_COMPLETE | 4 CC BY 4.0 arXiv pages (math, CS, 2× physics) |
| 3 | text + formulas + figures covered | VERIFIED_COMPLETE | display formulas 8/8 recalled, EM 8/8; figures 4/4 retained (synthetic GT) |
| 4 | ≥1 multi-column page | VERIFIED_COMPLETE | syn_cs_two_column (order 1.0), arxiv_physics_2col_eq_p3, arxiv_physics_2col_fig_p5 |
| 5 | translation model produces real Hindi | VERIFIED_COMPLETE | 79 text blocks: 69 masked, 4 span-wise, 6 copied, 0 failed (03 v2) |
| 6 | recognised math unaltered by translation | VERIFIED_COMPLETE | 83/83 math spans byte-identical; 0 protected-span losses, 0 number-issue blocks (03 v2) |
| 7 | figure assets referenced correctly | VERIFIED_COMPLETE | missing assets: none (8/8 pages, re-checked on download) |
| 8 | schema validation 100% | VERIFIED_COMPLETE | 8/8 in-kernel + re-validated locally + 04 v1 |
| 9 | HTML renders correctly (browser) | VERIFIED_COMPLETE | headless Chrome, CSP+SRI: 8/8 pages, 100/100 math nodes, 0 KaTeX errors, 0 missing images; strict KaTeX 183/183; screenshots runs/reconstruction/v2/shots |
| 10 | original crops for uncertain predictions | VERIFIED_COMPLETE | every block has a `source_asset` crop, linked in HTML |
| 11 | missing/failed blocks explicitly identified | VERIFIED_COMPLETE | uncovered OCR lines, low-confidence lines, fallback/number/terminology warnings per block; page status `partial` |
| 12 | known limitations documented | VERIFIED_COMPLETE | reports/known_ml_limitations.md (19 items, each with evidence) |
| 13 | no fabricated metrics/predictions | VERIFIED_COMPLETE | unmeasured values are `pending`/null (real-page CER & formula EM, Hindi adequacy, GPU latency) |

**Caveats carried into G2 (not blockers of G1 as defined, but must not be hidden):**
- Accuracy targets are met on a *small synthetic* set (2586 chars, 8 formulas, 4 figures, 187 order pairs); real-page
  CER/formula EM need human-annotated ground truth (pending).
- Hindi adequacy/fluency is **unmeasured** (pending human review); the rendered pages show meaning errors in ordinary
  words with a mathematical sense (limitations #13–15).
- Inline single-letter math recall 3/10; CPU latency 76–953 s/page end to end; parser RAM ≈ 6.6 GB.
- No live inference endpoint exists: Kaggle runs are batch jobs, local inference is blocked by App Control.

Quality targets (engineering targets, reported measured vs pending in reports/ML_VERIFICATION_REPORT.md):
CER ≤ 3% · formula normalized EM ≥ 85% · reading order ≥ 95% · figure retention ≥ 95% · math preservation = 100% · schema validity = 100%.

## G2 — Backend · **VERIFIED_COMPLETE (batch provider), 2026-12-04**
Evidence: reports/API_TEST_REPORT.md (16/16 checks against a real uvicorn process using the Kaggle reconstruction v2
artifacts) · tests/test_api.py + tests/test_ml_engine.py (pytest).

| criterion | state | evidence |
|---|---|---|
| API starts | VERIFIED_COMPLETE | /health 200, /ready reports DB, storage, providers |
| supported image uploads (PNG/JPEG/WEBP) | VERIFIED_COMPLETE | 202 + task; WEBP normalised to PNG (test) |
| persistent task created | VERIFIED_COMPLETE | SQLAlchemy/Alembic store (tasks, attempts, stages, assets) |
| real or explicitly identified batch provider processes it | VERIFIED_COMPLETE (batch) | BatchArtifactProvider, result labelled `live=false` with source run; LocalProvider composition tested with injected engines only — **live local inference unavailable on this laptop** (App Control, see limitations) |
| status transitions correct | VERIFIED_COMPLETE | queued → processing → completed/partial/failed/cancelled (tests incl. cancel mid-run) |
| results validate against schema | VERIFIED_COMPLETE | provider post-condition + smoke check |
| referenced assets retrievable | VERIFIED_COMPLETE | 17/17 assets, task-scoped ids |
| failed processing → actionable error | VERIFIED_COMPLETE | `no_live_provider` with reasons; `inference_error`; `lease_expired` |
| worker restart does not lose queued jobs | VERIFIED_COMPLETE | test_worker_restart_keeps_queued_jobs; expired-lease reclaim test |
| backend tests pass | VERIFIED_COMPLETE | pytest |

Not done (deferred to their phases): Dockerfile, PostgreSQL run (SQL is portable; untested on Postgres), object storage
adapter, hard job timeout for in-process inference (lease expiry only).
## G3 — Frontend · **VERIFIED_COMPLETE (against the batch provider), 2026-12-04**
Evidence: reports/FRONTEND_TEST_REPORT.md · `frontend/e2e/app.spec.ts` (Playwright 1.65.2, installed Google Chrome,
production `next build` + real uvicorn backend) · screenshots in reports/ui/.

| criterion | state | evidence |
|---|---|---|
| all required screens render | VERIFIED_COMPLETE | landing, upload, processing, workspace, quality review, export, recent — each opened in Chrome at 1440×900 and Pixel 7 |
| upload works with real backend | VERIFIED_COMPLETE | sample upload → task → workspace; client pre-check rejects non-images; server rejects a fake PNG and the UI shows its error |
| status display accurate | VERIFIED_COMPLETE | real stage list from /status; failed task shows `no_live_provider` with the server's reasons |
| Hindi renders correctly | VERIFIED_COMPLETE | Devanagari present; a Noto Sans Devanagari face is loaded (FontFaceSet), not a fallback |
| equations render | VERIFIED_COMPLETE | `.katex-display` ≥ equation count, 0 KaTeX errors in workspace and review |
| figures visible | VERIFIED_COMPLETE | figure and equation crops decoded (naturalWidth > 0) |
| bounding-box interactions | VERIFIED_COMPLETE | region click → block selected + scrolled into view; locate button → region pressed + in view; keyboard Enter on a region; overlay toggle; zoom |
| downloads work | VERIFIED_COMPLETE | JSON (block count), Markdown (Devanagari + `$$`), HTML (KaTeX 0.19.1 + SRI), ZIP (PK header, provenance.json) |
| mobile and desktop usable | VERIFIED_COMPLETE | same suite at both viewports, no horizontal page overflow; mobile panel switching |
| typecheck, lint, tests pass | VERIFIED_COMPLETE | `tsc --noEmit` 0 errors · `eslint .` 0 problems · e2e 22/22 · pytest 61/61 |

Caveats: results shown are precomputed batch results, labelled "not live" everywhere; the live path is exercised
only up to the honest `no_live_provider` failure. Not yet done: automated axe/contrast audit (manual review only),
cancel of a running job from the UI (backend cancel is tested in pytest; batch jobs finish too fast to catch in the UI),
CSP still allows inline scripts (Next.js bootstrap) — nonce-based CSP is a Phase 7 item.
## G4 — Release · NOT_STARTED
