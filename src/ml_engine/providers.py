"""Inference providers.  See package docstring for the contract."""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

from techdoc import reconstruct, schema


class ProviderUnavailable(RuntimeError):
    """The provider cannot process this request (not installed, not configured, unreachable...)."""


class NotInBatchIndex(ProviderUnavailable):
    """BatchArtifactProvider has no precomputed result for this exact input file."""


Progress = Callable[[str, str, dict], None]


def _noop(stage: str, state: str, info: dict) -> None:
    pass


@dataclass
class ProviderStatus:
    name: str
    available: bool
    live: bool  # True only if the provider runs inference on the submitted image at request time
    reason: str = ""
    details: dict = field(default_factory=dict)


@dataclass
class Provenance:
    provider: str
    live: bool
    source: str
    image_sha256: str
    model_versions: dict
    note: str
    produced_at: str
    # live: inference ran on this upload now (local/remote engines)
    # batch: inference ran on this exact upload in an offline batch run (Kaggle), imported afterwards
    # demo: a precomputed result for a known sample page, matched by identical bytes
    mode: str = "live"


@dataclass
class JobOutput:
    doc: dict
    out_dir: Path
    provenance: Provenance


def copy_result_tree(src: Path, dst: Path) -> None:
    """Copy a result directory without following symlinks: a link (e.g. planted in a batch run's output)
    would otherwise copy its target -- any file on this machine -- into the result and its ZIP."""
    src, dst = Path(src), Path(dst)
    for f in src.rglob("*"):
        if f.is_symlink():
            raise ValueError(f"refusing to import a result containing a symbolic link: {f.relative_to(src)}")
    shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _finish(doc: dict, out_dir: Path, prov: Provenance) -> JobOutput:
    """Common post-conditions for every provider: schema-valid result, all assets present."""
    schema.validate_document(doc)
    missing = reconstruct.missing_assets(doc, out_dir)
    if missing:
        raise RuntimeError(f"result references missing assets: {missing[:5]}")
    (out_dir / "provenance.json").write_text(json.dumps(asdict(prov), ensure_ascii=False, indent=2), encoding="utf-8",
                                             newline="\n")
    return JobOutput(doc=doc, out_dir=out_dir, provenance=prov)


class InferenceProvider:
    name = "base"

    def status(self) -> ProviderStatus:  # cheap; safe to call from /ready
        raise NotImplementedError

    def run(self, image: Path, out_dir: Path, job_id: str, progress: Optional[Progress] = None) -> JobOutput:
        """``progress(stage, state, info)`` is called at real stage boundaries; it may raise to
        abort (e.g. cancellation), which propagates to the caller."""
        raise NotImplementedError


# ----------------------------------------------------------------------------- local
LOCAL_REQUIRED = ("paddle", "paddleocr", "torch", "transformers", "IndicTransToolkit")


class LocalProvider(InferenceProvider):
    """In-process PP-StructureV3 + IndicTrans2 (the same techdoc code the Kaggle notebooks run).

    ``parser_factory() -> (engine, versions, init_sec, bench)`` and
    ``translator_factory() -> (translate_batch, translation_meta, init_sec)`` are injectable so the
    composition can be tested without the models; by default they build the real engines lazily,
    once, on first use.
    """
    name = "local"

    def __init__(self, model_dir: Optional[Path] = None, *, device: str = "cpu", config: Optional[dict] = None,
                 parser_factory: Optional[Callable] = None, translator_factory: Optional[Callable] = None,
                 sri: Optional[dict] = None):
        self.model_dir = Path(model_dir) if model_dir else None
        self.device = device
        self.config = config or {}
        self.sri = sri or self.config.get("katex", {}).get("sri")
        self._parser_factory = parser_factory or self._real_parser
        self._translator_factory = translator_factory or self._real_translator
        self._injected = parser_factory is not None and translator_factory is not None
        self._parser = None
        self._translator = None
        self._lock = threading.Lock()  # one page at a time: ~6.6 GB peak RSS for the parser alone

    # -- default factories (real models) --
    def _real_parser(self):
        from techdoc import pipeline
        pc = self.config.get("parser", {})
        return pipeline.create_parser(self.device, pc.get("model_overrides"), benchmark=False)

    def _real_translator(self):
        from techdoc.translation import IndicTrans2Translator
        tc = self.config.get("translation", {})
        info = json.loads((self.model_dir / "SNAPSHOT_INFO.json").read_text(encoding="utf-8"))
        tr = IndicTrans2Translator(str(self.model_dir), num_beams=tc.get("num_beams", 5),
                                   batch_size=tc.get("batch_size", 8), max_input_tokens=tc.get("max_input_tokens", 256),
                                   max_new_tokens=tc.get("max_new_tokens", 256))
        meta = {"model": info.get("repo"), "revision": info.get("sha"), "num_beams": tc.get("num_beams", 5)}
        return tr.translate_batch, meta, tr.init_sec

    def status(self) -> ProviderStatus:
        if self._injected:
            return ProviderStatus(self.name, True, True, "injected engines (tests)")
        missing = [m for m in LOCAL_REQUIRED if importlib.util.find_spec(m) is None]
        if missing:
            return ProviderStatus(self.name, False, True, f"packages not installed: {missing}")
        if not self.model_dir or not (self.model_dir / "SNAPSHOT_INFO.json").is_file():
            return ProviderStatus(self.name, False, True, "translation model snapshot (SNAPSHOT_INFO.json) not found")
        return ProviderStatus(self.name, True, True, "packages importable (not yet loaded)",
                              {"device": self.device, "model_dir": str(self.model_dir)})

    def import_probe(self, timeout: int = 120) -> ProviderStatus:
        """Deep check: actually import the stack in a child process (catches DLL/App-Control blocks
        that find_spec cannot see) without risking the server process."""
        st = self.status()
        if not st.available or self._injected:
            return st
        code = "import paddle, paddleocr, torch, transformers, IndicTransToolkit; print('ok')"
        try:
            r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return ProviderStatus(self.name, False, True, f"import probe timed out after {timeout}s")
        if r.returncode != 0 or "ok" not in r.stdout:
            last = (r.stderr.strip().splitlines() or ["unknown error"])[-1][:300]
            return ProviderStatus(self.name, False, True, f"import probe failed: {last}")
        return ProviderStatus(self.name, True, True, "import probe ok", st.details)

    STAGES = ("parse", "translation", "reconstruction", "validation")

    def run(self, image: Path, out_dir: Path, job_id: str, progress: Optional[Progress] = None) -> JobOutput:
        progress = progress or _noop
        st = self.status()
        if not st.available:
            raise ProviderUnavailable(st.reason)
        from techdoc import pipeline
        out_dir = Path(out_dir)
        with self._lock:
            try:
                if self._parser is None:
                    self._parser = self._parser_factory()
                if self._translator is None:
                    self._translator = self._translator_factory()
            except (ImportError, OSError) as e:
                raise ProviderUnavailable(f"local engines failed to load: {type(e).__name__}: {e}") from e
            engine, versions, init_sec, bench = self._parser
            translate_batch, meta, tr_init = self._translator
            pc = self.config.get("parser", {})
            # preprocessing + layout + text OCR + formula OCR are one PP-StructureV3 call: one stage
            progress("parse", "running", {})
            doc, _ = pipeline.parse_page(engine, Path(image), out_dir, versions=versions, init_sec=init_sec, bench=bench,
                                         min_long_side=pc.get("min_long_side", 1400),
                                         order_strategy=pc.get("order_strategy", "parser"), task_id=job_id,
                                         gt_dir=out_dir)
            progress("parse", "done", {"blocks": len(doc["blocks"])})
            style = self.config.get("translation", {}).get("placeholder_style", "url")
            doc, _, _ = pipeline.finalize_document(doc, translate_batch, out_dir, translation_meta=meta,
                                                   placeholder_style=style, glossary=pipeline.load_glossary(),
                                                   sri=self.sri, init_sec=tr_init, progress=progress)
        prov = Provenance(self.name, True, f"local:{self.device}", sha256_file(Path(image)), doc["model_versions"],
                          "live inference on the submitted image", _now())
        return _finish(doc, out_dir, prov)


# ----------------------------------------------------------------------------- batch artifacts
class BatchArtifactProvider(InferenceProvider):
    """Serves results from a downloaded, verified Kaggle reconstruction run for inputs whose bytes
    are identical (SHA-256) to a page that run processed.  It never claims live inference, and it
    never returns a result for an image it has not seen: unknown inputs raise NotInBatchIndex."""
    name = "batch_artifact"
    mode = "demo"

    def __init__(self, run_output: Path, input_dirs: list[Path], source_label: str, *, sri: Optional[dict] = None):
        self.run_output = Path(run_output)
        self.sri = sri
        self.source_label = source_label
        self.index: dict[str, str] = {}
        results = {p.parent.name: p.parent for p in self.run_output.glob("mvp/*/result.json")}
        self._results = results
        for d in input_dirs:
            for img in sorted(Path(d).glob("*.png")) + sorted(Path(d).glob("*.jpg")):
                if img.stem in results:
                    self.index[sha256_file(img)] = img.stem

    def status(self) -> ProviderStatus:
        if not self.index:
            return ProviderStatus(self.name, False, False, "no indexed batch results")
        return ProviderStatus(self.name, True, False,
                              "precomputed results of a verified Kaggle batch run; known inputs only",
                              {"source": self.source_label, "documents": sorted(self.index.values())})

    def lookup(self, sha256: str) -> Optional[str]:
        return self.index.get(sha256)

    def _note(self, doc_id: str) -> str:
        return (f"precomputed by {self.source_label} for sample document '{doc_id}' (byte-identical input); "
                "NOT live inference on this upload; timings are those of the batch run")

    STAGES = ("import",)

    def run(self, image: Path, out_dir: Path, job_id: str, progress: Optional[Progress] = None) -> JobOutput:
        progress = progress or _noop
        sha = sha256_file(Path(image))
        doc_id = self.lookup(sha)
        if doc_id is None:
            raise NotInBatchIndex("no precomputed result for this image; it must be processed by a batch run "
                                  "(Kaggle) or a live provider")
        out_dir = Path(out_dir)
        progress("import", "running", {"document": doc_id})
        copy_result_tree(self._results[doc_id], out_dir)
        doc = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        # presentation only: re-render HTML/Markdown with the current (patched, SRI-pinned) KaTeX;
        # result.json -- the batch run's output -- is served unchanged
        reconstruct.write_outputs(doc, out_dir, **({"sri": self.sri} if self.sri else {}))
        prov = Provenance(self.name, False, self.source_label, sha, doc.get("model_versions", {}),
                          self._note(doc_id), _now(), mode=self.mode)
        out = _finish(doc, out_dir, prov)
        progress("import", "done", {"document": doc_id})
        return out


class BatchImportProvider(BatchArtifactProvider):
    """Results of offline batch runs (Kaggle) of pages that *this server* queued.

    The worker defers an upload it cannot process live: the image is copied to the outbox as
    ``<key>.<ext>`` with ``key = sha256[:32]``; ``automation/batch_bridge.py`` sends the outbox to a
    private Kaggle dataset, runs the batch notebooks and imports their output under
    ``imports/<run>/mvp/<key>/``.  This provider serves such a result only for an image whose
    SHA-256 matches the key, so the result is real model output for this very upload -- but it was
    produced offline, not live; provenance says so (mode "batch").  The index is rescanned on every
    lookup so imports are picked up without a restart."""
    name = "batch_import"
    mode = "batch"

    def __init__(self, batch_dir: Path, *, sri: Optional[dict] = None):
        self.batch_dir = Path(batch_dir)
        self.sri = sri
        self.source_label = "kaggle batch run"
        self.index, self._results, self._labels = {}, {}, {}

    def _scan(self) -> None:
        results, labels = {}, {}
        for res in sorted((self.batch_dir / "imports").glob("*/mvp/*/result.json")):
            key, run = res.parent.name, res.parent.parent.parent
            results[key] = res.parent  # later (sorted) imports win
            info = run / "IMPORT_INFO.json"
            labels[key] = json.loads(info.read_text(encoding="utf-8")).get("label", run.name) if info.is_file() else run.name
        self._results, self._labels = results, labels
        self.index = {}
        for key in results:
            for img in (self.batch_dir / "outbox").glob(key + ".*"):
                if sha256_file(img)[:32] == key:
                    self.index[sha256_file(img)] = key

    def status(self) -> ProviderStatus:
        self._scan()
        return ProviderStatus(self.name, True, False,
                              "results of offline Kaggle batch runs of pages queued by this server",
                              {"imported_documents": len(self.index)})

    def lookup(self, sha256: str) -> Optional[str]:
        key = sha256[:32]
        if key not in self._results or sha256 not in self.index:
            self._scan()
        return self.index.get(sha256)

    def run(self, image: Path, out_dir: Path, job_id: str, progress: Optional[Progress] = None) -> JobOutput:
        sha = sha256_file(Path(image))
        self.source_label = self._labels.get(sha[:32], "kaggle batch run") if self.lookup(sha) else self.source_label
        return super().run(image, out_dir, job_id, progress)

    def _note(self, doc_id: str) -> str:
        return (f"processed offline by {self.source_label} on this exact upload (queued by this server, imported "
                "afterwards); real model output, but NOT live inference; timings are those of the batch run")


# ----------------------------------------------------------------------------- remote
class RemoteProvider(InferenceProvider):
    """HTTP client for a separately hosted inference server.

    Contract: ``GET {base}/health`` -> ``{"status": "ok", ...}``;
    ``POST {base}/v1/process`` (multipart field ``file``) -> ``application/zip`` containing
    ``result.json`` and the assets it references.  The bearer token is read from an environment
    variable and never logged.
    """
    name = "remote"
    MAX_ZIP_BYTES = 200 * 2**20
    MAX_FILES = 2000

    def __init__(self, base_url: Optional[str], *, token_env: str = "TECHDOC_REMOTE_TOKEN", timeout: float = 900):
        self.base_url = base_url.rstrip("/") if base_url else None
        self.token_env = token_env
        self.timeout = timeout

    def _headers(self) -> dict:
        tok = os.environ.get(self.token_env)
        return {"Authorization": f"Bearer {tok}"} if tok else {}

    def status(self) -> ProviderStatus:
        if not self.base_url:
            return ProviderStatus(self.name, False, True, "not configured (no remote URL)")
        import httpx
        try:
            r = httpx.get(f"{self.base_url}/health", headers=self._headers(), timeout=5)
            ok = r.status_code == 200 and r.json().get("status") == "ok"
        except Exception as e:
            return ProviderStatus(self.name, False, True, f"unreachable: {type(e).__name__}")
        return ProviderStatus(self.name, ok, True, "healthy" if ok else f"unhealthy (HTTP {r.status_code})",
                              {"url": self.base_url})

    STAGES = ("remote",)

    def run(self, image: Path, out_dir: Path, job_id: str, progress: Optional[Progress] = None) -> JobOutput:
        progress = progress or _noop
        if not self.base_url:
            raise ProviderUnavailable("remote provider not configured")
        import httpx
        image = Path(image)
        progress("remote", "running", {})
        with open(image, "rb") as f:
            try:
                r = httpx.post(f"{self.base_url}/v1/process", files={"file": (image.name, f, "application/octet-stream")},
                               data={"job_id": job_id}, headers=self._headers(), timeout=self.timeout,
                               # Modal answers requests running over 150 s with a 303 to a result URL
                               follow_redirects=True)
            except httpx.HTTPError as e:
                raise ProviderUnavailable(f"remote request failed: {type(e).__name__}") from e
        if r.status_code != 200:
            raise RuntimeError(f"remote returned HTTP {r.status_code}")
        if len(r.content) > self.MAX_ZIP_BYTES:
            raise RuntimeError("remote result exceeds size limit")
        out_dir = Path(out_dir)
        safe_extract(r.content, out_dir, self.MAX_FILES, self.MAX_ZIP_BYTES)
        doc = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        prov = Provenance(self.name, True, "remote", sha256_file(image), doc.get("model_versions", {}),
                          "live inference by the remote server", _now())
        out = _finish(doc, out_dir, prov)
        progress("remote", "done", {})
        return out


def safe_extract(blob: bytes, out_dir: Path, max_files: int, max_bytes: int) -> None:
    """Extract a zip refusing absolute paths, '..' traversal, links and zip bombs."""
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        infos = z.infolist()
        if len(infos) > max_files:
            raise RuntimeError("too many files in result archive")
        if sum(i.file_size for i in infos) > max_bytes:
            raise RuntimeError("result archive expands beyond the size limit")
        for i in infos:
            if (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise RuntimeError(f"symlink in result archive: {i.filename}")
            target = (out_dir / i.filename).resolve()
            if not target.is_relative_to(out_dir):
                raise RuntimeError(f"unsafe path in result archive: {i.filename}")
        z.extractall(out_dir)


# ----------------------------------------------------------------------------- selection
def select_provider(providers: list[InferenceProvider], image_sha256: Optional[str] = None) -> Optional[InferenceProvider]:
    """First available provider in the given priority order.  A BatchArtifactProvider is only
    eligible when it holds a result for this exact image."""
    for p in providers:
        if not p.status().available:
            continue
        if isinstance(p, BatchArtifactProvider) and (image_sha256 is None or p.lookup(image_sha256) is None):
            continue
        return p
    return None
