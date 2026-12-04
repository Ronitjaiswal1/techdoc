"""Regression tests on *recorded real model output* (no models are loaded here).

tests/fixtures/recorded/<page>/raw.json is the unmodified PP-StructureV3 output saved by a Kaggle run
(parser v5 for the 8 sample pages; the batch-mode parser run for the held-out page).  Replaying our own
post-processing (layout.build_blocks: block typing, reading order, equation numbers, crops) on it must
keep meeting the accuracy targets against exact ground truth, keep crops intact, and reproduce what the
run recorded (expected.json).  A change in our code that degrades real-page parsing fails here.
"""
import json
from pathlib import Path

import pytest
from PIL import Image

from techdoc import layout, metrics, pipeline, schema

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "recorded"
INPUT_DIRS = [ROOT / "samples" / d for d in ("synthetic", "real", "holdout")]
PAGES = sorted(p.name for p in FIX.iterdir() if p.is_dir())
GT_PAGES = [p for p in PAGES if p.startswith("syn_")]
REAL_PAGES = [p for p in PAGES if p.startswith("arxiv_")]


def _input(name: str) -> Path:
    return next(d / f"{name}.png" for d in INPUT_DIRS if (d / f"{name}.png").is_file())


def replay(name: str, out: Path) -> tuple[dict, float]:
    img, scale = pipeline.preprocess(_input(name), 1400)
    raw = json.loads((FIX / name / "raw.json").read_text(encoding="utf-8"))
    blocks, warns, _ = layout.build_blocks(raw, img, out, order_strategy="parser")
    doc = dict(task_id=name, status="processing", stage="parsed", image_width=img.width, image_height=img.height,
               source_asset="original.png", metrics={}, model_versions={}, blocks=blocks, warnings=warns)
    schema.validate_document(doc)
    return doc, scale


@pytest.fixture(scope="module")
def replays(tmp_path_factory):
    out = {}
    for name in PAGES:
        d = tmp_path_factory.mktemp(name)
        out[name] = (*replay(name, d), d)
    return out


def _gt(name: str, scale: float) -> dict:
    gt = json.loads(next(d / f"{name}.gt.json" for d in INPUT_DIRS if (d / f"{name}.gt.json").is_file())
                    .read_text(encoding="utf-8"))
    for b in gt["blocks"]:
        b["bbox"] = [round(v * scale) for v in b["bbox"]]
    return gt


def test_fixtures_present():
    assert len(GT_PAGES) == 5 and len(REAL_PAGES) == 4, PAGES


@pytest.mark.parametrize("name", PAGES)
def test_replay_reproduces_recorded_blocks(replays, name):
    """Same block types, reading order and boxes as the Kaggle run recorded."""
    doc, _, _ = replays[name]
    exp = json.loads((FIX / name / "expected.json").read_text(encoding="utf-8"))
    assert (doc["image_width"], doc["image_height"]) == (exp["image_width"], exp["image_height"])
    got = [{"type": b["type"], "order": b["order"], "bbox": b["bbox"]} for b in sorted(doc["blocks"], key=lambda b: b["order"])]
    assert got == sorted(exp["blocks"], key=lambda b: b["order"])


@pytest.mark.parametrize("name", GT_PAGES)
def test_ground_truth_targets_on_real_ocr(replays, name):
    """OCR, formula recognition, reading order and figure retention vs exact ground truth (per page)."""
    doc, scale, _ = replays[name]
    ev = metrics.evaluate_page(_gt(name, scale), doc)
    assert ev["block_recall"] == 1.0, ev.get("unmatched_gt")
    assert ev["cer_page"] <= 0.05, ev["cer_page"]                       # per-page sanity; target is set-level
    assert ev["reading_order_pairwise"] >= 0.95                          # reading-order target
    assert ev["figure_retention"] == 1.0                                 # every figure kept
    assert ev["formula_display_recall"] == 1.0                           # every display formula found


def test_cer_aggregate_meets_target(replays):
    """Character error rate over all GT pages (target <= 3 %; one dense exam page is ~3.2 % on its own)."""
    err = chars = 0
    for name in GT_PAGES:
        doc, scale, _ = replays[name]
        ev = metrics.evaluate_page(_gt(name, scale), doc)
        err += ev["cer_page"] * ev["page_chars"]
        chars += ev["page_chars"]
    assert chars > 2500 and err / chars <= 0.03, (err / chars, chars)


def test_formula_exact_match_aggregate(replays):
    """Normalized exact match of display LaTeX over all GT pages (target >= 85 %)."""
    hit = n = 0
    for name in GT_PAGES:
        doc, scale, _ = replays[name]
        ev = metrics.evaluate_page(_gt(name, scale), doc)
        hit += round(ev["formula_exact_match"] * ev["formula_exact_n"])
        n += ev["formula_exact_n"]
    assert n >= 10 and hit / n >= 0.85, (hit, n)


@pytest.mark.parametrize("name", REAL_PAGES)
def test_real_pages_word_recall_against_pdf_text_layer(replays, name):
    doc, _, _ = replays[name]
    ref = json.loads((ROOT / "samples" / "real" / f"{name}.ref.json").read_text(encoding="utf-8"))["words"]
    r = metrics.word_recall_precision(ref, doc)
    assert r["word_recall"] >= 0.90 and r["word_precision"] >= 0.95, r


@pytest.mark.parametrize("name", PAGES)
def test_crop_integrity(replays, name):
    """Every block has a decodable crop that covers its bounding box (+ padding, clipped to the page).
    An equation's verification crop deliberately also covers its equation number (layout.py), so it may
    be wider than the formula box but never shorter or narrower."""
    doc, _, out = replays[name]
    for b in doc["blocks"]:
        p = out / b["source_asset"]
        assert p.is_file(), b["source_asset"]
        with Image.open(p) as im:
            im.load()
            x0, y0, x1, y1 = b["bbox"]
            assert im.width >= x1 - x0 and im.height >= y1 - y0, (b["block_id"], im.size, b["bbox"])
            if not (b["type"] == "equation" and b.get("equation_number")):
                assert im.width <= x1 - x0 + 8 + 1 and im.height <= y1 - y0 + 8 + 1


@pytest.mark.parametrize("name", GT_PAGES)
def test_math_and_numbers_preserved_through_translation_path(replays, name):
    """On real OCR text, the protection layer round-trips every math span and number through a model
    that drops nothing (identity translator): masking/unmasking must be lossless."""
    from techdoc import translation
    doc, _, _ = replays[name]
    for b in doc["blocks"]:
        if b["type"] != "text":
            continue
        r = translation.translate_text(b["source_text"], lambda batch: list(batch), style="url")
        assert r.checks["protected_lost"] == 0, (b["block_id"], r.checks)
        assert r.checks["numbers_missing"] == [], (b["block_id"], r.checks)
