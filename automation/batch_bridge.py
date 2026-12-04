"""Batch-inference bridge: application outbox -> private Kaggle dataset -> batch notebooks -> import.

  python automation/batch_bridge.py status
  python automation/batch_bridge.py run          # export, upload, parse, translate+reconstruct, import
  python automation/batch_bridge.py import       # re-import the last verified batch_reconstruction run

Run it with the API's TECHDOC_* environment (same data directory).  It is started by an operator,
never by the API: Kaggle is a batch platform, not a live endpoint, and every run is a deliberate,
private, externally visible action on the operator's Kaggle account.
Privacy: only page images named by content hash (sha256[:32]) are uploaded, to a *private* dataset
(``batch_inbox_dataset`` in configs/pipeline.json); no file names, task ids or client data.
Retry policy (CLAUDE.md) applies through the orchestrator: the inbox digest is part of the kernel
config, so new pages make a new kernel version while an unchanged, already verified batch is skipped.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
sys.path.insert(0, str(ROOT / "src"))

import build_kernels  # noqa: E402
import kaggle_client as kc  # noqa: E402
import orchestrator  # noqa: E402
from techdoc_api import batch  # noqa: E402
from techdoc_api.config import Settings  # noqa: E402

INBOX = ROOT / "var" / "batch_inbox_dataset"  # git-ignored: user pages never enter the repository


def _metadata(ref: str) -> dict:
    return {"title": ref.split("/")[1], "id": ref, "licenses": [{"name": "other"}],
            "description": "Private inbox of the techdoc application's batch-inference mode: page images queued "
                           "by the operator's own server, named by content hash. Not for redistribution."}


def export_and_upload(cfg: dict) -> dict | None:
    s = Settings()
    man = batch.export(s, INBOX)
    if not man["keys"]:
        print("nothing is waiting for a batch run")
        return None
    ref = cfg["batch_inbox_dataset"]
    (INBOX / "dataset-metadata.json").write_text(json.dumps(_metadata(ref), indent=2) + "\n", encoding="utf-8",
                                                 newline="\n")
    print(f"exported {len(man['keys'])} page(s) -> {INBOX} (digest {man['digest'][:12]})")
    if kc.dataset_exists(ref):
        kc.dataset_version(INBOX, f"batch {man['digest'][:12]}")
    else:
        kc.dataset_create(INBOX)
    for _ in range(60):  # a new dataset version must finish processing before a kernel can mount it
        st = kc.dataset_status(ref)
        if st == "ready":
            break
        time.sleep(10)
    print(f"dataset {ref}: {st}")
    return man


def wheel_cache_reusable(state: dict, cfg: dict) -> bool:
    """The cache's content depends only on the paddle version and index, not on our code revision (which is part
    of every kernel's hash), so a verified cache for the same pins is reused instead of re-downloading 3.7 GB."""
    att = state.get("wheel_cache", {}).get("attempts", [{}])[-1]
    if att.get("status") != "verified" or not att.get("output_dir"):
        return False
    man = next(iter((ROOT / att["output_dir"]).rglob("wheels/manifest.json")), None)
    if man is None:
        return False
    m = json.loads(man.read_text(encoding="utf-8"))
    pp = cfg["parser"]
    return m.get("paddle_version") == pp["paddle_version"] and m.get("index") == pp["paddle_gpu_index"]


def run_stage(stage: str, state: dict, cfg: dict) -> dict | None:
    if not orchestrator.submit(stage, state, cfg=cfg):
        att = state.get(stage, {}).get("attempts", [{}])[-1]
        return att if att.get("status") == "verified" else None
    orchestrator.wait([stage], state)
    att = state[stage]["attempts"][-1]
    return att if att.get("status") == "verified" else None


def import_last(state: dict) -> dict:
    att = state["batch_reconstruction"]["attempts"][-1]
    if att.get("status") != "verified":
        raise SystemExit(f"last batch_reconstruction run is {att.get('status')}; nothing to import")
    hw = {"NvidiaTeslaT4": "Kaggle T4 GPU"}
    parse_att = state.get("batch_parser", {}).get("attempts", [{}])[-1]
    p_hw, r_hw = hw.get(parse_att.get("accelerator"), "Kaggle CPU"), hw.get(att.get("accelerator"), "Kaggle CPU")
    where = p_hw if p_hw == r_hw else f"parser on {p_hw}, translation on {r_hw}"
    label = f"techdoc-13-batch-reconstruction v{att['version']} ({where})"
    out = batch.import_run(Settings(), ROOT / att["output_dir"], label)
    print(json.dumps({k: out[k] for k in ("label", "keys", "released_tasks", "not_waiting")}, indent=2))
    return out


def main(cmd: str) -> int:
    if cmd == "status":
        print(json.dumps(batch.status(Settings()), indent=2))
        return 0
    state = orchestrator.load_state()
    if cmd == "import":
        import_last(state)
        return 0
    if not orchestrator.run_tests():
        print("local tests failed — refusing to submit")
        return 1
    cfg = build_kernels.load_config()
    man = export_and_upload(cfg)
    if man is None:
        return 0
    cfg["batch_inbox_digest"] = man["digest"]  # new pages => new kernel sha (retry policy stays meaningful)
    if cfg["kernels"]["batch_parser"].get("gpu"):
        # one-time wheel cache (unchanged + verified => not resubmitted); built without the inbox digest so new
        # pages do not trigger a new download
        wcfg = {k: v for k, v in cfg.items() if k != "batch_inbox_digest"}
        if wheel_cache_reusable(state, cfg):
            print("wheel_cache: reusing the verified cache (same paddle version and index)")
        elif run_stage("wheel_cache", state, wcfg) is None:
            print("wheel_cache did not verify; see runs/wheel_cache")
            return 1
        state = orchestrator.load_state()
    if run_stage("batch_parser", state, cfg) is None:
        print("batch_parser did not verify; see runs/batch_parser and execution_state.json")
        return 1
    state = orchestrator.load_state()
    if run_stage("batch_reconstruction", state, cfg) is None:
        print("batch_reconstruction did not verify; see runs/batch_reconstruction")
        return 1
    import_last(orchestrator.load_state())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "status"))
