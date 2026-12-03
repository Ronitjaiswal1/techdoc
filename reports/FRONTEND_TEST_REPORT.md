# Frontend test report (Gate G3)

_2026-12-04 · `frontend/e2e/app.spec.ts` · Playwright 1.65.2 · Google Chrome 158 (installed, `channel: "chrome"`)._

**Setup (real processes, started and stopped by `playwright.config.ts`):** production build (`next build`, `next start` on
:3100) proxying `/api/v1/*` to uvicorn (`techdoc_api.app:app` on :8000) with providers `local,batch`. Local inference is not
available on this laptop, so known sample pages are served by the BatchArtifactProvider from Kaggle reconstruction run v2
(labelled *not live*); any other image fails with `no_live_provider`. Fresh data directory `var/e2e` per run.

**Result: 22/22 passed** (11 tests × 2 projects: `desktop` 1440×900, `mobile` Pixel 7), ≈ 1.1 min.
Static checks: `npm run typecheck` 0 errors · `npm run lint` 0 problems · `npm run build` OK · `npm audit` 0 vulnerabilities.

| # | test | what is asserted |
|---|---|---|
| 1 | landing page renders honestly | h1; KaTeX specimen rendered, 0 KaTeX errors; Devanagari present; no horizontal overflow |
| 2 | upload rejects bad files | `.txt` refused by client pre-check; fake `.png` passes pre-check, server refuses it, error shown, stays on /upload |
| 3 | sample → processing → workspace | sample preview loads; upload → /tasks → auto-redirect to /documents; API result `live=false`, status completed; provenance banner says *not live*; Devanagari text; display equations ≥ equation blocks; 0 KaTeX errors; all crops decoded; Noto Sans Devanagari face loaded |
| 4 | bounding boxes both ways | region click selects + scrolls block into view and shows raw LaTeX; locate button presses the region and brings it into view; keyboard Enter on a region; zoom 100→125%; overlay toggle hides all but the selected region (mobile: via panel tabs) |
| 5 | bilingual mode | English source appears only in bilingual mode |
| 6 | export dialog downloads | `techdoc-<id>.{json,md,html,zip}`; JSON block count matches; MD has Devanagari and `$$`; HTML references KaTeX 0.19.1 with SRI; ZIP has PK header and provenance.json |
| 7 | quality review | one formula row per equation with decoded crop, 0 KaTeX errors; provenance "precomputed batch result"; "not a human verification" disclaimer |
| 8 | export page | four formats, explicit "no PDF" reason |
| 9 | partial result | status *Partial — review warnings*; every block warning shown in workspace; review shows document + block warnings (total matches API); dark theme renders (desktop) |
| 10 | unknown page fails honestly | random-noise PNG → task *Failed*, "This server cannot process new pages" + server reasons; no result exists (HTTP ≥ 400) |
| 11 | recent documents | entries written by the upload page itself are listed with server status (`completed · batch`, `failed`); delete removes it from the list and the server (status 404) |

Screenshots (reports/ui/): desktop landing, workspace with selection, workspace dark, review of a partial result;
mobile workspace with selection, mobile failed task.

**Not covered:** automated accessibility audit (axe) and contrast measurement; cancelling a running job from the UI
(backend cancel is covered by pytest); live inference (no live provider available here); Firefox/WebKit.

Re-run: `cd frontend && npm run build && npx playwright test` (needs ports 8000 and 3100 free).
