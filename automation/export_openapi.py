"""Write reports/openapi.json from the FastAPI app (then: cd frontend && npm run gen:api).

  python automation/export_openapi.py
tests/test_api.py::test_openapi_spec_on_disk_is_current fails when this file is stale."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from techdoc_api.app import create_app  # noqa: E402
from techdoc_api.config import Settings  # noqa: E402

if __name__ == "__main__":
    spec = create_app(Settings(run_worker=False)).openapi()
    out = ROOT / "reports" / "openapi.json"
    out.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print("wrote", out.relative_to(ROOT))
