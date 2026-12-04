# PROGRESS

Live log of the build-out (newest last). Statuses: ✅ verified · 🟡 in progress · ⛔ blocked · ⏳ pending.

## Plan / agent lanes
| lane | scope | status |
|---|---|---|
| A — parsing/CV | `techdoc.layout`, notebook 01, PP-StructureV3 on Kaggle CPU | 🟡 first real run on Kaggle |
| B — NLP/translation | `techdoc.protect`, `techdoc.translation`, notebook 02 on T4 | ⛔ waiting for HF_TOKEN to be attached to notebook 02 |
| C — Kaggle/MLOps | `automation/*`, execution_state.json, private dataset | ✅ orchestrator, builder, log classifier, retry policy |
| D — integration/QA | schema, notebooks 03/04, reconstruct, metrics, tests | 🟡 code + tests done; awaiting real inputs |

Research sub-agents (read-only, official sources) verified the PP-StructureV3 API/result schema and the
IndicTrans2/transformers compatibility; findings are folded into AUDIT.md.

## Log
- **2026-12-04 00:14** Audit: no git repo, Kaggle CLI 2.2.5 works via `python -m kaggle`, HF checkpoint gated. Baseline commit `e0b3448`.
- Research: paddle 3.3.x CPU crash → pin 3.2.2; transformers ≥4.54 breaks IndicTrans2 → pin 4.53.2; PP-FormulaNet_plus-L is the default formula model; `parsing_res_list` is already in reading order; PaddleX benchmark hook gives per-stage timing.
- Built `src/techdoc` (schema, layout, protect, translation, reconstruct, metrics, synthetic), 4 synthetic GT pages, 20 unit tests.
- Created private dataset `ronitjaiswal01/techdoc-samples` (4 synthetic pages + GT).
- **parser v1 / translation v1 → ERROR** `NameError: name 'false'` — CONFIG cell emitted raw JSON. Fix: embed as `json.loads(r'''…''')`; regression test executes every kernel's config cell. Also learned: Kaggle runtime = Python 3.13 (cp313 wheels verified).
- **translation v2 → ERROR (kaggle_secrets)**: installs succeeded on Py3.13; `HF_TOKEN` not attached to the new notebook. Manual step requested from the user. Notebook 02 now snapshots the checkpoint (pinned HF SHA) into its private output so notebook 03 needs no secret.
- Found + fixed own defect: shared `IndicProcessor` FIFO queue desync after a truncation error (would restore wrong placeholders) → per-batch processor + regression test.
- KaTeX 0.16.22 vendored; SRI hashes computed from CDN bytes verified identical to the npm tarball.
- parser v2 🟡 running on CPU.

## Next
1. Collect parser v2 → verify artifacts → local dry run (mock translator) on real parser output.
2. When HF_TOKEN is attached: translation v3 on T4 → choose placeholder style from measurements.
3. Reconstruction (03) on T4 consuming real 01 + 02 outputs; review (04) on CPU.
4. Stage B: CC BY 4.0 arXiv pages (math single-column, physics two-column, CS two-column) added to the dataset.

## 2026-12-04 (continued) — phase-gated brief received; G1 work
- **parser v4 (Kaggle CPU) ✅ verified**: 8 pages (4 synthetic GT + 4 CC BY 4.0 arXiv). Synthetic: CER 2.0% (n=2586 chars), display-formula recall 8/8, normalized EM 7/8 → after normalization fix the only miss (dropped `\,`) matches; reading order 100% (187 pairs), figures 4/4. Real pages: word recall 91.7–98.1%, precision 96.2–99.3% vs PDF text layer. CPU parse 50–863 s/page (formula-heavy pages slowest).
- Own defects found from evidence and fixed (each with regression test): equation bbox widened by number (recall 3/8→8/8); false "missing content" for equation numbers; LaTeX normaliser kept `\,`; heuristic order mis-placed running header/page number; orchestrator mislabelled RUNNING as failed; concurrent orchestrator processes clobbered state.
- KaTeX validity (vendored 0.16.22, strict): 183/183 on real parser output; headless Chrome: CSP+SRI+KaTeX render 100/100 math nodes, 0 errors (mock translation dry run).
- **Translation blocked on platform behaviour**: GPU push refused ("Maximum batch GPU session count of 2 reached"); moved to CPU. v4 (UI-triggered) and v5 (API) both: `KAGGLE_SECRET_MISSING (ConnectionError)` although HF_TOKEN is attached → batch sessions on this account do not receive secrets. Stopped retrying (3 strikes).
- **Resolution**: private model dataset `techdoc-indictrans2-en-indic-dist-200m` built from a one-time local download (`scripts/fetch_indictrans2.py`, token via hidden prompt, never stored). Notebooks 02/03 no longer use secrets.
- Local live inference: paddle CPU works, but Windows App Control blocks pandas DLLs in the venv → local parser unavailable; no bypass attempted.

## 2026-12-04 — G1 runs
- **translation ✅** (UI-started run after the user fixed the secret label; adopted): real Hindi on CPU; baseline without protection lost 30/36 protected spans; `url` placeholders 0/36 lost, deterministic → chosen. Model snapshot @ 2cfd0a2 exported to the private output.
- **reconstruction v1 ✅ verified, but evidence showed defects**: unprotected numbers altered on real pages (`[0, 1)`→`[0,1]`, `[8, 4.2]`→`[8,2]`, `2.3`→`2. 3`, `4.3, 4.4`→`4.3,4`); own checker defect: 18 "protected lost" warnings were false (str.count of single letters), LaTeX command names reported as untranslated English. Fixed + 4 regression tests; corrected checker replayed on v1 output: 0 variable/math/quantity losses, 7 real number/interval breaks.
- **reconstruction v2 ✅**: 0 protected losses, 0 number-issue blocks, math 83/83, KaTeX 183/183, headless Chrome 8/8 pages 100/100 math nodes. Reading the rendered pages found meaning errors no check detects ("mean zero"→"अर्थ शून्य"); documented.
- **review v1 ✅**: all automatic targets met on the synthetic GT set; Hindi adequacy pending human review.
- **G1 → VERIFIED_COMPLETE (engineering criteria)** with caveats in RELEASE_GATES.md. translation re-run (02) with the new protection patterns submitted to refresh its test-set numbers.

## 2026-12-04 — Phase 4 frontend / G3
- Next.js 16.5 + React 19.3 + Tailwind 4.3 + TanStack Query + Radix + KaTeX 0.19.1; types generated from reports/openapi.json.
  Seven screens: landing (real v2 specimen incl. its error), upload, processing, workspace (zoom/pan, bbox overlay, two-way
  mapping, Hindi/bilingual, copy, crops), quality review, export, recent (localStorage only; no server listing).
- typecheck 0 errors, lint 0 problems (fixed a setState-in-effect in the preview), production build OK.
- **Playwright e2e 22/22** (installed Chrome, desktop 1440×900 + Pixel 7) against `next start` + real uvicorn with the
  batch provider; both servers started and stopped by Playwright.
- Screenshot review found: empty "Flagged text blocks" section, unordered stage metrics, misaligned panel headers,
  "1 figures" → fixed. Also found a translation error no check caught: heading "Quadratic Equations" → "चतुर्भुज समीकरण"
  (quadrilateral); added glossary term (soft warning for future runs) and limitation #13.
- **G3 → VERIFIED_COMPLETE (batch provider)**.

## 2026-12-04 — Phase 5 integration
- Provenance modes live/batch/demo end to end (DB migration 0002, schemas, provider, UI banner, review page, recent list).
- Batch-inference mode: queue → `automation/batch_bridge.py run` (private inbox dataset, kernels techdoc-11/13) → import →
  task completes as `batch`. **Real flow executed:** held-out page `syn_chem_kinetics` uploaded through the UI, Kaggle
  batch_parser v1 + batch_reconstruction v1 verified, imported, shown as "Batch inference — not live"; upload→result 606 s.
  Held-out evaluation vs exact GT: CER 0.96%, WER 3.4%, blocks 8/8, display formulas 2/2, order 28/28, figure 1/1,
  inline math 0/1 — and two defects with 0 warnings (limitations #20-22).
- Runtime proxy (route handlers) replaced build-time rewrites; CORS off by default; trusted-proxy XFF.

## 2026-12-04 — Phase 6 QA
- Recorded-model regression tests on real Kaggle parser output (9 pages, 35 tests): GT targets, aggregate CER ≤ 3%,
  formula EM ≥ 85%, crop integrity, protection round-trip. e2e grew to 17 tests × 2 viewports: queued + browser refresh +
  cancel, fault injection (broken batch result fails visibly), real Kaggle import, missing figure asset, backend
  unavailable, keyboard, axe WCAG 2.1 A/AA (found and fixed a Radix tabs ARIA violation). Generated reports/TEST_REPORT.md.

## 2026-12-04 — Phase 7 security
- Independent read-only review: 0 blocker/high, 3 medium, 9 low; all fixed except the inline-script CSP (accepted for
  private use). pip-audit found 69 advisories in starlette/python-multipart/pillow → upgraded, now clean; npm audit 0.
  Found and fixed a real bug: WEBP uploads could never be released by a batch import (hash mismatch). 20 new tests in
  tests/test_security.py, each shown relevant (WEBP test fails without the fix). reports/SECURITY_REVIEW.md.

## 2026-12-04 — Phase 8 performance
- reports/PERFORMANCE_REPORT.md from recorded runs only: 76–953 s/page on Kaggle CPU (parser 61% of time), model init
  35 s + 38 s, peak RSS 6.6 GB (parser, 8 pages), 0 transient Kaggle failures. One measured bottleneck optimised: worker
  idle poll → wake on upload; upload→completed median 1455 → 621 ms (Docker), results unchanged, tests green.
- Cost per 1,000 pages from measured times × researched list prices (illustrative); free Kaggle credits ≠ unit economics.

## 2026-12-04 — Phase 9 deployment
- API Dockerfile (no ML, non-root), Next standalone Dockerfile, docker-compose.yml (127.0.0.1, healthchecks, named volume,
  read-only rootfs, optional split worker), .env.example, docs/DEPLOYMENT.md. Verified: `docker compose up --build`,
  demo flow through the proxy, queue for batch, ZIP export, persistence across restart / rebuild / down+up, 413 on
  oversized upload, docs off, split-worker profile, bind-mounted data shared with the host CLI. Nothing deployed publicly.

## 2026-12-04 — Phase 10 commercial assessment
- reports/COMMERCIAL_ASSESSMENT.md (unit economics, licensing/copyright, privacy incl. the Kaggle data path, throughput,
  B2B vs B2C, domain quality, operations, future work); LICENSES.md registry from installed metadata.
