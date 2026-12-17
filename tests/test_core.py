import json
import re
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError

from techdoc import layout, metrics, protect, reconstruct, schema
from techdoc.translation import IndicTrans2Translator, TruncationError, prefetching_batch, translate_document

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures"


# ----------------------------------------------------------------------------- helpers
def fake_raw():
    """Minimal PP-StructureV3-shaped result (keys per PaddleX result_v2.py)."""
    return {"res": {
        "width": 400, "height": 600,
        "parsing_res_list": [
            {"block_label": "paragraph_title", "block_content": "Newton's Second Law", "block_bbox": [20, 20, 300, 50], "block_id": 0, "block_order": 1},
            {"block_label": "text", "block_content": "A mass of 5 kg has $a=2$ m/s.", "block_bbox": [20, 60, 380, 120], "block_id": 1, "block_order": 2},
            {"block_label": "formula", "block_content": "F = m a", "block_bbox": [120, 130, 260, 170], "block_id": 2, "block_order": None},
            {"block_label": "formula_number", "block_content": "(1)", "block_bbox": [350, 135, 385, 165], "block_id": 3, "block_order": None},
            {"block_label": "image", "block_content": "", "block_bbox": [50, 200, 350, 450], "block_id": 4, "block_order": None},
            {"block_label": "figure_title", "block_content": "Figure 1: Force.", "block_bbox": [100, 460, 300, 485], "block_id": 5, "block_order": 3},
        ],
        "overall_ocr_res": {"rec_texts": ["Newton's Second Law", "A mass of 5 kg", "stray footer text"],
                            "rec_boxes": [[22, 22, 290, 48], [22, 62, 300, 90], [20, 560, 200, 590]],
                            "rec_scores": [0.99, 0.97, 0.95]},
    }}


def page_img():
    from PIL import ImageDraw
    im = Image.new("RGB", (400, 600), "white")
    d = ImageDraw.Draw(im)
    for y in range(0, 600, 9):
        d.line([(0, y), (400, y)], fill="black")  # non-blank everywhere
    return im


def build(tmp_path):
    blocks, warns, diag = layout.build_blocks(fake_raw(), page_img(), tmp_path)
    doc = dict(task_id="t", status="processing", stage="parsed", image_width=400, image_height=600,
               source_asset="original.png", metrics={}, blocks=blocks, warnings=warns)
    page_img().save(tmp_path / "original.png")
    return doc, diag


# ----------------------------------------------------------------------------- layout
def test_build_blocks_types_order_and_numbers(tmp_path):
    doc, diag = build(tmp_path)
    types = [(b["type"], b["subtype"]) for b in doc["blocks"]]
    assert types == [("text", "paragraph_title"), ("text", "text"), ("equation", "formula"),
                     ("graph", "image"), ("text", "figure_title")]
    eq = doc["blocks"][2]
    assert eq["latex"] == "F = m a" and eq["equation_number"] == "1"
    assert eq["bbox"] == [120, 130, 260, 170]
    assert doc["blocks"][1]["inline_math"] == ["a=2"]
    assert doc["blocks"][3]["caption_block_id"] == doc["blocks"][4]["block_id"]
    assert all((tmp_path / b["source_asset"]).is_file() for b in doc["blocks"])
    schema.validate_document(doc)


def test_uncovered_ocr_lines_reported(tmp_path):
    doc, diag = build(tmp_path)
    assert diag["ocr_lines_uncovered"] == 1
    assert any("stray footer text" in w for w in doc["warnings"])


def test_duplicate_and_degenerate_rows_dropped(tmp_path):
    raw = fake_raw()
    rows = raw["res"]["parsing_res_list"]
    rows.append(dict(rows[1]))  # exact duplicate
    rows.append({"block_label": "text", "block_content": "x", "block_bbox": [5, 5, 5, 40]})
    blocks, warns, _ = layout.build_blocks(raw, page_img(), tmp_path)
    assert len(blocks) == 5
    assert any("duplicate" in w for w in warns) and any("degenerate" in w for w in warns)


def test_strip_delimiters():
    assert layout.strip_math_delimiters("$$\nx^2\n$$") == "x^2"
    assert layout.strip_math_delimiters("\\[a+b\\]") == "a+b"
    assert layout.strip_math_delimiters("a$b") == "a$b"


def test_column_order_two_columns():
    W = 1000
    # spanning title, left col (2 blocks), right col (2 blocks) interleaved in y
    b = [[50, 10, 950, 60], [520, 100, 950, 200], [50, 100, 480, 200], [50, 220, 480, 300], [520, 210, 950, 260]]
    order = layout.column_aware_order(b, W)
    assert order == [0, 2, 3, 1, 4]
    assert layout.pairwise_order_agreement([0, 1, 2], [0, 1, 2]) == 1.0
    assert layout.pairwise_order_agreement([0, 1, 2], [2, 1, 0]) == 0.0


# ----------------------------------------------------------------------------- protection
def echo_translator(prefix="हिंदी "):
    """Fake translator: keeps placeholders, adds Devanagari so script checks pass."""
    return lambda batch: [prefix + s for s in batch]


def test_protected_spans_survive_masked_path():
    src = r"If $x^2+y^2=r^2$ is a circle of radius 5 cm, see [3] and http://a.org/x."
    r = protect.translate_text(src, echo_translator())
    assert r.method == "masked"
    for piece in ["$x^2+y^2=r^2$", "5 cm", "[3]", "http://a.org/x"]:
        assert piece in r.text
    assert r.checks["protected_lost"] == 0


def test_spanwise_fallback_when_model_drops_placeholder():
    def lossy(batch):
        return ["हिंदी " + re.sub(r"https://p\d+\.x", "", s) for s in batch]
    src = r"The value $E=mc^2$ is famous."
    r = protect.translate_text(src, lossy)
    assert r.method == "spanwise"
    assert "$E=mc^2$" in r.text
    assert any("span-wise" in w for w in r.warnings)


def test_number_change_is_flagged():
    src = "The trolley has a mass of 25 units and moves 7 metres."
    r = protect.translate_text(src, lambda b: ["हिंदी 52 इकाई 7" for _ in b])
    assert any("number" in w for w in r.warnings)


def test_pure_math_is_copied():
    r = protect.translate_text("$a+b=c$", echo_translator())
    assert r.method == "copied" and r.text == "$a+b=c$"


def test_translation_exception_becomes_failed():
    def boom(batch):
        raise RuntimeError("cuda oom")
    r = protect.translate_text("Plain sentence here.", boom)
    assert r.method == "failed" and r.text is None


def test_sentence_split_respects_abbreviations():
    s = protect.split_sentences("See Fig. 2 for details. The value is 3.5 m. Next sentence e.g. here.")
    assert s == ["See Fig. 2 for details.", "The value is 3.5 m.", "Next sentence e.g. here."]


def test_chunk_long_never_truncates():
    words = " ".join(f"w{i}" for i in range(150))
    chunks = protect.chunk_long(words, 60)
    assert " ".join(chunks).split() == words.split()


def test_repetition_detector():
    assert protect.has_repetition("a b c d a b c d a b c d")
    assert not protect.has_repetition("a b c d e f g h")


def test_glossary_soft_check():
    issues = protect.glossary_check("The force is large.", "यह बड़ा है", {"force": ["बल"]})
    assert issues


# ----------------------------------------------------------------------------- schema
def test_schema_rejects_bad_order_and_unknown_keys(tmp_path):
    doc, _ = build(tmp_path)
    bad = json.loads(json.dumps(doc))
    bad["blocks"][0]["order"] = 7
    with pytest.raises(ValidationError):
        schema.validate_document(bad)
    bad = json.loads(json.dumps(doc))
    bad["blocks"][0]["mystery"] = 1
    with pytest.raises(ValidationError):
        schema.validate_document(bad)


def test_completed_requires_translation_and_no_warnings(tmp_path):
    doc, _ = build(tmp_path)
    doc["warnings"] = []
    for b in doc["blocks"]:
        b["warnings"] = []
    doc.update(status="completed", stage="translated")
    with pytest.raises(ValidationError):
        schema.validate_document(doc)
    for b in doc["blocks"]:
        if b["type"] == "text":
            b["translated_text"] = "हिंदी"
    schema.validate_document(doc)


# ----------------------------------------------------------------------------- end-to-end (mock translator)
def test_end_to_end_mock(tmp_path):
    doc, _ = build(tmp_path)
    translate_document(doc, echo_translator())
    doc["stage"] = "reconstructed"
    doc["status"] = schema.decide_status(doc)
    schema.validate_document(doc)
    info = reconstruct.write_outputs(doc, tmp_path)
    assert info["missing_assets"] == []
    html = (tmp_path / "document.html").read_text(encoding="utf-8")
    assert 'data-latex="F = m a"' in html and 'data-latex="a=2"' in html
    assert "Content-Security-Policy" in html
    md = (tmp_path / "document.md").read_text(encoding="utf-8")
    assert "$$\nF = m a \\tag{1}\n$$" in md
    # order in md follows block order
    assert md.index("Newton") < md.index("F = m a") < md.index("assets/b004.png")


def test_batch_truncation_retries_only_the_cut_off_rows():
    tr = object.__new__(IndicTrans2Translator)  # engine logic only; no model weights
    tr.batch_size, tr.calls, tr.sentences = 8, 0, 0
    singles = []

    def gen(batch):
        if len(batch) > 1:  # in a batch, "loop" runs to max_new_tokens; the rest finish
            raise TruncationError("hit max", partial=[None if s in ("loop", "really long") else "hi " + s for s in batch])
        singles.append(batch[0])
        if batch[0] == "really long":
            raise TruncationError("hit max", partial=[None])
        return ["hi " + batch[0]]
    tr._generate = gen
    assert tr.translate_batch(["a", "loop", "b"]) == ["hi a", "hi loop", "hi b"]
    assert singles == ["loop"]
    with pytest.raises(TruncationError):  # a sentence that is cut off on its own still fails
        tr.translate_batch(["a", "really long"])

    def too_long_input(batch):  # an input-length error has no partial result: every row is redone alone
        if len(batch) > 1:
            raise TruncationError("input too long")
        return ["hi " + batch[0]]
    tr._generate = too_long_input
    assert tr.translate_batch(["a", "b"]) == ["hi a", "hi b"]


def test_prefetching_batch_matches_per_block_translation_in_fewer_calls():
    texts = ["Newton's law says $F=ma$ for a mass of 5 kg.", "See [3] and http://a.org/x for details.",
             "Short title", "Newton's law says $F=ma$ for a mass of 5 kg.", "$x^2$", "The value $E=mc^2$ is famous."]

    def page():
        return {"blocks": [{"type": "text", "block_id": f"b{i}", "source_text": t, "warnings": []}
                           for i, t in enumerate(texts)] + [{"type": "equation", "block_id": "e", "latex": "a"}]}

    def counting(fn):
        calls = []
        def tb(batch):
            calls.append(list(batch))
            return fn(batch)
        return tb, calls

    def lossy(batch):  # drops the $E=mc^2$ placeholder -> that block takes the span-wise fallback
        return ["हिंदी " + (re.sub(r"https://p\d+\.x", "", s) if "famous" in s else s) for s in batch]

    plain, plain_calls = counting(lossy)
    ref = page()
    ref_details = translate_document(ref, plain)
    fast, fast_calls = counting(lossy)
    got = page()
    batch = prefetching_batch(got, fast, batch_size=16)
    assert batch.prefetched == 0  # nothing runs until the first call (inside the caller's timer)
    got_details = translate_document(got, batch)
    keys = ("translated_text", "translation_method", "warnings")
    assert [{k: b.get(k) for k in keys} for b in got["blocks"]] == [{k: b.get(k) for k in keys} for b in ref["blocks"]]
    assert got_details == ref_details
    assert any(b.get("translation_method") == "spanwise" for b in got["blocks"])
    assert len(fast_calls) < len(plain_calls)
    assert len(fast_calls[0]) == batch.prefetched == len(set(fast_calls[0]))  # one de-duplicated batch

    def broken(batch):
        raise RuntimeError("cuda out of memory")
    failed = page()
    translate_document(failed, prefetching_batch(failed, broken))
    assert all(b["translation_method"] == "failed" for b in failed["blocks"]
               if b["type"] == "text" and b["source_text"] != "$x^2$")


# ----------------------------------------------------------------------------- metrics
def test_metrics_basic():
    assert metrics.cer("abcd", "abed") == (1, 4)
    assert metrics.normalize_latex(r"\frac{1}{2} m v^{2}") == metrics.normalize_latex(r"\frac12mv^2".replace("12", "{1}{2}"))
    assert metrics.normalize_latex(r"\left( x \right)") == "(x)"
    assert metrics.braces_balanced("{a}{b}") and not metrics.braces_balanced("{a}}")


def test_evaluate_page_perfect_prediction():
    gt = json.loads((ROOT / "samples/synthetic/syn_physics_newton.gt.json").read_text(encoding="utf-8"))
    pred = {"blocks": []}
    for b in gt["blocks"]:
        p = {"type": b["type"], "bbox": b["bbox"], "order": b["order"]}
        if b["type"] == "text":
            p["source_text"] = b["text"]
            p["inline_math"] = layout.find_inline_math(b["text"])
        elif b["type"] == "equation":
            p["latex"] = b["latex"]
        pred["blocks"].append(p)
    r = metrics.evaluate_page(gt, pred)
    assert r["cer_page"] == 0 and r["formula_exact_match"] == 1 and r["figure_retention"] == 1
    assert r["reading_order_pairwise"] == 1 and r["block_recall"] == 1


def test_synthetic_gt_is_consistent():
    for f in (ROOT / "samples/synthetic").glob("*.gt.json"):
        gt = json.loads(f.read_text(encoding="utf-8"))
        assert [b["order"] for b in gt["blocks"]] == list(range(1, len(gt["blocks"]) + 1))
        assert (f.parent / gt["image"]).is_file()


def test_equation_bbox_not_widened_by_number(tmp_path):
    # regression (parser v2): widening the bbox to the right-margin number broke the
    # source mapping and made 5/8 correct equations unmatchable in evaluation.
    doc, _ = build(tmp_path)
    eq = doc["blocks"][2]
    assert eq["bbox"] == [120, 130, 260, 170]
    crop = Image.open(tmp_path / eq["source_asset"])
    assert crop.width > 260 - 120 + 8  # the verification crop still includes the number


def test_single_letter_variables_protected():
    spans = protect.find_protected("a body of mass m moving with speed v has energy E, see the x-axis, e.g. here and A or I.")
    vars_ = [s.text for s in spans if s.kind == "variable"]
    assert vars_ == ["m", "v", "E"]


def test_attached_equation_number_counts_as_covered(tmp_path):
    # regression (parser v4): after the bbox fix, "(1)" OCR lines were reported as missing content
    raw = fake_raw()
    raw["res"]["overall_ocr_res"]["rec_texts"].append("(1)")
    raw["res"]["overall_ocr_res"]["rec_boxes"].append([352, 138, 383, 162])
    raw["res"]["overall_ocr_res"]["rec_scores"].append(0.99)
    _, warns, diag = layout.build_blocks(raw, page_img(), tmp_path)
    assert diag["ocr_lines_uncovered"] == 1  # only the genuine stray footer line


def test_latex_normalization_drops_symbol_spacing_commands():
    # regression (parser v4): "\," before a letter survived normalization
    assert metrics.normalize_latex(r"\int_{0}^{1} x^{2}\,dx") == metrics.normalize_latex(r"\int_{0}^{1}x^{2}dx")
    assert metrics.normalize_latex(r"a \leftarrow b") != metrics.normalize_latex(r"a ( b")  # \left prefix untouched


def test_column_order_ignores_page_furniture():
    # regression (parser v4, arxiv_physics_2col_eq_p3): a narrow running header and a
    # top-right page number were treated as column content -> false disagreement warning
    W = 1275
    b = [[580, 90, 690, 108], [1158, 92, 1168, 106],          # header, page number
         [100, 135, 607, 310], [100, 318, 607, 495],          # left column
         [660, 135, 1170, 180], [660, 188, 1170, 310]]        # right column
    labels = ["header", "number", "text", "text", "text", "text"]
    assert layout.column_aware_order(b, W, labels) == [0, 1, 2, 3, 4, 5]


def test_compound_units_protected():
    # regression (translation run): "1000 kg/m³" was protected only as "1000 kg"; the model
    # turned "/m³" into "/m 3"
    texts = [s.text for s in protect.find_protected("density 1000 kg/m³ and g = 9.8 m/s² and 3 N·m")]
    assert "1000 kg/m³" in texts and "9.8 m/s²" in texts and "3 N·m" in texts


def test_symbol_loss_flagged():
    w, checks = protect.verify_translation("area is 4 units² here", "क्षेत्र 4 units 2 है", [])
    assert checks["symbols_missing"] == ["²"] and any("symbol" in x for x in w)


def test_intervals_and_section_numbers_protected():
    # regression (reconstruction v1, real pages): "[0, 1)" -> "[0,1]", "[8, 4.2]" -> "[8,2]",
    # "2.3" -> "2. 3", "Sections 4.3, 4.4" -> "4.3,4"
    src = "On [0, 1) the factor (compare [8, 4.2]); see Sections 4.3, 4.4 and 8.1. 2.3 Newton's law (2014, 2016)."
    by = {s.text: s.kind for s in protect.find_protected(src)}
    for t in ["[0, 1)", "[8, 4.2]", "(2014, 2016)"]:
        assert by.get(t) == "interval", (t, by)
    for t in ["4.3", "4.4", "8.1", "2.3"]:
        assert by.get(t) == "number", (t, by)
    # quantities keep precedence over bare decimals
    assert dict((s.text, s.kind) for s in protect.find_protected("g is 9.8 m/s² here"))["9.8 m/s²"] == "quantity"


def test_variable_loss_not_counted_from_letters_in_words():
    # regression (reconstruction v1): str.count("s") counted every letter s of the English
    # source, flagging variables as lost although the Hindi kept them
    src = "the area gives the displacement s of the trolley."
    spans = protect.find_protected(src)
    _, checks = protect.verify_translation(src, "क्षेत्र ट्रॉली का विस्थापन s देता है।", spans)
    assert checks["protected_lost"] == 0
    _, checks = protect.verify_translation(src, "क्षेत्र ट्रॉली का विस्थापन देता है।", spans)
    assert checks["protected_lost"] == 1


def test_variable_inside_math_does_not_mask_loss_or_leak_latex_words():
    src = r"any influencer v selects $\operatorname{b}_{v}=(\operatorname{b}_{v}(c_{1}),\ldots)$ here"
    spans = protect.find_protected(src)
    math = [s.text for s in spans if s.kind == "math"][0]
    _, checks = protect.verify_translation(src, f"कोई भी इन्फ्लुएंसर {math} चुनता है", spans)
    assert checks["protected_lost"] == 1                       # the standalone v is gone
    assert not any("operatorname" in w for w in checks["untranslated_latin_words"])


def test_number_check_separates_comma_lists():
    assert protect.numbers_in("(2014,2016)") == ["2014", "2016"]
    assert protect.numbers_in("1,000,000 cells") == ["1000000"]
