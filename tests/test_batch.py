"""Batch-inference mode: defer -> export -> (offline run) -> import -> completed with mode "batch"."""
import json

from ml_engine import BatchImportProvider, LocalProvider
from techdoc_api import batch
from tests.test_api import make_client, png_bytes, upload
from tests.test_core import page_img
from tests.test_ml_engine import _local


def _batch_client(tmp_path):
    from techdoc_api.config import Settings
    s = Settings(data_dir=tmp_path / "var", run_worker=False, batch_queue=True)
    return make_client(tmp_path, [LocalProvider(model_dir=tmp_path), BatchImportProvider(s.batch_dir)], batch_queue=True)


def _defer(app, c, data=None):
    tid = upload(c, data).json()["task_id"]
    assert app.state.runtime["worker"].process_one()
    return tid


def test_unprocessable_page_is_deferred_to_batch_not_failed(tmp_path):
    app, client = _batch_client(tmp_path)
    with client as c:
        tid = _defer(app, c)
        st = c.get(f"/api/v1/status/{tid}").json()
        assert st["status"] == "queued" and st["batch_state"] == "waiting" and st["current_stage"] == "batch_wait"
        assert st["error"] is None and st["mode"] is None
        assert st["progress"]["plan"] == ["upload", "batch_wait", "import"] and st["progress"]["percent"] == 33.3
        assert st["attempt_history"][0]["outcome"] == "deferred_to_batch"
        assert c.get(f"/api/v1/results/{tid}").status_code == 409
        assert not app.state.runtime["worker"].process_one()       # not claimable while waiting
        key = app.state.runtime["db"].get(tid)["image_sha256"][:32]
        assert app.state.runtime["storage"].batch_outbox_file(key) is not None
        rd = c.get("/ready").json()
        assert rd["batch_queue_enabled"] is True and rd["live_inference_available"] is False


def test_export_import_completes_task_as_batch_mode(tmp_path):
    app, client = _batch_client(tmp_path)
    s = app.state.settings
    with client as c:
        tid = _defer(app, c)
        tid2 = _defer(app, c)                                      # identical bytes share one batch input
        man = batch.export(s, tmp_path / "inbox")
        assert len(man["keys"]) == 1 and man["missing_outbox_files"] == []
        key = man["keys"][0]
        files = sorted(p.name for p in (tmp_path / "inbox").iterdir())
        assert files == [f"{key}.png", "manifest.json"]            # only content hashes leave the server
        # what a batch run produces for that inbox (same layout as Kaggle's mvp/<doc_id>/)
        run_out = tmp_path / "kaggle_out"
        _local(tmp_path).run(tmp_path / "inbox" / f"{key}.png", run_out / "mvp" / key, key)
        imp = batch.import_run(s, run_out, "techdoc-13-batch-reconstruction v1")
        assert imp["keys"] == [key] and imp["released_tasks"] == 2
        for t in (tid, tid2):
            assert app.state.runtime["worker"].process_one()
            st = c.get(f"/api/v1/status/{t}").json()
            assert st["status"] in ("completed", "partial"), st
            assert st["provider"] == "batch_import" and st["live"] is False and st["mode"] == "batch"
            assert st["progress"]["percent"] == 100.0
            assert [x["state"] for x in st["stages"] if x["name"] == "batch_wait"] == ["done"]
            prov = c.get(f"/api/v1/results/{t}").json()["provenance"]
            assert prov["mode"] == "batch" and "NOT live" in prov["note"]
            assert "techdoc-13-batch-reconstruction v1" in prov["source"]
        # deleting both tasks removes every batch copy of the page
        assert c.delete(f"/api/v1/tasks/{tid}").status_code == 204
        assert app.state.runtime["storage"].batch_outbox_file(key) is not None   # still referenced by tid2
        assert c.delete(f"/api/v1/tasks/{tid2}").status_code == 204
        st_ = app.state.runtime["storage"]
        assert st_.batch_outbox_file(key) is None and not list((st_.batch_root / "imports").glob(f"*/mvp/{key}"))


def test_cancel_waiting_task_removes_outbox_copy(tmp_path):
    app, client = _batch_client(tmp_path)
    with client as c:
        tid = _defer(app, c)
        key = app.state.runtime["db"].get(tid)["image_sha256"][:32]
        assert c.post(f"/api/v1/tasks/{tid}/cancel").json()["result"] == "cancelled"
        assert c.get(f"/api/v1/status/{tid}").json()["status"] == "cancelled"
        assert app.state.runtime["storage"].batch_outbox_file(key) is None
        assert batch.export(app.state.settings, tmp_path / "inbox")["keys"] == []


def test_broken_batch_result_fails_visibly(tmp_path):
    """Fault injection: an imported result that is not schema-valid must fail the task, never be shown."""
    app, client = _batch_client(tmp_path)
    s = app.state.settings
    with client as c:
        tid = _defer(app, c)
        key = app.state.runtime["db"].get(tid)["image_sha256"][:32]
        bad = tmp_path / "bad" / "mvp" / key
        bad.mkdir(parents=True)
        (bad / "result.json").write_text(json.dumps({"task_id": key, "blocks": "nope"}), encoding="utf-8")
        assert batch.import_run(s, tmp_path / "bad", "broken run")["released_tasks"] == 1
        assert app.state.runtime["worker"].process_one()
        st = c.get(f"/api/v1/status/{tid}").json()
        assert st["status"] == "failed" and st["error"]["category"] == "inference_error"
        assert c.get(f"/api/v1/results/{tid}").status_code == 409


def test_import_ignores_results_for_pages_nobody_queued(tmp_path):
    app, client = _batch_client(tmp_path)
    with client as c:
        _defer(app, c, png_bytes(page_img()))
        other = tmp_path / "out" / "mvp" / ("f" * 32)
        other.mkdir(parents=True)
        (other / "result.json").write_text("{}", encoding="utf-8")
        imp = batch.import_run(app.state.settings, tmp_path / "out", "x")
        assert imp["keys"] == [] and imp["not_waiting"] == ["f" * 32] and imp["released_tasks"] == 0
