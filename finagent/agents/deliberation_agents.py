"""Deliberation layer — Bull, Bear and Synthesis agents (design Section 4.8).

Bull and Bear run in PARALLEL on identical validated inputs (adversarial
independence); Synthesis weighs both. Hard guardrails are enforced in code,
not in prompts:
- CRITICAL risk / unexplained going-concern → APPROVE/BUY is downgraded.
- Confidence < 0.6 forces an explicit "needs more information" list.
"""

from __future__ import annotations

from finagent.agents.base_agent import BaseAgent
from finagent.agents.context_builder import (
    agent_findings_summary, company_header, ratio_lines, scores_summary,
)
from finagent.core.state import (
    RECOMMENDATIONS_BY_USE_CASE, AgentOutput, FinAgentState, Recommendation, UseCase,
)

BULL_SYSTEM = """
Bạn là CHUYÊN GIA PHÂN TÍCH LẠC QUAN (Bull Analyst).

Xây dựng luận điểm TỐT NHẤT có thể cho doanh nghiệp, CHỈ từ dữ liệu đã cho.
Được phép: nhấn mạnh điểm tích cực, đặt điểm tiêu cực trong bối cảnh có lợi.
KHÔNG được: bịa số liệu, bỏ qua hoàn toàn rủi ro nghiêm trọng (phải nhắc đến
nhưng có thể lập luận giảm nhẹ).

OUTPUT JSON:
{"thesis": "1 câu luận điểm chính",
 "arguments": [{"point": "...", "evidence": "dẫn số liệu cụ thể từ dữ liệu"}],
 "catalysts": ["yếu tố hỗ trợ tăng trưởng"],
 "acknowledged_risks": [{"risk": "...", "mitigation_argument": "..."}],
 "confidence": 0.0-1.0}
"""

BEAR_SYSTEM = """
Bạn là CHUYÊN GIA PHÂN TÍCH THẬN TRỌNG (Bear Analyst).

Xây dựng luận điểm RỦI RO NHẤT có thể, CHỈ từ dữ liệu đã cho.
Được phép: nhấn mạnh rủi ro, diễn giải điểm không chắc chắn theo hướng tiêu cực.
KHÔNG được: bịa số liệu, phóng đại ngoài phạm vi dữ liệu.
Trọng tâm: kịch bản xấu nhất, rủi ro mất vốn vĩnh viễn, downside.

OUTPUT JSON:
{"thesis": "1 câu luận điểm chính",
 "arguments": [{"point": "...", "evidence": "dẫn số liệu cụ thể từ dữ liệu"}],
 "worst_case_scenario": "mô tả kịch bản xấu nhất có cơ sở",
 "deal_breakers": ["yếu tố đủ nghiêm trọng để từ chối/bán"],
 "confidence": 0.0-1.0}
"""

SYNTHESIS_SYSTEM = """
Bạn là TRƯỞNG BỘ PHẬN PHÂN TÍCH — người ra quyết định cuối cùng.

INPUT: luận điểm Bull và Bear trên cùng một bộ dữ liệu đã validate.

NHIỆM VỤ:
1. Đánh giá trọng lượng từng luận điểm (dựa trên bằng chứng, không dựa văn phong)
2. Điểm ĐỒNG THUẬN giữa hai bên = độ tin cậy cao; điểm TRANH LUẬN = tin cậy thấp
3. Kết luận: recommendation ∈ {allowed_recommendations}
4. Ba kịch bản (base/bull/bear) với xác suất ước tính, tổng = 1.0

NGUYÊN TẮC CỨNG:
- Rủi ro CRITICAL chưa được giải thích thỏa đáng → không được APPROVE/BUY
- confidence < 0.6 → bắt buộc liệt kê "needs_more_info"

OUTPUT JSON:
{"recommendation": "...", "confidence": 0.0-1.0,
 "rationale": "đoạn lập luận chính, 150-300 từ",
 "agreements": ["điểm hai bên đồng thuận"],
 "disagreements": ["điểm tranh luận và bên nào thuyết phục hơn, vì sao"],
 "conditions": ["điều kiện kèm theo nếu áp dụng (covenant, giám sát...)"],
 "scenarios": {"base": {"description": "...", "probability": 0.5},
               "bull": {"description": "...", "probability": 0.25},
               "bear": {"description": "...", "probability": 0.25}},
 "needs_more_info": ["..."]}
"""


def _deliberation_context(state: FinAgentState) -> str:
    return f"""{company_header(state)}

TỔNG HỢP PHÁT HIỆN TỪ CÁC AGENT PHÂN TÍCH (đã qua validation):
{agent_findings_summary(state)}

MÔ HÌNH ĐIỂM SỐ:
{scores_summary(state)}

CHỈ SỐ CHÍNH:
{ratio_lines(state, groups=["profitability", "liquidity", "solvency", "growth", "cash_flow"])}"""


class BullAgent(BaseAgent):
    name = "bull_analysis"
    temperature = 0.3
    max_tokens = 3072

    async def _run(self, state: FinAgentState, output: AgentOutput) -> None:
        prompt = _deliberation_context(state) + "\n\nXây dựng bull case. OUTPUT JSON."
        parsed = await self.ask_json(prompt, BULL_SYSTEM, output)
        output.data = parsed if isinstance(parsed, dict) else {}
        output.confidence_score = float(output.data.get("confidence") or 0.6)
        output.reasoning_chain.append(
            f"Bull case: {len(output.data.get('arguments') or [])} luận điểm")


class BearAgent(BaseAgent):
    name = "bear_analysis"
    temperature = 0.3
    max_tokens = 3072

    async def _run(self, state: FinAgentState, output: AgentOutput) -> None:
        prompt = _deliberation_context(state) + "\n\nXây dựng bear case. OUTPUT JSON."
        parsed = await self.ask_json(prompt, BEAR_SYSTEM, output)
        output.data = parsed if isinstance(parsed, dict) else {}
        output.confidence_score = float(output.data.get("confidence") or 0.6)
        output.reasoning_chain.append(
            f"Bear case: {len(output.data.get('arguments') or [])} luận điểm")


class SynthesisAgent(BaseAgent):
    name = "synthesis"
    tier = "smart"           # final decision uses the stronger model
    temperature = 0.2
    max_tokens = 8192        # Pro thinking tokens count against this budget

    async def _run(self, state: FinAgentState, output: AgentOutput) -> None:
        use_case = UseCase(state.get("use_case", UseCase.HEALTH_CHECK.value))
        allowed = [r.value for r in RECOMMENDATIONS_BY_USE_CASE[use_case]]
        system = SYNTHESIS_SYSTEM.replace("{allowed_recommendations}", ", ".join(allowed))

        import json
        bull = (state.get("bull_case") or {}).get("data") or {}
        bear = (state.get("bear_case") or {}).get("data") or {}
        prompt = f"""{_deliberation_context(state)}

===== BULL CASE =====
{json.dumps(bull, ensure_ascii=False, indent=1)[:6000]}

===== BEAR CASE =====
{json.dumps(bear, ensure_ascii=False, indent=1)[:6000]}

Ra quyết định cuối cùng. OUTPUT JSON."""

        parsed = await self.ask_json(prompt, system, output)
        recommendation = str(parsed.get("recommendation", "")).upper().strip()
        confidence = float(parsed.get("confidence") or 0.5)

        # ---- hard guardrails (in code, not prompts) ----
        guard_notes: list[str] = []
        if recommendation not in allowed:
            fallback = {"credit_analysis": "APPROVE_WITH_CONDITIONS",
                        "investment_analysis": "HOLD",
                        "health_check": "MONITOR"}[use_case.value]
            guard_notes.append(
                f"LLM trả recommendation không hợp lệ ('{recommendation}') → dùng {fallback}")
            recommendation = fallback
            confidence = min(confidence, 0.5)

        risk_data = (state.get("risk_analysis") or {}).get("data") or {}
        overall_risk = risk_data.get("overall_risk_level")
        going_concern = risk_data.get("going_concern_probability")
        if recommendation in ("APPROVE", "BUY", "HEALTHY"):
            if overall_risk == "CRITICAL" or going_concern == "HIGH":
                downgrade = {"APPROVE": "APPROVE_WITH_CONDITIONS",
                             "BUY": "HOLD", "HEALTHY": "MONITOR"}[recommendation]
                guard_notes.append(
                    f"Guardrail: rủi ro {overall_risk}/going-concern {going_concern} "
                    f"→ hạ {recommendation} xuống {downgrade}")
                recommendation = downgrade
                confidence = min(confidence, 0.55)

        needs_more = parsed.get("needs_more_info") or []
        if confidence < 0.6 and not needs_more:
            needs_more = ["Confidence thấp nhưng LLM không nêu thông tin còn thiếu — "
                          "cần bổ sung dữ liệu (thuyết minh đầy đủ, lịch trả nợ, kế hoạch KD)"]

        output.data = {
            "recommendation": recommendation,
            "confidence": confidence,
            "rationale": parsed.get("rationale", ""),
            "agreements": parsed.get("agreements") or [],
            "disagreements": parsed.get("disagreements") or [],
            "conditions": parsed.get("conditions") or [],
            "scenarios": parsed.get("scenarios") or {},
            "needs_more_info": needs_more,
            "guardrail_notes": guard_notes,
        }
        output.confidence_score = confidence
        output.reasoning_chain.append(
            f"Kết luận: {recommendation} (confidence {confidence:.2f})")
        output.reasoning_chain.extend(guard_notes)
