# techdoc: English → Hindi translation of technical documents

Upload a page image or a PDF of an English technical document (lecture notes, papers, exam sheets) and get it back in
Hindi (Devanagari). Equations, numbers, units, figures, tables and the page layout are kept.

**[Live demo →](https://ronitjaiswal1.github.io/techdoc/)** Browse 8 pages (synthetic and CC BY 4.0 arXiv) exactly as the
pipeline translated them: original page with clickable layout boxes, Hindi / bilingual / English views, and KaTeX maths.
It replays **recorded results** of a real Kaggle-CPU batch run ([`pages-demo/recorded/`](pages-demo/recorded/)). It is not live
inference, because free hosting has no GPU, and the page says so.

[![CI](https://github.com/Ronitjaiswal1/techdoc/actions/workflows/ci.yml/badge.svg)](https://github.com/Ronitjaiswal1/techdoc/actions/workflows/ci.yml)

![Demo: sample page → Hindi → bilingual → page view → review → export → PDF job](docs/images/demo.gif)

<sub>The walkthrough shows results processed live on a laptop GPU, recorded from a local instance. Only openly
licensed pages are shown (CC BY 4.0 arXiv pages and synthetic pages).</sub>

---

## Contents

1. [What it does](#what-it-does)
2. [Key results](#key-results)
3. [Screenshots](#screenshots)
4. [How it works](#how-it-works)
5. [Models and why they were chosen](#models-and-why-they-were-chosen)
6. [Protecting formulas, numbers and units](#protecting-formulas-numbers-and-units)
7. [Fine-tuning IndicTrans2 on technical lectures](#fine-tuning-indictrans2-on-technical-lectures)
8. [Pipeline evaluation](#pipeline-evaluation)
9. [Performance](#performance)
10. [The web application](#the-web-application)
11. [REST API](#rest-api)
12. [Getting started](#getting-started)
13. [Configuration](#configuration)
14. [Testing](#testing)
15. [Repository structure](#repository-structure)
16. [Limitations](#limitations)
17. [Future work](#future-work)
18. [Related work](#related-work)
19. [Licences and attribution](#licences-and-attribution)

---

## What it does

| input | output |
|---|---|
| A page image (PNG/JPEG) | A Hindi version of the page: JSON, Markdown, HTML (math rendered with KaTeX) or a ZIP of all three plus image crops |
| A PDF (up to 20 pages) | A Hindi PDF: each page keeps its original image and size, and only the text blocks are replaced by Hindi fitted into the same boxes |

What is kept through translation:
- **Display and inline LaTeX math**, byte for byte.
- **Numbers, units, URLs, citations, variable names and code**, which are masked before translation and restored after.
- **Figures and tables**, as image crops of the original page.
- **Reading order**, including two-column pages.
- **A link from every block back to its crop of the original page**, so a reviewer can check any sentence.

You can also correct any Hindi block in the browser. The correction is stored next to the machine translation (never
over it), and every PDF built afterwards uses it.

## Key results

| what | result |
|---|---|
| OCR on synthetic pages with exact ground truth | **CER 2.0%** (2,586 characters) |
| OCR on a held-out page | **CER 0.96%, WER 3.4%** |
| Display formulas found and recognised exactly (synthetic) | **8/8** |
| Reading order, two-column pages included (synthetic, pairs) | **187/187** |
| Word recall against the PDF text layer, real arXiv pages | **91.7–98.1%** |
| Math spans kept through translation | **83/83** |
| Protected items (formulas, numbers, units) altered by the translator | **30/39 without protection → 0/39 with it** |
| Fine-tuned translator on technical lectures (Shiksha test, chrF++) | **63.37 → 67.09** (+3.72, 95% CI +3.15 to +4.12) |
| Same fine-tuned model on general text (FLORES-200, chrF++) | 58.52 → 58.21 (no significant change) |
| Translation time for a dense page on the laptop GPU | **146 s → 39 s** after batching fixes |
| Dense arXiv page end to end | **952 s** on Kaggle CPU → **90 s** on a 4 GB laptop GPU |

Every number above was measured in this repository. The method and raw outputs are linked in the sections below.

## Screenshots

| | |
|---|---|
| ![Landing page](docs/images/landing.png) **Landing page.** Upload an image or PDF, or open a sample page. | ![Hindi view](docs/images/workspace-hindi.png) **Hindi view** of a CC BY 4.0 arXiv page, with equations rendered by KaTeX. |
| ![Bilingual view](docs/images/workspace-bilingual.png) **Bilingual view.** English and Hindi side by side, block by block. | ![Page view](docs/images/workspace-page-view.png) **Page view.** The original page next to the Hindi page laid out like the PDF. |
| ![Two-column page](docs/images/two-column-page.png) **Two-column page.** Reading order is recovered across columns. | ![Quality review](docs/images/quality-review.png) **Quality review.** Warnings per block (math kept, numbers checked, fallbacks used). |
| ![Export](docs/images/export.png) **Export.** JSON, Markdown, HTML or ZIP. | ![PDF job](docs/images/pdf-job.png) **PDF job.** A multi-page PDF is processed page by page, then a Hindi PDF is built. |
| ![Compare and correct](docs/images/pdf-compare.png) **Compare & correct.** Click a block on the Hindi page to fix its text. | ![Dark theme](docs/images/workspace-dark.png) **Dark theme.** |

<p align="center"><img src="docs/images/mobile.png" alt="Mobile layout" width="280"><br><sub>Mobile layout (Pixel 7 size).</sub></p>

## How it works

```mermaid
flowchart LR
    U[Browser<br/>Next.js 16] -->|upload| P[Next.js proxy<br/>/api/*]
    P --> A[FastAPI]
    A --> Q[(SQLite queue<br/>leases + heartbeats)]
    Q --> W[Worker]
    W --> C{Provider chain}
    C -->|live| R[RemoteProvider]
    C -->|batch| B[BatchImport<br/>Kaggle runs]
    C -->|demo| D[BatchArtifact<br/>stored sample results]
    R --> PS[Parser server :8101<br/>PP-StructureV3 on GPU]
    R --> TS[Translator server :8102<br/>IndicTrans2 on GPU]
    W --> S[(result.json, crops,<br/>edits.json)]
    S --> A
```

One page goes through five stages. All of the logic lives in [`src/techdoc/`](src/techdoc/), which is the single
source used by the API, the GPU servers and the Kaggle notebooks.

1. **Parse the layout** ([`layout.py`](src/techdoc/layout.py)). PaddleOCR PP-StructureV3 finds the blocks (title,
   paragraph, formula, figure, table, header, footer), reads the text with PP-OCRv5, turns formula images into LaTeX
   with PP-FormulaNet, and orders the blocks for reading, including across columns.
2. **Protect spans** ([`protect.py`](src/techdoc/protect.py)). Twelve regular expressions of nine types find math,
   numbers with units, URLs, citations, code identifiers and similar spans. Each is replaced by a URL-style placeholder that the translator
   copies through unchanged.
3. **Translate** ([`translation.py`](src/techdoc/translation.py)). IndicTrans2 translates sentence by sentence, with
   the whole page sent to the GPU in batches. Placeholders are restored and checked. If any are lost, that sentence is
   translated again span by span, so a formula is never dropped or changed.
4. **Reconstruct** ([`reconstruct.py`](src/techdoc/reconstruct.py)). The blocks are put back together in reading
   order with their crops, warnings and provenance into one validated `result.json` ([`schema.py`](src/techdoc/schema.py)).
5. **Render and export.** JSON, Markdown, HTML with KaTeX (strict mode, CSP and SRI), a ZIP, or for PDFs a Hindi PDF
   printed by headless Chrome/Edge so that Devanagari is shaped correctly ([`pdfjobs.py`](src/techdoc_api/pdfjobs.py)).

The parser and the translator run as **two separate GPU processes**, because GPU Paddle and PyTorch clash (NCCL) in
one process. The models stay loaded between pages.

More detail: [ARCHITECTURE.md](ARCHITECTURE.md).

## Models and why they were chosen

| task | model | why |
|---|---|---|
| Layout, OCR, formulas | **PaddleOCR PP-StructureV3** (`paddleocr[doc-parser]` 3.8.0, `paddlepaddle` 3.2.2): PP-DocLayout_plus-L, PP-OCRv5, PP-FormulaNet_plus-L | One open pipeline that does layout, text and LaTeX formula recognition together, runs offline on CPU or a small GPU, and is Apache 2.0. Separate OCR and math tools would need their own alignment step. |
| English → Hindi | **IndicTrans2 en→indic dist-200M** (`ai4bharat/indictrans2-en-indic-dist-200M`, pinned to commit `2cfd0a2`) | Built for Indian languages, MIT licensed, and small enough (212M parameters) to run on a 4 GB laptop GPU or a free Kaggle CPU. Larger models (NLLB-3.3B, the 1B IndicTrans2) do not fit this budget. |

Pins and the reasons for each are in [AUDIT.md](AUDIT.md): for example `transformers` 4.53.2 (4.54 breaks the
IndicTrans2 remote code) and `paddlepaddle` 3.2.2 (3.3.x fails on CPU).

## Protecting formulas, numbers and units

A general translator changes things that must not change in a technical document: it rewrites `x^2`, converts
"12 V" into words, or drops a citation. This was measured, not assumed.

On a 22-sentence technical test set with 39 protected items:

| setting | protected items lost | sentences with number errors |
|---|---|---|
| no protection | **30 / 39** | 2 |
| placeholders in `url` style (used) | **0 / 39** | 0 |
| placeholders in `bracket` style | 0 / 39 | 0 (1 sentence needed the span-wise fallback) |
| placeholders in `token` style | 0 / 39 | 0 |

How it works ([`src/techdoc/protect.py`](src/techdoc/protect.py)):
- 12 regular expressions of 9 types: math (`$…$`, `$$…$$`, `\(…\)`, `\[…\]`), URL, e-mail, citation (`[3]`),
  numeric interval (`[0, 1)`), quantity with unit (`9.8 m/s²`), code identifier (`max_len`, `getValue()`),
  decimal or section number (`2.3`) and single-letter variable (`v`).
- Each span becomes a placeholder that looks like a URL, which IndicTrans2 has learned to copy unchanged.
- After translation every placeholder must come back exactly once. If not, the sentence is translated again piece by
  piece between the protected spans (deterministic fallback), and the block gets a warning.
- Integrity checks compare the numbers in the source and the output.

## Fine-tuning IndicTrans2 on technical lectures

The base model is trained mostly on general text. To see whether it can be adapted to technical teaching language, it
was fully fine-tuned on English–Hindi lecture transcripts and checked on held-out data.

**Data**

| dataset | use | licence |
|---|---|---|
| [Shiksha](https://huggingface.co/datasets/SPRINGLab/shiksha) (SPRINGLab): NPTEL technical lectures translated into Indian languages | training, validation, test | CC BY 4.0 |
| [FLORES-200](https://github.com/facebookresearch/flores) devtest | a check that general translation did not get worse | CC BY-SA 4.0 |

Cleaning ([`finetune/prepare_data.py`](finetune/prepare_data.py)):
- Keep pairs with 3–80 English words, mostly Latin script on the English side, mostly Devanagari on the Hindi side,
  a Hindi/English length ratio of 0.6–2.2, and an alignment score of at least 0.75. Remove duplicates.
- **Validation** is 2,000 pairs taken from 14 whole lectures, so no lecture appears in both training and validation.
- **Test** is 2,000 pairs from Shiksha's own test split, after removing any sentence also in training.
- Training is decontaminated against validation, test and both FLORES splits.
- Result: 288,611 raw training pairs → 248,004 clean → **245,965** used for training.

**Training** ([`finetune/kaggle/train_indictrans2_shiksha.py`](finetune/kaggle/train_indictrans2_shiksha.py)),
on a free Kaggle T4 GPU:

| setting | value |
|---|---|
| method | full fine-tuning of all 212M parameters |
| optimiser | AdamW (β 0.9/0.98), learning rate 5e-5, 400 warm-up steps, linear decay to 0.1× |
| regularisation | label smoothing 0.1, dropout 0.2, gradient clipping 1.0 |
| precision | fp16 mixed precision with a gradient scaler |
| batch | 32 pairs × 2 accumulation steps, capped at 3,000 tokens per batch (avoids running out of GPU memory) |
| model selection | evaluate every 800 steps (validation loss and chrF++ on 500 pairs); keep the best; stop after 4 evaluations without improvement |
| final decoding | beam search, 5 beams |
| statistics | paired bootstrap, 300 resamples, on chrF++ |
| tools | sacrebleu 2.5.1 (chrF++, BLEU, spBLEU with the flores200 tokenizer) |
| cost | about 51 min of training, 75 min in total, peak GPU memory 11.3 GB |

**Results** (beam 5, 2,000 sentences per set):

| set | metric | base | fine-tuned | change |
|---|---|---|---|---|
| Shiksha test (technical lectures) | chrF++ | 63.37 | **67.09** | **+3.72** (95% CI +3.15 to +4.12) |
| | BLEU | 43.29 | **50.23** | +6.94 |
| | spBLEU | 47.62 | **52.77** | +5.15 |
| Shiksha validation | chrF++ | 65.30 | 68.97 | +3.67 |
| | BLEU | 46.64 | 52.78 | +6.14 |
| FLORES-200 devtest (general) | chrF++ | 58.52 | 58.21 | −0.31 (95% CI −0.70 to +0.10, not significant) |
| | BLEU | 36.10 | 35.76 | −0.34 |
| | spBLEU | 41.65 | 41.36 | −0.29 |

![Validation curve](docs/images/finetune-validation-curve.png)

The best checkpoint came at step 800 (chrF++ 68.76 on the 500-pair check). Validation loss kept falling until step
3,200, but chrF++ did not improve after step 800, so training stopped at step 4,000.

**Checks inside the pipeline:** both models kept all protected spans (22/22 sentences masked, 0/39 items lost).
On a 26-term technical glossary the base model used the expected Hindi term 25 times, the fine-tuned model 24.

**What changed in the translations.** The fine-tuned model writes the way the lectures speak: it transliterates
many terms instead of using formal Hindi words, for example रेसिस्टर (resistor), करंट (current), डेरिवेटिव (derivative),
इंटीग्रल (integral). Some sentences got better ("Summing" → योग करने), some got worse ("mean" → मतलब, where the base
model had the correct माध्य).

**Decision.** The scores improved, but the change is partly one of style, and the metrics reward matching the
reference style. The application keeps the base model until a human evaluation decides which style readers prefer.
COMET could not be measured (a protobuf import error in the Kaggle image) and is reported as not measured.

Full report: [finetune/FINETUNE_REPORT.md](finetune/FINETUNE_REPORT.md) · analysis: [finetune/analysis_v3.md](finetune/analysis_v3.md).

## Pipeline evaluation

Two kinds of test pages are used ([`samples/`](samples/)):
- **Synthetic pages** generated with exact ground truth for text, formulas, reading order and figures
  ([`src/techdoc/synthetic.py`](src/techdoc/synthetic.py)).
- **Real pages** from four CC BY 4.0 arXiv papers, compared with the PDF's own text layer (an approximate reference).

| measure | result |
|---|---|
| Synthetic: character error rate | 2.0% (2,586 characters) |
| Synthetic: display formulas found / exact LaTeX | 8/8 / 8/8 |
| Synthetic: reading order (pairs in the right order) | 187/187 |
| Synthetic: figures found | 4/4 |
| Held-out page: CER / WER | 0.96% / 3.4% |
| Held-out page: display formulas exact / reading order | 2/2 / 28/28 |
| Held-out page: inline math | **0/1** (a known weakness) |
| Real arXiv pages: word recall / precision | 91.7–98.1% / 96.2–99.3% |
| Math kept through translation | 83/83 spans |
| KaTeX rendering of all formulas (strict mode) | 183/183 valid |

Details: [reports/ML_VERIFICATION_REPORT.md](reports/ML_VERIFICATION_REPORT.md) ·
[reports/known_ml_limitations.md](reports/known_ml_limitations.md).

## Performance

| case | before | after |
|---|---|---|
| Dense arXiv page (cs_rank p5), end to end | 952 s on Kaggle CPU | **90 s** on the laptop GPU (46 s parse, 41 s translate) |
| Two-column physics page | 376 s on Kaggle CPU | **115 s** on the laptop GPU |
| Translation of a dense page (40 blocks) | 146 s | **39 s** |
| 3-page PDF → Hindi PDF | 318 s | **120 s** (PDF build about 4 s) |

The translation speed-up came from three fixes found by tracing every `generate` call:
1. send the whole page to the GPU in batches, not one block at a time;
2. give each batch a token limit of 2 × its longest input + 16, and redo only the rows that did not finish;
3. release cached GPU memory after each page, so the 4 GB card no longer spills into system RAM.

38 of 40 blocks came out identical to before (the other 2 differed by one space). Hardware: RTX 3050 laptop GPU,
4 GB. Measurements: [docs/DEPLOYMENT.md §7a](docs/DEPLOYMENT.md) · [reports/PERFORMANCE_REPORT.md](reports/PERFORMANCE_REPORT.md).

## The web application

**Frontend** ([`frontend/`](frontend/)), Next.js 16 + TypeScript:
- Upload an image or PDF, or open a sample page.
- Live progress while a task runs; cancel or delete a task.
- Workspace with three views: **Hindi**, **Bilingual** and **Page** (original next to the laid-out Hindi page).
- Quality review with a warning for each block, and a link from each block to its crop of the original.
- Edit any Hindi block in the Page view; "Back to machine translation" undoes it.
- Export to JSON, Markdown, HTML or ZIP; download a Hindi PDF for PDF jobs.
- Recent documents, light and dark theme, mobile layout.
- A server-side proxy forwards `/api/*` to the backend (`TECHDOC_API_URL`), so the browser never talks to the API
  directly.

**Backend** ([`src/techdoc_api/`](src/techdoc_api/)), FastAPI:
- A SQLite task queue (Alembic migrations) with leases and heartbeats, so a crashed worker's task is picked up again.
- A provider chain ([`src/ml_engine/`](src/ml_engine/)) decides how each page is processed, and every result says how:

| label | meaning |
|---|---|
| **Live inference** | processed now by the GPU servers (`RemoteProvider` or `LocalProvider`) |
| **Batch inference — not live** | this exact upload was processed by a Kaggle run and imported (`BatchImportProvider`) |
| **Demo result** | a known sample page, shown from its stored Kaggle result (`BatchArtifactProvider`) |

- Security: upload size and type checks, rate limiting, an optional API key, a 7-day retention cleanup, path checks on
  every file served, and a strict Content Security Policy on the HTML export. Review: [reports/SECURITY_REVIEW.md](reports/SECURITY_REVIEW.md)
  (0 blocker or high findings).

> **Private use only.** There are no user accounts. The Docker stack binds to `127.0.0.1`. Do not expose it to a
> network without adding authentication.

## REST API

| method | path | what it does |
|---|---|---|
| GET | `/health`, `/ready` | liveness and readiness |
| POST | `/api/v1/translate-image` | upload one page image; returns a task id |
| POST | `/api/v1/translate-pdf` | upload a PDF; returns a PDF job id |
| GET | `/api/v1/pdf-jobs/{job_id}` | status of a PDF job and its pages |
| GET | `/api/v1/pdf-jobs/{job_id}/download` | the Hindi PDF |
| GET | `/api/v1/status/{task_id}` | status of one task |
| GET | `/api/v1/results/{task_id}` | the result (blocks, translations, warnings, provenance) |
| PUT | `/api/v1/results/{task_id}/blocks/{block_id}` | save or remove a correction for one block |
| GET | `/api/v1/results/{task_id}/layout` | block boxes and fitted text for the Page view |
| GET | `/api/v1/results/{task_id}/download` | export as JSON, Markdown, HTML or ZIP |
| GET | `/api/v1/results/{task_id}/assets/{asset_id}` | a figure, table or block crop |
| POST | `/api/v1/tasks/{task_id}/cancel` | cancel a task |
| DELETE | `/api/v1/tasks/{task_id}` | delete a task and its files |
| GET | `/api/v1/tasks` | list tasks |

The full OpenAPI spec is in [reports/openapi.json](reports/openapi.json). The frontend's TypeScript types are generated
from it (`npm run gen:api`), and a test fails if the spec on disk is out of date.

## Getting started

### 1. Docker (sample pages and the queue)

```bash
cp .env.example .env            # optional
docker compose up --build -d    # about 2 minutes the first time
# open http://127.0.0.1:3000 and click "Try a sample page"
```
Sample pages open straight away. Other uploads are queued for a batch run (section 4) unless the GPU servers
(section 3) are running. Sample results need a collected Kaggle run in `runs/reconstruction/v2/output` (git-ignored);
without it the app still runs and queues every upload.

### 2. Local development without Docker

```bash
python -m venv var/venv-api
var/venv-api/Scripts/python -m pip install -r requirements/test.txt
cd frontend && npm ci && npm run build
```
How to start the API and the web app separately: [docs/DEPLOYMENT.md §7](docs/DEPLOYMENT.md).

### 3. Live inference on a laptop GPU (Windows + WSL)

Needs an NVIDIA GPU with 4 GB or more, WSL Ubuntu with `networkingMode=mirrored` and `memory=10GB` in
`%USERPROFILE%\.wslconfig`, and about 10–15 GB of disk for the environment.

```bash
wsl -d Ubuntu -- bash deploy/local/setup_wsl.sh      # once: creates the GPU environments and downloads the models
wsl -d Ubuntu -- bash -c "bash deploy/local/start_wsl.sh; exec sleep infinity"   # parser :8101 and translator :8102
powershell -ExecutionPolicy Bypass -File deploy\local\start_windows.ps1          # API + web app
#   add -Tunnel for a temporary public link (no authentication; stop it after a demo)
```
(Run the WSL commands with the repository's path inside WSL, for example `/mnt/d/.../technical_mvp/deploy/local/...`.)
Idle GPU memory is about 1.8 GB with both models loaded. Details: [docs/DEPLOYMENT.md §7a](docs/DEPLOYMENT.md).

### 4. Batch processing on Kaggle (no GPU needed)

Needs an authenticated Kaggle CLI (`~/.kaggle`, never committed) and the private model dataset named in
[`configs/pipeline.json`](configs/pipeline.json).

```bash
export PYTHONPATH=src TECHDOC_DATA_DIR=<the API's data folder> TECHDOC_BATCH_QUEUE=1
python automation/batch_bridge.py status
python automation/batch_bridge.py run   # export → private dataset → parser + translation kernels → import
```
Only page images, named by content hash and with metadata removed, leave the machine. A run takes about 10 minutes.

The original pipeline notebooks are driven by the orchestrator:
```bash
python automation/build_kernels.py   # embeds src/techdoc and configs into kernels/ and notebooks/ (never edit the .ipynb files)
python automation/orchestrator.py --preflight | --stage <parser|translation|reconstruction|review> | --all | --status
```

### 5. Reproducing the fine-tuning

```bash
bash finetune/download_data.sh                   # Shiksha (Hugging Face) and FLORES-200
python finetune/prepare_data.py                  # clean, split, decontaminate → train/valid/test files + prep_stats.json
bash finetune/dryrun.sh                          # a tiny CPU run of the training script to catch errors early
# upload the prepared files as a private Kaggle dataset, then from finetune/kaggle/:
python -m kaggle kernels push -p . --accelerator NvidiaTeslaT4
python finetune/make_report.py                   # builds FINETUNE_REPORT.md from the downloaded outputs
```

## Configuration

Copy [`.env.example`](.env.example) to `.env`. The main settings:

| variable | default | meaning |
|---|---|---|
| `WEB_PORT` | 3000 | port of the web app |
| `TECHDOC_API_KEY` | empty | if set, every API call must send it |
| `TECHDOC_MAX_UPLOAD_MB` | 15 | maximum image upload |
| `TECHDOC_MAX_PDF_MB` / `TECHDOC_MAX_PDF_PAGES` | 50 / 20 | PDF limits |
| `TECHDOC_RETENTION_DAYS` | 7 | how long tasks and files are kept |
| `TECHDOC_RATE_PER_MIN` | 30 | uploads per minute per client |
| `TECHDOC_RUN_WORKER` | 1 | run the worker inside the API process |
| `TECHDOC_BATCH_QUEUE` | 0 | queue non-sample uploads for a Kaggle batch run |
| `TECHDOC_ENABLE_DOCS` | 0 | serve the interactive API docs |
| `TECHDOC_NUM_BEAMS` | 5 | beams used by the translator server |
| `TECHDOC_TRANSLATE_BATCH` | 16 | sentences per GPU call |

All settings: [docs/DEPLOYMENT.md §6](docs/DEPLOYMENT.md).

## Testing

```bash
var/venv-api/Scripts/python -m pytest -q                       # 133 passed, 2 skipped
cd frontend && npm run typecheck && npm run lint
TECHDOC_PYTHON=../var/venv-api/Scripts/python npx playwright test   # end-to-end, desktop and Pixel 7
python automation/make_test_report.py --e2e                    # writes reports/TEST_REPORT.md
```
- **pytest** covers the ML core, regressions recorded from real model outputs, the providers, the API, batch mode,
  security checks and the automation scripts. `tests/test_kernels.py` builds every Kaggle kernel and runs its
  configuration cell.
- **Playwright** runs the production frontend against a real backend: 18 tests × 2 device profiles (desktop and
  Pixel 7), including an axe WCAG 2.1 A/AA scan. Demo results come from the recorded v2 run; in CI, from the committed
  copy in `pages-demo/recorded/` (`TECHDOC_E2E_BATCH_RUN_DIR`).
- CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs pytest, pip-audit, typecheck, lint, npm audit, the
  build, Playwright and a Docker Compose smoke test on every push.
- The live demo ([`.github/workflows/pages.yml`](.github/workflows/pages.yml)) first checks that the recorded results
  match their SHA-256 in `pages-demo/recorded/index.json`, validate against the strict result schema, and keep every
  inline-math span ([`tests/test_pages_demo.py`](tests/test_pages_demo.py)). It then publishes the static viewer.

## Repository structure

| path | contents |
|---|---|
| [`src/techdoc/`](src/techdoc/) | ML core: schema, layout, span protection, translation, reconstruction, metrics, synthetic pages |
| [`src/ml_engine/`](src/ml_engine/) | inference providers (Local, Remote, BatchImport, BatchArtifact) with provenance |
| [`src/techdoc_api/`](src/techdoc_api/) | FastAPI app, SQLite queue, storage, worker, PDF jobs, batch CLI |
| [`frontend/`](frontend/) | Next.js 16 web app, Playwright tests, screenshot script (`scripts/readme-shots.mjs`) |
| [`finetune/`](finetune/) | data preparation, Kaggle training script, report generator, fine-tuning report |
| [`deploy/local/`](deploy/local/) | live GPU setup for WSL and the Windows start script |
| [`automation/`](automation/) | Kaggle orchestrator, kernel builder, batch bridge, measurement and report scripts |
| [`notebooks/src/`](notebooks/src/), [`kernels/`](kernels/) | notebook sources and generated Kaggle kernels |
| [`tests/`](tests/) | pytest suite |
| [`pages-demo/`](pages-demo/) | static live-demo viewer and the recorded results it replays (`scripts/export_pages_demo.py`) |
| [`samples/`](samples/) | synthetic pages with ground truth, CC BY 4.0 arXiv pages, a held-out page |
| [`reports/`](reports/) | test, ML, security and performance reports, OpenAPI spec |
| [`docs/`](docs/) | deployment guide, project summary, images used in this README |
| `infrastructure/docker/`, `docker-compose.yml` | Docker deployment |

Other documents: [ARCHITECTURE.md](ARCHITECTURE.md) · [DECISIONS.md](DECISIONS.md) · [FINAL_REPORT.md](FINAL_REPORT.md) ·
[docs/PROJECT_SUMMARY_FOR_PROFESSOR.md](docs/PROJECT_SUMMARY_FOR_PROFESSOR.md).

## Limitations

- **Inline math inside a sentence** is often read as plain text by the parser (held-out page: 0/1).
- **Low-quality scans** lose word spacing in OCR (12.4 characters per word on a JPEG-compressed page against 5.2 on
  the original PNG).
- **Overlapping layout boxes** can make a block in the Hindi PDF very small.
- **Exports** (ZIP, JSON, Markdown, HTML) contain the machine translation; corrections appear in the Page view and
  the Hindi PDF.
- **The fine-tuned model is not used by the app yet**; it waits for a human evaluation.
- **No human evaluation of translation quality** has been done; all translation scores are automatic.
- **No user accounts**; the app is for private, local use.
- **The public demo replays recorded results only.** Live inference needs a GPU or a slow CPU, so it runs on your own
  machine or Kaggle, not on free static hosting.

## Future work

- Human evaluation of the base and fine-tuned translations, then offer the fine-tuned model as a "lecture style" option.
- Measure COMET once the Kaggle image's protobuf issue is fixed.
- Better inline-math detection, for example a second formula pass on text lines that contain symbols.
- A glossary or terminology constraint, so a reader can choose between formal Hindi terms and transliterated ones.
- More languages: IndicTrans2 already covers 22 Indian languages.
- Accounts and authentication for a hosted deployment.

## Related work

- **PDFMathTranslate** (EMNLP 2025 demo) translates scientific PDFs while keeping formulas and layout, using large
  general-purpose translation services. techdoc works offline with a small Indic model, works from scanned images as
  well as PDFs, measures span preservation directly (30/39 → 0/39), and studies domain fine-tuning for English → Hindi.
- **Shiksha** (SPRINGLab) introduced the lecture dataset used here and fine-tuned NLLB-3.3B on it. techdoc fine-tunes
  the much smaller IndicTrans2 200M model and checks it with lecture-disjoint splits, decontamination and a
  general-domain control set.

## Licences and attribution

- **IndicTrans2** (AI4Bharat): MIT. **PaddleOCR / PaddlePaddle**: Apache 2.0. **KaTeX**: MIT.
- **Shiksha** dataset (SPRINGLab): CC BY 4.0. **FLORES-200**: CC BY-SA 4.0.
- Sample pages are from arXiv papers published under CC BY 4.0; the papers are cited in [`samples/real/ATTRIBUTION.md`](samples/real/ATTRIBUTION.md).
- Full third-party licence list: [LICENSES.md](LICENSES.md).
- This project's own code has no licence chosen yet: all rights reserved by the author until one is added.

## Author

**Ronit Jaiswal**
