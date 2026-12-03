"""Backend API: upload validation, task lifecycle, provenance, leases, asset safety."""
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from ml_engine import BatchArtifactProvider, LocalProvider
from techdoc_api.app import create_app
from techdoc_api.config import Settings
from techdoc_api.db import DB
from tests.test_core import page_img
from tests.test_ml_engine import _local


def png_bytes(im=None) -> bytes:
    buf = io.BytesIO()
    (im or page_img()).save(buf, "PNG")
    return buf.getvalue()


def make_client(tmp_path, providers, **kw):
    s = Settings(data_dir=tmp_path / "var", run_worker=False, cors_origins=["http://localhost:3000"], **kw)
    app = create_app(s, providers=providers)
    return app, TestClient(app)


def upload(c, data=None, name="page.png", headers=None):
    return c.post("/api/v1/translate-image", files={"file": (name, data if data is not None else png_bytes(), "image/png")},
                  headers=headers or {})


def test_full_lifecycle_with_live_provider(tmp_path):
    app, client = make_client(tmp_path, [_local(tmp_path)])
    with client as c:
        r = upload(c)
        assert r.status_code == 202, r.text
        tid = r.json()["task_id"]
        assert c.get(f"/api/v1/status/{tid}").json()["status"] == "queued"
        assert c.get(f"/api/v1/results/{tid}").status_code == 409
        assert app.state.runtime["worker"].process_one()
        st = c.get(f"/api/v1/status/{tid}").json()
        assert st["status"] in ("completed", "partial") and st["provider"] == "local" and st["live"] is True
        res = c.get(f"/api/v1/results/{tid}").json()
        assert res["provenance"]["live"] is True and res["document"]["task_id"] == tid
        crop = next(b["source_asset"] for b in res["document"]["blocks"])
        url = res["asset_urls"][crop]
        a = c.get(url)
        assert a.status_code == 200 and a.headers["content-type"] == "image/png"
        assert a.headers["x-content-type-options"] == "nosniff"
        z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/v1/download/{tid}?format=zip").content))
        assert {"result.json", "document.html", "provenance.json"} <= set(z.namelist())
        h = c.get(f"/api/v1/download/{tid}?format=html")
        assert h.status_code == 200 and "attachment" in h.headers["content-disposition"]
        assert c.get(f"/api/v1/download/{tid}?format=exe").status_code == 422


def test_no_live_provider_means_awaiting_batch_not_fake(tmp_path):
    app, client = make_client(tmp_path, [LocalProvider(model_dir=tmp_path)])  # stack not installed here
    with client as c:
        tid = upload(c).json()["task_id"]
        app.state.runtime["worker"].process_one()
        st = c.get(f"/api/v1/status/{tid}").json()
        assert st["status"] == "awaiting_batch" and st["error"]["category"] == "no_live_provider"
        assert c.get(f"/api/v1/results/{tid}").status_code == 409
        rd = c.get("/ready").json()
        assert rd["ready"] is True and rd["live_inference_available"] is False


def test_batch_provider_result_is_labelled_not_live(tmp_path):
    inputs = tmp_path / "inputs"; inputs.mkdir()
    data = png_bytes()
    (inputs / "known.png").write_bytes(data)
    run = tmp_path / "run"
    _local(tmp_path).run(inputs / "known.png", run / "mvp" / "known", "batch")
    app, client = make_client(tmp_path, [LocalProvider(model_dir=tmp_path), BatchArtifactProvider(run, [inputs], "kaggle:test v1")])
    with client as c:
        tid = upload(c, data).json()["task_id"]
        app.state.runtime["worker"].process_one()
        st = c.get(f"/api/v1/status/{tid}").json()
        assert st["provider"] == "batch_artifact" and st["live"] is False
        assert "NOT live" in c.get(f"/api/v1/results/{tid}").json()["provenance"]["note"]


@pytest.mark.parametrize("data,code", [
    (b"GIF89a....", 415),
    (b"\x89PNG\r\n\x1a\n" + b"garbage" * 10, 400),
])
def test_upload_rejections(tmp_path, data, code):
    _, client = make_client(tmp_path, [])
    with client as c:
        assert upload(c, data).status_code == code


def test_upload_limits(tmp_path):
    _, client = make_client(tmp_path, [], max_upload_bytes=1000)
    with client as c:
        assert upload(c).status_code == 413
    _, client = make_client(tmp_path, [], min_side=1000)
    with client as c:
        assert upload(c).status_code == 400
    _, client = make_client(tmp_path, [], max_pixels=1000)
    with client as c:
        assert upload(c).status_code == 413


def test_api_key_and_rate_limit(tmp_path):
    _, client = make_client(tmp_path, [], api_key="k", rate_per_min=2)
    with client as c:
        assert upload(c).status_code == 401
        assert upload(c, headers={"X-API-Key": "k"}).status_code == 202
        assert upload(c, headers={"X-API-Key": "k"}).status_code == 202
        assert upload(c, headers={"X-API-Key": "k"}).status_code == 429
        assert c.get("/health").status_code == 200  # liveness needs no key


def test_unknown_ids_and_traversal(tmp_path):
    _, client = make_client(tmp_path, [])
    with client as c:
        assert c.get("/api/v1/status/../../etc/passwd").status_code == 404
        assert c.get("/api/v1/status/" + "0" * 32).status_code == 404
        assert c.get("/api/v1/assets/" + "0" * 32).status_code == 404
        r = c.get("/health")
        assert "default-src 'none'" in r.headers["content-security-policy"]


def test_storage_refuses_paths_outside_result_dir(tmp_path):
    from techdoc_api.storage import LocalStorage
    st = LocalStorage(tmp_path / "var")
    (tmp_path / "secret.txt").write_text("x")
    st.result_dir("abc").mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        st.resolve_result_file("abc", "../../../secret.txt")


def test_expired_lease_is_retaken_then_failed_after_max_attempts(tmp_path):
    db = DB(tmp_path / "t.sqlite3")
    tid = db.create_task(filename="a.png", content_type="image/png", sha256="x", image_path="uploads/a.png")
    assert db.lease_next("w1", lease_sec=-1, max_attempts=2)["id"] == tid       # lease already expired
    assert db.lease_next("w2", lease_sec=-1, max_attempts=2)["id"] == tid       # retaken by another worker
    assert db.finish(tid, "w1", "completed") is False                           # stale owner cannot finish
    assert db.lease_next("w3", lease_sec=60, max_attempts=2) is None            # budget exhausted
    t = db.get(tid)
    assert t["status"] == "failed" and t["error_category"] == "lease_expired"
