"""Evaluation metrics against ground truth.  Every metric reports its sample size.

Ground truth format (``*.gt.json``): {"doc_id", "source", "license", "image",
"blocks": [{"order", "type": text|equation|graph, "bbox", "text"?, "latex"?}]}
"""
from __future__ import annotations

import re
from typing import Optional

from .layout import INLINE_MATH_RE, iou


def edit_distance(a, b) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(cur[j - 1] + 1, prev[j] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def normalize_text(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("−", "-")
    s = s.replace("ﬁ", "fi").replace("ﬂ", "fl")
    return re.sub(r"\s+", " ", s).strip()


def mask_math(s: str) -> str:
    return INLINE_MATH_RE.sub(" ⟨M⟩ ", s)


def cer(ref: str, hyp: str) -> tuple[int, int]:
    r, h = normalize_text(ref), normalize_text(hyp)
    return edit_distance(r, h), len(r)


def wer(ref: str, hyp: str) -> tuple[int, int]:
    r, h = normalize_text(ref).split(), normalize_text(hyp).split()
    return edit_distance(r, h), len(r)


_LATEX_DROP = [r"\\left", r"\\right", r"\\displaystyle", r"\\,", r"\\;", r"\\!", r"\\:", r"\\quad", r"\\qquad",
               r"~", r"\\limits", r"\\nolimits"]
_LATEX_EQUIV = [(r"\\mathrm\{([^{}]*)\}", r"\1"), (r"\\operatorname\{([^{}]*)\}", r"\1"),
                (r"\\text\{([^{}]*)\}", r"\1"), (r"\\textrm\{([^{}]*)\}", r"\1"),
                (r"\\mathit\{([^{}]*)\}", r"\1"),
                (r"\\dfrac", r"\\frac"), (r"\\tfrac", r"\\frac"), (r"\\times", "×"), (r"\\cdot", "·"),
                (r"\\le\b", r"\\leq"), (r"\\ge\b", r"\\geq"), (r"\\ne\b", r"\\neq"), (r"\\to\b", r"\\rightarrow")]


def normalize_latex(s: str) -> str:
    """Conservative normalisation: spacing/sizing commands and font wrappers removed,
    a few synonyms unified, single-token braces removed.  Documented in reports."""
    s = s.strip().strip("$").strip()
    for p in _LATEX_DROP:
        # word commands (\left) must not match a prefix of a longer command (\leftarrow);
        # symbol commands (\, \; \!) are complete as written.
        s = re.sub(p + (r"(?![A-Za-z])" if p[-1].isalpha() else ""), "", s)
    for _ in range(3):
        for p, r in _LATEX_EQUIV:
            s = re.sub(p, r, s)
    s = re.sub(r"\s+", "", s)
    for _ in range(3):
        s = re.sub(r"(?<![\\A-Za-z_^])\{([A-Za-z0-9])\}", r"\1", s)  # {x} -> x when not an argument
        s = re.sub(r"([_^])\{([A-Za-z0-9])\}", r"\1\2", s)          # x^{2} -> x^2
    return s.rstrip(".,")


def braces_balanced(s: str) -> bool:
    depth = 0
    for i, c in enumerate(s):
        if c == "{" and (i == 0 or s[i - 1] != "\\"):
            depth += 1
        elif c == "}" and (i == 0 or s[i - 1] != "\\"):
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _text_sim(a: str, b: str) -> float:
    a, b = normalize_text(mask_math(a)).lower(), normalize_text(mask_math(b)).lower()
    if not a and not b:
        return 1.0
    d = edit_distance(a, b)
    return 1 - d / max(len(a), len(b), 1)


def match_blocks(gt: list[dict], pred: list[dict]) -> list[tuple[int, Optional[int]]]:
    """Greedy one-to-one matching: same coarse type, then bbox IoU + text similarity."""
    pairs = []
    for gi, g in enumerate(gt):
        for pi, p in enumerate(pred):
            if g["type"] != p["type"]:
                continue
            ov = iou(g["bbox"], p["bbox"])
            if g["type"] == "text":
                sim = _text_sim(g.get("text", ""), p.get("source_text", ""))
                score = 0.5 * ov + 0.5 * sim
                ok = sim > 0.5 or ov > 0.5
            elif g["type"] == "equation":
                score = ov
                ok = ov > 0.3
            else:
                score = ov
                ok = ov > 0.5
            if ok:
                pairs.append((score, gi, pi))
    pairs.sort(reverse=True)
    used_g, used_p, match = set(), set(), {}
    for _s, gi, pi in pairs:
        if gi in used_g or pi in used_p:
            continue
        used_g.add(gi)
        used_p.add(pi)
        match[gi] = pi
    return [(gi, match.get(gi)) for gi in range(len(gt))]


def evaluate_page(gt: dict, result: dict) -> dict:
    g_blocks = sorted(gt["blocks"], key=lambda b: b["order"])
    p_blocks = result["blocks"]
    m = match_blocks(g_blocks, p_blocks)

    # --- OCR quality on matched text blocks (inline math masked on both sides)
    ce = cc = we = wc = 0
    for gi, pi in m:
        g = g_blocks[gi]
        if g["type"] == "text" and pi is not None:
            e, n = cer(mask_math(g["text"]), mask_math(p_blocks[pi]["source_text"]))
            ce += e; cc += n
            e, n = wer(mask_math(g["text"]), mask_math(p_blocks[pi]["source_text"]))
            we += e; wc += n
    # page-level CER: full GT text (in GT order) vs full predicted text (in predicted
    # order) — also penalises missing blocks and wrong order.
    gt_text = " ".join(mask_math(b["text"]) for b in g_blocks if b["type"] == "text")
    pr_text = " ".join(mask_math(b["source_text"]) for b in p_blocks if b["type"] == "text")
    pe, pn = cer(gt_text, pr_text)

    # --- formulas (display): normalized exact match on matched, recall over all GT
    eq_gt = [(gi, pi) for gi, pi in m if g_blocks[gi]["type"] == "equation"]
    eq_exact = [normalize_latex(g_blocks[gi]["latex"]) == normalize_latex(p_blocks[pi]["latex"])
                for gi, pi in eq_gt if pi is not None]
    # inline math (inside text) exact match by multiset
    inl_gt = [normalize_latex(x) for b in g_blocks if b["type"] == "text" for x in
              [next(g for g in mm.groups() if g is not None) for mm in INLINE_MATH_RE.finditer(b["text"])]]
    inl_pr = [normalize_latex(x) for b in p_blocks if b["type"] == "text" for x in b.get("inline_math", [])]
    pool = list(inl_pr)
    inl_hit = 0
    for x in inl_gt:
        if x in pool:
            pool.remove(x); inl_hit += 1

    # --- figures
    fig = [(gi, pi) for gi, pi in m if g_blocks[gi]["type"] == "graph"]
    fig_hit = sum(pi is not None for _gi, pi in fig)

    # --- reading order over matched blocks (pairwise agreement)
    matched = [(gi, pi) for gi, pi in m if pi is not None]
    pairs_ok = pairs_total = 0
    for a in range(len(matched)):
        for b in range(a + 1, len(matched)):
            pairs_total += 1
            pairs_ok += (matched[a][1] < matched[b][1]) == (matched[a][0] < matched[b][0])

    found = sum(pi is not None for _gi, pi in m)
    return {
        "doc_id": gt.get("doc_id"),
        "gt_blocks": len(g_blocks), "pred_blocks": len(p_blocks), "matched_blocks": found,
        "block_recall": found / len(g_blocks) if g_blocks else None,
        "cer_matched": ce / cc if cc else None, "cer_chars": cc,
        "wer_matched": we / wc if wc else None, "wer_words": wc,
        "cer_page": pe / pn if pn else None, "page_chars": pn,
        "formula_display_n": len(eq_gt),
        "formula_display_recall": (sum(pi is not None for _g, pi in eq_gt) / len(eq_gt)) if eq_gt else None,
        "formula_exact_match": (sum(eq_exact) / len(eq_exact)) if eq_exact else None,
        "formula_exact_n": len(eq_exact),
        "inline_math_n": len(inl_gt),
        "inline_math_recall_exact": inl_hit / len(inl_gt) if inl_gt else None,
        "figure_n": len(fig), "figure_retention": fig_hit / len(fig) if fig else None,
        "reading_order_pairwise": pairs_ok / pairs_total if pairs_total else None,
        "reading_order_pairs": pairs_total,
        "unmatched_gt": [g_blocks[gi]["order"] for gi, pi in m if pi is None],
    }


_WORD = re.compile(r"[A-Za-z]{3,}")


def word_recall_precision(ref_words: list[str], result: dict) -> dict:
    """Order-insensitive bag-of-words match on alphabetic words (>=3 letters), case-folded.
    For real pages whose only reference is an (approximate) PDF text layer."""
    from collections import Counter
    ref = Counter(w.lower() for t in ref_words for w in _WORD.findall(t))
    hyp = Counter(w.lower() for b in result["blocks"] if b["type"] == "text"
                  for w in _WORD.findall(mask_math(b["source_text"])))
    inter = sum((ref & hyp).values())
    return {"ref_words": sum(ref.values()), "hyp_words": sum(hyp.values()),
            "word_recall": inter / sum(ref.values()) if ref else None,
            "word_precision": inter / sum(hyp.values()) if hyp else None}


def aggregate(pages: list[dict]) -> dict:
    def wavg(key, wkey):
        num = sum(p[key] * p[wkey] for p in pages if p.get(key) is not None and p.get(wkey))
        den = sum(p[wkey] for p in pages if p.get(key) is not None and p.get(wkey))
        return (num / den, den) if den else (None, 0)

    out = {"pages": len(pages)}
    for key, w in [("cer_matched", "cer_chars"), ("wer_matched", "wer_words"), ("cer_page", "page_chars"),
                   ("formula_exact_match", "formula_exact_n"), ("formula_display_recall", "formula_display_n"),
                   ("inline_math_recall_exact", "inline_math_n"), ("figure_retention", "figure_n"),
                   ("reading_order_pairwise", "reading_order_pairs"), ("block_recall", "gt_blocks")]:
        v, n = wavg(key, w)
        out[key] = v
        out[key + "__n"] = n
    return out
