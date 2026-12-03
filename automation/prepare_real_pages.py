"""Stage B: render pages of CC BY 4.0 arXiv papers + approximate text references.

  python -I automation/prepare_real_pages.py <pdf_dir> <out_dir> <spec.json>

spec.json: [{"id": "2512.01234", "page": 1, "doc_id": "arxiv_physics_2col", "license": "...", "title": "..."}]

Reference = the PDF text layer of the same page (PyMuPDF).  It is an *approximate*
reference: math in the text layer is garbled and its order may differ from visual
reading order, so for these pages we report order-insensitive **word recall /
precision** on alphabetic words (>=3 letters), not CER.  Attribution is written to
ATTRIBUTION.md as required by CC BY 4.0.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def main(pdf_dir: Path, out_dir: Path, spec_path: Path):
    import pymupdf
    out_dir.mkdir(parents=True, exist_ok=True)
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    attrib = ["# Attribution (CC BY 4.0 pages)", ""]
    for s in spec:
        pdf = pdf_dir / f"{s['id']}.pdf"
        doc = pymupdf.open(pdf)
        page = doc[s["page"] - 1]
        pix = page.get_pixmap(dpi=150)
        img = out_dir / f"{s['doc_id']}.png"
        pix.save(img)
        words = page.get_text("words")  # (x0,y0,x1,y1,word,block,line,wordno)
        ref = {"doc_id": s["doc_id"], "source": f"arXiv:{s['id']} page {s['page']}", "license": s["license"],
               "title": s["title"], "image": img.name, "width": pix.width, "height": pix.height,
               "reference_kind": "pdf_text_layer_approximate",
               "words": [w[4] for w in words]}
        (out_dir / f"{s['doc_id']}.ref.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        attrib.append(f"- `{img.name}`: page {s['page']} of “{s['title']}”, arXiv:{s['id']} "
                      f"(https://arxiv.org/abs/{s['id']}), licensed {s['license']}. Rendered to PNG at 150 dpi; unmodified otherwise.")
        print(img.name, pix.width, "x", pix.height, len(words), "words")
    (out_dir / "ATTRIBUTION.md").write_text("\n".join(attrib) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
