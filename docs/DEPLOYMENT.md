# Deployment (local or private, batch-processing MVP)

**What this deploys:**
- The web app and an API that serves batch-inference and demo results.
- New pages are queued for an offline Kaggle batch run.
- There is **no live model inference in the containers.** The ML stack needs about 7–8 GB of RAM and runs only in
  private Kaggle notebooks (see PERFORMANCE_REPORT.md).
- **No user authentication:** keep it on `127.0.0.1` or a private network (reports/SECURITY_REVIEW.md §5).

Verified on 2026-12-04 with Docker 29.6.2 and Compose v5.3.1 (Docker Desktop, Windows 11). Every command below
was run against this repository.

## 1. Start

```bash
cp .env.example .env          # optional; every value has a safe default
docker compose up --build -d  # first build about 2 min (downloads base images, npm ci, next build)
docker compose ps             # api and web: "Up (healthy)"
```
Open http://127.0.0.1:3000. A sample page ("Try a sample page") completes in under a second. It shows the stored
Kaggle result labelled **Demo result**. Any other page is **queued for a batch run**.

| service | image | port | health check |
|---|---|---|---|
| `api` | `techdoc-api:local` (python:3.12-slim, 252 MB) | 8000, internal only | `GET /health` |
| `web` | `techdoc-web:local` (node:22-slim, Next standalone, 424 MB) | `127.0.0.1:3000` | `GET /` |
| `worker` (optional, profile `split-worker`) | same as api | — | — |

Check from the host:
```bash
curl -s http://127.0.0.1:3000/backend/ready     # ready, providers (names/availability), queue counts
```

## 2. Stop, restart, update

```bash
docker compose stop            # stop, keep containers
docker compose start
docker compose down            # remove containers and network; the data volume is KEPT
docker compose up --build -d   # rebuild after a code change
docker compose logs -f api     # worker and API logs (no file contents or keys are logged)
```
`docker compose down -v` also deletes the data volume, including every upload and result. Nothing asks you to
confirm.

## 3. Persistence

| path in container | what | default backing |
|---|---|---|
| `/data/techdoc.sqlite3` | tasks, attempts, stages, assets | named volume `techdoc_techdoc-data` |
| `/data/uploads`, `/data/results` | uploaded pages (metadata stripped), result files | same volume |
| `/data/batch/{outbox,imports}` | pages waiting for a batch run; imported batch results | same volume |
| `/demo/run`, `/demo/samples` | demo results (a collected Kaggle run) and sample pages, read-only | bind mounts `${TECHDOC_DEMO_RUN}`, `./samples` |

- **Verified:** a queued task survived `docker compose restart api`, an image rebuild, and `down` followed by `up`.
- **Schema:** migrations (Alembic) run automatically when the API starts, which also creates the database on first
  start. No separate init step is needed.
- **Retention:** terminal tasks older than `TECHDOC_RETENTION_DAYS` (default 7) are deleted with their files by
  the worker. Set it to 0 to keep them forever.
- **Backup** (stop first so SQLite is consistent):
  ```bash
  docker compose stop api
  docker run --rm -v techdoc_techdoc-data:/data -v "$PWD:/backup" alpine tar czf /backup/techdoc-data.tgz -C /data .
  docker compose start api
  ```
- **Bind mount instead of a volume:** set `TECHDOC_DATA=./var/docker-data` in `.env`. This is needed if the batch
  bridge on the host must read the queue. Both the container and the host CLI can then use it (verified).
- **Demo results:** `./runs/` is git-ignored. On a fresh clone `TECHDOC_DEMO_RUN` does not exist, Docker creates an
  empty folder, and `/ready` reports `batch_artifact` unavailable. The app still runs, and every upload is queued.
  To enable demo results, copy a collected run there, e.g. with `python automation/orchestrator.py --collect reconstruction`.

## 4. Worker configuration

- **Default:** the worker is a thread inside the API container (`TECHDOC_RUN_WORKER=1`). An upload wakes it
  immediately.
- **Separate process (verified):**
  ```bash
  # .env: TECHDOC_RUN_WORKER=0
  docker compose --profile split-worker up -d
  ```
  - The worker shares the volume and the SQLite queue, and claims tasks with leases (`TECHDOC_LEASE_SEC`,
    default 1800 s).
  - It polls every 1 s, because it cannot receive the upload wake-up.
  - Run only one worker on SQLite. Multiple workers would need PostgreSQL, which is untested.
- **Other settings:** `TECHDOC_MAX_ATTEMPTS` (default 3) bounds retries after an expired lease.

## 5. Processing queued pages (batch inference on Kaggle)

The operator runs this by hand. It is never automatic, and every run is a private but externally visible action on
the operator's Kaggle account.
```bash
# with TECHDOC_DATA=./var/docker-data (bind mount) so the host can see the queue:
export TECHDOC_DATA_DIR=./var/docker-data TECHDOC_BATCH_QUEUE=1 PYTHONPATH=src
python automation/batch_bridge.py status
python automation/batch_bridge.py run      # export -> private dataset -> 2 kernels -> import (about 10 min for 1 page)
```
- **What leaves the machine:** only page images named by content hash, with metadata stripped, sent to the
  private dataset in `configs/pipeline.json`.
- **Release:** waiting tasks are released as soon as the import finishes. The UI then shows them as
  **Batch inference — not live**.
- **Alternative with a named volume:** export inside the container, run the bridge's Kaggle steps on the host,
  then import inside the container:
  ```bash
  docker compose exec api python -m techdoc_api.batch export /data/export
  docker compose exec api python -m techdoc_api.batch import /data/run_output --label "..."
  ```
  `docker compose cp` moves the folders between the container and the host.

## 6. Environment variables

`.env.example` documents every compose variable. All `TECHDOC_*` settings are in `src/techdoc_api/config.py`.
Security-relevant ones:
- `TECHDOC_API_KEY`: optional. When set, the web proxy adds it server-side. It authenticates the web server to the
  API, not users.
- `TECHDOC_ENABLE_DOCS=1`: turns on `/api/docs`. Off by default.
- `TECHDOC_TRUST_FORWARDED=1` (web) together with `TECHDOC_TRUSTED_PROXIES` (api): only behind an edge proxy that
  rewrites `X-Forwarded-For`.
- `TECHDOC_CORS_ORIGINS`: exact origins only. Not needed, because the browser talks only to the web origin.

## 7. Local development without Docker

```bash
python -m venv var/venv-api && var/venv-api/Scripts/python -m pip install -r requirements/test.txt
PYTHONPATH=src TECHDOC_BATCH_QUEUE=1 TECHDOC_PROVIDERS=batch \
  TECHDOC_BATCH_RUN_DIR=runs/reconstruction/v2/output TECHDOC_BATCH_INPUT_DIRS="samples/real;samples/synthetic" \
  var/venv-api/Scripts/python -m uvicorn techdoc_api.app:app --port 8000
cd frontend && npm ci && npm run build && npm start        # http://127.0.0.1:3000 (TECHDOC_API_URL defaults to :8000)
```
Use `:` instead of `;` in `TECHDOC_BATCH_INPUT_DIRS` on Linux and macOS.

## 7a. Live GPU demo on this laptop (WSL)

Live inference on the laptop's RTX 3050 (4 GB) inside WSL Ubuntu; the Windows API reaches it through
`RemoteProvider`. Files: `deploy/local/`. Needs `networkingMode=mirrored` and `memory=10GB` in
`%USERPROFILE%\.wslconfig`.

```bash
wsl -d Ubuntu -- bash /mnt/d/technical-document-ai/technical_mvp/deploy/local/setup_wsl.sh   # once (~10-15 GB)
wsl -d Ubuntu -- bash -c "bash /mnt/d/technical-document-ai/technical_mvp/deploy/local/start_wsl.sh; exec sleep infinity"
powershell -ExecutionPolicy Bypass -File deploy\local\start_windows.ps1 -Tunnel   # API + web + public trycloudflare link
```
- Two processes, because GPU Paddle and torch cannot share one: parser on `127.0.0.1:8101`, translator (the
  endpoint the API calls) on `:8102`. Models stay loaded: about 1.8 GB of GPU memory idle, 3.9 GB after a dense page.
- Sample pages are still served from the stored Kaggle results; every other upload runs live (`mode: live`).
- Measured 2026-12-14, one run each, warm models, upload → result through the web proxy:

| page | Kaggle (CPU batch) | laptop GPU | parse / translation |
|---|---|---|---|
| arxiv_cs_rank_p5 (re-encoded JPEG) | 952 s inference | 90 s | 46.0 s / 40.8 s |
| arxiv_physics_2col_eq_p3 (re-encoded JPEG) | 376 s inference | 115 s | 12.2 s / 98.1 s |

  Block counts and types match the Kaggle results for both pages. Translation (5 beams) is now the larger cost on
  text-heavy pages.
- **Translation speed-ups (2026-12-14).** Measured on a dense one-page resume (40 text blocks, 41 sentences), the
  same page each time:
  - Before: 146 s of translation, 163 s in total. A trace of every generate call showed why:
    - the page went to the GPU one block at a time;
    - a batch whose slowest row failed to stop decoded to the 256-token limit and was then redone sentence by
      sentence;
    - the parser and translator together left the 4 GB card full, so the driver spilled to system RAM.
  - Now: 39 s of translation, 48 s in total. The fixes:
    - the translator server batches the whole page (`prefetching_batch` in `techdoc.translation`);
    - a batch gets 2 × its longest input + 16 new tokens, and only the rows that did not finish are redone, each
      with the full limit;
    - both servers release cached GPU memory after each page (0.75 GB in use afterwards, was 3.9 GB).
  - Output: 38 of 40 blocks are identical to before; the other 2 differ by a space, from padding in the batch.
  - Optional: `TECHDOC_NUM_BEAMS=2` (set before `start_wsl.sh`) brought the same page to 34 s, but changed the wording
    of 10 of the 40 blocks. The default stays at 5 beams, the setting the Kaggle quality runs used.
    `TECHDOC_TRANSLATE_BATCH` (16) sets the number of sentences per GPU call; `TECHDOC_TRACE_GENERATE=1` logs each call.
- The quick-tunnel link changes on every start and has no authentication: anyone with it can upload. Stop the
  tunnel after a demo.
- **Quick tunnels drop on this network.**
  - On 2026-12-14, `cloudflared` held a single connection. It dropped several times an hour and once took 5 minutes
    to come back: its reconnects tried IPv6 first, which this network cannot reach, and local DNS lookups timed out.
  - While the tunnel is down, the link shows Cloudflare's 530 error page. A click on Download in that window never
    reaches the laptop. That is how the first "download not working" report happened.
  - The script now starts the tunnel with `--edge-ip-version 4`.
  - Check `var\tunnel.log` for `Registered tunnel connection` before sending the link.
  - A brand-new link can take a minute or two to resolve in DNS.

**Multi-page PDF → Hindi PDF** (`POST /api/v1/translate-pdf`, page `/pdf/<job>` in the web app):
- Each page becomes an ordinary task. Text PDFs are rendered at 150 dpi, the resolution of every measured sample page.
  A page that is one embedded image (a scan) keeps its own pixels.
- The download (`/api/v1/pdf-jobs/<job>/download`) keeps every page's image and size. Only translated text blocks are
  covered and replaced by Hindi, fitted to the same box. Equations, figures and tables stay as in the original.
  Headless Chrome or Edge prints it (`TECHDOC_CHROME` to override), so Devanagari is shaped correctly.
- Limits: `TECHDOC_MAX_PDF_PAGES` (20) and `TECHDOC_MAX_PDF_MB` (50). The web proxy reads the same `TECHDOC_MAX_PDF_MB`.
- Measured 2026-12-14 on pages 3–5 of arXiv:2611.31162 (CC BY 4.0), normal word spacing (6.0–6.2 characters per
  word):
  - 3 pages took 318 s on the laptop GPU; 120 s after the translation speed-ups above.
  - Building the PDF takes about 4 s.
- The API builds the PDF in the background as soon as the last page finishes (first status poll that sees it done),
  so the download is immediate.
- The web page fetches the file itself and retries up to 4 times when the connection drops, then shows an error
  instead of an error page.
- Low-quality scans lose word spacing in OCR: a test PDF of the synthetic pages stored as JPEG (quality ~75) gave
  12.4 characters per word, against 5.2 for the same page as the original PNG.
- How a page is printed (`overlay_boxes`, `FIT_JS` in `src/techdoc_api/pdfjobs.py`):
  - a block keeps its original print when there is nothing useful to replace it with: a running header, footer or
    page number; a block copied unchanged; or a translation with no Devanagari in it;
  - the Hindi is never set larger than the original's estimated print size (from the English text in the same box),
    and body paragraphs on a page share one size, justified;
  - a bullet the model dropped is put back; where the parser's boxes overlap, a replaced box is trimmed to its
    neighbour's edge; cover boxes use the page's paper colour.
  - Known limit: where the parser's boxes overlap badly (seen in the achievements list of a resume), a block can come
    out very small and part of the English line beside it can show.

**Compare & correct** (the "Compare & correct" section of `/pdf/<job>`, and the **Page** view of `/documents/<id>`):
- The original page and the Hindi page side by side. The Hindi page is laid out like the PDF, from
  `GET /api/v1/results/<id>/layout`, with the same fitting rules (`frontend/src/lib/fit-layout.ts`; keep it the same
  as `FIT_JS`).
- Click a block to correct its Hindi. The Hindi page updates while you type; Save stores the correction with
  `PUT /api/v1/results/<id>/blocks/<block>`; "Back to machine translation" removes it.
- Corrections are kept in `edits.json` next to the page's `result.json`. The machine translation is never overwritten.
  The viewer, the layout and every PDF built after the save use the corrections; the PDFs of jobs containing that
  page are deleted and rebuilt on the next download.
- The ZIP, JSON, Markdown and HTML exports still contain the machine translation.

## 8. Hosting beyond this machine

Nothing has been deployed publicly. A public URL or any paid resource needs explicit approval first. The options
were researched on 2026-12-04 and are in `reports/HOSTING_FEASIBILITY.md`. In short:
- **No $0 host runs the ML live.** Kaggle stays an offline batch backend and is never presented as an endpoint.
- **An honest $0 demo is possible:** a free container host serving read-only demo results, clearly labelled. Free
  disks are ephemeral, so uploads and the queue would not survive.
- **The cheapest verified private live option is paid:** a private HF Space on CPU Upgrade at about $31/month.
