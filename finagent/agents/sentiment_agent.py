"""Sentiment Analysis Agent — qualitative signals from notes (thuyết minh) + news.

Purely qualitative by design; every observation must cite its source
("Thuyết minh tr.X" or news article). Numbers it mentions are still grounded
by the Validator like every other narrative.
"""

from __future__ import annotations

from finagent.agents.base_agent import BaseAgent
from finagent.agents.context_builder import company_header
from finagent.core.state import AgentOutput, FinAgentState

SYSTEM_PROMPT = """
Bạn là chuyên gia phân tích thông tin định tính tài chính Việt Nam.

NGUỒN 1 — THUYẾT MINH BCTC: tìm các tín hiệu:
- Thay đổi chính sách kế toán (đặc biệt nếu làm tăng lợi nhuận) → flag ngay
- Giao dịch với bên liên quan bất thường → flag ngay
- Nghĩa vụ nợ tiềm ẩn, bảo lãnh, cam kết ngoài bảng
- Thay đổi đơn vị kiểm toán, ý kiến kiểm toán không phải chấp nhận toàn phần
- Ngôn ngữ mô tả rủi ro (thẳng thắn vs né tránh)

NGUỒN 2 — TIN TỨC (nếu có): phân loại tích cực/tiêu cực/trung tính,
mức ảnh hưởng, độ tin cậy nguồn.

QUY TẮC:
1. MỖI nhận xét ghi rõ nguồn: "Thuyết minh tr.X" hoặc "Tin: [tiêu đề]"
2. KHÔNG suy diễn quá mức; thiếu dữ liệu thì nói thiếu dữ liệu
3. KHÔNG đưa ra con số không có trong nguồn

OUTPUT JSON:
{
  "notes_analysis": {"accounting_policy_changes": [...],
                      "related_party_transactions": [...],
                      "off_balance_sheet": [...], "audit_signals": [...],
                      "language_tone": "..."},
  "news_sentiment": {"overall": "positive|negative|neutral|no_data",
                      "items": [{"title": "...", "sentiment": "...", "impact": "..."}]},
  "qualitative_risk_score": 0.0-10.0,
  "key_qualitative_flags": ["..."],
  "key_findings": ["3-5 phát hiện"], "confidence": 0.0-1.0
}
"""


class SentimentAgent(BaseAgent):
    name = "sentiment_analysis"
    temperature = 0.2
    max_tokens = 4096

    async def _run(self, state: FinAgentState, output: AgentOutput) -> None:
        notes_text = (state.get("notes_data") or {}).get("raw_text", "")
        news = state.get("news_data") or []

        if not notes_text and not news:
            output.status = "partial"
            output.data = {
                "notes_analysis": {}, "news_sentiment": {"overall": "no_data", "items": []},
                "qualitative_risk_score": None,
                "key_qualitative_flags": [],
                "key_findings": ["Không có thuyết minh BCTC hoặc tin tức để phân tích định tính"],
            }
            output.confidence_score = 0.1
            output.reasoning_chain.append("Không có dữ liệu định tính — bỏ qua")
            return

        news_lines = "\n".join(
            f"- [{n.get('date', '?')}] {n.get('title', '')}: {n.get('summary', '')[:200]}"
            for n in news[:20]) or "(không có tin tức)"

        prompt = f"""{company_header(state)}

TRÍCH THUYẾT MINH BCTC (có thể không đầy đủ):
{notes_text[:15000] or '(không có thuyết minh)'}

TIN TỨC GẦN ĐÂY:
{news_lines}

Phân tích định tính. OUTPUT JSON đúng schema."""

        parsed = await self.ask_json(prompt, SYSTEM_PROMPT, output)
        output.data = {
            "notes_analysis": parsed.get("notes_analysis") or {},
            "news_sentiment": parsed.get("news_sentiment") or {},
            "qualitative_risk_score": parsed.get("qualitative_risk_score"),
            "key_qualitative_flags": parsed.get("key_qualitative_flags") or [],
            "key_findings": parsed.get("key_findings") or [],
        }
        output.confidence_score = float(parsed.get("confidence") or 0.5)
