"""Multi-page PDF documents: split an uploaded PDF into page images (one ordinary task per page) and rebuild a
translated PDF that keeps every page's layout.

Translated PDF design
  * each output page is the page image the parser saw (``original.png``), at the source page's physical size;
  * only text blocks with a useful translation are covered (a box in the page's paper colour over the block's bbox)
    and replaced by the Hindi text, set no larger than the original print and at one size per page for body text;
    equations, figures, tables, page headers/numbers and untranslated blocks stay as original pixels;
  * the HTML is printed to PDF by headless Chrome/Edge, whose text engine shapes Devanagari (conjuncts, matras)
    correctly; inline math in the translations is rendered with the vendored KaTeX.
A job is a small JSON file (``<data>/pdf_jobs/<id>.json``) listing its page tasks; it needs no database change.
"""
from __future__ import annotations

import html
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Optional

from techdoc.layout import INLINE_MATH_RE
from techdoc.reconstruct import _inline_html

ROOT = Path(__file__).resolve().parents[2]
KATEX_DIR = ROOT / "vendor" / "katex" / "package" / "dist"
JOB_RE = re.compile(r"^[0-9a-f]{32}$")
# 8.5x11 in -> 1275x1650 px: the resolution every measured sample page has.  Measured 2026-12-14 on a PDF of
# 150-dpi page images: rendering at 200 dpi (upsampled, softer) made OCR drop spaces between words
# (15.4 vs ~6 characters per word); the parser itself upscales pages below 1400 px.
RENDER_DPI = 150
MAX_RENDER_SIDE = 3000    # cap for large-format pages
BROWSERS = [os.environ.get("TECHDOC_CHROME"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            "google-chrome", "chromium", "chromium-browser", "microsoft-edge"]


class PdfError(ValueError):
    pass


# ----------------------------------------------------------------------------- split
def split_pdf(data: bytes, max_pages: int) -> list[dict]:
    """PDF bytes -> [{"png": bytes, "width_pt", "height_pt", "width_px", "height_px"}] in page order."""
    import pypdfium2 as pdfium
    if not data.startswith(b"%PDF-"):
        raise PdfError("not a PDF file")
    try:
        doc = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        raise PdfError(f"the PDF could not be opened ({e})") from e
    try:
        n = len(doc)
        if n == 0:
            raise PdfError("the PDF has no pages")
        if n > max_pages:
            raise PdfError(f"the PDF has {n} pages; the limit is {max_pages}")
        pages = []
        for i in range(n):
            page = doc[i]
            w_pt, h_pt = page.get_size()
            im = _embedded_page_image(page, w_pt, h_pt)
            if im is None:
                scale = min(RENDER_DPI / 72, MAX_RENDER_SIDE / max(w_pt, h_pt))
                im = page.render(scale=scale, fill_color=(255, 255, 255, 255)).to_pil().convert("RGB")
            buf = io.BytesIO()
            im.save(buf, "PNG")
            pages.append({"png": buf.getvalue(), "width_pt": round(w_pt, 2), "height_pt": round(h_pt, 2),
                          "width_px": im.width, "height_px": im.height})
            page.close()
        return pages
    finally:
        doc.close()


def _embedded_page_image(page, w_pt: float, h_pt: float):
    """A scanned/image-only page (exactly one image object with the page's aspect ratio): its own pixels.
    Measured 2026-12-14: re-rendering such a page resamples the scan (1650 -> 1651 px) and OCR then drops spaces
    between words (11.5 vs 5.2 characters per word on the same page); the embedded pixels avoid that."""
    import pypdfium2.raw as pdfium_c
    try:
        objs = list(page.get_objects())
        if len(objs) != 1 or objs[0].type != pdfium_c.FPDF_PAGEOBJ_IMAGE:
            return None
        im = objs[0].get_bitmap(render=False).to_pil().convert("RGB")
    except Exception:
        return None  # unusual image encodings: fall back to rendering the page
    if max(im.size) > MAX_RENDER_SIDE * 2 or min(im.size) < 200 or abs(im.width / im.height - w_pt / h_pt) > 0.02:
        return None
    return im


# ----------------------------------------------------------------------------- job store
class PdfJobStore:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir) / "pdf_jobs"
        self.dir.mkdir(parents=True, exist_ok=True)

    def create(self, filename: str, pages: list[dict]) -> str:
        jid = uuid.uuid4().hex
        self._write(jid, {"job_id": jid, "filename": filename, "pages": pages})
        return jid

    def get(self, jid: str) -> Optional[dict]:
        if not JOB_RE.match(jid):
            return None
        p = self.dir / f"{jid}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None

    def pdf_path(self, jid: str) -> Path:
        assert JOB_RE.match(jid)
        return self.dir / f"{jid}.pdf"

    def invalidate_task(self, task_id: str) -> None:
        """Drop the built PDF of every job that contains this page task (it is rebuilt on the next request)."""
        for f in self.dir.glob("*.json"):
            try:
                job = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            if any(p.get("task_id") == task_id for p in job.get("pages", [])):
                self.pdf_path(f.stem).unlink(missing_ok=True)

    def _write(self, jid: str, job: dict) -> None:
        tmp = self.dir / f"{jid}.json.part"
        tmp.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.dir / f"{jid}.json")


# ----------------------------------------------------------------------------- translated PDF
# Fitting rules (FIT_JS here; the web preview's copy is frontend/src/lib/fit-layout.ts: keep them the same):
#  1. the original print size of a block is estimated as the largest serif size at which its English text fills
#     the block's box; the Hindi is never set larger than that (a short heading no longer balloons to fill its box);
#  2. body paragraphs on a page share one size: the median of their fitted sizes (a paragraph that needs a smaller
#     size to fit keeps it); body text is justified like the typical source.
CSS = """
@page{margin:0}
html,body{margin:0;padding:0}
.page{position:relative;overflow:hidden;break-after:page}
.page:last-child{break-after:auto}
.page img.bg{position:absolute;inset:0;width:100%;height:100%}
.tb{position:absolute;overflow:hidden;box-sizing:border-box}
.tb .fit{font-family:'Noto Sans Devanagari','Nirmala UI','Mangal',sans-serif;line-height:1.35;color:#111;
  overflow-wrap:anywhere}
.tb[data-kind=body] .fit{text-align:justify}
.tb[data-kind=heading] .fit{font-weight:700}
.untranslated{position:absolute;right:4px;bottom:4px;font:9px sans-serif;color:#9a4b00;background:#fff6e5;padding:1px 4px}
"""

FIT_JS = """
function techdocSearch(lo,hi,ok){if(hi<=lo)return lo;if(ok(hi))return hi;
  while(hi-lo>0.25){var m=(lo+hi)/2;if(ok(m)){lo=m}else{hi=m}}return lo;}
function techdocMedian(a){if(!a.length)return 0;a=a.slice().sort(function(x,y){return x-y});
  var k=Math.floor(a.length/2);return a.length%2?a[k]:(a[k-1]+a[k])/2;}
function techdocFitPage(page,meas){
  var boxes=[].slice.call(page.querySelectorAll('.tb'));
  boxes.forEach(function(box){
    meas.style.width=box.clientWidth+'px';meas.textContent=box.getAttribute('data-src')||'';
    box._eng=techdocSearch(4,Math.min(72,box.clientHeight),function(s){meas.style.fontSize=s+'px';
      return meas.scrollHeight<=box.clientHeight+0.5;});
  });
  var body=boxes.filter(function(b){return b.getAttribute('data-kind')==='body';});
  var base=techdocMedian(body.map(function(b){return b._eng;}));
  boxes.forEach(function(box){
    var f=box.firstElementChild,max=box._eng;
    if(box.getAttribute('data-kind')==='body'&&base)max=Math.min(max,base*1.1);
    box._size=techdocSearch(4,Math.max(4,max),function(s){f.style.fontSize=s+'px';
      return f.scrollHeight<=box.clientHeight+0.5&&f.scrollWidth<=box.clientWidth+0.5;});
    f.style.fontSize=box._size+'px';
  });
  var target=techdocMedian(body.map(function(b){return b._size;}));
  body.forEach(function(b){if(b._size>target){b._size=target;b.firstElementChild.style.fontSize=target+'px';}});
}
function techdocFit(){
  document.querySelectorAll('[data-latex]').forEach(function(el){
    try{katex.render(el.getAttribute('data-latex'),el,{throwOnError:true,trust:false,strict:'ignore',maxExpand:500,maxSize:20});}
    catch(e){el.textContent='$'+el.getAttribute('data-latex')+'$';}
    el.removeAttribute('data-latex');
  });
  var meas=document.createElement('div');
  meas.style.cssText='position:absolute;left:-10000px;top:0;visibility:hidden;font-family:"Times New Roman",Times,serif;line-height:1.2;overflow-wrap:anywhere';
  document.body.appendChild(meas);
  document.querySelectorAll('.page').forEach(function(p){techdocFitPage(p,meas);});
  meas.remove();
  document.body.setAttribute('data-fitted','1');
}
"""

HEADING_SUBTYPES = {"doc_title", "paragraph_title", "title", "abstract_title", "chapter_title", "section_title"}
# running headers, footers and page numbers keep the original print (a journal's running title is a name, and the
# parser also reports logos with text as headers)
KEEP_SUBTYPES = {"header", "footer", "number", "page_number", "header_image", "footer_image"}
PAD = 3  # px of the page image added around a covered block, so no English ascenders/descenders peek out
BULLETS = "•●▪◦‣"
DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")


def display_text(source: str, translated: str) -> str:
    """The translation as printed: a list bullet the model dropped is put back."""
    if source.lstrip()[:1] in BULLETS and translated.lstrip()[:1] not in BULLETS:
        return "• " + translated.lstrip()
    return translated


def _measure_text(source: str) -> str:
    # LaTeX source is much longer than the rendered math: count a formula as a few characters when estimating
    # the original print size from the English text
    return INLINE_MATH_RE.sub(lambda m: "M" * max(1, min(len(m.group(0)) // 4, 10)), source)


def _keep_reason(b: dict) -> Optional[str]:
    t, src = b.get("translated_text"), b.get("source_text") or ""
    if not t or not t.strip():
        return "not translated"
    if b.get("subtype") in KEEP_SUBTYPES:
        return "page header, footer or number"
    if b.get("translation_method") == "copied" or t.strip() == src.strip():
        return "nothing to translate"
    if not DEVANAGARI_RE.search(t):
        return "no Hindi in the translation"
    return None


def overlay_boxes(doc: dict, edited: frozenset | set = frozenset()) -> list[dict]:
    """Every text block of a page, in page pixels, and whether it is covered by its Hindi text.

    Shared by the PDF builder and the web preview (``GET /api/v1/results/{id}/layout``).  A block keeps its
    original print when nothing useful was translated (see ``_keep_reason``), unless a person edited it."""
    W, H = doc["image_width"], doc["image_height"]
    out = []
    for b in doc["blocks"]:
        if b["type"] != "text" or not (b.get("source_text") or "").strip():
            continue
        is_edited = b["block_id"] in edited
        t = b.get("translated_text") or ""
        reason = None if is_edited and t.strip() else _keep_reason(b)
        x0, y0, x1, y1 = b["bbox"]
        out.append({"block_id": b["block_id"], "x0": max(0, x0 - PAD), "y0": max(0, y0 - PAD),
                    "x1": min(W, x1 + PAD), "y1": min(H, y1 + PAD),
                    "kind": "heading" if b.get("subtype") in HEADING_SUBTYPES else "body",
                    "covered": reason is None, "keep_reason": reason, "edited": is_edited,
                    "text": display_text(b.get("source_text") or "", t) if t else None,
                    "source_text": b.get("source_text") or "", "measure_text": _measure_text(b.get("source_text") or ""),
                    "warnings": list(b.get("warnings") or []), "method": b.get("translation_method")})
    _resolve_overlaps(out)
    return out


def _resolve_overlaps(boxes: list[dict]) -> None:
    """The parser's boxes can overlap (a project title inside the paragraph box below it).  A covered box would
    then paint over its neighbour, so where two boxes overlap and one of them is covered, the covered one is
    trimmed to the edge of the other, if at least half of it remains."""
    for i, a in enumerate(boxes):
        for c in boxes[i + 1:]:
            if not (a["covered"] or c["covered"]):
                continue
            ox = min(a["x1"], c["x1"]) - max(a["x0"], c["x0"])
            oy = min(a["y1"], c["y1"]) - max(a["y0"], c["y0"])
            if ox <= 0 or oy <= 0 or ox < 0.5 * min(a["x1"] - a["x0"], c["x1"] - c["x0"]):
                continue
            top, bot = (a, c) if a["y0"] <= c["y0"] else (c, a)
            if bot["covered"] and bot["y1"] - top["y1"] >= 0.5 * (bot["y1"] - bot["y0"]):
                bot["y0"] = top["y1"]
            elif top["covered"] and bot["y0"] - top["y0"] >= 0.5 * (top["y1"] - top["y0"]):
                top["y1"] = bot["y0"]


def page_background(image: Path) -> str:
    """The page's paper colour (most common colour of a small copy), so cover boxes blend into scans."""
    from PIL import Image
    with Image.open(image) as im:
        small = im.convert("RGB").resize((64, 64))
    r, g, b = max(small.getcolors(64 * 64), key=lambda c: c[0])[1]
    return f"#{r:02x}{g:02x}{b:02x}"


def page_html(doc: dict, image: Path, width_pt: float, height_pt: float, name: str,
              edited: frozenset | set = frozenset()) -> str:
    """One page: the original page image with every translated text block replaced in place."""
    W, H = doc["image_width"], doc["image_height"]
    bg = page_background(image)
    parts = [f'<section class="page" style="page:{name};width:{width_pt}pt;height:{height_pt}pt">',
             f'<img class="bg" src="{image.resolve().as_uri()}" alt="">']
    for bx in overlay_boxes(doc, edited):
        if not bx["covered"]:
            continue
        style = (f"left:{100 * bx['x0'] / W:.3f}%;top:{100 * bx['y0'] / H:.3f}%;"
                 f"width:{100 * (bx['x1'] - bx['x0']) / W:.3f}%;height:{100 * (bx['y1'] - bx['y0']) / H:.3f}%;"
                 f"background:{bg}")
        parts.append(f'<div class="tb" data-kind="{bx["kind"]}" data-src="{html.escape(bx["measure_text"], quote=True)}" '
                     f'style="{style}"><div class="fit">{_inline_html(bx["text"])}</div></div>')
    parts.append("</section>")
    return "".join(parts)


def failed_page_html(image: Path, width_pt: float, height_pt: float, name: str, reason: str) -> str:
    return (f'<section class="page" style="page:{name};width:{width_pt}pt;height:{height_pt}pt">'
            f'<img class="bg" src="{image.resolve().as_uri()}" alt="">'
            f'<div class="untranslated">not translated: {html.escape(reason)}</div></section>')


def document_html(pages_html: list[str], sizes: list[tuple[float, float]], title: str) -> str:
    names = {}
    page_rules = []
    for w, h in sizes:  # one named @page per distinct size, so mixed-size PDFs keep every page's size
        if (w, h) not in names:
            names[(w, h)] = f"p{len(names)}"
            page_rules.append(f"@page {names[(w, h)]}{{size:{w}pt {h}pt;margin:0}}")
    katex_css = (KATEX_DIR / "katex.min.css").resolve().as_uri()
    katex_js = (KATEX_DIR / "katex.min.js").resolve().as_uri()
    return ("<!DOCTYPE html><html lang=\"hi\"><head><meta charset=\"utf-8\">"
            f"<title>{html.escape(title)}</title>"
            f'<link rel="stylesheet" href="{katex_css}"><script src="{katex_js}"></script>'
            f"<style>{CSS}{''.join(page_rules)}</style></head><body>"
            + "".join(pages_html)
            + f"<script>{FIT_JS}techdocFit();</script></body></html>")


def page_names(sizes: list[tuple[float, float]]) -> list[str]:
    names: dict = {}
    return [names.setdefault(s, f"p{len(names)}") for s in sizes]


def find_browser() -> str:
    for b in BROWSERS:
        if not b:
            continue
        path = shutil.which(b) or (b if Path(b).is_file() else None)
        if path:
            return path
    raise RuntimeError("no Chrome/Edge found to print the PDF (set TECHDOC_CHROME)")


def print_pdf(doc_html: str, out: Path, timeout: int = 180) -> None:
    """Render with headless Chrome/Edge (system Devanagari fonts, correct shaping) to ``out``."""
    browser = find_browser()
    out = Path(out).resolve()  # Chrome resolves a relative --print-to-pdf path against its own directory
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "doc.html"
        src.write_text(doc_html, encoding="utf-8")
        part = out.with_suffix(".pdf.part")
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
               f"--user-data-dir={Path(tmp) / 'profile'}", "--allow-file-access-from-files",
               "--no-pdf-header-footer", "--run-all-compositor-stages-before-draw", "--virtual-time-budget=20000",
               f"--print-to-pdf={part}", src.as_uri()]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if not part.is_file() or part.stat().st_size == 0:
            raise RuntimeError(f"PDF printing failed (exit {r.returncode}): {(r.stderr or '').strip()[-300:]}")
        part.replace(out)
