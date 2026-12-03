# Architecture

## Current (verified-in-progress): batch pipeline on Kaggle
```
samples dataset (private) ──► 01 parser (CPU)  ─── parsed/<doc>/{parsed.json, crops, layout.png}
                               PP-StructureV3        │
                                                     ▼
                     02 translation (T4) ──► model snapshot + measured placeholder style
                     IndicTrans2 validation          │
                                                     ▼
                               03 reconstruction (T4) ── mvp/<doc>/{result.json, document.md/html, assets}
                                                     │
                                                     ▼
                               04 review (CPU) ── quality_report.{json,md}
```
* All logic lives in `src/techdoc`; notebooks are generated (`automation/build_kernels.py`), never hand-edited.
* `automation/orchestrator.py` is the single submitter; `execution_state.json` records versions, code SHA, accelerator, error category, artifacts.
* Data contract: `techdoc.schema.DocumentResult` (Pydantic v2, `extra=forbid`, schema_version 1.2).

## Module map (`src/techdoc`)
| module | responsibility |
|---|---|
| `schema` | strict contract; status rules (`completed` only with zero warnings) |
| `layout` | PP-StructureV3 rows → blocks; crops; equation numbers; captions; duplicate/blank/degenerate checks; uncovered-OCR-line detection; reading-order cross-check |
| `protect` | span protection (math, URL, e-mail, citation, quantity, code), sentence segmentation, masked → span-wise fallback, post-translation checks |
| `translation` | IndicTrans2 engine (lazy torch), per-batch IndicProcessor, truncation detection; document translation |
| `reconstruct` | Markdown; HTML with KaTeX via `data-latex`, CSP, SRI, original-crop drill-down |
| `metrics` | CER/WER, normalized LaTeX EM, block matching, reading-order pairwise accuracy, figure retention, word recall |
| `synthetic` | original GT pages |

## Planned (after G1): application
Per the phase-gated brief: `ml_engine` adapters wrapping `techdoc` (Local / BatchArtifact / Remote inference
providers), FastAPI + SQLite job store with leased workers, filesystem storage adapter, Next.js workspace.
Kaggle remains a batch platform; it is never presented as a live inference endpoint.
