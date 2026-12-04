"""Central (and only) controller of Kaggle submissions.

  python automation/orchestrator.py --preflight
  python automation/orchestrator.py --stage parser [--force]
  python automation/orchestrator.py --stage translation
  python automation/orchestrator.py --all
  python automation/orchestrator.py --resume          # continue from execution_state.json
  python automation/orchestrator.py --status
  python automation/orchestrator.py --collect parser  # (re)download + verify latest run without pushing

Lifecycle per stage: build (syntax + config gate) -> local tests -> retry policy ->
push -> record version -> poll -> logs + outputs -> classify / verify artifacts ->
state.  Independent stages (parser, translation) are submitted together and polled
in parallel.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import artifact_manager  # noqa: E402
import build_kernels  # noqa: E402
import dependency_graph  # noqa: E402
import kaggle_client as kc  # noqa: E402
import log_analyzer  # noqa: E402
import retry_manager  # noqa: E402

STATE = ROOT / "execution_state.json"
# stages whose full output stays on Kaggle (only what verification needs is downloaded)
OUTPUT_PATTERN = {"wheel_cache": r".*(manifest\.json|\.log)$"}
SETTINGS = {"poll_sec": 45, "max_wait_sec": 3 * 3600, "max_retries": 3, "gpu_accelerator": "NvidiaTeslaT4"}


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def load_state() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.is_file() else {}


_TOUCHED: set[str] = set()


def save_state(s: dict, stage: str | None = None):
    """Read-modify-write only the stages this process changed, so concurrent orchestrator
    processes (e.g. parser on CPU + translation on GPU) never clobber each other's records."""
    if stage:
        _TOUCHED.add(stage)
    disk = load_state()
    for k in _TOUCHED:
        if k in s:
            disk[k] = s[k]
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(disk, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")
    tmp.replace(STATE)


def run_tests() -> bool:
    r = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT, capture_output=True, text=True)
    print(r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-500:])
    return r.returncode == 0


def preflight() -> bool:
    ok = True
    print("python", sys.version.split()[0])
    try:
        print("kaggle CLI:", kc.version())
        kc.whoami_kernels(1)
        print("kaggle auth: OK (kernel listing succeeded; credentials not displayed)")
    except Exception as e:
        ok = False
        print("kaggle auth: FAILED —", str(e)[:300])
    git = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True)
    print("git:", "clean" if not git.stdout.strip() else f"{len(git.stdout.splitlines())} uncommitted change(s)")
    ok &= run_tests()
    cfg = build_kernels.load_config()
    for st in cfg["kernels"]:
        try:
            info = build_kernels.build(st, cfg)
            print(f"build {st}: OK gpu={info['gpu']} sha={info['sha256'][:12]}")
        except FileNotFoundError:
            print(f"build {st}: no source yet")
        except Exception as e:
            ok = False
            print(f"build {st}: FAILED — {e}")
    return ok


def submit(stage: str, state: dict, force=False, cfg: dict | None = None) -> bool:
    cfg = cfg or build_kernels.load_config()
    ready, missing = dependency_graph.ready(stage, state)
    if not ready and not force:
        print(f"[{stage}] blocked: dependencies not verified: {missing}")
        return False
    info = build_kernels.build(stage, cfg)
    st = state.setdefault(stage, {"slug": info["slug"], "attempts": []})
    allowed, why = retry_manager.may_submit(st, info["sha256"], SETTINGS["max_retries"])
    if not allowed and not force:
        print(f"[{stage}] not submitting: {why}")
        return False
    acc = SETTINGS["gpu_accelerator"] if info["gpu"] else None
    try:
        version = kc.push(Path(info["path"]), accelerator=acc)
    except kc.KaggleCLIError as e:
        # e.g. "Maximum batch GPU session count of 2 reached": a platform concurrency limit,
        # not a code defect — record it and stop; never loop-retry against the limit.
        cat = "gpu_quota" if "session count" in str(e) or "quota" in str(e).lower() else "invalid_metadata"
        print(f"[{stage}] push refused by Kaggle ({cat}): {str(e)[-200:]}")
        st.setdefault("push_refusals", []).append({"at": now(), "category": cat, "message": str(e)[-300:]})
        save_state(state, stage)
        return False
    st.update(slug=info["slug"], status="running")
    st["attempts"].append({"version": version, "sha256": info["sha256"], "revision": info["revision"],
                           "accelerator": acc or "cpu", "submitted": now(), "status": "running", "why": why})
    save_state(state, stage)
    print(f"[{stage}] pushed {info['slug']} v{version} ({acc or 'cpu'}) — {why}")
    return True


def collect(stage: str, state: dict, final_status: str | None = None):
    st = state[stage]
    att = st["attempts"][-1] if st.get("attempts") else {"version": "adhoc"}
    status = final_status or kc.status(st["slug"])
    if status not in kc.TERMINAL:
        # never classify a run that has not finished (once mislabelled a RUNNING kernel as failed)
        print(f"[{stage}] v{att['version']} is {status}; nothing collected")
        return att
    run_dir = ROOT / "runs" / stage / f"v{att['version']}"
    run_dir.mkdir(parents=True, exist_ok=True)
    text = log_analyzer.to_text(kc.logs(st["slug"]))
    (run_dir / "log.txt").write_text(text, encoding="utf-8", newline="\n")
    att["kaggle_status"] = status
    att["completed"] = now()
    try:
        files = kc.output(st["slug"], run_dir / "output", OUTPUT_PATTERN.get(stage))
    except Exception as e:
        files = []
        att["output_error"] = str(e)[:300]
    att["outputs"] = len(files)
    att["output_dir"] = str((run_dir / "output").relative_to(ROOT))
    if status == "COMPLETE":
        v = artifact_manager.verify(stage, run_dir / "output")
        att["verification"] = v
        att["status"] = st["status"] = "verified" if v["ok"] else "failed_verification"
        if not v["ok"]:
            att["error"] = {"category": "missing_artifacts" if any("missing" in p for p in v["problems"]) else "incorrect_prediction",
                            "transient": False, "signature": v["problems"][0][:200]}
    else:
        att["error"] = log_analyzer.classify(text)
        att["status"] = st["status"] = "failed"
    save_state(state, stage)
    print(f"[{stage}] v{att['version']} {status} -> {att['status']}"
          + (f" | {att['error']['category']}: {att['error']['signature']}" if att.get("error") else ""))
    return att


def wait(stages: list[str], state: dict):
    pending = set(stages)
    t0 = time.time()
    while pending and time.time() - t0 < SETTINGS["max_wait_sec"]:
        for s in sorted(pending):
            stt = kc.status(state[s]["slug"])
            if stt in kc.TERMINAL:
                collect(s, state, stt)
                pending.discard(s)
        if pending:
            print(f"{now()} waiting: {sorted(pending)}")
            time.sleep(SETTINGS["poll_sec"])
    for s in pending:
        print(f"[{s}] still running after {SETTINGS['max_wait_sec']}s; use --resume later")


def run(stages: list[str], force=False):
    state = load_state()
    if not run_tests():
        print("local tests failed — refusing to submit")
        return
    launched = [s for s in stages if submit(s, state, force)]
    wait(launched, state)


def resume():
    state = load_state()
    running = [s for s, v in state.items() if v.get("status") == "running"]
    if running:
        wait(running, state)
    for s in dependency_graph.topo_order():
        if s in dependency_graph.BATCH_STAGES:  # never sent automatically; see automation/batch_bridge.py
            continue
        if state.get(s, {}).get("status") != "verified" and dependency_graph.ready(s, state)[0]:
            run([s])
            state = load_state()


def show_status():
    state = load_state()
    for s in dependency_graph.topo_order():
        v = state.get(s)
        if not v:
            print(f"{s:15s} not submitted")
            continue
        a = v["attempts"][-1] if v.get("attempts") else {}
        live = kc.status(v["slug"]) if v.get("status") == "running" else a.get("kaggle_status")
        print(f"{s:15s} {v.get('status'):20s} v{a.get('version')} {a.get('accelerator')} attempts={len(v.get('attempts', []))} "
              f"kaggle={live} {('| ' + a['error']['category']) if a.get('error') else ''}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--preflight", action="store_true")
    g.add_argument("--stage", choices=list(dependency_graph.DEPENDS_ON))
    g.add_argument("--all", action="store_true")
    g.add_argument("--resume", action="store_true")
    g.add_argument("--status", action="store_true")
    g.add_argument("--collect", choices=list(dependency_graph.DEPENDS_ON))
    g.add_argument("--adopt", choices=list(dependency_graph.DEPENDS_ON),
                   help="record a run the user started in the Kaggle UI, then collect it")
    ap.add_argument("--force", action="store_true", help="override retry policy / dependency gate")
    a = ap.parse_args()
    if a.preflight:
        sys.exit(0 if preflight() else 1)
    elif a.stage:
        run([a.stage], a.force)
    elif a.all:
        state = load_state()
        run([s for s in ("parser", "translation") if state.get(s, {}).get("status") != "verified"], a.force)
        for s in ("reconstruction", "review"):
            run([s], a.force)
    elif a.resume:
        resume()
    elif a.status:
        show_status()
    elif a.collect:
        st = load_state()
        collect(a.collect, st)
    elif a.adopt:
        st = load_state()
        stage = a.adopt
        st[stage]["attempts"].append({"version": "ui-" + now()[:19].replace(":", ""), "sha256": "unknown (started in Kaggle UI)",
                                      "revision": "code of the latest saved Kaggle version", "accelerator": "as set in UI",
                                      "submitted": None, "status": "running", "why": "user-triggered run adopted"})
        st[stage]["status"] = "running"
        save_state(st, stage)
        collect(stage, st)
