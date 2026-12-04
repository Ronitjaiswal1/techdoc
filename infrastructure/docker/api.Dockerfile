# syntax=docker/dockerfile:1
# techdoc API + in-process worker. No ML stack: this image serves batch-imported and demo results and queues
# new pages for an offline Kaggle batch run (automation/batch_bridge.py). Live inference is not in this image.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

COPY requirements/api.txt requirements/api.txt
RUN pip install --no-compile -r requirements/api.txt

COPY src/ src/
COPY configs/ configs/

# unprivileged user; /data is the only writable path (SQLite DB, uploads, results, batch queue)
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin techdoc \
 && mkdir -p /data && chown techdoc:techdoc /data
USER techdoc

ENV PYTHONPATH=/app/src \
    TECHDOC_DATA_DIR=/data \
    TECHDOC_PROVIDERS=batch
EXPOSE 8000
VOLUME ["/data"]

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

# DB schema migrations (alembic) run automatically at startup (techdoc_api.db.DB).
CMD ["python", "-m", "uvicorn", "techdoc_api.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
