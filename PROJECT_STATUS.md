# Project status

_Last updated: 2026-12-04. Evidence links point to `runs/` (downloaded Kaggle artifacts, git-ignored) and `reports/`._

| phase | state | evidence / blocker |
|---|---|---|
| 0 Repository audit & environment | VERIFIED_COMPLETE | AUDIT.md; Kaggle auth verified via CLI listing; baseline commit e0b3448 |
| 1 Execution orchestrator | VERIFIED_COMPLETE (functional) | `automation/`; used for real submissions/collection; 26 unit tests |
| G1 Core ML verification | IN_PROGRESS / partly BLOCKED | see RELEASE_GATES.md |
| — parser (01) on Kaggle CPU | IN_PROGRESS | v1 FAILED (own CONFIG bug, fixed); v2 running: syn_cs_two_column 13 blocks/0 warnings 53.7 s, syn_exam_physics 10 blocks/0 warnings 70.8 s |
| — translation (02) on Kaggle T4 | **BLOCKED (user action)** | v2: `KAGGLE_SECRET_MISSING` — HF_TOKEN exists but is not attached to `techdoc-02-translation-smoke` |
| — reconstruction (03) | NOT_STARTED | needs 01 + 02 outputs |
| — review (04) | NOT_STARTED | needs 03 |
| 2 ML refactor into application modules | NOT_STARTED | gated by G1 |
| 3 Backend | NOT_STARTED | gated by G1 |
| 4 Frontend | NOT_STARTED | gated by G2 |
| 5–10 | NOT_STARTED | |

## Single action needed from the user
Open https://www.kaggle.com/code/ronitjaiswal01/techdoc-02-translation-smoke → **Edit → Add-ons → Secrets → enable `HF_TOKEN`** for this notebook.
(Kaggle grants secrets per notebook; the secret in your account is not visible to a new notebook until enabled there.)
