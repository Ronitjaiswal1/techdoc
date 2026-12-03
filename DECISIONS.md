# Decisions (ADR-lite)

| # | date | decision | why | alternatives rejected |
|---|---|---|---|---|
| D1 | 2026-12-04 | One shared package `src/techdoc`; notebooks generated from percent-format sources with the package embedded | single source of truth; fixes reach every notebook; reviewable diffs | hand-editing .ipynb (diverging copies, the prototype's failure mode); package as Kaggle dataset (version lag) |
| D2 | 2026-12-04 | paddlepaddle 3.2.2 + paddleocr[doc-parser] 3.8.0 | 3.3.x CPU oneDNN crash (Paddle#77340); same PP-StructureV3 schema | latest paddle 3.3.1 |
| D3 | 2026-12-04 | Pipeline-default models (PP-DocLayout_plus-L, PP-OCRv5 server, PP-FormulaNet_plus-L) | quality-first defaults of the official pipeline | forcing PP-FormulaNet-L (older) |
| D4 | 2026-12-04 | transformers 4.53.2, IndicTransToolkit 1.1.1, dist-200M | ≥4.54 breaks remote code; 1B only if measured need | unmerged HF PR revision |
| D5 | 2026-12-04 | Math/URL/citation/quantity masking with measured placeholder style + deterministic span-wise fallback | exact preservation guaranteed even when the model drops placeholders | failing the whole block on mismatch (prototype) |
| D6 | 2026-12-04 | Notebook 02 snapshots the checkpoint (pinned HF SHA) into private output; 03 loads it | only one notebook needs the secret; pins `trust_remote_code` code | secret in every notebook |
| D7 | 2026-12-04 | Evaluation: synthetic pages with exact GT (CER, formula EM, order, figures) + CC BY 4.0 arXiv pages with approximate text-layer reference (word recall/precision) | measured not assumed; honest about reference quality | inventing GT for real pages |
| D8 | 2026-12-04 | KaTeX rendered from `data-latex` attributes (no regex auto-render), CSP + SRI, vendored copy for offline | untrusted OCR text cannot inject HTML/script; `$` in prose cannot break rendering | auto-render over body |
| D9 | 2026-12-04 | Backend/frontend deferred until G1 passes | brief's phase-gate rule | parallel full-stack build on an unverified pipeline |
