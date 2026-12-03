"""Turn a Kaggle kernel log into plain text and classify the failure.

Categories (from the brief): authentication, kaggle_secrets, gpu_quota, gpu_memory,
dependency, network_download, api_incompatibility, invalid_metadata, schema_mismatch,
missing_artifacts, model_inference, incorrect_prediction, reconstruction, code_error,
unknown.  ``transient`` marks platform failures worth retrying with unchanged code.
"""
from __future__ import annotations

import json
import re

RULES = [  # (category, transient, regex) — first match wins, most specific first
    ("kaggle_secrets", False, r"KAGGLE_SECRET_MISSING|MODEL_DATASET_MISSING|UserSecretsClient|secret.*not (found|attached)"),
    ("authentication", False, r"\b401\b.*(huggingface|hf\.co)|GatedRepoError|Access to model .* is restricted|"
                              r"Cannot access gated repo|Unauthorized"),
    ("gpu_quota", True, r"quota|GPU (is )?not available|exceeded your .*accelerator"),
    ("gpu_memory", False, r"CUDA out of memory|OutOfMemoryError|ResourceExhaustedError|out of memory"),
    ("network_download", True, r"ConnectionError|ReadTimeout|Temporary failure in name resolution|"
                               r"HTTPSConnectionPool|Max retries exceeded|IncompleteRead|503 Service|502 Bad Gateway"),
    ("dependency", False, r"No matching distribution|ResolutionImpossible|ModuleNotFoundError|ImportError|"
                          r"pip.*subprocess-exited-with-error|undefined symbol|GLIBC"),
    ("schema_mismatch", False, r"ValidationError|validation error for DocumentResult"),
    ("missing_artifacts", False, r"Expected one parsed\.json|no page parsed|FileNotFoundError.*(parsed|result)\.json|"
                                 r"no parsed docs found"),
    ("api_incompatibility", False, r"AttributeError: .*(has no attribute)|TypeError: .*unexpected keyword|"
                                   r"got an unexpected keyword argument|NotImplementedError"),
    ("model_inference", False, r"TruncationError|RuntimeError: .*(CUDA|cuDNN)|Segmentation fault|"
                               r"PreconditionNotMet|InvalidArgumentError"),
    ("incorrect_prediction", False, r"AssertionError: .*(protected content lost|no page parsed|translation failures)"),
    ("reconstruction", False, r"missing assets|RECONSTRUCTION_FAILED"),
    ("code_error", False, r"NameError|SyntaxError|KeyError|IndexError|ValueError|AssertionError|TypeError"),
]


def to_text(raw: str) -> str:
    """Kaggle logs are a JSON list of {stream_name, time, data}; fall back to raw text."""
    try:
        ev = json.loads(raw)
        if isinstance(ev, list):
            return "".join(e.get("data", "") for e in ev if isinstance(e, dict))
    except Exception:
        pass
    return raw


def error_excerpt(text: str, n: int = 2500) -> str:
    i = text.find("Exception encountered at")
    if i == -1:
        i = text.rfind("Traceback (most recent call last)")
    return text[i:i + n] if i != -1 else text[-n:]


def classify(text: str) -> dict:
    exc = error_excerpt(text)
    for cat, transient, rx in RULES:
        if re.search(rx, exc, re.I) or (cat in ("kaggle_secrets", "gpu_quota") and re.search(rx, text, re.I)):
            sig = re.findall(r"^\w*(?:Error|Exception)[^\n]{0,160}", exc, re.M)
            return {"category": cat, "transient": transient, "signature": (sig[-1] if sig else cat)[:200],
                    "excerpt": exc[-1500:]}
    return {"category": "unknown", "transient": False, "signature": "unknown", "excerpt": exc[-1500:]}
