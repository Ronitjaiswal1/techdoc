"""The Pages demo replays recorded results; they must be the real pipeline outputs, complete and unaltered."""
import hashlib
import json
from pathlib import Path

from techdoc.schema import DocumentResult

ROOT = Path(__file__).resolve().parents[1]
REC = ROOT / "pages-demo" / "recorded"


def _index():
    return json.loads((REC / "index.json").read_text(encoding="utf-8"))


def test_index_lists_only_openly_licensed_pages():
    pages = _index()["pages"]
    assert len(pages) == 8
    for p in pages:
        assert p["id"].startswith(("syn_", "arxiv_")), p["id"]
        assert "CC BY 4.0" in p["licence"] or p["licence"].startswith("synthetic"), p


def test_recorded_results_are_unaltered_and_complete():
    for p in _index()["pages"]:
        d = REC / p["id"]
        res_bytes = (d / "result.json").read_bytes()
        assert hashlib.sha256(res_bytes).hexdigest() == p["result_sha256"], p["id"]
        res = json.loads(res_bytes)
        DocumentResult.model_validate(res)            # the strict result schema the app serves
        assert (d / "original.png").is_file() and (d / "layout.png").is_file()
        assert res["image_width"] > 0 and res["image_height"] > 0
        assert len(res["blocks"]) == p["blocks"]
        for b in res["blocks"]:
            if b.get("source_asset"):
                assert (d / b["source_asset"]).is_file(), (p["id"], b["source_asset"])
            if b["type"] == "text" and b.get("translation_method") in ("masked", "spanwise"):
                assert b.get("translated_text"), (p["id"], b["block_id"])


def test_math_spans_survive_translation():
    """Every inline-math span of a translated block appears unchanged in its Hindi text."""
    for p in _index()["pages"]:
        res = json.loads((REC / p["id"] / "result.json").read_text(encoding="utf-8"))
        for b in res["blocks"]:
            if b["type"] == "text" and b.get("translated_text"):
                for m in b.get("inline_math") or []:
                    assert m in b["translated_text"], (p["id"], b["block_id"], m)
