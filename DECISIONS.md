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
| D10 | 2026-12-04 | Three explicit provenance modes: `live`, `batch`, `demo` (stored per task and per result, shown in every view) | the brief forbids presenting cached/imported output as live; "batch" (this exact upload, processed offline) and "demo" (a known sample's stored result) are different claims | one boolean `live` (cannot tell batch from demo) |
| D11 | 2026-12-04 | Batch-inference mode: unprocessable pages are queued (outbox named by sha256[:32]) and released by an operator-run Kaggle bridge, not failed | gives a real end-to-end path with actual model inference without a live server; Kaggle stays a batch platform | API calling Kaggle automatically (would make Kaggle a de-facto endpoint and hide externally visible actions) |
| D12 | 2026-12-04 | Next.js route-handler proxy reading `TECHDOC_API_URL` per request (rewrites removed) | rewrites were baked into the build (`routes-manifest`), so one image could not target another backend; same-origin keeps CORS off | `next.config` rewrites; browser calling the API cross-origin |
| D13 | 2026-12-04 | CORS off by default, exact origins only, `*` rejected; XFF trusted only from configured proxies (rightmost untrusted hop) | the browser only talks to the web origin; forged XFF must not bypass limits | permissive CORS for convenience |
| D14 | 2026-12-04 | Backend deps upgraded (fastapi 0.165 / starlette 1.10 / python-multipart 0.0.34 / pillow 13) with exact pins in requirements/api.txt | 69 published advisories in the previous set; tests and recorded-model regressions pass on the new set | staying on tested-but-vulnerable versions |
| D15 | 2026-12-04 | Docker images without the ML stack; API image = batch/demo server; compose binds 127.0.0.1, read-only rootfs, cap_drop ALL | ML needs ~7-8 GB RAM and runs only on Kaggle; no auth means private use only | bundling torch/paddle into a container nobody can run on the target hosts |
| D16 | 2026-12-04 | Lossless metadata stripping on upload; task hash = hash of stored bytes | EXIF/GPS must not reach the external batch platform; one hash for reuse, demo matching and batch keys (fixed WEBP never matching) | re-encoding JPEGs (lossy, changes OCR input) |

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
