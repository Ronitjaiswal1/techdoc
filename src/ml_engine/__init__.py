"""Application-facing inference layer over :mod:`techdoc`.

One interface (:class:`InferenceProvider`), three implementations:

* :class:`LocalProvider`         - runs PP-StructureV3 + IndicTrans2 in-process (live).
* :class:`BatchArtifactProvider` - serves results that a verified Kaggle batch run already
                                   produced for byte-identical inputs (NOT live; labelled so).
* :class:`RemoteProvider`        - calls a separately hosted inference server over HTTP (live).

Every result carries a :class:`Provenance` record (``provenance.json``) stating which provider
produced it and whether it was live inference on the submitted image.  Kaggle is never treated as
a live endpoint: its outputs are only reachable through ``BatchArtifactProvider``.
"""
from .providers import (BatchArtifactProvider, InferenceProvider, JobOutput, LocalProvider, NotInBatchIndex,
                        Provenance, ProviderStatus, ProviderUnavailable, RemoteProvider, select_provider,
                        sha256_file)

__all__ = ["BatchArtifactProvider", "InferenceProvider", "JobOutput", "LocalProvider", "NotInBatchIndex",
           "Provenance", "ProviderStatus", "ProviderUnavailable", "RemoteProvider", "select_provider", "sha256_file"]
