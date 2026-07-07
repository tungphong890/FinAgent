"""Risk Detection Agent — deterministic rule engine + LLM enrichment.

The A/B/C/D risk catalog from design Section 4.4 is implemented as PURE PYTHON
rules over pre-computed data, so a risk flag can never be hallucinated. The
LLM's only job is to enrich confirmed flags with better descriptions and
management questions; if the LLM fails, template descriptions remain.

Standard Beneish sub-index thresholds (Beneish 1999) are used — the design
doc's "GMI < 1" was inverted; deterioration is GMI > 1.193.
"""

from __future__ import annotations

from typing import Optional

from finagent.agents.base_agent import BaseAgent
from finagent.agents.context_builder import (
    company_header, fmt_money, merged_statements,
)
from finagent.core.state import AgentOutput, FinAgentState, RiskFlag, RiskLevel

BENEISH_THRESHOLDS = {"DSRI": 1.465, "GMI": 1.193, "AQI": 1.254, "SGI": 1.607,
                      "DEPI": 1.077, "TATA": 0.031, "LVGI": 1.111}

ENRICH_SYSTEM_PROMPT = """
Bạn là chuyên gia kiểm toán rủi ro tài chính Việt Nam.

Danh sách cờ rủi ro dưới đây đã được PHÁT HIỆN BẰNG QUY TẮC XÁC ĐỊNH trên số
liệu thật — không được thêm/bớt cờ, không được thay đổi mức độ nghiêm trọng.

Nhiệm vụ: với MỖI cờ, viết lại:
- "description": giải thích rõ tại sao đây là rủi ro, dẫn đúng số liệu cho sẵn
- "recommendation": hành động giảm thiểu cụ thể
- "management_question": câu hỏi ban lãnh đạo cần trả lời

Phân biệt rõ "rủi ro thực sự" vs "đặc thù bình thường của ngành" trong mô tả
(VD: tồn kho cao là bình thường với bất động sản).

OUTPUT JSON: {"flags": [{"flag_id": "...", "description": "...",
"recommendation": "...", "management_question": "..."}],
"overall_comment": "...", "confidence": 0.0-1.0}
"""


class RiskAgent(BaseAgent):
    name = "risk_detection"
    temperature = 0.1
    max_tokens = 5120

    async def _run(self, state: FinAgentState, output: AgentOutput) -> None:
        flags = self._rule_engine(state, output)
        overall = self._overall_level(flags)
        output.reasoning_chain.append(
            f"Rule engine phát hiện {len(flags)} cờ rủi ro; mức tổng thể: {overall}")

        if flags:
            await self._enrich_with_llm(state, flags, output)

        scores = state.get("computed_scores") or {}
        output.data = {
            "overall_risk_level": overall,
            "risk_flags": [f.model_dump() for f in flags],
            "altman": scores.get("altman"),
            "beneish": scores.get("beneish"),
            "piotroski": scores.get("piotroski"),
            "going_concern_probability": self._going_concern(flags),
            "critical_questions": [f.management_question for f in flags
                                   if f.management_question],
            "key_findings": [f"[{f.severity.value}] {f.title}" for f in flags[:8]]
                            or ["Không phát hiện cờ rủi ro trọng yếu nào"],
        }
        output.confidence_score = 0.85  # rule-based detection: high confidence

    # ------------------------------------------------------------------
    def _rule_engine(self, state: FinAgentState, output: AgentOutput) -> list[RiskFlag]:
        merged = merged_statements(state)
        periods = state.get("periods") or []
        computed = state.get("computed_ratios") or {}
        scores = state.get("computed_scores") or {}
        flags: list[RiskFlag] = []

        def ratio(period: str, name: str) -> Optional[float]:
            return ((computed.get(period) or {}).get(name) or {}).get("value")

        def series(name: str, source: str = "ratio") -> list[Optional[float]]:
            if source == "ratio":
                return [ratio(p, name) for p in periods]
            return [(merged.get(p) or {}).get(name) for p in periods]

        def add(flag_id: str, category: str, severity: RiskLevel, title: str,
                description: str, evidence: dict, question: str = "") -> None:
            flags.append(RiskFlag(
                flag_id=flag_id, category=category, severity=severity,
                title=title, description=description, evidence_values=evidence,
                management_question=question, confidence=0.9,
            ))
            output.reasoning_chain.append(f"Flag {flag_id}: {title}")

        # ═══ GROUP A — GOING CONCERN ═══
        wc = series("working_capital")
        wc_known = [v for v in wc if v is not None]
        if len(wc_known) >= 2 and all(v < 0 for v in wc_known[-2:]):
            add("A1", "going_concern", RiskLevel.HIGH,
                "Vốn lưu động âm nhiều kỳ liên tục",
                f"Vốn lưu động ròng âm {len([v for v in wc_known if v < 0])} kỳ "
                f"(gần nhất: {fmt_money(wc_known[-1])}).",
                {"working_capital_by_period": dict(zip(periods, wc))},
                "Kế hoạch tái cấu trúc nguồn vốn ngắn hạn là gì?")

        latest = merged.get(periods[-1], {}) if periods else {}
        re_, cc = latest.get("retained_earnings"), latest.get("charter_capital")
        if re_ is not None and cc and re_ < -0.5 * cc:
            add("A2", "going_concern", RiskLevel.CRITICAL,
                "Lỗ lũy kế vượt 50% vốn điều lệ",
                f"Lỗ lũy kế {fmt_money(re_)} so với vốn điều lệ {fmt_money(cc)}.",
                {"retained_earnings": re_, "charter_capital": cc},
                "Doanh nghiệp có kế hoạch bù đắp lỗ lũy kế như thế nào?")

        cfo = series("cfo", "merged")
        cfo_known = [v for v in cfo if v is not None]
        if len(cfo_known) >= 3 and all(v < 0 for v in cfo_known[-3:]):
            add("A3", "going_concern", RiskLevel.CRITICAL,
                "CFO âm 3 kỳ liên tục",
                "Dòng tiền từ hoạt động kinh doanh âm 3 kỳ liên tiếp — "
                "hoạt động cốt lõi không tạo ra tiền.",
                {"cfo_by_period": dict(zip(periods, cfo))},
                "Nguồn tiền nào đang tài trợ cho hoạt động kinh doanh?")
        elif len(cfo_known) >= 2 and all(v < 0 for v in cfo_known[-2:]):
            add("A3b", "going_concern", RiskLevel.HIGH,
                "CFO âm 2 kỳ liên tục",
                "Dòng tiền hoạt động kinh doanh âm 2 kỳ liên tiếp.",
                {"cfo_by_period": dict(zip(periods, cfo))},
                "Khi nào CFO dự kiến dương trở lại?")

        altman = scores.get("altman") or {}
        if altman.get("zone") == "distress":
            add("A4", "going_concern", RiskLevel.HIGH,
                f"Altman Z-Score trong vùng nguy hiểm ({altman.get('score'):.2f})",
                f"Z-Score ({altman.get('selected_variant')}) = {altman.get('score'):.2f}, "
                "dưới ngưỡng distress — xác suất kiệt quệ tài chính cao theo mô hình Altman.",
                {"altman": {"score": altman.get("score"),
                            "variant": altman.get("selected_variant")}},
                "Ban lãnh đạo đánh giá thế nào về khả năng hoạt động liên tục?")

        # ═══ GROUP B — MANIPULATION SIGNALS (Beneish + derived) ═══
        beneish = scores.get("beneish") or {}
        indices = beneish.get("indices") or {}
        for key, threshold in BENEISH_THRESHOLDS.items():
            value = indices.get(key)
            if value is not None and value > threshold:
                add(f"B-{key}", "fraud_indicator", RiskLevel.MEDIUM,
                    f"Chỉ số Beneish {key} vượt ngưỡng ({value:.2f} > {threshold})",
                    f"{key} = {value:.2f} vượt ngưỡng {threshold} theo mô hình Beneish.",
                    {key: value, "threshold": threshold},
                    f"Yếu tố nào giải thích biến động bất thường của {key}?")
        if beneish.get("signal") == "strong_manipulation_signal":
            add("B0", "fraud_indicator", RiskLevel.HIGH,
                f"Beneish M-Score = {beneish.get('score'):.2f} — tín hiệu thao túng mạnh",
                "M-Score vượt -1.78: hồ sơ tài chính giống nhóm công ty từng "
                "thao túng lợi nhuận trong nghiên cứu gốc của Beneish.",
                {"m_score": beneish.get("score")},
                "Đề nghị giải trình chính sách ghi nhận doanh thu và dồn tích.")

        rev = series("revenue", "merged")
        if (len(periods) >= 2 and rev[-1] and rev[-2] and cfo[-1] is not None
                and cfo[-2] is not None):
            rev_growth = (rev[-1] - rev[-2]) / abs(rev[-2])
            if rev_growth > 0.10 and cfo[-1] < cfo[-2]:
                add("B6", "fraud_indicator", RiskLevel.MEDIUM,
                    "Doanh thu tăng nhưng CFO giảm",
                    f"Doanh thu tăng {rev_growth:.1%} nhưng CFO giảm từ "
                    f"{fmt_money(cfo[-2])} xuống {fmt_money(cfo[-1])} — "
                    "lợi nhuận có thể chỉ nằm trên sổ sách.",
                    {"revenue_growth": rev_growth, "cfo_current": cfo[-1],
                     "cfo_previous": cfo[-2]},
                    "Vì sao tăng trưởng doanh thu không chuyển thành dòng tiền?")

        ar = series("accounts_receivable", "merged")
        if len(periods) >= 2 and all(x is not None for x in (ar[-1], ar[-2], rev[-1], rev[-2])) \
                and ar[-2] > 0 and rev[-2] > 0:
            ar_growth = (ar[-1] - ar[-2]) / ar[-2]
            rev_growth = (rev[-1] - rev[-2]) / abs(rev[-2])
            if ar_growth > rev_growth + 0.20:
                add("B7", "fraud_indicator", RiskLevel.MEDIUM,
                    "Phải thu tăng nhanh hơn doanh thu đáng kể",
                    f"Phải thu tăng {ar_growth:.1%} trong khi doanh thu tăng "
                    f"{rev_growth:.1%} — rủi ro doanh thu ảo hoặc nới lỏng tín dụng quá mức.",
                    {"receivables_growth": ar_growth, "revenue_growth": rev_growth},
                    "Chính sách công nợ có thay đổi không? Có khách hàng lớn chậm trả?")

        inv = series("inventory", "merged")
        cogs = series("cogs", "merged")
        if len(periods) >= 2 and all(x is not None for x in (inv[-1], inv[-2], cogs[-1], cogs[-2])) \
                and inv[-2] > 0 and abs(cogs[-2]) > 0:
            inv_growth = (inv[-1] - inv[-2]) / inv[-2]
            cogs_growth = (abs(cogs[-1]) - abs(cogs[-2])) / abs(cogs[-2])
            if inv_growth > cogs_growth + 0.20:
                add("B8", "fraud_indicator", RiskLevel.MEDIUM,
                    "Tồn kho tăng nhanh hơn giá vốn đáng kể",
                    f"Tồn kho tăng {inv_growth:.1%} so với giá vốn tăng {cogs_growth:.1%} — "
                    "rủi ro tồn kho ứ đọng hoặc vốn hóa chi phí vào tồn kho.",
                    {"inventory_growth": inv_growth, "cogs_growth": cogs_growth},
                    "Cơ cấu tồn kho theo tuổi như thế nào? Có cần trích lập dự phòng?")

        # ═══ GROUP C — STRUCTURAL ═══
        de = series("debt_to_equity")
        de_known = [v for v in de if v is not None]
        if len(de_known) >= 3 and de_known[-1] > de_known[-2] > de_known[-3]:
            add("C2", "structural", RiskLevel.MEDIUM,
                "D/E tăng liên tục qua các kỳ",
                f"Hệ số nợ/vốn CSH tăng liên tục: "
                + " → ".join(f"{v:.2f}" for v in de_known[-3:]) + ".",
                {"de_by_period": dict(zip(periods, de))},
                "Chiến lược cơ cấu vốn dài hạn là gì?")

        icr = ratio(periods[-1], "interest_coverage") if periods else None
        if icr is not None and icr < 2.0:
            severity = RiskLevel.HIGH if icr < 1.5 else RiskLevel.MEDIUM
            add("C3", "structural", severity,
                f"Khả năng trả lãi vay thấp (ICR = {icr:.2f})",
                f"EBIT chỉ gấp {icr:.2f} lần chi phí lãi vay (an toàn: ≥ 2.0).",
                {"interest_coverage": icr},
                "Kế hoạch giảm chi phí lãi vay hoặc tăng EBIT?")

        dscr = ratio(periods[-1], "debt_service_coverage") if periods else None
        if dscr is not None and dscr < 1.25:
            # A low DSCR is NOT distress when it merely reflects revolving-debt
            # turnover: the firm has positive operating cash flow (dscr >= 0),
            # comfortably covers interest (strong ICR), is solvent (positive
            # equity) and is not in the Altman distress zone. Such companies
            # roll large gross principal each year without difficulty (e.g.
            # FPT/PNJ). Genuine distress instead shows a NEGATIVE DSCR (CFO
            # burning cash) or pairs with negative equity / Altman distress —
            # those keep the CRITICAL severity. (Diagnosed in EVAL 3 backtest.)
            icr_now = ratio(periods[-1], "interest_coverage")
            equity_now = latest.get("equity")
            altman_zone = (scores.get("altman") or {}).get("zone")
            revolving_not_distress = (
                dscr >= 0 and icr_now is not None and icr_now >= 3.0
                and equity_now is not None and equity_now > 0
                and altman_zone != "distress")
            if dscr < 1.0:
                severity = RiskLevel.MEDIUM if revolving_not_distress else RiskLevel.CRITICAL
            else:
                severity = RiskLevel.LOW if revolving_not_distress else RiskLevel.HIGH
            context = (" Tuy nhiên khả năng trả lãi (ICR) mạnh, vốn chủ sở hữu dương "
                       "và Altman ngoài vùng nguy hiểm — DSCR thấp chủ yếu do quay vòng "
                       "nợ gốc lớn trong kỳ, không phải dấu hiệu kiệt quệ."
                       if revolving_not_distress else "")
            add("C5", "structural", severity,
                f"DSCR dưới ngưỡng an toàn ({dscr:.2f})",
                f"Dòng tiền HĐKD chỉ đáp ứng {dscr:.2f} lần nghĩa vụ nợ "
                f"(lãi + gốc đến hạn); ngưỡng ngân hàng thường yêu cầu ≥ 1.25.{context}",
                {"dscr": dscr, "interest_coverage": icr_now},
                "Nguồn trả nợ bổ sung ngoài CFO là gì?")

        # ═══ GROUP D — BUSINESS ═══
        gm = series("gross_profit_margin")
        gm_known = [v for v in gm if v is not None]
        if len(gm_known) >= 3 and gm_known[-1] < gm_known[-2] < gm_known[-3]:
            add("D1", "business", RiskLevel.MEDIUM,
                "Biên lợi nhuận gộp giảm liên tục",
                "Biên gộp giảm qua 3 kỳ liên tiếp: "
                + " → ".join(f"{v:.1%}" for v in gm_known[-3:])
                + " — áp lực cạnh tranh hoặc chi phí đầu vào tăng.",
                {"gross_margin_by_period": dict(zip(periods, gm))},
                "Nguyên nhân chính khiến biên gộp suy giảm là gì?")

        capex = series("capex", "merged")
        dep = series("depreciation", "merged")
        if capex[-1] is not None and dep[-1] is not None and dep[-1] > 0 \
                and abs(capex[-1]) < 0.5 * abs(dep[-1]):
            add("D3", "business", RiskLevel.LOW,
                "CAPEX thấp bất thường so với khấu hao",
                f"CAPEX ({fmt_money(abs(capex[-1]))}) < 50% khấu hao "
                f"({fmt_money(abs(dep[-1]))}) — dấu hiệu thiếu đầu tư tái tạo tài sản.",
                {"capex": abs(capex[-1]), "depreciation": abs(dep[-1])},
                "Kế hoạch đầu tư TSCĐ 2-3 năm tới như thế nào?")

        at = series("asset_turnover")
        at_known = [v for v in at if v is not None]
        if len(at_known) >= 3 and at_known[-1] < at_known[-2] < at_known[-3]:
            add("D4", "business", RiskLevel.LOW,
                "Vòng quay tài sản giảm liên tục",
                "Hiệu quả sử dụng tài sản giảm qua 3 kỳ: "
                + " → ".join(f"{v:.2f}" for v in at_known[-3:]) + ".",
                {"asset_turnover_by_period": dict(zip(periods, at))})

        severity_order = {RiskLevel.CRITICAL: 0, RiskLevel.HIGH: 1,
                          RiskLevel.MEDIUM: 2, RiskLevel.LOW: 3}
        flags.sort(key=lambda f: severity_order[f.severity])
        return flags

    # ------------------------------------------------------------------
    @staticmethod
    def _overall_level(flags: list[RiskFlag]) -> str:
        counts = {level: sum(1 for f in flags if f.severity == level)
                  for level in RiskLevel}
        if counts[RiskLevel.CRITICAL]:
            return RiskLevel.CRITICAL.value
        if counts[RiskLevel.HIGH] >= 2:
            return RiskLevel.CRITICAL.value
        if counts[RiskLevel.HIGH] or counts[RiskLevel.MEDIUM] >= 3:
            return RiskLevel.HIGH.value
        if counts[RiskLevel.MEDIUM]:
            return RiskLevel.MEDIUM.value
        return RiskLevel.LOW.value

    @staticmethod
    def _going_concern(flags: list[RiskFlag]) -> str:
        gc = [f for f in flags if f.category == "going_concern"]
        if any(f.severity == RiskLevel.CRITICAL for f in gc):
            return "HIGH"
        if gc:
            return "MEDIUM"
        return "LOW"

    async def _enrich_with_llm(self, state: FinAgentState,
                               flags: list[RiskFlag], output: AgentOutput) -> None:
        flag_lines = "\n".join(
            f"- {f.flag_id} [{f.severity.value}] {f.title}: {f.description} "
            f"| bằng chứng: {f.evidence_values}"
            for f in flags)
        prompt = f"""{company_header(state)}

CÁC CỜ RỦI RO ĐÃ PHÁT HIỆN (bằng quy tắc xác định):
{flag_lines}

Viết lại description/recommendation/management_question cho từng cờ. OUTPUT JSON."""
        try:
            parsed = await self.ask_json(prompt, ENRICH_SYSTEM_PROMPT, output)
            by_id = {f.get("flag_id"): f for f in (parsed.get("flags") or [])}
            for flag in flags:
                enriched = by_id.get(flag.flag_id)
                if not enriched:
                    continue
                flag.description = enriched.get("description") or flag.description
                flag.recommendation = enriched.get("recommendation") or flag.recommendation
                flag.management_question = (enriched.get("management_question")
                                            or flag.management_question)
            output.reasoning_chain.append("LLM đã enrich mô tả các cờ rủi ro")
        except Exception as exc:
            output.flags.append(f"LLM enrichment thất bại (giữ mô tả template): {exc}")
