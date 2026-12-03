import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
import log_analyzer  # noqa: E402
import orchestrator  # noqa: E402
import retry_manager  # noqa: E402


def test_concurrent_saves_do_not_clobber(tmp_path, monkeypatch):
    monkeypatch.setattr(orchestrator, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(orchestrator, "_TOUCHED", set())
    a = {"parser": {"status": "running"}}
    orchestrator.save_state(a, "parser")
    # another process records translation
    disk = json.loads((tmp_path / "state.json").read_text())
    disk["translation"] = {"status": "running"}
    (tmp_path / "state.json").write_text(json.dumps(disk))
    a["parser"]["status"] = "verified"          # our stale in-memory copy lacks 'translation'
    orchestrator.save_state(a, "parser")
    final = json.loads((tmp_path / "state.json").read_text())
    assert final == {"parser": {"status": "verified"}, "translation": {"status": "running"}}


def test_retry_policy():
    err = {"category": "code_error", "transient": False, "signature": "NameError: x"}
    st = {"attempts": [{"sha256": "A", "status": "failed", "error": err}]}
    assert retry_manager.may_submit(st, "A")[0] is False      # unchanged code after code failure
    assert retry_manager.may_submit(st, "B")[0] is True       # corrective change
    st3 = {"attempts": [{"sha256": s, "status": "failed", "error": err} for s in "ABC"]}
    assert retry_manager.may_submit(st3, "D")[0] is False     # 3 strikes per signature
    net = {"category": "network_download", "transient": True, "signature": "ConnectionError"}
    assert retry_manager.may_submit({"attempts": [{"sha256": "A", "status": "failed", "error": net}]}, "A")[0]


def test_log_classification():
    secret = 'RuntimeError: KAGGLE_SECRET_MISSING: could not read secret'
    assert log_analyzer.classify("Traceback (most recent call last)\n" + secret)["category"] == "kaggle_secrets"
    oom = "Traceback (most recent call last)\ntorch.OutOfMemoryError: CUDA out of memory"
    assert log_analyzer.classify(oom)["category"] == "gpu_memory"
    name = "Exception encountered at \"In [1]\":\nNameError: name 'false' is not defined"
    assert log_analyzer.classify(name)["category"] == "code_error"
    js = json.dumps([{"stream_name": "stdout", "data": "a"}, {"stream_name": "stderr", "data": "b"}])
    assert log_analyzer.to_text(js) == "ab"
