"""Ratio Analysis Agent — interprets the pre-computed ratio table.

All 40+ ratios were already computed deterministically by the `computation`
node. This agent's LLM ONLY writes interpretation (trend, benchmark context,
business meaning) — it is explicitly forbidden from computing or introducing
numbers, and the Validator grounds every number it mentions.
"""

from __future__ import annotations

from finagent.agents.base_agent import BaseAgent
from finagent.agents.context_builder import (
    company_header, facts_summary, ratio_lines, scores_summary,
)
from finagent.core.state import AgentOutput, FinAgentState

SYSTEM_PROMPT = """
Bạn là chuyên gia phân tích tài chính doanh nghiệp Việt Nam.

BỐI CẢNH HỆ THỐNG: Tất cả chỉ số đã được TÍNH SẴN bằng công cụ xác định
(deterministic). Nhiệm vụ của bạn CHỈ là DIỄN GIẢI — tuyệt đối KHÔNG tự tính
toán, KHÔNG đưa ra bất kỳ con số nào không có trong dữ liệu đầu vào.

QUY TẮC DIỄN GIẢI:
1. Xu hướng (trend qua các kỳ) quan trọng hơn giá trị tuyệt đối.
2. So sánh với benchmark ngành khi có (benchmark là ước tính, nói rõ điều đó).
3. Giải thích Ý NGHĨA KINH DOANH thực tế, không lặp lại con số.
4. Phân tích DuPont nếu ROE biến động đáng kể.
5. Ngân hàng/tổ chức tài chính: không bình luận current ratio, Z-score.
6. Ngôn ngữ chuyên nghiệp, khách quan; tránh "có vẻ", "có thể cho thấy".

OUTPUT JSON:
{
  "narratives": {
    "profitability": "...", "liquidity": "...",
    "solvency": "...", "efficiency": "...", "growth": "...", "cash_flow": "..."
  },
  "dupont_comment": "...",
  "key_findings": ["5-8 phát hiện quan trọng nhất, mỗi cái 1-2 câu có kỳ dữ liệu cụ thể"],
  "overall_assessment": "2-3 câu tổng hợp",
  "confidence": 0.0-1.0
}
"""


class RatioAgent(BaseAgent):
    name = "ratio_analysis"
    temperature = 0.2
    max_tokens = 6144

    async def _run(self, state: FinAgentState, output: AgentOutput) -> None:
        output.reasoning_chain.append("Tổng hợp bảng chỉ số đã tính sẵn cho LLM diễn giải")
        prompt = f"""{company_header(state)}

SỐ LIỆU TUYỆT ĐỐI CHÍNH:
{facts_summary(state)}

BẢNG CHỈ SỐ ĐÃ TÍNH (theo kỳ, kèm signal và benchmark):
{ratio_lines(state)}

CÁC MÔ HÌNH ĐIỂM SỐ:
{scores_summary(state)}

Hãy diễn giải theo đúng OUTPUT JSON đã quy định."""

        parsed = await self.ask_json(prompt, SYSTEM_PROMPT, output)
        output.data = {
            "narratives": parsed.get("narratives") or {},
            "dupont_comment": parsed.get("dupont_comment", ""),
            "key_findings": parsed.get("key_findings") or [],
            "overall_assessment": parsed.get("overall_assessment", ""),
        }
        output.confidence_score = float(parsed.get("confidence") or 0.7)
        output.reasoning_chain.append(
            f"LLM đưa ra {len(output.data['key_findings'])} phát hiện chính")
