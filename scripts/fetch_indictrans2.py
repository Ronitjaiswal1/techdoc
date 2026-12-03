"""One-time download of the gated IndicTrans2 checkpoint for the private Kaggle model dataset.

Run it YOURSELF in a normal terminal (the token prompt is hidden):

    python scripts/fetch_indictrans2.py

* The Hugging Face token is read with getpass, used in memory only, never printed,
  logged or saved (pass via the HF_TOKEN environment variable as an alternative).
* Downloads only what inference needs (safetensors weights, tokenizer files, the
  repo's custom code, LICENSE) into data/indictrans2-en-indic-dist-200m/ (git-ignored).
* Records the exact commit SHA so `trust_remote_code` runs pinned, reviewed code.
* Writes dataset-metadata.json for a PRIVATE Kaggle dataset; the upload is done by
  the orchestrator afterwards (`kaggle datasets create`, private by default).
"""
import getpass
import json
import os
import sys
from pathlib import Path

REPO = "ai4bharat/indictrans2-en-indic-dist-200M"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "indictrans2-en-indic-dist-200m"


def main():
    from huggingface_hub import HfApi, snapshot_download

    token = os.environ.get("HF_TOKEN") or getpass.getpass("Hugging Face read token (input hidden): ").strip()
    if not token:
        sys.exit("no token given")
    info = HfApi().model_info(REPO, token=token)
    print(f"access OK: {REPO} @ {info.sha}")
    OUT.mkdir(parents=True, exist_ok=True)
    snapshot_download(REPO, revision=info.sha, local_dir=str(OUT), token=token,
                      allow_patterns=["*.json", "*.py", "*.safetensors", "model.SRC", "model.TGT", "LICENSE", "README.md"])
    del token
    (OUT / "SNAPSHOT_INFO.json").write_text(json.dumps({"repo": REPO, "sha": info.sha, "license": "MIT (see LICENSE)"}),
                                           encoding="utf-8")
    (OUT / "dataset-metadata.json").write_text(json.dumps({
        "title": "techdoc-indictrans2-en-indic-dist-200m",
        "id": "ronitjaiswal01/techdoc-indictrans2-en-indic-dist-200m",
        "licenses": [{"name": "other"}],
        "description": f"Private mirror of {REPO} at commit {info.sha} (MIT license, see LICENSE) for "
                       "offline use by private techdoc notebooks. Unmodified files.",
    }, indent=2), encoding="utf-8")
    for p in sorted(OUT.rglob("*")):
        if p.is_file() and ".cache" not in p.parts:
            print(f"  {p.relative_to(OUT)}  {p.stat().st_size / 2**20:.1f} MB")
    print("done ->", OUT)


if __name__ == "__main__":
    main()
