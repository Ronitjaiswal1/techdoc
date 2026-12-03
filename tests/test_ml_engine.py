"""ml_engine providers: composition, provenance labelling, batch lookup, remote contract, safety."""
import io
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from ml_engine import (BatchArtifactProvider, LocalProvider, NotInBatchIndex, ProviderUnavailable, RemoteProvider,
                       select_provider, sha256_file)
from ml_engine.providers import safe_extract
from tests.test_core import fake_raw, page_img

ROOT = Path(__file__).resolve().parents[1]


class _FakeResult:
    def save_to_json(self, path):
        Path(path).write_text(json.dumps(fake_raw()), encoding="utf-8")


class _FakeEngine:
    """Test double with the PP-StructureV3 predict() shape; never used outside tests."""
    def predict(self, path):
        return [_FakeResult()]


def _local(tmp_path):
    return LocalProvider(config={"parser": {"min_long_side": 600}},
                         parser_factory=lambda: (_FakeEngine(), {"parser": "fake"}, 0.0, None),
                         translator_factory=lambda: (lambda b: ["हिंदी " + s for s in b], {"model": "fake"}, 0.0))


def test_local_provider_composes_parse_translate_reconstruct(tmp_path):
    img = tmp_path / "page.png"
    page_img().save(img)
    out = _local(tmp_path).run(img, tmp_path / "job", "job-1")
    assert out.doc["task_id"] == "job-1" and out.doc["stage"] == "reconstructed"
    assert out.provenance.live is True and out.provenance.provider == "local"
    assert out.provenance.image_sha256 == sha256_file(img)
    for f in ["result.json", "document.html", "document.md", "provenance.json", "original.png"]:
        assert (tmp_path / "job" / f).is_file(), f
    texts = [b for b in out.doc["blocks"] if b["type"] == "text"]
    assert texts and all(b["translated_text"].startswith("हिंदी") for b in texts)


def test_local_provider_unavailable_without_stack_or_model(tmp_path):
    st = LocalProvider(model_dir=tmp_path).status()
    assert not st.available  # paddleocr is not installed in the dev env / snapshot missing
    with pytest.raises(ProviderUnavailable):
        LocalProvider(model_dir=tmp_path).run(tmp_path / "x.png", tmp_path / "o", "j")


@pytest.fixture
def batch_run(tmp_path):
    """A miniature 'downloaded Kaggle run': mvp/<doc>/result.json produced by the real local code path."""
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    page_img().save(inputs / "known_page.png")
    run = tmp_path / "run" / "output"
    _local(tmp_path).run(inputs / "known_page.png", run / "mvp" / "known_page", "batch-task")
    return run, inputs


def test_batch_provider_serves_only_identical_inputs_and_says_not_live(batch_run, tmp_path):
    run, inputs = batch_run
    p = BatchArtifactProvider(run, [inputs], "kaggle:techdoc-03 vTEST")
    st = p.status()
    assert st.available and st.live is False and st.details["documents"] == ["known_page"]
    out = p.run(inputs / "known_page.png", tmp_path / "job", "job-2")
    assert out.provenance.live is False and "NOT live" in out.provenance.note
    assert json.loads((tmp_path / "job" / "provenance.json").read_text(encoding="utf-8"))["live"] is False
    other = tmp_path / "other.png"
    page_img().rotate(90).save(other)
    with pytest.raises(NotInBatchIndex):
        p.run(other, tmp_path / "job3", "job-3")


def test_select_provider_skips_batch_for_unknown_images(batch_run, tmp_path):
    run, inputs = batch_run
    batch = BatchArtifactProvider(run, [inputs], "kaggle:test")
    remote = RemoteProvider(None)
    known = sha256_file(inputs / "known_page.png")
    assert select_provider([remote, batch], known) is batch
    assert select_provider([remote, batch], "0" * 64) is None


def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_safe_extract_rejects_traversal(tmp_path):
    with pytest.raises(RuntimeError):
        safe_extract(_zip({"../evil.txt": "x"}), tmp_path / "o", 10, 10_000)
    with pytest.raises(RuntimeError):
        safe_extract(_zip({"a.txt": "x" * 5000}), tmp_path / "o2", 10, 100)
    assert not (tmp_path / "evil.txt").exists()


def test_remote_provider_contract(batch_run, tmp_path, monkeypatch):
    run, inputs = batch_run
    rdir = run / "mvp" / "known_page"
    blob = _zip({str(p.relative_to(rdir)).replace("\\", "/"): p.read_bytes() for p in rdir.rglob("*") if p.is_file()})
    seen = {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen["auth"] = self.headers.get("Authorization")
            body = json.dumps({"status": "ok"}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200); self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(len(blob))); self.end_headers(); self.wfile.write(blob)

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("TECHDOC_REMOTE_TOKEN", "test-token")
        p = RemoteProvider(f"http://127.0.0.1:{srv.server_port}")
        assert p.status().available and seen["auth"] == "Bearer test-token"
        out = p.run(inputs / "known_page.png", tmp_path / "job", "job-r")
        assert out.provenance.live is True and out.provenance.provider == "remote"
        assert "test-token" not in (tmp_path / "job" / "provenance.json").read_text(encoding="utf-8")
    finally:
        srv.shutdown()
    assert not RemoteProvider(None).status().available
