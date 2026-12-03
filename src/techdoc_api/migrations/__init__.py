"""Alembic migrations, applied programmatically on start-up (no alembic.ini needed).

  new revision:  python -m alembic -c <none>  ->  use `techdoc_api.migrations.revision("message")`
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent


def _config(engine):
    from alembic.config import Config
    cfg = Config()
    cfg.set_main_option("script_location", str(HERE))
    cfg.set_main_option("sqlalchemy.url", engine.url.render_as_string(hide_password=False))
    return cfg


def upgrade(engine, target: str = "head") -> None:
    from alembic import command
    cfg = _config(engine)
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, target)


def current(engine):
    from alembic.runtime.migration import MigrationContext
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()
