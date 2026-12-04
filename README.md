# techdoc: English → Hindi technical document translation (batch-processing MVP)

Upload an image of an English technical page and get a Hindi (Devanagari) version back.

**What is preserved:**
- display and inline LaTeX math, byte-for-byte
- figures and tables, as image crops
- reading order, including two-column pages
- a link from every block to its crop of the original page

**Exports:** JSON, Markdown, HTML (KaTeX) and ZIP.

**Models:**
- PaddleOCR PP-StructureV3 (layout, OCR, formula recognition)
- IndicTrans2 en→indic dist-200M (translation)

**Release type: batch-processing MVP.**
- The models run in **private Kaggle notebooks**, started by an operator.
- The web app shows every result with its provenance:

| label | meaning |
|---|---|
| **Live inference** | processed by this server's own models. No deployment here offers this yet: the ML needs about 7–8 GB of RAM. |
| **Batch inference — not live** | this exact upload was processed by an offline Kaggle run and then imported |
| **Demo result** | a known sample page; its stored Kaggle result is shown |

Status, evidence and limitations: [FINAL_REPORT.md](FINAL_REPORT.md) ·
[reports/known_ml_limitations.md](reports/known_ml_limitations.md) · [RELEASE_GATES.md](RELEASE_GATES.md).

> **Private use only.** There are no user accounts. The Docker stack binds `127.0.0.1`. Don't expose it to a
> network without adding authentication (reports/SECURITY_REVIEW.md §5).

## Quick start (Docker)

```bash
cp .env.example .env            # optional
docker compose up --build -d    # about 2 min the first time
# open http://127.0.0.1:3000  →  "Try a sample page"
```
- **Sample pages:** they open immediately as labelled demo results.
- **Any other page:** it is queued for a batch run. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for persistence,
  backup, worker options and how to run the Kaggle batch.
- **Demo results need a collected Kaggle run** in `runs/reconstruction/v2/output`, which is git-ignored. Without one
  the app still runs and queues every upload.

## Processing queued pages (Kaggle batch)

Prerequisites: the Kaggle CLI is authenticated (`~/.kaggle`, never committed), and the private model dataset exists
(`configs/pipeline.json`).
```bash
export PYTHONPATH=src TECHDOC_DATA_DIR=<the API's data dir> TECHDOC_BATCH_QUEUE=1
python automation/batch_bridge.py status
python automation/batch_bridge.py run     # export → private dataset → parser + translation kernels → import
```
Only page images named by content hash leave the machine, with metadata stripped. Expect about 10 minutes per run.

## Development

```bash
python -m venv var/venv-api && var/venv-api/Scripts/python -m pip install -r requirements/test.txt
var/venv-api/Scripts/python -m pytest -q                         # 122 passed, 2 skipped
cd frontend && npm ci && npm run typecheck && npm run lint && npm run build
TECHDOC_PYTHON=../var/venv-api/Scripts/python npx playwright test   # 34 e2e tests (installed Chrome)
python automation/make_test_report.py [--e2e]                    # → reports/TEST_REPORT.md
```
Running the API and web app without Docker is covered in docs/DEPLOYMENT.md §7.

The Kaggle pipeline (the ML core) is driven by the orchestrator:
```bash
python automation/build_kernels.py            # embeds src/techdoc + configs into kernels/ and notebooks/
python automation/orchestrator.py --preflight | --stage <parser|translation|reconstruction|review> | --all | --status
```
- Never edit generated `.ipynb` files.
- Pins and project rules are in [CLAUDE.md](CLAUDE.md), with the reasons in [AUDIT.md](AUDIT.md).
- The original manual notebook guide is in [docs/KAGGLE_NOTEBOOKS_MANUAL.md](docs/KAGGLE_NOTEBOOKS_MANUAL.md).

## Repository map

| path | what |
|---|---|
| `src/techdoc/` | ML core (single source of truth): schema, layout, protection, translation, reconstruction, metrics, synthetic GT |
| `src/ml_engine/` | inference providers (Local, Remote, BatchArtifact = demo, BatchImport = batch) with provenance |
| `src/techdoc_api/` | FastAPI app, SQLite/Alembic task queue with leases, storage, worker, batch CLI |
| `frontend/` | Next.js 16 app: upload, processing, workspace, review, export, recent; runtime API proxy |
| `automation/` | Kaggle orchestrator, kernel builder, batch bridge, report and measurement scripts |
| `notebooks/src/`, `kernels/` | notebook sources and generated Kaggle kernels |
| `tests/` | pytest: unit, recorded real-model regressions, API, batch mode, security |
| `infrastructure/docker/`, `frontend/Dockerfile`, `docker-compose.yml` | deployment |
| `reports/` | test, ML, security, performance, hosting and commercial reports, plus UI screenshots |
| `samples/` | synthetic pages with exact ground truth, 4 CC BY 4.0 arXiv pages, and a held-out page |

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md): components, data flow, provenance
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): Docker, persistence, workers, batch bridge, hosting
- [reports/TEST_REPORT.md](reports/TEST_REPORT.md): generated test results
- [reports/ML_VERIFICATION_REPORT.md](reports/ML_VERIFICATION_REPORT.md): measured accuracy
- [reports/SECURITY_REVIEW.md](reports/SECURITY_REVIEW.md)
- [reports/PERFORMANCE_REPORT.md](reports/PERFORMANCE_REPORT.md)
- [reports/HOSTING_FEASIBILITY.md](reports/HOSTING_FEASIBILITY.md)
- [reports/COMMERCIAL_ASSESSMENT.md](reports/COMMERCIAL_ASSESSMENT.md)
- [LICENSES.md](LICENSES.md): third-party licenses (this project's own license is not chosen yet)
- [DECISIONS.md](DECISIONS.md), [PROGRESS.md](PROGRESS.md), [PROJECT_STATUS.md](PROJECT_STATUS.md)
