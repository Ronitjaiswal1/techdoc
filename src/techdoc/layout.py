"""Convert a PP-StructureV3 page result into contract blocks + integrity checks.

Pure Python (PIL only) so it is unit-testable without Paddle.  The raw result is
whatever ``result.json`` returns for one page; we accept both ``{"res": {...}}``
and the bare inner dict.

Checks implemented here (each emits an explicit warning, never a silent fix):
  * invalid / out-of-page bboxes (clamped; dropped only if empty after clamping)
  * blank or degenerate crops
  * duplicate blocks (high IoU + near-identical content)
  * OCR text lines not covered by any emitted block  -> possible missing content
  * reading-order disagreement between the parser and a column-aware heuristic
  * empty formulas, standalone inline formulas, unattached formula numbers
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable, Optional

VISUAL_LABELS = {"image", "figure", "chart", "graph", "table", "seal",
                 "header_image", "footer_image"}
DISPLAY_MATH_LABELS = {"display_formula", "formula", "equation", "isolate_formula"}
INLINE_MATH_LABELS = {"inline_formula"}
FORMULA_NUMBER_LABELS = {"formula_number"}
CAPTION_LABELS = {"figure_title", "chart_title", "table_title", "figure_caption",
                  "table_caption", "vision_footnote", "figure_table_chart_title"}
# Text-like labels are everything else that carries content.

_DELIMS = [("$$", "$$"), ("\\[", "\\]"), ("\\(", "\\)"), ("$", "$")]


# ----------------------------------------------------------------------------- geometry
def clamp_bbox(b: Iterable[float], w: int, h: int) -> list[int]:
    x1, y1, x2, y2 = [int(round(float(v))) for v in b]
    x1, x2 = sorted((x1, x2))
    y1, y2 = sorted((y1, y2))
    return [max(0, x1), max(0, y1), min(w, x2), min(h, y2)]


def area(b) -> float:
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def iou(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = area(a) + area(b) - inter
    return inter / union if union else 0.0


def contains_point(b, x, y, pad=0) -> bool:
    return b[0] - pad <= x <= b[2] + pad and b[1] - pad <= y <= b[3] + pad


def poly_to_bbox(p) -> list[float]:
    """Accept [x1,y1,x2,y2] or [[x,y],...] polygons."""
    if p and isinstance(p[0], (list, tuple)):
        xs = [float(q[0]) for q in p]
        ys = [float(q[1]) for q in p]
        return [min(xs), min(ys), max(xs), max(ys)]
    return [float(v) for v in p]


# ----------------------------------------------------------------------------- latex
def strip_math_delimiters(s: str) -> str:
    s = s.strip()
    for a, z in _DELIMS:
        if s.startswith(a) and s.endswith(z) and len(s) > len(a) + len(z):
            return s[len(a):-len(z)].strip()
    return s


INLINE_MATH_RE = re.compile(r"(?<!\\)\$\$(.+?)(?<!\\)\$\$|(?<![\\$])\$([^$\n]+?)(?<!\\)\$|\\\((.+?)\\\)", re.S)


def find_inline_math(text: str) -> list[str]:
    out = []
    for m in INLINE_MATH_RE.finditer(text):
        out.append(next(g for g in m.groups() if g is not None).strip())
    return out


# ----------------------------------------------------------------------------- reading order
PAGE_FURNITURE = {"header", "footer", "number", "header_image", "footer_image", "doc_title"}


def column_aware_order(bboxes: list[list[int]], page_w: int, labels: Optional[list[str]] = None) -> list[int]:
    """Independent reading-order heuristic (used as a cross-check, not ground truth).

    Blocks wider than 55% of the page are 'spanning' and cut the page into bands.
    Within a band, blocks whose centre is left of the band's column gap come first
    (top-down), then the right column (top-down).  Returns indices in reading order.
    """
    idx = list(range(len(bboxes)))
    labels = labels or [""] * len(bboxes)
    # wide blocks and page furniture (running header, page number) are outside the column flow
    spanning = {i for i in idx if (bboxes[i][2] - bboxes[i][0]) > 0.55 * page_w or labels[i] in PAGE_FURNITURE}
    order: list[int] = []
    band: list[int] = []

    def flush(band):
        if not band:
            return []
        # Column split = midpoint of the page unless blocks clearly cluster elsewhere.
        centers = sorted((bboxes[i][0] + bboxes[i][2]) / 2 for i in band)
        split = page_w / 2
        if len(centers) >= 2:
            gaps = [(centers[k + 1] - centers[k], k) for k in range(len(centers) - 1)]
            g, k = max(gaps)
            if g > 0.2 * page_w:
                split = (centers[k] + centers[k + 1]) / 2
        left = [i for i in band if (bboxes[i][0] + bboxes[i][2]) / 2 < split]
        right = [i for i in band if i not in left]
        key = lambda i: (bboxes[i][1], bboxes[i][0])
        return sorted(left, key=key) + sorted(right, key=key)

    for i in sorted(idx, key=lambda i: (bboxes[i][1], bboxes[i][0])):
        if i in spanning:
            # a spanning block closes the band only if it starts below band content tops
            order += flush(band)
            band = []
            order.append(i)
        else:
            band.append(i)
    order += flush(band)
    return order


def pairwise_order_agreement(a: list, b: list) -> float:
    """Fraction of item pairs ordered identically in two permutations (1.0 = same)."""
    pos_b = {x: k for k, x in enumerate(b)}
    items = [x for x in a if x in pos_b]
    n = len(items)
    if n < 2:
        return 1.0
    agree = total = 0
    for i in range(n):
        for j in range(i + 1, n):
            total += 1
            agree += pos_b[items[i]] < pos_b[items[j]]
    return agree / total


# ----------------------------------------------------------------------------- raw access
def unwrap(raw: dict) -> dict:
    return raw.get("res", raw) if isinstance(raw, dict) else raw


def ocr_lines(raw: dict) -> list[tuple[list[float], str, Optional[float]]]:
    """(bbox, text, score) for every OCR line in ``overall_ocr_res`` if present."""
    res = unwrap(raw).get("overall_ocr_res") or {}
    texts = res.get("rec_texts") or []
    boxes = res.get("rec_boxes")
    if boxes is None or len(boxes) != len(texts):
        boxes = res.get("rec_polys") or res.get("dt_polys") or []
    scores = res.get("rec_scores") or [None] * len(texts)
    out = []
    for t, b, s in zip(texts, boxes, scores):
        try:
            out.append((poly_to_bbox(list(b)), str(t), None if s is None else float(s)))
        except Exception:
            continue
    return out


def layout_boxes(raw: dict) -> list[dict]:
    res = unwrap(raw).get("layout_det_res") or {}
    return list(res.get("boxes") or [])


# ----------------------------------------------------------------------------- main conversion
def _norm_label(label: Any) -> str:
    return str(label).strip().lower().replace(" ", "_")


def _norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def build_blocks(raw: dict, image, out_dir: Path, *, crop_pad: int = 4,
                 order_strategy: str = "parser") -> tuple[list[dict], list[str], dict]:
    """Convert one page. Saves a crop for every block under ``out_dir/assets``.

    Returns (blocks, document_warnings, diagnostics).
    """
    from PIL import ImageStat  # local import keeps module import cheap

    out_dir = Path(out_dir)
    (out_dir / "assets").mkdir(parents=True, exist_ok=True)
    W, H = image.size
    res = unwrap(raw)
    rows = res.get("parsing_res_list") or []
    doc_warn: list[str] = []
    diag: dict = {"raw_rows": len(rows)}

    lboxes = layout_boxes(raw)
    lines = ocr_lines(raw)

    # 1. normalise rows ----------------------------------------------------------
    items = []
    for k, row in enumerate(rows):
        label = _norm_label(row.get("block_label", "unknown"))
        content = str(row.get("block_content") or "").strip()
        raw_bbox = row.get("block_bbox")
        if raw_bbox is None:
            doc_warn.append(f"row {k} ({label}) has no bbox; dropped")
            continue
        bbox = clamp_bbox(poly_to_bbox(list(raw_bbox)), W, H)
        if bbox[2] - bbox[0] < 2 or bbox[3] - bbox[1] < 2:
            doc_warn.append(f"row {k} ({label}) degenerate bbox {list(raw_bbox)}; dropped")
            continue
        items.append(dict(label=label, content=content, bbox=bbox, raw_index=k))

    # 2. duplicates -----------------------------------------------------------------
    keep = []
    for it in items:
        dup = next((o for o in keep if iou(o["bbox"], it["bbox"]) > 0.7 and
                    (_norm_text(o["content"]) == _norm_text(it["content"]) or not it["content"])), None)
        if dup is not None:
            doc_warn.append(f"duplicate region (raw row {it['raw_index']}, {it['label']}) "
                            f"overlaps row {dup['raw_index']}; dropped")
            continue
        keep.append(it)
    items = keep

    # 3. attach formula numbers to equations ---------------------------------------
    numbers = [it for it in items if it["label"] in FORMULA_NUMBER_LABELS]
    items = [it for it in items if it["label"] not in FORMULA_NUMBER_LABELS]
    eqs = [it for it in items if it["label"] in DISPLAY_MATH_LABELS]
    for n in numbers:
        cy = (n["bbox"][1] + n["bbox"][3]) / 2
        cands = [e for e in eqs if e["bbox"][1] - 10 <= cy <= e["bbox"][3] + 10 and "number" not in e]
        if cands:
            e = min(cands, key=lambda e: abs((e["bbox"][1] + e["bbox"][3]) / 2 - cy))
            e["number"] = n["content"].strip()
            e["number_bbox"] = n["bbox"]
        else:
            n["label"] = "formula_number_unattached"
            items.append(n)
            items.sort(key=lambda it: it["raw_index"])

    # 4. reading order --------------------------------------------------------------
    parser_order = list(range(len(items)))  # parsing_res_list is the parser's reading order
    heur = column_aware_order([it["bbox"] for it in items], W, [it["label"] for it in items])
    agreement = pairwise_order_agreement(parser_order, heur)
    diag["order_agreement_parser_vs_heuristic"] = round(agreement, 4)
    if agreement < 0.999:
        doc_warn.append(f"reading-order cross-check disagreement (pairwise agreement {agreement:.2f}); "
                        f"verify order against original (strategy={order_strategy})")
    if order_strategy == "heuristic":
        items = [items[i] for i in heur]

    # 5. emit blocks + crops -------------------------------------------------------------
    blocks: list[dict] = []
    for it in items:
        i = len(blocks) + 1
        bid = f"b{i:03d}"
        bbox = it["bbox"]  # the block's own region (never widened: keeps source mapping exact)
        cb = bbox
        if "number_bbox" in it:  # only the verification crop also covers the equation number
            nb = it["number_bbox"]
            cb = [min(bbox[0], nb[0]), min(bbox[1], nb[1]), max(bbox[2], nb[2]), max(bbox[3], nb[3])]
        crop_box = (max(0, cb[0] - crop_pad), max(0, cb[1] - crop_pad),
                    min(W, cb[2] + crop_pad), min(H, cb[3] + crop_pad))
        crop = image.crop(crop_box)
        asset = f"assets/{bid}.png"
        crop.save(out_dir / asset)
        label, content = it["label"], it["content"]
        b: dict = dict(block_id=bid, order=i, bbox=bbox, subtype=label, source_asset=asset, warnings=[])

        stat = ImageStat.Stat(crop.convert("L"))
        if stat.stddev[0] < 2.0:
            b["warnings"].append("crop is (near) blank; region may be mislocated")

        if label in VISUAL_LABELS:
            b.update(type="graph", asset_url=asset)
            if label == "table":
                b["warnings"].append("table preserved as image only (V1); cell text not translated")
        elif label in DISPLAY_MATH_LABELS or label in INLINE_MATH_LABELS:
            latex = strip_math_delimiters(content)
            b.update(type="equation", latex=latex)
            if it.get("number"):
                b["equation_number"] = it["number"].strip().strip("()")
            if not latex:
                b["warnings"].append("empty formula recognition; inspect source crop")
            if label in INLINE_MATH_LABELS:
                b["warnings"].append("standalone inline formula block; verify placement")
        elif content:
            b.update(type="text", source_text=content, translated_text=None,
                     inline_math=find_inline_math(content))
            if label == "formula_number_unattached":
                b["warnings"].append("formula number not attached to any equation")
        else:
            b.update(type="graph", asset_url=asset)
            b["warnings"].append(f"empty '{label}' region preserved as image crop")

        # confidence: mean OCR score of lines inside text blocks; layout score otherwise
        if b["type"] == "text":
            sc = [s for (lb, _t, s) in lines if s is not None and
                  contains_point(bbox, (lb[0] + lb[2]) / 2, (lb[1] + lb[3]) / 2, pad=3)]
            if sc:
                b["confidence"] = round(sum(sc) / len(sc), 4)
                if min(sc) < 0.80:
                    b["warnings"].append(f"low OCR confidence line (min {min(sc):.2f}); verify against crop")
        else:
            best = max(lboxes, key=lambda lb: iou(bbox, clamp_bbox(lb.get("coordinate", [0, 0, 1, 1]), W, H)),
                       default=None)
            if best is not None and iou(bbox, clamp_bbox(best.get("coordinate", [0, 0, 1, 1]), W, H)) > 0.5:
                b["confidence"] = round(float(best.get("score", 0.0)), 4)
        blocks.append(b)

    # 6. captions -> figures ----------------------------------------------------------------
    for g in (b for b in blocks if b["type"] == "graph"):
        caps = [b for b in blocks if b["type"] == "text" and b["subtype"] in CAPTION_LABELS]
        if caps:
            gy = (g["bbox"][1] + g["bbox"][3]) / 2
            c = min(caps, key=lambda c: abs((c["bbox"][1] + c["bbox"][3]) / 2 - gy))
            if abs(c["bbox"][1] - g["bbox"][3]) < 0.1 * H or abs(g["bbox"][1] - c["bbox"][3]) < 0.1 * H:
                g["caption_block_id"] = c["block_id"]

    # 7. coverage: OCR lines outside every block -> possible missing content ---------------
    missed = []
    covered = [b["bbox"] for b in blocks] + [it["number_bbox"] for it in items if "number_bbox" in it]
    for lb, text, _s in lines:
        cx, cy = (lb[0] + lb[2]) / 2, (lb[1] + lb[3]) / 2
        if not any(contains_point(bb, cx, cy, pad=6) for bb in covered) and text.strip():
            missed.append(text.strip())
    diag["ocr_lines"] = len(lines)
    diag["ocr_lines_uncovered"] = len(missed)
    if missed:
        preview = " | ".join(m[:60] for m in missed[:5])
        doc_warn.append(f"{len(missed)} OCR line(s) not covered by any block (possible missing "
                        f"content): {preview}")
    if not blocks:
        doc_warn.append("parser produced no usable blocks")
    return blocks, doc_warn, diag


def draw_overlay(image, blocks: list[dict]):
    from PIL import ImageDraw
    colors = {"text": (220, 30, 30), "equation": (20, 120, 220), "graph": (20, 160, 60)}
    ov = image.copy().convert("RGB")
    d = ImageDraw.Draw(ov)
    for b in blocks:
        c = colors.get(b["type"], (0, 0, 0))
        d.rectangle(b["bbox"], outline=c, width=3)
        d.text((b["bbox"][0] + 3, max(0, b["bbox"][1] - 12)), f"{b['order']}:{b['subtype']}", fill=c)
    return ov
