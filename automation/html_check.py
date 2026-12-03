"""Browser verification of document.html with headless Chrome (real KaTeX execution).

  python automation/html_check.py <dir-containing-*/document.html> [--screenshots out_dir]

For each document: loads the page from file://, lets scripts run, dumps the rendered
DOM and checks: render script finished (body[data-math-rendered]), number of KaTeX
nodes == number of data-latex elements, zero .math-error nodes, every <img> present.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
          r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]


def chrome() -> str:
    for c in CHROME:
        if Path(c).is_file():
            return c
    raise SystemExit("no Chrome/Edge found")


def check(html: Path, shot_dir: Path | None) -> dict:
    url = html.resolve().as_uri()
    base = [chrome(), "--headless=new", "--disable-gpu", "--no-first-run", "--virtual-time-budget=15000",
            "--allow-file-access-from-files"]
    dom = subprocess.run(base + ["--dump-dom", url], capture_output=True, text=True, encoding="utf-8",
                         errors="replace", timeout=120).stdout
    src = html.read_text(encoding="utf-8")
    expected = len(re.findall(r"data-latex=", src))
    rendered = len(re.findall(r'class="katex"', dom)) + len(re.findall(r'class="katex-display"', dom))
    errors = len(re.findall(r'class="[^"]*math-error', dom))
    imgs = re.findall(r'<img [^>]*src="([^"]+)"', src)
    missing_imgs = [i for i in imgs if not (html.parent / i).is_file()]
    res = {"doc": html.parent.name, "render_done": 'data-math-rendered="1"' in dom, "math_expected": expected,
           "katex_nodes": len(re.findall(r'class="katex"', dom)), "math_errors": errors,
           "images": len(imgs), "missing_images": missing_imgs}
    res["ok"] = res["render_done"] and res["katex_nodes"] == expected and errors == 0 and not missing_imgs
    if shot_dir:
        shot_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(base + ["--window-size=1100,2600", f"--screenshot={(shot_dir / (html.parent.name + '.png')).resolve()}", url],  # Chrome resolves relative paths against its own cwd
                       capture_output=True, timeout=120)
    return res


if __name__ == "__main__":
    root = Path(sys.argv[1])
    shots = Path(sys.argv[sys.argv.index("--screenshots") + 1]) if "--screenshots" in sys.argv else None
    out = [check(h, shots) for h in sorted(root.rglob("document.html"))]
    print(json.dumps(out, indent=1))
    sys.exit(0 if all(r["ok"] for r in out) else 1)
