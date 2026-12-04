"""Measure the serving path (no model inference): upload -> completed for a demo page, result/asset/ZIP fetch
latency, through the web proxy of a running stack.  Writes reports/serving_latency.json.

  python automation/measure_serving.py [--base http://127.0.0.1:3000] [--n 10]

Measured, not estimated: every number is a wall-clock timing of a real HTTP request on this machine.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import statistics
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(p / 100 * (len(xs) - 1)))]


def summ(xs):
    return {"n": len(xs), "median_ms": round(statistics.median(xs) * 1000, 1), "p95_ms": round(pct(xs, 95) * 1000, 1),
            "max_ms": round(max(xs) * 1000, 1)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:3000")
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--page", default=str(ROOT / "samples" / "synthetic" / "syn_math_calculus.png"))
    a = ap.parse_args()
    data = Path(a.page).read_bytes()
    e2e, upl, res, asset, zips = [], [], [], [], []
    with httpx.Client(base_url=a.base, timeout=60) as c:
        for _ in range(a.n):
            t0 = time.perf_counter()
            r = c.post("/api/v1/translate-image", files={"file": (Path(a.page).name, data, "image/png")})
            r.raise_for_status()
            upl.append(time.perf_counter() - t0)
            tid = r.json()["task_id"]
            while True:
                st = c.get(f"/api/v1/status/{tid}").json()
                if st["status"] in ("completed", "partial", "failed"):
                    break
                time.sleep(0.05)
            e2e.append(time.perf_counter() - t0)
            assert st["status"] in ("completed", "partial"), st
            t = time.perf_counter(); body = c.get(f"/api/v1/results/{tid}").json(); res.append(time.perf_counter() - t)
            url = next(iter(body["asset_urls"].values()))
            t = time.perf_counter(); c.get(url).raise_for_status(); asset.append(time.perf_counter() - t)
            t = time.perf_counter(); z = c.get(f"/api/v1/results/{tid}/download?format=zip"); zips.append(time.perf_counter() - t)
            zsize = len(z.content)
            c.delete(f"/api/v1/tasks/{tid}")
    out = {"measured_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "base": a.base,
           "machine": f"{platform.system()} {platform.release()}, {platform.processor()}",
           "page": Path(a.page).name, "page_bytes": len(data), "provider_path": st["provider"], "mode": st.get("mode"),
           "upload_202": summ(upl), "upload_to_completed": summ(e2e), "get_result": summ(res),
           "get_asset": summ(asset), "get_zip": summ(zips), "zip_bytes": zsize,
           "note": "serving path only (demo/batch result import, validation, re-render); no model inference. "
                   "The worker polls its queue every 1 s when idle, which bounds upload_to_completed from below."}
    (ROOT / "reports" / "serving_latency.json").write_text(json.dumps(out, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
