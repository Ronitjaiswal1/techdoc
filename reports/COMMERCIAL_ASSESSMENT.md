# Commercialization assessment (Phase 10)

_2026-12-04. An engineering assessment, not legal advice. The numbers come from PERFORMANCE_REPORT.md and
HOSTING_FEASIBILITY.md; nothing here is a market forecast._

## 1. What exists today

An English → Hindi page translator for technical documents:
- **Output:** math kept as LaTeX, figures kept, reading order kept.
- **Processing:** pages are processed in **batch** on private Kaggle CPU notebooks.
- **App:** a private web app (Docker, 127.0.0.1) where you upload pages, follow progress and review results
  against the original crop.
- **Exports:** JSON, Markdown, HTML and ZIP.

Measured quality, on the evaluated set only:
- Synthetic set: CER 2.0% (synthetic) and 0.96% on a held-out page.
- Display-formula exact match: 8/8 + 2/2.
- Math spans kept through translation: 83/83.
- Reading order: 1.0.

**Unmeasured:** Hindi adequacy and fluency, which need human review. Real-page accuracy is only approximate (word
recall 91.7–98.1% against PDF text layers).

## 2. Unit economics per page

| cost item | measured / sourced | per 1,000 pages |
|---|---|---|
| Inference compute, Kaggle (current) | $0, quota-limited, operator-run, not a production service | $0, **not sustainable** |
| Inference compute, paid CPU (illustrative) | 124–560 s/page measured on Kaggle CPU; same speed assumed | $1.03 (HF CPU Upgrade) to $31.36 (AWS m7i.xlarge, real-page mean); worst page $53 |
| Inference compute, GPU | **not measured** | unknown until a T4 run is measured |
| Idle / always-on (low volume) | $22–147 per month for a CPU box with ≥ 16 GB | dominates below roughly 5–10k pages/month |
| Storage | median 336 KB of results per page | about $0.01 |
| Web and API serving | 60 + 43 MiB idle; 0.6 s per completed demo request | negligible next to inference |
| Human review (if quality must be guaranteed) | **not measured**; the dominant cost in practice | — |

**Free credits vs. sustainable:**
- Everything run so far cost $0 because Kaggle's free notebooks were used as a batch backend.
- That is fine for an MVP. It is not a business model: quotas are finite, the platform is not a production
  service, and runs are manual.
- **Sustainable floor:** about $1–5 per 1,000 typical pages on the cheapest paid CPU (HF CPU Upgrade, if its terms
  fit), or $5–30 on mainstream clouds, before idle time, people and review.

## 3. Licensing and copyright

- **Code and models:**
  - The models are permissive: IndicTrans2 is MIT; PaddleOCR is Apache-2.0, with the per-sub-model weight licenses
    unverified.
  - No dependency blocks commercial use. LGPL libvips is dynamically loaded; MPL items are unmodified or dev-only
    (LICENSES.md).
  - This project's own code has **no license chosen**.
- **Input documents (the main legal risk):**
  - Translating a document is creating a derivative work.
  - Customers must hold the rights to the documents they upload: their own material, licensed material, or
    material under open licenses that allow derivatives (e.g. CC BY, not CC BY-ND).
  - A B2C "translate any textbook" offer would invite infringement. Terms of service must put that responsibility
    on the uploader, with a takedown process.
- **Machine output:** whether a copyright exists in raw machine translation differs by jurisdiction. Do not promise
  the customer exclusive rights in it.
- **Sample pages:** the four arXiv pages are CC BY 4.0, and attribution is kept.

## 4. Privacy and retention

- **Defaults:**
  - Uploads and results are deleted after 7 days.
  - Delete and cancel remove every copy, including batch copies.
  - Metadata (EXIF and GPS, XMP, PNG text) is stripped before storage.
  - No accounts, no analytics, no third-party requests at runtime (fonts are self-hosted).
- **The batch path sends page images to Kaggle**, into a private dataset named by content hash. For a commercial
  service that makes Kaggle (Google) a processor of customer documents, which needs:
  - a data-processing agreement, or a different compute provider;
  - a privacy notice;
  - for Indian customers, review under the DPDP Act 2023.
  - Confidential documents (exam papers before release, unpublished research, corporate reports) should not go
    through free Kaggle at all.
- A live deployment would keep documents on the operator's own host, which simplifies the above.

## 5. Throughput and scaling

| setup | measured / derived throughput |
|---|---|
| Kaggle batch, 1 page | 606 s from upload to result, of which about 4 min is job overhead |
| Kaggle batch, 8 pages | parser 33 min + translation 20 min ≈ 53 min, about 6.6 min per page |
| One CPU worker, warm (derived, not measured live) | 124–560 s per page → 6–29 pages per hour |
| Serving path | well over 1 page/s for stored results (0.6 s each, one worker) |

How to scale:
- **Horizontally:** one worker process per 8 GB of RAM, with PostgreSQL (untested) replacing SQLite.
- **Batching:** many pages per batch run cuts the fixed overhead.
- **GPU:** once measured, likely the cheapest per page at volume. An always-on GPU costs $290–590/month, so it only
  pays with scale-to-zero or steady volume.

## 6. B2B vs. B2C

| | B2B (publishers, coaching institutes, universities, government education boards) | B2C (students, individuals) |
|---|---|---|
| Document rights | Usually owned or licensed by the customer | Often not; high infringement risk |
| Quality expectation | Can include a human post-editing step, and the review screen already supports it | Expects finished output; errors in ordinary words with a mathematical sense (limitation #13) hurt trust |
| Volume pattern | Batches (a syllabus, a question bank) fit batch mode well | Spiky single pages need live latency (minutes on CPU today) |
| Privacy | Needs a DPA and data residency; on-premise Docker is a plus | Simple consent, but uploads of others' documents |
| Willingness to pay | Per-page or per-project pricing can carry review cost | Low; compute alone is $0.001–0.03 per page, but support and review are not |
| **Fit today** | **Plausible pilot**: batch processing plus human review, on the customer's own content | **Not ready**: latency, rights and unmeasured fluency |

## 7. Domain quality

- **Strong (measured):**
  - Display formulas are kept byte-for-byte as LaTeX.
  - Numbers, units, URLs and citations are protected (0/39 lost with masking vs. 30/39 without).
  - Figures are kept, and two-column reading order is correct on the tested pages.
- **Weak (observed, documented in reports/known_ml_limitations.md):**
  - Inline single-letter math recall is 3/10, and an inline `$t_{1/2}$` was read as plain text and transliterated.
  - Ordinary words with a technical sense are mistranslated ("mean zero", "quadratic").
  - Citation names get transliterated.
  - OCR run-together text is not repaired.
- **"Completed" does not mean correct.** The held-out page finished with 0 warnings and still had two defects. A
  commercial product needs human review, or measured fluency and adequacy on a domain test set of 20–30
  annotated pages, before claiming quality.

## 8. Operational limitations

- No live inference anywhere yet. The batch wait is about 10 minutes per run.
- A single SQLite worker; PostgreSQL is untested.
- No authentication, so only private use is possible.
- Hosting free tiers cannot run the model (HOSTING_FEASIBILITY.md).
- The Kaggle pipeline is operator-run, depends on one account's quota, and a pin change in its preinstalled image
  can break runs. The `CLAUDE.md` pins exist for that reason.
- Only Chrome was tested. Only Hindi is supported as a target.

## 9. Recommendation

- **Next step:** a **B2B pilot** with one education customer, on content they own.
  - Batch mode with a human post-editor, priced per page.
  - On their own machine (Docker) or a paid private CPU host, with the operator's approval for any spend.
- **Before any pilot:**
  - choose a license for this code;
  - write terms covering document rights and the Kaggle data path, or move inference off Kaggle;
  - add authentication.
- **Before any B2C offering:**
  - live inference with measured latency;
  - measured Hindi quality;
  - copyright controls.

## 10. Future improvements (kept out of V1)

- Measured GPU run (Kaggle T4, free), then a scale-to-zero GPU worker.
- Live provider deployment: a private CPU host with ≥ 16 GB, after approval.
- Inline math: a second formula-recognition pass for single-letter variables and short inline expressions.
- Translation:
  - a domain glossary with enforced terms;
  - IndicTrans2 1B, or a reviewed post-editing LLM, as an optional quality tier, measured against human references;
  - repair of OCR run-together text before translation.
- Tables translated cell by cell; today they are kept as images.
- More target languages (IndicTrans2 covers 22 Indic languages).
- Accounts, organizations, audit log, PostgreSQL, object storage, nonce-based CSP.
- A human-review workflow: per-block accept and edit, reviewer metrics, exports with the edit history.
