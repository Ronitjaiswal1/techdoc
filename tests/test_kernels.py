"""Regression: generated kernels must build, parse, and their pure cells must execute."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
import build_kernels  # noqa: E402

CFG = build_kernels.load_config()
STAGES = [s for s in CFG["kernels"] if (ROOT / "notebooks" / "src" / CFG["kernels"][s]["source"]).is_file()]


@pytest.mark.parametrize("stage", STAGES)
def test_config_cell_executes(stage):
    info = build_kernels.build(stage, CFG)
    nb = json.loads((Path(info["path"]) / f"{CFG['kernels'][stage]['slug']}.ipynb").read_text(encoding="utf-8"))
    cfg_cell = next("".join(c["source"]) for c in nb["cells"] if "CONFIG = " in "".join(c["source"]))
    ns = {}
    exec(cfg_cell, ns)  # regression: JSON literals (false/null) once broke this cell on Kaggle
    assert ns["CONFIG"] == CFG and ns["KERNEL_STAGE"] == stage
    meta = json.loads((Path(info["path"]) / "kernel-metadata.json").read_text(encoding="utf-8"))
    assert meta["is_private"] is True and meta["enable_internet"] is True
    assert meta["code_file"] in {p.name for p in Path(info["path"]).iterdir()}
