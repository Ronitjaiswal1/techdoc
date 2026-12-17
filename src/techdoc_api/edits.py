"""Human corrections of a result's Hindi text.

The stored ``result.json`` is the machine output and stays untouched: corrections live next to it in
``edits.json`` ({block_id: {"text", "edited_at"}}) and are applied when a result is read, so the viewer, the layout
preview and the translated PDF all show them, and the API reports which blocks a person changed and what the
model had produced.
"""
from __future__ import annotations

import copy
import json
import time
from pathlib import Path

FILE = "edits.json"
MAX_CHARS = 5000


def load(result_dir: Path) -> dict[str, dict]:
    try:
        data = json.loads((result_dir / FILE).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict) and isinstance(v.get("text"), str)}


def save(result_dir: Path, block_id: str, text: str | None) -> dict[str, dict]:
    """Set (or with ``None`` remove) the correction of one block; returns all corrections."""
    edits = load(result_dir)
    if text is None:
        edits.pop(block_id, None)
    else:
        edits[block_id] = {"text": text, "edited_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    tmp = result_dir / (FILE + ".part")
    tmp.write_text(json.dumps(edits, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(result_dir / FILE)
    return edits


def apply(doc: dict, edits: dict[str, dict]) -> dict:
    """A copy of ``doc`` with corrected blocks' ``translated_text`` replaced (schema unchanged)."""
    if not edits:
        return doc
    doc = copy.deepcopy(doc)
    for b in doc["blocks"]:
        e = edits.get(b["block_id"])
        if e is not None and b["type"] == "text":
            b["translated_text"] = e["text"]
    return doc
