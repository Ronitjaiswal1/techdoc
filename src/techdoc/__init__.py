"""techdoc — English→Hindi technical document intelligence (MVP).

Single source of truth for all logic shared by the Kaggle kernels.  The kernel
notebooks are *generated* from ``notebooks/src`` by ``automation/build_kernels.py``,
which embeds this package verbatim, so a fix here reaches every notebook.

Heavy ML dependencies (paddle, torch, transformers) are imported lazily inside the
functions that need them so the package (and its tests) run on a plain laptop.
"""

__version__ = "0.2.0"
SCHEMA_VERSION = "1.2"
