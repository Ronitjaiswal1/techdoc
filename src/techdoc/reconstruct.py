"""Markdown + HTML (KaTeX) reconstruction from a validated result dict.

HTML design
  * math is never found by regex in the browser: inline/display LaTeX is emitted as
    ``<span|div data-latex="...">`` and rendered by one small script with KaTeX
    (``throwOnError: false``; failures are visibly marked, never hidden);
  * every block carries a collapsible original crop for verification;
  * a Content-Security-Policy limits scripts to KaTeX's origin + the hashed inline
    script.  ``katex_base`` may point to the jsDelivr CDN (with SRI hashes) or to a
    vendored local copy (offline viewing).
"""
from __future__ import annotations

import base64
import hashlib
import html
import re
from pathlib import Path
from typing import Optional

from .layout import INLINE_MATH_RE

KATEX_VERSION = "0.19.1"  # >=0.18.2 fixes GHSA-238p-pmpm-9mq7
CDN_BASE = f"https://cdn.jsdelivr.net/npm/katex@{KATEX_VERSION}/dist"

RENDER_JS = (
    "document.addEventListener('DOMContentLoaded',function(){"
    "document.querySelectorAll('[data-latex]').forEach(function(el){"
    "var d=el.tagName==='DIV';"
    "try{katex.render(el.getAttribute('data-latex'),el,{displayMode:d,throwOnError:true,trust:false,strict:'ignore',maxExpand:500,maxSize:20});}"
    "catch(e){el.classList.add('math-error');el.textContent=(d?'$$':'$')+el.getAttribute('data-latex')+(d?'$$':'$');"
    "el.title='KaTeX: '+e.message;}"
    "});"
    "document.body.setAttribute('data-math-rendered','1');});"
)

CSS = """
body{max-width:880px;margin:32px auto;padding:0 20px;font:19px/1.85 'Noto Sans Devanagari','Nirmala UI','Mangal',sans-serif;color:#1d1d1f}
header{border-bottom:1px solid #ddd;margin-bottom:18px;padding-bottom:8px;font-size:14px;color:#555}
.blk{margin:14px 0}.blk.heading p{font-weight:700;font-size:1.25em}
.eq{display:flex;align-items:center;gap:12px;overflow-x:auto}.eq>div[data-latex]{flex:1}
.eqno{font-family:serif;color:#333}
figure{margin:18px 0;text-align:center}figure img{max-width:100%;border:1px solid #eee}
.warn{font-size:13px;color:#9a4b00;background:#fff6e5;border-left:3px solid #f0a020;padding:2px 8px;margin:4px 0}
details{font-size:13px;color:#666}details img{max-width:100%;border:1px dashed #bbb}
.math-error{color:#b00020;font-family:monospace;background:#fde7ea}
.src{color:#777;font-size:14px;font-style:italic}
"""

HEADING_SUBTYPES = {"doc_title", "paragraph_title", "title", "abstract_title", "chapter_title", "section_title"}


def _inline_html(text: str) -> str:
    """Escape text, turning $..$ / \\(..\\) spans into data-latex spans."""
    out, pos = [], 0
    for m in INLINE_MATH_RE.finditer(text):
        out.append(html.escape(text[pos:m.start()]))
        tex = next(g for g in m.groups() if g is not None).strip()
        out.append(f'<span data-latex="{html.escape(tex, quote=True)}"></span>')
        pos = m.end()
    out.append(html.escape(text[pos:]))
    return "".join(out)


def _sri(path: Optional[Path]) -> Optional[str]:
    if path is None or not path.is_file():
        return None
    return "sha384-" + base64.b64encode(hashlib.sha384(path.read_bytes()).digest()).decode()


def md_escape(text: str) -> str:
    """Neutralise Markdown/HTML syntax that OCR'd or translated text could carry into a Markdown viewer
    (raw HTML tags, links, remote images); math spans are left exactly as they are."""
    out, last = [], 0
    for m in INLINE_MATH_RE.finditer(text):
        out.append(_md_plain(text[last:m.start()]))
        out.append(m.group())
        last = m.end()
    out.append(_md_plain(text[last:]))
    return "".join(out)


def _md_plain(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace("[", "\\[").replace("]", "\\]")


def render_markdown(doc: dict) -> str:
    md = []
    for b in doc["blocks"]:
        if b["type"] == "text":
            t = b.get("translated_text")
            if t is None:
                t = f"{md_escape(b['source_text'])}  \n*\\[अनुवाद उपलब्ध नहीं — मूल अंग्रेज़ी पाठ\\]*"
            else:
                t = md_escape(t)
            if b.get("subtype") in HEADING_SUBTYPES:
                t = ("# " if b.get("subtype") == "doc_title" else "## ") + t
            md.append(t)
        elif b["type"] == "equation":
            tag = f" \\tag{{{b['equation_number']}}}" if b.get("equation_number") else ""
            md.append(f"$$\n{b['latex']}{tag}\n$$")
        else:
            alt = b.get("subtype") or "figure"
            md.append(f"![{alt}]({b['asset_url']})")
        if b.get("warnings"):
            md.append("> ⚠ " + md_escape(" · ".join(b["warnings"])))
    return "\n\n".join(md) + "\n"


def render_html(doc: dict, *, katex_base: str = CDN_BASE, sri: Optional[dict] = None,
                title: str = "हिंदी तकनीकी दस्तावेज़") -> str:
    sri = sri or {}
    script_hash = "sha256-" + base64.b64encode(hashlib.sha256(RENDER_JS.encode()).digest()).decode()
    origin = re.match(r"^(https?://[^/]+)", katex_base)
    src_origin = origin.group(1) if origin else "'self'"
    csp = (f"default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline' {src_origin}; "
           f"font-src 'self' data: {src_origin}; script-src '{script_hash}' {src_origin}")
    if not origin:
        csp = csp.replace("script-src '", "script-src 'self' '")

    def integ(name):
        v = sri.get(name)
        return f' integrity="{v}" crossorigin="anonymous"' if v else ""

    parts = [
        "<!doctype html>", '<html lang="hi"><head><meta charset="utf-8">',
        f'<meta http-equiv="Content-Security-Policy" content="{html.escape(csp, quote=True)}">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>{html.escape(title)}</title>",
        f'<link rel="stylesheet" href="{katex_base}/katex.min.css"{integ("katex.min.css")}>',
        f'<script defer src="{katex_base}/katex.min.js"{integ("katex.min.js")}></script>',
        f"<script>{RENDER_JS}</script>", f"<style>{CSS}</style></head><body>",
        f"<header>task {html.escape(str(doc.get('task_id')))} · status <b>{html.escape(str(doc.get('status')))}</b>"
        + (f' · <a href="{html.escape(doc["source_asset"], quote=True)}">मूल पृष्ठ (original page)</a>'
           if doc.get("source_asset") else "") + "</header>",
    ]
    for w in doc.get("warnings", []):
        parts.append(f'<div class="warn">⚠ {html.escape(w)}</div>')
    for b in doc["blocks"]:
        cls = "blk heading" if b.get("subtype") in HEADING_SUBTYPES else "blk"
        parts.append(f'<section class="{cls}" id="{html.escape(b["block_id"])}" data-type="{b["type"]}">')
        if b["type"] == "text":
            t = b.get("translated_text")
            if t is None:
                parts.append(f'<p class="src" lang="en">{_inline_html(b["source_text"])}</p>')
            else:
                parts.append(f"<p>{_inline_html(t)}</p>")
        elif b["type"] == "equation":
            no = f'<span class="eqno">({html.escape(b["equation_number"])})</span>' if b.get("equation_number") else ""
            parts.append(f'<div class="eq"><div data-latex="{html.escape(b["latex"], quote=True)}"></div>{no}</div>')
        else:
            alt = html.escape(b.get("subtype") or "figure", quote=True)
            parts.append(f'<figure><img src="{html.escape(b["asset_url"], quote=True)}" alt="{alt}" loading="lazy"></figure>')
        for w in b.get("warnings", []):
            parts.append(f'<div class="warn">⚠ {html.escape(w)}</div>')
        if b.get("source_asset") and b["type"] != "graph":
            parts.append(f'<details><summary>original crop · {html.escape(b["block_id"])} · '
                         f'{html.escape(str(b.get("subtype")))}</summary>'
                         f'<img src="{html.escape(b["source_asset"], quote=True)}" alt="source crop"></details>')
        parts.append("</section>")
    parts.append("</body></html>")
    return "\n".join(parts)


def referenced_assets(doc: dict) -> list[str]:
    refs = []
    if doc.get("source_asset"):
        refs.append(doc["source_asset"])
    for b in doc["blocks"]:
        for k in ("asset_url", "source_asset"):
            if b.get(k):
                refs.append(b[k])
    return sorted(set(refs))


def missing_assets(doc: dict, root: Path) -> list[str]:
    root = Path(root)
    return [a for a in referenced_assets(doc) if not (root / a).is_file()]


def write_outputs(doc: dict, out_dir: Path, **html_kw) -> dict:
    out_dir = Path(out_dir)
    (out_dir / "document.md").write_text(render_markdown(doc), encoding="utf-8", newline="\n")
    (out_dir / "document.html").write_text(render_html(doc, **html_kw), encoding="utf-8", newline="\n")
    return {"missing_assets": missing_assets(doc, out_dir)}
