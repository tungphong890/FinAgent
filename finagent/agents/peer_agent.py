"""Peer Comparison Agent — positioning vs industry benchmarks and peer data.

Benchmark numbers come from (1) live vnstock peer data when available, else
(2) the static estimate table — always labelled as estimates in the output.
"""

from __future__ import annotations

from finagent.agents.base_agent import BaseAgent
from finagent.agents.context_builder import company_header, fmt_ratio, ratio_lines
from finagent.core.state import AgentOutput, FinAgentState
from finagent.data.industry_benchmarks import BENCHMARK_SOURCE_LABEL, get_benchmarks

SYSTEM_PROMPT = """
Bạn là chuyên gia phân tích ngành và định vị cạnh tranh tại Việt Nam.

Mọi con số đã cho sẵn — KHÔNG tự tính, KHÔNG bịa số liệu ngành mới.
Benchmark là ƯỚC TÍNH — mọi so sánh phải nói rõ điều này.

NHIỆM VỤ:
1. Định vị công ty trong ngành (top/giữa/cuối) theo từng nhóm chỉ số
2. Lợi thế cạnh tranh tài chính và điểm yếu so với mặt bằng ngành
3. Lưu ý đặc thù ngành (VD: BĐS tồn kho cao là bình thường)

OUTPUT JSON:
{
  "positioning": "top|above_average|average|below_average|bottom|unknown",
  "positioning_statement": "2-3 câu",
  "comparison_table": [{"metric": "...", "company": "...", "benchmark": "...",
                         "assessment": "better|inline|worse"}],
  "strengths_vs_industry": ["..."], "weaknesses_vs_industry": ["..."],
  "key_findings": ["3-5 phát hiện"], "confidence": 0.0-1.0
}
"""


class PeerAgent(BaseAgent):
    name = "peer_comparison"
    temperature = 0.2
    max_tokens = 4096

    async def _run(self, state: FinAgentState, output: AgentOutput) -> None:
        industry = state.get("company_industry", "")
        benchmarks, source = get_benchmarks(industry)
        peer_data = state.get("peer_data") or {}

        if not benchmarks and not peer_data:
            output.status = "partial"
            output.data = {
                "positioning": "unknown",
                "positioning_statement": (
                    f"Không có dữ liệu benchmark cho ngành '{industry or 'không rõ'}' — "
                    "bỏ qua so sánh ngành, các phần khác không bị ảnh hưởng."),
                "comparison_table": [], "key_findings": [],
                "benchmark_source": "",
            }
            output.confidence_score = 0.2
            output.reasoning_chain.append("Không có benchmark ngành phù hợp")
            return

        benchmark_lines = "\n".join(
            f"- {name}: ~{fmt_ratio(value, 'percent' if 'margin' in name or name == 'roe' else 'ratio')}"
            for name, value in benchmarks.items())
        peer_lines = ""
        if peer_data.get("raw_latest_ratios"):
            peer_lines = "\nDỮ LIỆU THAM CHIẾU TỪ THỊ TRƯỜNG (vnstock):\n" + "\n".join(
                f"- {k}: {v}" for k, v in list(peer_data["raw_latest_ratios"].items())[:15])

        prompt = f"""{company_header(state)}

CHỈ SỐ CÔNG TY (đã tính sẵn):
{ratio_lines(state, groups=["profitability", "liquidity", "solvency", "efficiency"])}

BENCHMARK NGÀNH ({source or 'không có'}):
{benchmark_lines or '(trống)'}
{peer_lines}

So sánh và định vị. OUTPUT JSON đúng schema."""

        parsed = await self.ask_json(prompt, SYSTEM_PROMPT, output)
        output.data = {
            "positioning": parsed.get("positioning", "unknown"),
            "positioning_statement": parsed.get("positioning_statement", ""),
            "comparison_table": parsed.get("comparison_table") or [],
            "strengths_vs_industry": parsed.get("strengths_vs_industry") or [],
            "weaknesses_vs_industry": parsed.get("weaknesses_vs_industry") or [],
            "key_findings": parsed.get("key_findings") or [],
            "benchmark_source": source or BENCHMARK_SOURCE_LABEL,
        }
        output.confidence_score = min(0.6, float(parsed.get("confidence") or 0.5))
        output.flags.append("Benchmark ngành là ước tính — độ tin cậy giới hạn")
