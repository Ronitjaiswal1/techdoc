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
| 3 Backend (G2) | VERIFIED_COMPLETE (batch provider) | reports/API_TEST_REPORT.md 16/16 (historical); live local inference unavailable on this laptop |
| 4 Frontend (G3) | VERIFIED_COMPLETE (batch provider) | `frontend/` Next.js 16.5; 7 screens; Playwright e2e 22/22 at G3 (now 34/34) in Chrome (desktop + Pixel 7) against real backend; reports/FRONTEND_TEST_REPORT.md |
| 5 Integration | VERIFIED_COMPLETE | provenance modes, batch-inference mode, runtime proxy; real UI → Kaggle → import flow (task 207ec078…) |
| 6 QA | VERIFIED_COMPLETE | reports/TEST_REPORT.md: pytest 122 passed / 2 skipped, e2e 34/34 (Chrome, desktop + Pixel 7) |
| 7 Security | VERIFIED_COMPLETE | reports/SECURITY_REVIEW.md (0 blocker/high; mediums fixed; deps upgraded, audits clean) |
| 8 Performance | VERIFIED_COMPLETE | reports/PERFORMANCE_REPORT.md (measured only; one bottleneck fixed) |
| 9 Deployment | VERIFIED_COMPLETE (local/private) | docs/DEPLOYMENT.md; compose verified incl. fresh clone; **no public deployment** (needs approval) |
| 10 Commercial | VERIFIED_COMPLETE | reports/COMMERCIAL_ASSESSMENT.md, LICENSES.md |
| G4 Release | **VERIFIED_COMPLETE as a batch-processing MVP** | RELEASE_GATES.md; FINAL_REPORT.md; live inference not available |

Known limitations: reports/known_ml_limitations.md.
