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

## 2026-12-04 — KaTeX 0.16.22 → 0.19.1 (security)
`npm audit` reported GHSA-238p-pmpm-9mq7 (low): KaTeX < 0.18.2 treats inherited `Object.prototype` properties as
renderer options (e.g. `trust`), so with prototype pollution elsewhere, attacker-controlled LaTeX — which ours is: it
comes from OCR of user uploads — could produce XSS-capable links. Upgraded everywhere (vendored copy, CDN + SRI,
frontend). Breaking changes 0.17–0.19 reviewed: internal-class selectors, `__defineFunction`, strict reporting of missing
font metrics — none used by us. Evidence: tarball and jsDelivr bytes hash-identical; strict validity 183/183 on the
reconstruction v2 output; headless Chrome (CSP + SRI) 8/8 pages, 100/100 math nodes, 0 errors. Batch-imported results
are re-rendered (HTML/Markdown only) with the current KaTeX; their result.json is served unchanged.

## 2026-12-04 — Model weights via private dataset, not Kaggle Secrets
API-pushed kernel versions (v4, v5, v8) never received the `HF_TOKEN` secret; a UI-started run did. Instead of retrying,
the pinned snapshot (HF commit 2cfd0a2, MIT) exported by that run is mirrored to the private dataset
`techdoc-indictrans2-en-indic-dist-200m` and attached to notebooks 02/03; no secret is needed at run time.
