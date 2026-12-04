"""Stage dependency graph.

parser (01) and translation (02) are independent.  reconstruction (03) needs a
verified parser output (file dependency via kernel_sources) and a passing
translation validation (quality gate: same canonical code).  review (04) needs 03.
"""
from __future__ import annotations

DEPENDS_ON = {
    "parser": [],
    "translation": [],
    "reconstruction": ["parser", "translation"],
    "review": ["reconstruction"],
    # batch-inference mode (pages queued by the application); run only via automation/batch_bridge.py
    "wheel_cache": [],
    "batch_parser": ["wheel_cache"],
    "batch_reconstruction": ["batch_parser"],
}
BATCH_STAGES = {"wheel_cache", "batch_parser", "batch_reconstruction"}


def ready(stage: str, state: dict) -> tuple[bool, list[str]]:
    missing = [d for d in DEPENDS_ON[stage] if state.get(d, {}).get("status") != "verified"]
    return (not missing, missing)


def topo_order() -> list[str]:
    done, order = set(), []

    def visit(s):
        if s in done:
            return
        for d in DEPENDS_ON[s]:
            visit(d)
        done.add(s)
        order.append(s)

    for s in DEPENDS_ON:
        visit(s)
    return order
