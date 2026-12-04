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
        names = [x["name"] for x in st["stages"] if x["state"] == "done"]
        for n in ["upload", "parse", "translation", "reconstruction", "validation"]:
            assert n in names, names
        assert st["progress"]["percent"] == 100.0 and st["attempt_history"][0]["outcome"] == st["status"]
        res = c.get(f"/api/v1/results/{tid}").json()
        assert res["provenance"]["live"] is True and res["document"]["task_id"] == tid
        crop = next(b["source_asset"] for b in res["document"]["blocks"])
        url = res["asset_urls"][crop]
        a = c.get(url)
        assert a.status_code == 200 and a.headers["content-type"] == "image/png"
        assert a.headers["x-content-type-options"] == "nosniff"
        z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/v1/results/{tid}/download?format=zip").content))
        assert {"result.json", "document.html", "provenance.json"} <= set(z.namelist())
        h = c.get(f"/api/v1/results/{tid}/download?format=html")
        assert h.status_code == 200 and "attachment" in h.headers["content-disposition"]
        assert c.get(f"/api/v1/results/{tid}/download?format=exe").status_code == 422
        # asset ids are scoped to their task
        other = upload(c).json()["task_id"]
        assert c.get(url.replace(tid, other)).status_code == 404
        # recent documents: only the ids the client already holds
        assert [x["task_id"] for x in c.get(f"/api/v1/tasks?ids={tid},{'f'*32}").json()["tasks"]] == [tid]
        assert c.delete(f"/api/v1/tasks/{other}").status_code == 409        # still queued
        assert c.delete(f"/api/v1/tasks/{tid}").status_code == 204
        assert c.get(f"/api/v1/status/{tid}").status_code == 404 and c.get(url).status_code == 404


def test_no_live_provider_fails_with_actionable_error_not_fake(tmp_path):
    app, client = make_client(tmp_path, [LocalProvider(model_dir=tmp_path)])  # stack not installed here
    with client as c:
        tid = upload(c).json()["task_id"]
        app.state.runtime["worker"].process_one()
        st = c.get(f"/api/v1/status/{tid}").json()
        assert st["status"] == "failed" and st["error"]["category"] == "no_live_provider"
        assert "batch run" in st["error"]["message"]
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
        assert st["provider"] == "batch_artifact" and st["live"] is False and st["mode"] == "demo"
        prov = c.get(f"/api/v1/results/{tid}").json()["provenance"]
        assert "NOT live" in prov["note"] and prov["mode"] == "demo"


def test_webp_accepted_and_normalised(tmp_path):
    app, client = make_client(tmp_path, [_local(tmp_path)])
    buf = io.BytesIO(); page_img().save(buf, "WEBP")
    with client as c:
        r = c.post("/api/v1/translate-image", files={"file": ("p.webp", buf.getvalue(), "image/webp")})
        assert r.status_code == 202
        tid = r.json()["task_id"]
        app.state.runtime["worker"].process_one()
        st = c.get(f"/api/v1/status/{tid}").json()
        assert st["input"]["content_type"] == "image/webp" and st["status"] in ("completed", "partial")


def test_cancel_queued_and_running(tmp_path):
    app, client = make_client(tmp_path, [_local(tmp_path)])
    with client as c:
        t1 = upload(c).json()["task_id"]
        assert c.post(f"/api/v1/tasks/{t1}/cancel").json()["result"] == "cancelled"
        assert c.get(f"/api/v1/status/{t1}").json()["status"] == "cancelled"
        assert app.state.runtime["worker"].process_one() is False                  # nothing left to claim
        t2 = upload(c).json()["task_id"]
        db = app.state.runtime["db"]
        orig = db.stage
        def stage_then_cancel(tid, attempt, name, st, info=None):
            orig(tid, attempt, name, st, info)
            if name == "parse" and st == "done":
                db.request_cancel(tid)                                               # user cancels mid-run
        db.stage = stage_then_cancel
        app.state.runtime["worker"].process_one()
        st = c.get(f"/api/v1/status/{t2}").json()
        assert st["status"] == "cancelled" and "translation" not in [x["name"] for x in st["stages"] if x["state"] == "done"]
        assert c.get(f"/api/v1/results/{t2}").status_code == 409


def test_worker_restart_keeps_queued_jobs(tmp_path):
    app, client = make_client(tmp_path, [_local(tmp_path)])
    with client as c:
        tid = upload(c).json()["task_id"]
    # a new process (new app, same data dir) still sees and processes the queued job
    app2, client2 = make_client(tmp_path, [_local(tmp_path)])
    with client2 as c2:
        assert c2.get(f"/api/v1/status/{tid}").json()["status"] == "queued"
        assert app2.state.runtime["worker"].process_one()
        assert c2.get(f"/api/v1/status/{tid}").json()["status"] in ("completed", "partial")


def test_retention_cleanup_deletes_old_terminal_tasks(tmp_path):
    app, client = make_client(tmp_path, [_local(tmp_path)], retention_days=1)
    with client as c:
        tid = upload(c).json()["task_id"]
        w = app.state.runtime["worker"]; w.process_one()
        assert w.cleanup() == 0
        db = app.state.runtime["db"]
        import sqlalchemy as sa
        from techdoc_api.db import tasks
        with db.engine.begin() as conn:
            conn.execute(tasks.update().where(tasks.c.id == tid).values(finished_at="2000-01-01T00:00:00+00:00"))
        assert w.cleanup() == 1
        assert c.get(f"/api/v1/status/{tid}").status_code == 404
        assert not app.state.runtime["storage"].result_dir(tid).exists()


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
    assert [a["outcome"] for a in db.attempts_for(tid)] == ["lease_expired", "lease_expired"]


def test_openapi_spec_on_disk_is_current():
    """frontend types are generated from reports/openapi.json; it must match the code."""
    from pathlib import Path
    spec = create_app(Settings(run_worker=False)).openapi()
    on_disk = json.loads((Path(__file__).resolve().parents[1] / "reports" / "openapi.json").read_text(encoding="utf-8"))
    assert spec == on_disk, "regenerate reports/openapi.json and run `npm run gen:api` in frontend/"


def test_cors_is_off_by_default_and_exact_when_configured(tmp_path):
    pre = {"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"}
    app = create_app(Settings(data_dir=tmp_path / "a", run_worker=False), providers=[])
    with TestClient(app) as c:
        r = c.options("/api/v1/translate-image", headers=pre)
        assert "access-control-allow-origin" not in r.headers
    _, client = make_client(tmp_path, [])  # configured: http://localhost:3000
    with client as c:
        ok = c.options("/api/v1/translate-image", headers={**pre, "Origin": "http://localhost:3000"})
        assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
        bad = c.options("/api/v1/translate-image", headers=pre)
        assert "access-control-allow-origin" not in bad.headers
    with pytest.raises(ValueError):
        create_app(Settings(data_dir=tmp_path / "b", run_worker=False, cors_origins=["*"]), providers=[])


def test_forwarded_for_only_trusted_from_configured_proxy(tmp_path):
    # TestClient's peer address is "testclient"
    _, client = make_client(tmp_path, [], rate_per_min=1, trusted_proxies=["testclient"])
    with client as c:
        assert upload(c, headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 202
        assert upload(c, headers={"X-Forwarded-For": "10.0.0.2"}).status_code == 202   # a different client
        assert upload(c, headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 429
    _, client = make_client(tmp_path / "u", [], rate_per_min=1)                     # proxy not trusted
    with client as c:
        assert upload(c, headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 202
        assert upload(c, headers={"X-Forwarded-For": "10.0.0.2"}).status_code == 429   # spoofing does not help
