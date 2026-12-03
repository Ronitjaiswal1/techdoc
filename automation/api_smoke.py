"""End-to-end API smoke test against a real uvicorn process -> reports/API_TEST_REPORT.md.

Uses the downloaded, verified Kaggle reconstruction artifacts through BatchArtifactProvider (labelled
not-live) and, when the ML stack is importable, LocalProvider.  Every line of the report is produced
from the responses of this run.

  python automation/api_smoke.py runs/reconstruction/v2/output "kaggle:<owner>/techdoc-03-mvp-reconstruction v2"
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PORT = 8799
BASE = f"http://127.0.0.1:{PORT}"


def main(run_dir: Path, label: str):
    data = ROOT / "var" / "api_smoke"
    shutil.rmtree(data, ignore_errors=True)
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), TECHDOC_DATA_DIR=str(data), TECHDOC_PROVIDERS="local,batch",
               TECHDOC_BATCH_RUN_DIR=str(run_dir.resolve()), TECHDOC_BATCH_LABEL=label,
               TECHDOC_BATCH_INPUT_DIRS=os.pathsep.join(str(ROOT / "samples" / d) for d in ("real", "synthetic")))
    log = open(data.parent / "api_smoke_server.log", "w") if data.parent.mkdir(parents=True, exist_ok=True) is None else None
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "techdoc_api.app:app", "--port", str(PORT)],
                           env=env, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    rows, examples = [], []

    def check(name, ok, detail=""):
        rows.append((name, "PASS" if ok else "FAIL", detail))

    try:
        for _ in range(60):
            try:
                if httpx.get(f"{BASE}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        c = httpx.Client(base_url=BASE, timeout=30)
        r = c.get("/health"); check("GET /health", r.status_code == 200, r.text)
        rd = c.get("/ready").json()
        check("GET /ready", rd["ready"], f"live_inference_available={rd['live_inference_available']}, "
              f"batch_results_available={rd['batch_results_available']}; providers: "
              + "; ".join(f"{p['name']}={'available' if p['available'] else 'unavailable'} ({p['reason']})" for p in rd["providers"]))

        known = ROOT / "samples" / "real" / "arxiv_physics_2col_fig_p5.png"
        r = c.post("/api/v1/translate-image", files={"file": (known.name, known.read_bytes(), "image/png")})
        check("POST /api/v1/translate-image (known page)", r.status_code == 202, f"HTTP {r.status_code}")
        examples.append(("Upload", f'curl -F "file=@{known.name};type=image/png" {BASE}/api/v1/translate-image', r.json()))
        tid = r.json()["task_id"]
        seen = []
        for _ in range(120):
            st = c.get(f"/api/v1/status/{tid}").json()
            if not seen or seen[-1] != st["status"]:
                seen.append(st["status"])
            if st["status"] in ("completed", "partial", "failed", "cancelled"):
                break
            time.sleep(0.5)
        check("status transitions", seen[-1] in ("completed", "partial"), " → ".join(seen))
        examples.append(("Status", f"curl {BASE}/api/v1/status/{tid}", {k: st[k] for k in ("status", "provider", "live", "progress")}))
        res = c.get(f"/api/v1/results/{tid}").json()
        prov = res["provenance"]
        check("result provenance is labelled", prov["live"] is False and "NOT live" in prov["note"], prov["source"])
        sys.path.insert(0, str(ROOT / "src"))
        from techdoc import schema
        try:
            schema.validate_document(res["document"]); valid = True
        except Exception as e:
            valid = False
        check("result validates against schema", valid, f"techdoc.schema (Pydantic, strict), "
              f"{len(res['document']['blocks'])} blocks")
        examples.append(("Result (excerpt)", f"curl {BASE}/api/v1/results/{tid}",
                         {"provenance": {k: prov[k] for k in ("provider", "live", "source", "note")},
                          "first_block": {k: res["document"]["blocks"][0].get(k) for k in ("block_id", "type", "source_text", "translated_text")}}))
        bad = [u for u in res["asset_urls"].values() if c.get(u).status_code != 200]
        check("all referenced assets retrievable", not bad, f"{len(res['asset_urls'])} assets, {len(bad)} failed")
        for fmt in ("zip", "json", "md", "html"):
            d = c.get(f"/api/v1/results/{tid}/download", params={"format": fmt})
            check(f"download format={fmt}", d.status_code == 200 and "attachment" in d.headers.get("content-disposition", ""),
                  f"{len(d.content)} bytes")
        examples.append(("Download", f"curl -OJ '{BASE}/api/v1/results/{tid}/download?format=zip'", "application/zip"))

        im = Image.open(known).rotate(1, fillcolor="white")
        buf = io.BytesIO(); im.save(buf, "WEBP")
        r = c.post("/api/v1/translate-image", files={"file": ("unseen.webp", buf.getvalue(), "image/webp")})
        tid2 = r.json()["task_id"]
        for _ in range(60):
            st2 = c.get(f"/api/v1/status/{tid2}").json()
            if st2["status"] in ("completed", "partial", "failed", "cancelled"):
                break
            time.sleep(0.5)
        expect_fail = not rd["live_inference_available"]
        check("unseen WEBP page without live provider → actionable failure (no fabricated result)",
              (st2["status"] == "failed" and st2["error"]["category"] == "no_live_provider") if expect_fail
              else st2["status"] in ("completed", "partial"), f"{st2['status']}: {(st2['error'] or {}).get('message', '')[:160]}")
        examples.append(("Unseen image, no live provider", "", {k: st2[k] for k in ("status", "error")}))

        for name, req, code in [("GIF rejected", ("x.gif", b"GIF89a" + b"0" * 100, "image/gif"), 415),
                                ("corrupt PNG rejected", ("x.png", b"\x89PNG\r\n\x1a\n" + b"0" * 100, "image/png"), 400)]:
            r = c.post("/api/v1/translate-image", files={"file": req})
            check(name, r.status_code == code, f"HTTP {r.status_code}: {r.json().get('detail')}")
        r = c.get("/api/v1/results/" + "0" * 32 + "/assets/" + "0" * 32)
        check("unknown asset → 404", r.status_code == 404)
        r = c.post(f"/api/v1/tasks/{tid}/cancel")
        check("cancel on finished task is a no-op", r.json()["result"] in ("completed", "partial"), json.dumps(r.json()))
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except subprocess.TimeoutExpired:
            srv.kill()
        if log:
            log.close()

    when = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    passed = sum(r[1] == "PASS" for r in rows)
    lines = ["# API test report", "", f"_Generated by `automation/api_smoke.py` at {when} against a real uvicorn process "
             f"(port {PORT}); batch artifacts: `{run_dir}` ({label})._", "",
             f"**{passed}/{len(rows)} checks passed.** Unit/integration tests: `python -m pytest -q tests/test_api.py tests/test_ml_engine.py`.", "",
             "| check | result | detail |", "|---|---|---|"]
    lines += [f"| {a} | {b} | {c.replace('|', '/')} |" for a, b, c in rows]
    lines += ["", "## Example requests and responses (from this run)", ""]
    for title, cmd, body in examples:
        lines += [f"### {title}", ""] + ([f"```\n{cmd}\n```"] if cmd else []) + \
                 ["```json", json.dumps(body, ensure_ascii=False, indent=2)[:2500], "```", ""]
    (ROOT / "reports" / "API_TEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"{passed}/{len(rows)} passed")
    for r in rows:
        print(r)
    return passed == len(rows)


if __name__ == "__main__":
    sys.exit(0 if main(Path(sys.argv[1]), sys.argv[2]) else 1)
