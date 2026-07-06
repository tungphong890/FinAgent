"""Liquidity & Cash Flow Agent — the 5-dimension framework (design Section 4.3).

Numbers are pre-computed; the deterministic part below also derives a
liquidity score and cash runway so the LLM has zero arithmetic to do.
"""

from __future__ import annotations

from typing import Optional

from finagent.agents.base_agent import BaseAgent
from finagent.agents.context_builder import (
    company_header, facts_summary, fmt_money, merged_statements, ratio_lines,
)
from finagent.core.state import AgentOutput, FinAgentState

SYSTEM_PROMPT = """
Bạn là chuyên gia phân tích dòng tiền và thanh khoản doanh nghiệp Việt Nam.

Mọi con số đã được tính sẵn — bạn CHỈ diễn giải, KHÔNG tự tính, KHÔNG bịa số.

FRAMEWORK 5 CHIỀU (phân tích đủ cả 5):
1. Thanh khoản ngắn hạn (0-12 tháng): khả năng trả nợ đến hạn
2. Chất lượng lợi nhuận: CFO/LNST, accruals — lợi nhuận có thành tiền không?
3. Xu hướng dòng tiền: CFO/FCF qua các kỳ; cơ cấu CFO+/CFI-/CFF- là lý tưởng
4. Cấu trúc nợ & khả năng trả nợ: kỳ hạn, DSCR, refinancing risk
5. Rủi ro thanh khoản ngoại sinh: mùa vụ, tập trung khách hàng (nếu có dữ liệu)

OUTPUT JSON:
{
  "dimension_analysis": {"short_term": "...", "earnings_quality": "...",
                          "cashflow_trend": "...", "debt_structure": "...",
                          "external_risks": "..."},
  "liquidity_risks": ["rủi ro cụ thể, có số liệu dẫn chứng"],
  "key_findings": ["4-6 phát hiện quan trọng nhất"],
  "confidence": 0.0-1.0
}
"""


class LiquidityAgent(BaseAgent):
    name = "liquidity_analysis"
    temperature = 0.2
    max_tokens = 5120

    async def _run(self, state: FinAgentState, output: AgentOutput) -> None:
        score, runway, derivation = self._deterministic_scores(state)
        output.reasoning_chain.extend(derivation)

        prompt = f"""{company_header(state)}

SỐ LIỆU CHÍNH:
{facts_summary(state)}

CHỈ SỐ THANH KHOẢN & DÒNG TIỀN (đã tính sẵn):
{ratio_lines(state, groups=["liquidity", "cash_flow", "solvency"])}

ĐIỂM THANH KHOẢN (tính deterministic): {score:.1f}/10
CASH RUNWAY (ước tính): {f"{runway:.0f} tháng" if runway is not None else "không tính được"}

Diễn giải theo framework 5 chiều, OUTPUT JSON đúng schema."""

        parsed = await self.ask_json(prompt, SYSTEM_PROMPT, output)
        output.data = {
            "liquidity_score": score,
            "cash_runway_months": runway,
            "dimension_analysis": parsed.get("dimension_analysis") or {},
            "liquidity_risks": parsed.get("liquidity_risks") or [],
            "key_findings": parsed.get("key_findings") or [],
        }
        output.confidence_score = float(parsed.get("confidence") or 0.7)

    def _deterministic_scores(
        self, state: FinAgentState,
    ) -> tuple[float, Optional[float], list[str]]:
        """Liquidity score 0-10 from computed ratios; cash runway in months."""
        periods = state.get("periods") or []
        if not periods:
            return 0.0, None, ["Không có kỳ dữ liệu"]
        latest = periods[-1]
        ratios = (state.get("computed_ratios") or {}).get(latest, {})

        def val(name: str) -> Optional[float]:
            return (ratios.get(name) or {}).get("value")

        chain: list[str] = []
        score = 5.0
        rules: list[tuple[str, Optional[float], float, float, float]] = [
            # (ratio, value, good_threshold, bad_threshold, weight)
            ("current_ratio", val("current_ratio"), 1.5, 1.0, 1.5),
            ("quick_ratio", val("quick_ratio"), 1.0, 0.5, 1.0),
            ("operating_cash_ratio", val("operating_cash_ratio"), 0.4, 0.0, 1.5),
            ("cfo_to_net_income", val("cfo_to_net_income"), 1.0, 0.5, 1.0),
            ("debt_service_coverage", val("debt_service_coverage"), 1.5, 1.0, 2.0),
        ]
        for name, value, good, bad, weight in rules:
            if value is None:
                continue
            if value >= good:
                score += weight
                chain.append(f"{name}={value:.2f} ≥ {good} → +{weight}")
            elif value < bad:
                score -= weight
                chain.append(f"{name}={value:.2f} < {bad} → -{weight}")
        score = max(0.0, min(10.0, score))

        # cash runway: months the company survives on cash if CFO stops
        merged = merged_statements(state).get(latest, {})
        cash = merged.get("cash_and_equivalents")
        opex = None
        if merged.get("cogs") is not None:
            opex = abs(merged["cogs"]) + abs(merged.get("selling_expenses") or 0) \
                + abs(merged.get("admin_expenses") or 0)
        runway = None
        if cash is not None and opex and opex > 0:
            runway = cash / (opex / 12)
            chain.append(f"Runway = tiền {fmt_money(cash)} / chi phí HĐ {fmt_money(opex)}/năm "
                         f"= {runway:.0f} tháng")
        return score, runway, chain
