"""Validator Agent — deterministic gate before deliberation.

Runs the three anti-hallucination tiers over everything produced so far:
1. re-verify stored ratios against their recorded inputs,
2. ground every number in the analysis agents' narratives,
3. sanity/consistency checks + completeness checks.

Purely deterministic — using an LLM to validate LLMs would be circular.
Critical errors route the workflow to a retry or a degraded path (routers.py).
"""

from __future__ import annotations

import json

from finagent.agents.base_agent import BaseAgent
from finagent.agents.context_builder import merged_statements
from finagent.core.anti_hallucination import (
    KnownValueIndex, ground_narrative, sanity_checks, verify_stored_ratios,
)
from finagent.core.config import get_settings
from finagent.core.state import AgentOutput, FinAgentState

NARRATIVE_AGENT_KEYS = ["ratio_analysis", "liquidity_analysis", "risk_analysis",
                        "peer_analysis", "sentiment_analysis"]
GROUNDING_THRESHOLD = 0.85  # narrative below this grounding rate is an error


class ValidatorAgent(BaseAgent):
    name = "validation"

    async def _run(self, state: FinAgentState, output: AgentOutput) -> None:
        errors: list[dict] = []
        warnings: list[str] = []

        # --- Tier 1: computational self-verification ---
        mismatches = verify_stored_ratios(state.get("computed_ratios") or {})
        for m in mismatches:
            errors.append({"severity": "critical", "type": "computation_mismatch",
                           "detail": m})
        output.reasoning_chain.append(
            f"Tier 1 (tính toán): {len(mismatches)} sai lệch")

        # --- Tier 2: source grounding of every narrative ---
        index = KnownValueIndex()
        index.add_from_facts([state.get("balance_sheet"),
                              state.get("income_statement"),
                              state.get("cash_flow_statement")])
        index.add_from_ratios(state.get("computed_ratios") or {})
        index.add_from_scores(state.get("computed_scores") or {})
        if state.get("market_data"):
            index.add_from_scores(state["market_data"])

        grounding_results: dict[str, float] = {}
        for key in NARRATIVE_AGENT_KEYS:
            agent_out = state.get(key)
            if not agent_out:
                continue
            text = json.dumps(agent_out.get("data") or {}, ensure_ascii=False)
            result = ground_narrative(text, index)
            grounding_results[key] = result["grounding_rate"]
            if result["ungrounded_claims"]:
                sample = ", ".join(str(c["value"]) for c in result["ungrounded_claims"][:5])
                message = (f"{key}: {len(result['ungrounded_claims'])} con số không có "
                           f"nguồn (grounding {result['grounding_rate']:.0%}); VD: {sample}")
                if result["grounding_rate"] < GROUNDING_THRESHOLD:
                    errors.append({"severity": "major", "type": "ungrounded_numbers",
                                   "agent": key, "detail": message})
                else:
                    warnings.append(message)
        output.reasoning_chain.append(
            f"Tier 2 (grounding): " + ", ".join(
                f"{k}={v:.0%}" for k, v in grounding_results.items()))

        # --- Tier 3: sanity & consistency ---
        issues = sanity_checks(state.get("computed_ratios") or {},
                               merged_statements(state))
        warnings.extend(issues)
        output.reasoning_chain.append(f"Tier 3 (sanity): {len(issues)} cảnh báo")

        # --- Completeness ---
        settings = get_settings()
        quality = state.get("extraction_quality", 0.0)
        if quality < settings.extraction_quality_threshold:
            warnings.append(
                f"Extraction quality thấp ({quality:.2f} < "
                f"{settings.extraction_quality_threshold}) — kết luận cần thận trọng")
        failed_agents = [k for k in NARRATIVE_AGENT_KEYS
                         if (state.get(k) or {}).get("status") == "failed"]
        for agent in failed_agents:
            if agent in ("ratio_analysis", "risk_analysis"):
                errors.append({"severity": "critical", "type": "agent_failed",
                               "agent": agent,
                               "detail": f"Agent cốt lõi {agent} thất bại"})
            else:
                warnings.append(f"Agent {agent} thất bại — báo cáo sẽ thiếu phần này")

        critical = [e for e in errors if e["severity"] == "critical"]
        passed = not critical
        output.data = {
            "validation_passed": passed,
            "errors": errors,
            "warnings": warnings,
            "grounding_rates": grounding_results,
        }
        output.confidence_score = 1.0 if passed and not errors else (0.6 if passed else 0.2)
        output.reasoning_chain.append(
            f"Kết luận: {'PASSED' if passed else 'FAILED'} "
            f"({len(critical)} lỗi nghiêm trọng, {len(errors)} lỗi, {len(warnings)} cảnh báo)")
