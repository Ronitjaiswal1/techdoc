# Project status

_Last updated: 2026-12-04. Evidence links point to `runs/` (downloaded Kaggle artifacts, git-ignored) and `reports/`._

| phase | state | evidence / blocker |
|---|---|---|
| 0 Repository audit & environment | VERIFIED_COMPLETE | AUDIT.md; Kaggle auth verified via CLI listing; baseline commit e0b3448 |
| 1 Execution orchestrator | VERIFIED_COMPLETE (functional) | `automation/`; used for real submissions/collection; 26 unit tests |
| G1 Core ML verification | IN_PROGRESS / partly BLOCKED | see RELEASE_GATES.md |
| — parser (01) on Kaggle CPU | VERIFIED (v4); v5 rerun with latest fixes in progress | runs/parser/v4: 8/8 pages parsed, schema-valid, assets complete; metrics in reports/ML_VERIFICATION_REPORT.md |
| — translation (02) | **BLOCKED (user action)** | Kaggle batch runs do not receive the HF_TOKEN secret (v4, v5: ConnectionError). Fix ready: private model dataset from a one-time local download |
| — reconstruction (03) | NOT_STARTED | needs 01 + 02 outputs |
| — review (04) | NOT_STARTED | needs 03 |
| 2 ML refactor into application modules | NOT_STARTED | gated by G1 |
| 3 Backend | NOT_STARTED | gated by G1 |
| 4 Frontend | NOT_STARTED | gated by G2 |
| 5–10 | NOT_STARTED | |

## Single action needed from the user
In your own terminal: `cd D:/technical-document-ai/technical_mvp` then `python scripts/fetch_indictrans2.py`
etch_indictrans2.py`
and paste your Hugging Face read token at the hidden prompt. The token is used once in memory and never stored.
