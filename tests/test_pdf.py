"""Multi-page PDF upload and the translated, layout-preserving PDF download."""
import io

import pytest

from techdoc_api import pdfjobs
from tests.test_api import make_client
from tests.test_core import page_img
from tests.test_ml_engine import _local


def pdf_bytes(n: int) -> bytes:
    pages = [page_img().convert("RGB") for _ in range(n)]
    buf = io.BytesIO()
    pages[0].save(buf, "PDF", save_all=True, append_images=pages[1:], resolution=150)
    return buf.getvalue()


def upload_pdf(c, data, name="paper.pdf"):
    return c.post("/api/v1/translate-pdf", files={"file": (name, data, "application/pdf")})


def has_browser() -> bool:
    try:
        pdfjobs.find_browser()
        return True
    except RuntimeError:
        return False


def test_split_pdf_renders_every_page_in_order():
    pages = pdfjobs.split_pdf(pdf_bytes(3), max_pages=5)
    assert len(pages) == 3
    for p in pages:  # 400x600 px at 150 dpi = 192x288 pt, rendered at RENDER_DPI
        assert p["png"].startswith(b"\x89PNG") and (p["width_pt"], p["height_pt"]) == (192.0, 288.0)
        assert abs(p["width_px"] - 192 * pdfjobs.RENDER_DPI / 72) <= 1
    with pytest.raises(pdfjobs.PdfError, match="limit is 2"):
        pdfjobs.split_pdf(pdf_bytes(3), max_pages=2)
    with pytest.raises(pdfjobs.PdfError):
        pdfjobs.split_pdf(b"%PDF-1.7 broken", max_pages=5)


def test_pdf_upload_rejects_non_pdf_and_too_many_pages(tmp_path):
    app, client = make_client(tmp_path, [_local(tmp_path)], max_pdf_pages=2)
    with client as c:
        assert upload_pdf(c, b"\x89PNG not a pdf").status_code == 415
        r = upload_pdf(c, pdf_bytes(3))
        assert r.status_code == 400 and "limit is 2" in r.json()["detail"]
        assert c.get("/api/v1/pdf-jobs/" + "f" * 32).status_code == 404
        assert c.get("/api/v1/pdf-jobs/../etc").status_code == 404


@pytest.mark.skipif(not has_browser(), reason="needs Chrome/Edge to print the PDF")
def test_pdf_job_lifecycle_and_translated_pdf(tmp_path):
    import pypdfium2 as pdfium
    app, client = make_client(tmp_path, [_local(tmp_path)])
    with client as c:
        r = upload_pdf(c, pdf_bytes(2), name="My paper.pdf")
        assert r.status_code == 202, r.text
        job = r.json()
        assert [p["page"] for p in job["pages"]] == [1, 2]
        st = c.get(job["status_url"]).json()
        assert st["status"] == "processing" and st["pages_finished"] == 0 and not st["download_ready"]
        assert c.get(job["download_url"]).status_code == 409
        # each page is an ordinary task: the per-page views keep working
        assert c.get(f"/api/v1/status/{job['pages'][0]['task_id']}").json()["filename"] == "My paper - page 1.png"
        w = app.state.runtime["worker"]
        assert w.process_one() and w.process_one()
        st = c.get(job["status_url"]).json()
        assert st["pages_translated"] == 2 and st["download_ready"] and st["status"] in ("completed", "partial")
        d = c.get(job["download_url"])
        assert d.status_code == 200 and d.headers["content-type"] == "application/pdf"
        assert "My%20paper.hi.pdf" in d.headers["content-disposition"]
        out = pdfium.PdfDocument(d.content)
        try:
            assert len(out) == 2
            w_pt, h_pt = out[0].get_size()
            src = pdfjobs.split_pdf(pdf_bytes(1), 1)[0]
            assert abs(w_pt - src["width_pt"]) < 1 and abs(h_pt - src["height_pt"]) < 1  # same physical size
        finally:
            out.close()


def _tb(bid, bbox, src, hi, subtype="text", method="masked"):
    return {"block_id": bid, "type": "text", "bbox": bbox, "subtype": subtype, "source_text": src,
            "translated_text": hi, "translation_method": method, "warnings": []}


def test_overlay_keeps_original_print_where_nothing_useful_was_translated():
    doc = {"image_width": 1000, "image_height": 1000, "blocks": [
        _tb("h", [10, 10, 200, 30], "SHADEROUS", "छाया", subtype="header"),
        _tb("n", [900, 10, 920, 30], "3", "3", subtype="number", method="copied"),
        _tb("e", [10, 40, 400, 60], "a@b.com https://x.org", "a@b.com https://x.org"),
        _tb("t", [10, 100, 600, 120], "1. Entity Resolution", "1. इकाई समाधान", subtype="paragraph_title"),
        _tb("p", [10, 110, 900, 300], "• Built a matcher for $x^2$ data", "एक मिलानकर्ता बनाया"),
        {"block_id": "q", "type": "equation", "bbox": [10, 400, 500, 450], "latex": "x"},
    ]}
    boxes = {b["block_id"]: b for b in pdfjobs.overlay_boxes(doc)}
    assert set(boxes) == {"h", "n", "e", "t", "p"}  # text blocks only
    assert not boxes["h"]["covered"] and boxes["h"]["keep_reason"] == "page header, footer or number"
    assert not boxes["n"]["covered"] and not boxes["e"]["covered"]
    assert boxes["e"]["keep_reason"] == "nothing to translate"
    assert boxes["t"]["covered"] and boxes["t"]["kind"] == "heading" and boxes["p"]["kind"] == "body"
    assert boxes["p"]["text"] == "• एक मिलानकर्ता बनाया"  # the bullet the model dropped is restored
    assert "$" not in boxes["p"]["measure_text"]  # LaTeX source does not inflate the size estimate
    # the paragraph box overlapped the title; it now starts below it
    assert boxes["p"]["y0"] == boxes["t"]["y1"] == 120 + pdfjobs.PAD
    # a person's correction is printed even where the rules would keep the original
    edited = {b["block_id"]: b for b in pdfjobs.overlay_boxes(doc, {"h"})}
    assert edited["h"]["covered"] and edited["h"]["edited"]


def test_block_edits_layout_and_pdf_invalidation(tmp_path):
    app, client = make_client(tmp_path, [_local(tmp_path)])
    with client as c:
        job = upload_pdf(c, pdf_bytes(1)).json()
        assert app.state.runtime["worker"].process_one()
        tid = job["pages"][0]["task_id"]
        lay = c.get(f"/api/v1/results/{tid}/layout").json()
        assert lay["width"] > 0 and lay["image_url"].startswith(f"/api/v1/results/{tid}/assets/")
        assert lay["background"].startswith("#") and lay["boxes"]
        box = next(b for b in lay["boxes"] if b["covered"])
        bid, machine = box["block_id"], box["machine_text"]

        pdf = app.state.runtime["pdfjobs"].pdf_path(job["job_id"])
        pdf.write_bytes(b"%PDF-1.7 stale")  # a PDF built before the edit
        r = c.put(f"/api/v1/results/{tid}/blocks/{bid}", json={"translated_text": "  सुधारा गया अनुवाद  "})
        assert r.status_code == 200 and r.json() == {"block_id": bid, "translated_text": "सुधारा गया अनुवाद", "edited": True}
        assert not pdf.exists()  # rebuilt with the correction on the next download

        res = c.get(f"/api/v1/results/{tid}").json()
        blk = next(b for b in res["document"]["blocks"] if b["block_id"] == bid)
        assert blk["translated_text"] == "सुधारा गया अनुवाद"
        assert res["edits"][bid]["machine_text"] == machine and res["edits"][bid]["text"] == "सुधारा गया अनुवाद"
        lay = c.get(f"/api/v1/results/{tid}/layout").json()
        box = next(b for b in lay["boxes"] if b["block_id"] == bid)
        assert box["edited"] and box["text"].endswith("सुधारा गया अनुवाद") and box["machine_text"] == machine

        # identical to the machine text, or null: no correction is kept
        r = c.put(f"/api/v1/results/{tid}/blocks/{bid}", json={"translated_text": machine})
        assert r.json()["edited"] is False and c.get(f"/api/v1/results/{tid}").json()["edits"] == {}
        assert c.put(f"/api/v1/results/{tid}/blocks/{bid}", json={"translated_text": None}).json()["edited"] is False

        assert c.put(f"/api/v1/results/{tid}/blocks/nope", json={"translated_text": "x"}).status_code == 404
        assert c.put(f"/api/v1/results/{tid}/blocks/{bid}", json={"translated_text": "x" * 5001}).status_code == 422
        assert c.get(f"/api/v1/results/{'f' * 32}/layout").status_code == 404
