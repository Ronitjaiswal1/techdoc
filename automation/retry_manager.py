"""Bounded retry policy.

* transient platform failures (network, temporary quota): retry the *same* code,
  at most ``max_retries`` times per failure signature;
* code / model failures: never resubmit unchanged code (same notebook SHA-256) —
  a new corrective change is required; a changed SHA resets nothing but is allowed
  up to ``max_retries`` attempts per distinct signature.
"""
from __future__ import annotations


def may_submit(stage_state: dict, new_sha: str, max_retries: int = 3) -> tuple[bool, str]:
    attempts = stage_state.get("attempts", [])
    if not attempts:
        return True, "first submission"
    last = attempts[-1]
    if last.get("status") in ("verified",) and last.get("sha256") == new_sha:
        return False, "identical code already verified; nothing to do (use --force to rerun)"
    err = last.get("error") or {}
    if not err:
        return True, "previous attempt did not fail"
    same_sig = [a for a in attempts if (a.get("error") or {}).get("signature") == err.get("signature")]
    if len(same_sig) >= max_retries:
        return False, f"failure '{err.get('signature')}' already seen {len(same_sig)}x (max {max_retries})"
    if err.get("transient"):
        return True, "transient platform failure; retrying"
    if last.get("sha256") == new_sha:
        return False, "previous attempt failed with a code/model error and the notebook is unchanged"
    return True, "code changed since the failed attempt"
