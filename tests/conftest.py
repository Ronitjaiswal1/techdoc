"""Test isolation: Settings() reads TECHDOC_* environment variables, so a shell that runs the app or the batch bridge
(e.g. TECHDOC_BATCH_QUEUE=1, as automation/batch_bridge.py does before its pre-submit test run) must not change
what the tests check. Every test starts from the documented defaults; tests set what they need explicitly."""
import os

import pytest


@pytest.fixture(autouse=True)
def _no_techdoc_env(monkeypatch):
    for k in [k for k in os.environ if k.startswith("TECHDOC_")]:
        monkeypatch.delenv(k)
