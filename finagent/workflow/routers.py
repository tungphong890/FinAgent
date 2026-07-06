"""Conditional-edge routing functions."""

from __future__ import annotations

from finagent.core.config import get_settings
from finagent.core.state import FinAgentState

ANALYSIS_NODES = ["ratio_analysis", "liquidity_analysis", "risk_detection",
                  "peer_comparison", "sentiment_analysis"]


def route_after_extraction(state: FinAgentState) -> str:
    """Low quality still proceeds (flagged) — design decision Section 5.
    Only a total failure (no periods) aborts to the degraded path."""
    if not state.get("periods"):
        return "aborted"
    return "proceed"


def route_after_validation(state: FinAgentState) -> list[str] | str:
    settings = get_settings()
    result = (state.get("validation_result") or {}).get("data") or {}
    if result.get("validation_passed", False):
        return ["bull_analysis", "bear_analysis"]   # parallel deliberation fan-out

    retries = state.get("validation_retries", 0)
    errors = result.get("errors") or []
    critical = [e for e in errors if e.get("severity") == "critical"
                and e.get("type") == "computation_mismatch"]
    # computation mismatches won't fix themselves by re-running LLM agents
    if critical or retries > settings.max_validation_retries:
        return "degraded"
    # retriable: ungrounded narratives / failed agents → re-run analysis layer
    return "retry"
