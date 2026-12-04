"""Phase 7 security fixes: each test pins one finding of reports/SECURITY_REVIEW.md."""
import hashlib
import io
import os

import pytest
from PIL import Image, PngImagePlugin

from ml_engine import LocalProvider
from ml_engine.providers import copy_result_tree
from techdoc import reconstruct, schema
from techdoc_api import batch
from techdoc_api.app import RateLimiter, client_address, strip_metadata
from tests.test_api import make_client, png_bytes, upload
from tests.test_batch import _batch_client
from tests.test_core import page_img
from tests.test_ml_engine import _local


# ---------------------------------------------------------------- M2 rate limiting
def test_forwarded_for_uses_rightmost_untrusted_hop():
    trusted = ["172.18.0.3"]
    assert client_address("172.18.0.3", "6.6.6.6, 203.0.113.9", trusted) == "203.0.113.9"  # left part is forged
    assert client_address("172.18.0.3", "203.0.113.9, 172.18.0.3", trusted) == "203.0.113.9"
    assert client_address("10.9.9.9", "1.2.3.4", trusted) == "10.9.9.9"                     # peer not trusted
    assert client_address("172.18.0.3", None, trusted) == "172.18.0.3"


def test_forged_leftmost_forwarded_for_does_not_reset_the_limit(tmp_path):
    _, client = make_client(tmp_path, [], rate_per_min=1, trusted_proxies=["testclient"])
    with client as c:
        assert upload(c, headers={"X-Forwarded-For": "1.1.1.1, 10.0.0.1"}).status_code == 202
        assert upload(c, headers={"X-Forwarded-For": "2.2.2.2, 10.0.0.1"}).status_code == 429


def test_rate_limiter_memory_is_bounded():
    rl = RateLimiter(5, max_keys=100)
    for i in range(1000):
        rl.allow(f"k{i}")
    for q in rl.hits.values():  # age every entry past the window
        q[0] -= 120
    rl.allow("new")
    assert len(rl.hits) <= 2


# ---------------------------------------------------------------- M3 body size before parsing
def test_oversized_body_rejected_by_content_length(tmp_path):
    _, client = make_client(tmp_path, [], max_upload_bytes=200_000)
    with client as c:
        r = upload(c, b"\x89PNG\r\n\x1a\n" + b"0" * 400_000)
        assert r.status_code == 413 and "limit" in r.json()["detail"]


def test_oversized_chunked_body_rejected_while_streaming(tmp_path):
    _, client = make_client(tmp_path, [], max_upload_bytes=200_000)

    def gen():
        yield b"--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"p.png\"\r\nContent-Type: image/png\r\n\r\n"
        for _ in range(40):
            yield b"0" * 16_384

    with client as c:
        r = c.post("/api/v1/translate-image", content=gen(), headers={"content-type": "multipart/form-data; boundary=b"})
        assert r.status_code == 413
        assert upload(c).status_code == 202  # normal uploads still work


# ---------------------------------------------------------------- L1/L2 API access
def test_api_key_compare_and_docs_off_by_default(tmp_path):
    _, client = make_client(tmp_path, [], api_key="s3cret")
    with client as c:
        assert upload(c).status_code == 401
        assert upload(c, headers={"X-API-Key": "s3cre"}).status_code == 401
        assert upload(c, headers={"X-API-Key": "s3cret"}).status_code == 202
        assert c.get("/api/docs").status_code == 404 and c.get("/api/openapi.json").status_code == 404
    _, client = make_client(tmp_path / "d", [], enable_docs=True)
    with client as c:
        assert c.get("/api/docs").status_code == 200


def test_ready_exposes_no_paths_or_document_names(tmp_path):
    _, client = make_client(tmp_path, [LocalProvider(model_dir=tmp_path), _local(tmp_path)])
    with client as c:
        body = c.get("/ready").text
        assert str(tmp_path) not in body and str(tmp_path).replace("\\", "\\\\") not in body
        assert all(p["details"] == {} for p in c.get("/ready").json()["providers"])


# ---------------------------------------------------------------- L3 no internals in client-visible errors
class _Boom(LocalProvider):
    def status(self):
        from ml_engine.providers import ProviderStatus
        return ProviderStatus(self.name, True, True, "ok")

    def run(self, *a, **k):
        raise RuntimeError(r"failed to open C:\srv\secret\model.bin")


def test_inference_error_message_has_no_server_paths(tmp_path):
    app, client = make_client(tmp_path, [_Boom(model_dir=tmp_path)])
    with client as c:
        tid = upload(c).json()["task_id"]
        app.state.runtime["worker"].process_one()
        err = c.get(f"/api/v1/status/{tid}").json()["error"]
        assert err["category"] == "inference_error" and "RuntimeError" in err["message"]
        assert "secret" not in err["message"] and "C:" not in err["message"]


def test_no_provider_message_has_no_server_paths(tmp_path):
    app, client = make_client(tmp_path, [LocalProvider(model_dir=tmp_path / "models")])
    with client as c:
        tid = upload(c).json()["task_id"]
        app.state.runtime["worker"].process_one()
        msg = c.get(f"/api/v1/status/{tid}").json()["error"]["message"]
        assert "Providers tried: local" in msg and str(tmp_path) not in msg


# ---------------------------------------------------------------- L4 metadata never leaves the server
def _jpeg_with_exif() -> bytes:
    im = page_img().convert("RGB")
    exif = Image.Exif()
    exif[0x013B] = "Jane Example"      # Artist
    exif[0x8825] = {2: (1.0, 2.0, 3.0)}  # GPS IFD
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92, exif=exif.tobytes())
    return buf.getvalue()


def _png_with_text() -> bytes:
    info = PngImagePlugin.PngInfo()
    info.add_text("Author", "Jane Example")
    buf = io.BytesIO()
    page_img().save(buf, "PNG", pnginfo=info)
    return buf.getvalue()


def test_strip_metadata_is_lossless_and_removes_identifying_fields():
    j = _jpeg_with_exif()
    js = strip_metadata(j, "jpg")
    assert b"Jane Example" in j and b"Jane Example" not in js and b"Exif" not in js
    assert Image.open(io.BytesIO(j)).tobytes() == Image.open(io.BytesIO(js)).tobytes()
    p = _png_with_text()
    ps = strip_metadata(p, "png")
    assert b"Jane Example" in p and b"Jane Example" not in ps
    assert Image.open(io.BytesIO(p)).tobytes() == Image.open(io.BytesIO(ps)).tobytes()
    clean = png_bytes()
    assert strip_metadata(clean, "png") == clean  # sample pages keep their exact bytes (demo matching)


def test_uploaded_and_queued_files_carry_no_metadata(tmp_path):
    app, client = _batch_client(tmp_path)
    with client as c:
        r = c.post("/api/v1/translate-image", files={"file": ("p.jpg", _jpeg_with_exif(), "image/jpeg")})
        tid = r.json()["task_id"]
        app.state.runtime["worker"].process_one()
        t = app.state.runtime["db"].get(tid)
        stored = (app.state.settings.data_dir / t["image_path"]).read_bytes() \
            if not os.path.isabs(t["image_path"]) else open(t["image_path"], "rb").read()
        assert b"Jane Example" not in stored and hashlib.sha256(stored).hexdigest() == t["image_sha256"]
        out = app.state.runtime["storage"].batch_outbox_file(t["batch_key"])
        assert b"Jane Example" not in out.read_bytes()


# ---------------------------------------------------------------- WEBP batch-key bug
def test_webp_upload_can_be_released_by_a_batch_import(tmp_path):
    app, client = _batch_client(tmp_path)
    s = app.state.settings
    buf = io.BytesIO(); page_img().save(buf, "WEBP")
    with client as c:
        tid = c.post("/api/v1/translate-image", files={"file": ("p.webp", buf.getvalue(), "image/webp")}).json()["task_id"]
        assert app.state.runtime["worker"].process_one()
        man = batch.export(s, tmp_path / "inbox")
        key = man["keys"][0]
        run_out = tmp_path / "kaggle_out"
        _local(tmp_path).run(tmp_path / "inbox" / f"{key}.png", run_out / "mvp" / key, key)
        assert batch.import_run(s, run_out, "t v1")["released_tasks"] == 1
        assert app.state.runtime["worker"].process_one()
        st = c.get(f"/api/v1/status/{tid}").json()
        assert st["status"] in ("completed", "partial") and st["mode"] == "batch", st


# ---------------------------------------------------------------- L5/L6 output rendering
def test_markdown_escapes_markup_but_keeps_math():
    doc = {"blocks": [{"type": "text", "translated_text": "देखें <img src=x onerror=alert(1)> [x](javascript:alert(1)) $a<b$"},
                      {"type": "text", "translated_text": None, "source_text": "![t](https://tracker.example/p.png)"}]}
    md = reconstruct.render_markdown(doc)
    assert "<img" not in md and "[x](" not in md and "![t](" not in md
    assert "$a<b$" in md


def test_exported_html_bounds_katex():
    assert "maxExpand:500" in reconstruct.RENDER_JS and "maxSize:20" in reconstruct.RENDER_JS and "trust:false" in reconstruct.RENDER_JS


# ---------------------------------------------------------------- L7/L8 untrusted result contents
@pytest.mark.parametrize("bad", ["/etc/passwd", r"C:\x.png", "../x.png", "assets/../../x.png", "\\\\host\\s.png"])
def test_schema_rejects_asset_paths_outside_result(bad):
    block = {"block_id": "b1", "order": 1, "bbox": [0, 0, 10, 10], "type": "graph", "asset_url": bad}
    with pytest.raises(Exception):
        schema.GraphBlock.model_validate(block)
    schema.GraphBlock.model_validate({**block, "asset_url": "assets/b001.png"})


def test_import_refuses_symlinks(tmp_path):
    src = tmp_path / "src"; src.mkdir()
    (src / "result.json").write_text("{}")
    secret = tmp_path / "secret.txt"; secret.write_text("private")
    try:
        os.symlink(secret, src / "leak.txt")
    except (OSError, NotImplementedError):
        pytest.skip("creating symlinks needs extra privileges on this Windows account")
    with pytest.raises(ValueError, match="symbolic link"):
        copy_result_tree(src, tmp_path / "dst")
