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

## 8. Hosting beyond this machine

Nothing has been deployed publicly. A public URL or any paid resource needs explicit approval first. The options
were researched on 2026-12-04 and are in `reports/HOSTING_FEASIBILITY.md`. In short:
- **No $0 host runs the ML live.** Kaggle stays an offline batch backend and is never presented as an endpoint.
- **An honest $0 demo is possible:** a free container host serving read-only demo results, clearly labelled. Free
  disks are ephemeral, so uploads and the queue would not survive.
- **The cheapest verified private live option is paid:** a private HF Space on CPU Upgrade at about $31/month.
