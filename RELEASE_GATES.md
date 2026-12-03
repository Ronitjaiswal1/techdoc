# Release gates

States: NOT_STARTED · IN_PROGRESS · BLOCKED · FAILED · VERIFIED_COMPLETE.
A gate is VERIFIED_COMPLETE only with linked execution evidence (Kaggle run version + downloaded artifact path,
or a test report). Notebook status "COMPLETE" alone is never evidence.

## G1 — Core ML (must pass before substantial backend/frontend work)
| # | criterion | state | evidence |
|---|---|---|---|
| 1 | synthetic page, real end-to-end inference (parse → translate → reconstruct) | IN_PROGRESS | parser v2 running; translation blocked |
| 2 | ≥3 real technical pages processed | NOT_STARTED | 4 CC BY 4.0 arXiv pages in dataset v2, not yet parsed |
| 3 | text + formulas + figures covered | IN_PROGRESS | synthetic set covers all three |
| 4 | ≥1 multi-column page | IN_PROGRESS | syn_cs_two_column parsed (13/13 blocks); real 2-col pending |
| 5 | translation model produces real Hindi | BLOCKED | `HF_TOKEN` not attached to notebook 02 (user action) |
| 6 | recognised math unaltered by translation | BLOCKED | depends on 5 |
| 7 | figure assets referenced correctly | IN_PROGRESS | artifact verification in `automation/artifact_manager.py` |
| 8 | schema validation 100% | IN_PROGRESS | validated in-kernel + re-validated on download |
| 9 | HTML renders correctly (browser) | NOT_STARTED | needs reconstruction output |
| 10 | original crops for uncertain predictions | IN_PROGRESS | every block has `source_asset` crop |
| 11 | missing/failed blocks explicitly identified | IN_PROGRESS | uncovered-OCR-line check, failed translation state |
| 12 | known limitations documented | IN_PROGRESS | AUDIT.md; reports/known_ml_limitations.md pending |
| 13 | no fabricated metrics/predictions | ongoing | nulls + notes for unmeasured values |

Quality targets (engineering targets, reported measured vs pending in reports/ML_VERIFICATION_REPORT.md):
CER ≤ 3% · formula normalized EM ≥ 85% · reading order ≥ 95% · figure retention ≥ 95% · math preservation = 100% · schema validity = 100%.

## G2 — Backend · NOT_STARTED (blocked by G1)
## G3 — Frontend · NOT_STARTED (blocked by G2 interfaces)
## G4 — Release · NOT_STARTED
