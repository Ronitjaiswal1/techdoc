"""Settings from environment variables (TECHDOC_*).  No secrets have defaults."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default=None):
    v = os.environ.get(f"TECHDOC_{name}")
    return default if v in (None, "") else v


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", ROOT / "var")))
    max_upload_bytes: int = field(default_factory=lambda: int(_env("MAX_UPLOAD_MB", 15)) * 2**20)
    max_pixels: int = field(default_factory=lambda: int(_env("MAX_PIXELS", 40_000_000)))
    min_side: int = field(default_factory=lambda: int(_env("MIN_SIDE", 200)))
    # provider priority; "local", "remote", "batch"
    providers: list[str] = field(default_factory=lambda: _env("PROVIDERS", "local,remote,batch").split(","))
    model_dir: Path | None = field(default_factory=lambda: Path(_env("MODEL_DIR")) if _env("MODEL_DIR") else None)
    remote_url: str | None = field(default_factory=lambda: _env("REMOTE_URL"))
    batch_run_dir: Path | None = field(default_factory=lambda: Path(_env("BATCH_RUN_DIR")) if _env("BATCH_RUN_DIR") else None)
    batch_input_dirs: list[Path] = field(default_factory=lambda: [Path(p) for p in _env("BATCH_INPUT_DIRS", "").split(os.pathsep) if p])
    batch_label: str = field(default_factory=lambda: _env("BATCH_LABEL", "kaggle batch run"))
    lease_sec: int = field(default_factory=lambda: int(_env("LEASE_SEC", 1800)))
    max_attempts: int = field(default_factory=lambda: int(_env("MAX_ATTEMPTS", 3)))
    run_worker: bool = field(default_factory=lambda: _env("RUN_WORKER", "1") == "1")  # in-process worker thread
    api_key: str | None = field(default_factory=lambda: _env("API_KEY"))  # optional shared key (X-API-Key)
    cors_origins: list[str] = field(default_factory=lambda: [o for o in _env("CORS_ORIGINS", "http://localhost:3000").split(",") if o])
    db_url: str | None = field(default_factory=lambda: _env("DB_URL"))  # e.g. postgresql+psycopg://...; default SQLite in data_dir
    retention_days: float = field(default_factory=lambda: float(_env("RETENTION_DAYS", 7)))  # 0 = keep forever
    rate_per_min: int = field(default_factory=lambda: int(_env("RATE_PER_MIN", 30)))  # uploads per client IP per minute

    @property
    def pipeline_config(self) -> dict:
        return json.loads((ROOT / "configs" / "pipeline.json").read_text(encoding="utf-8"))
