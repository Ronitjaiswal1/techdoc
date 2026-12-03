# Project status

_Last updated: 2026-12-04. Evidence links point to `runs/` (downloaded Kaggle artifacts, git-ignored) and `reports/`._

| phase | state | evidence / blocker |
|---|---|---|
| 0 Repository audit & environment | VERIFIED_COMPLETE | AUDIT.md; Kaggle auth verified via CLI listing; baseline commit e0b3448 |
| 1 Execution orchestrator | VERIFIED_COMPLETE (functional) | `automation/`; used for every real submission/collection; unit tests in tests/test_orchestrator.py |
| G1 Core ML verification | **VERIFIED_COMPLETE** (engineering criteria; Hindi adequacy + real-page GT pending) | RELEASE_GATES.md |
| — parser (01) on Kaggle CPU | VERIFIED_COMPLETE (v5) | runs/parser/v5: 8/8 pages, schema-valid, assets complete; metrics in reports/ML_VERIFICATION_REPORT.md |
| — translation (02) on Kaggle CPU | VERIFIED_COMPLETE (v9, API-pushed, no secret) | runs/translation/v9: model from private dataset @ 2cfd0a2; `url` placeholders 0/39 protected spans lost (baseline unprotected 30/39), deterministic |
| — reconstruction (03) | VERIFIED_COMPLETE (v2) | runs/reconstruction/v2: 8/8 schema-valid, math 83/83 kept, 0 protected losses, browser 100/100 math nodes; v1 exposed number/interval corruption → fixed |
| — review (04) | VERIFIED_COMPLETE (v1) | runs/review/v1/output/review/quality_report.md: all automatic targets met (small synthetic n); human adequacy pending |
| 2 ML refactor into application modules | VERIFIED_COMPLETE | `techdoc.pipeline.finalize_document` shared by notebook 03 + `ml_engine` (Local/BatchArtifact/Remote providers, provenance); tests/test_ml_engine.py |
| 3 Backend (G2) | VERIFIED_COMPLETE (batch provider) | reports/API_TEST_REPORT.md 16/16; live local inference unavailable on this laptop |
| 4 Frontend (G3) | VERIFIED_COMPLETE (batch provider) | `frontend/` Next.js 16.5; 7 screens; Playwright e2e 22/22 in Chrome (desktop + Pixel 7) against real backend; reports/FRONTEND_TEST_REPORT.md |
| 5–10 | NOT_STARTED | |

Known limitations: reports/known_ml_limitations.md.
