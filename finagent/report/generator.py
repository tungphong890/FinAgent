"""Chunked report generation engine.

- One LLM call per section (never the whole report at once) with per-section
  context blocks; short sections get one retry with an expansion instruction.
- Appendices are rendered deterministically from state (exact numbers, exact
  sources) — no LLM involved.
- Credit stress test table is computed in Python and handed to the LLM as
  read-only input.
- After generation, every section is grounded (Tier 2) and ungrounded numbers
  are reported as warnings on the state.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Optional

from loguru import logger

from finagent.agents.context_builder import (
    company_header, facts_summary, fmt_money, fmt_ratio, merged_statements,
    ratio_lines, scores_summary,
)
from finagent.core.anti_hallucination import (
    KnownValueIndex, extract_numeric_claims, ground_narrative,
)
from finagent.core.config import get_settings
from finagent.core.llm import get_llm
from finagent.core.state import FinAgentState
from finagent.report.section_prompts import (
    COMMON_RULES, REPORT_TEMPLATES, RETRY_SUFFIX, SectionSpec,
)

USE_CASE_TITLES = {
    "credit_analysis": "BÁO CÁO PHÂN TÍCH TÍN DỤNG",
    "investment_analysis": "BÁO CÁO PHÂN TÍCH ĐẦU TƯ",
    "health_check": "BÁO CÁO SỨC KHỎE TÀI CHÍNH",
}


# ---------------------------------------------------------------------------
# Context blocks
# ---------------------------------------------------------------------------
def build_context_blocks(state: FinAgentState) -> dict[str, str]:
    blocks: dict[str, str] = {}
    blocks["company"] = company_header(state)
    blocks["facts"] = "SỐ LIỆU TUYỆT ĐỐI:\n" + facts_summary(state)
    blocks["key_ratios"] = "BẢNG CHỈ SỐ ĐẦY ĐỦ:\n" + ratio_lines(state)
    blocks["scores"] = "MÔ HÌNH ĐIỂM SỐ:\n" + scores_summary(state)

    def agent_block(key: str, label: str) -> str:
        data = (state.get(key) or {}).get("data") or {}
        return f"{label}:\n" + json.dumps(data, ensure_ascii=False, indent=1)[:7000]

    blocks["ratio_narratives"] = agent_block("ratio_analysis", "DIỄN GIẢI CHỈ SỐ (từ agent)")
    blocks["liquidity"] = agent_block("liquidity_analysis", "PHÂN TÍCH THANH KHOẢN (từ agent)")
    blocks["risk_flags"] = agent_block("risk_analysis", "CỜ RỦI RO ĐÃ PHÁT HIỆN")
    blocks["peer"] = agent_block("peer_analysis", "SO SÁNH NGÀNH")
    blocks["sentiment"] = agent_block("sentiment_analysis", "PHÂN TÍCH ĐỊNH TÍNH")
    blocks["synthesis"] = agent_block("synthesis", "KẾT LUẬN TỔNG HỢP")

    bull = (state.get("bull_case") or {}).get("data") or {}
    bear = (state.get("bear_case") or {}).get("data") or {}
    blocks["deliberation"] = ("BULL CASE:\n" + json.dumps(bull, ensure_ascii=False)[:4000]
                              + "\n\nBEAR CASE:\n" + json.dumps(bear, ensure_ascii=False)[:4000])

    if state.get("use_case") == "credit_analysis":
        blocks["stress_test"] = build_stress_test(state)
    if state.get("use_case") == "investment_analysis":
        blocks["valuation"] = build_valuation_block(state)
    return blocks


def build_stress_test(state: FinAgentState) -> str:
    """Deterministic revenue-shock stress test for the credit use case.

    Assumptions (stated in the output): gross margin held constant, operating
    expenses fixed, CFO scales with EBIT. Simplistic by design — it is a
    sensitivity illustration, not a forecast.
    """
    periods = state.get("periods") or []
    if not periods:
        return "STRESS TEST: không có dữ liệu"
    latest = merged_statements(state).get(periods[-1], {})
    gp, rev = latest.get("gross_profit"), latest.get("revenue")
    sell = abs(latest.get("selling_expenses") or 0)
    admin = abs(latest.get("admin_expenses") or 0)
    interest = latest.get("interest_expense")
    cfo = latest.get("cfo")
    debt_repay = abs(latest.get("debt_repayment") or 0)
    if gp is None or rev is None or not rev:
        return "STRESS TEST: thiếu dữ liệu lợi nhuận gộp/doanh thu — không lập được"

    base_ebit = gp - sell - admin
    lines = ["BẢNG STRESS TEST (giả định: biên gộp không đổi, chi phí HĐ cố định, "
             "CFO tỷ lệ theo EBIT — chỉ mang tính minh họa độ nhạy):",
             "| Kịch bản | Doanh thu | EBIT ước tính | ICR | DSCR |",
             "|---|---|---|---|---|"]
    for label, shock in [("Cơ sở (thực tế)", 0.0), ("Doanh thu -10%", -0.10),
                         ("Doanh thu -20%", -0.20), ("Doanh thu -30%", -0.30)]:
        rev_s = rev * (1 + shock)
        ebit_s = gp * (1 + shock) - sell - admin
        icr_s = ebit_s / interest if interest else None
        dscr_s = None
        if cfo is not None and base_ebit and base_ebit > 0 and ebit_s is not None:
            cfo_s = cfo * (ebit_s / base_ebit) if ebit_s > 0 else min(cfo, 0.0)
            denom = (interest or 0) + debt_repay
            dscr_s = cfo_s / denom if denom else None
        lines.append(
            f"| {label} | {fmt_money(rev_s)} | {fmt_money(ebit_s)} | "
            f"{f'{icr_s:.2f}' if icr_s is not None else 'n/a'} | "
            f"{f'{dscr_s:.2f}' if dscr_s is not None else 'n/a'} |")
    return "\n".join(lines)


def build_valuation_block(state: FinAgentState) -> str:
    """Deterministic DCF + comparables for the investment use case."""
    from finagent.calculators.valuation import (
        comparable_valuation, dcf_valuation, valuation_summary,
    )
    periods = state.get("periods") or []
    computed = state.get("computed_ratios") or {}
    market = state.get("market_data") or {}
    if not periods:
        return "ĐỊNH GIÁ: không có dữ liệu"
    latest = periods[-1]
    ratios = computed.get(latest, {})

    def rv(name: str) -> Optional[float]:
        return (ratios.get(name) or {}).get("value")

    merged = merged_statements(state).get(latest, {})
    growth_history = [((computed.get(p) or {}).get("revenue_growth") or {}).get("value")
                      for p in periods]
    net_debt = (merged.get("short_term_debt") or 0) + (merged.get("long_term_debt") or 0) \
        - (merged.get("cash_and_equivalents") or 0)
    shares = merged.get("shares_outstanding") or market.get("shares_outstanding")

    dcf = dcf_valuation(rv("free_cash_flow"), growth_history, shares, net_debt)
    bvps = None
    if merged.get("equity") is not None and shares:
        bvps = merged["equity"] / shares
    # peer multiples: static industry defaults when live peer data is absent
    comps = comparable_valuation(rv("eps"), bvps, peer_pe=12.0, peer_pb=1.5)
    summary = valuation_summary(dcf, comps, market.get("price"))

    return ("KẾT QUẢ ĐỊNH GIÁ (tính sẵn — trình bày nguyên trạng kèm giả định):\n"
            + json.dumps({"dcf": dcf, "comparables": comps, "summary": summary},
                         ensure_ascii=False, indent=1, default=str)[:6000]
            + "\n(peer P/E=12.0, P/B=1.5 là giả định mặc định khi thiếu dữ liệu peer — nêu rõ trong báo cáo)")


# ---------------------------------------------------------------------------
# Deterministic appendices
# ---------------------------------------------------------------------------
def render_appendix_ratios(state: FinAgentState) -> str:
    computed = state.get("computed_ratios") or {}
    periods = state.get("periods") or sorted(computed.keys())
    if not computed:
        return "_Không có dữ liệu chỉ số._"
    names: list[str] = []
    for ratios in computed.values():
        for n in ratios:
            if n not in names:
                names.append(n)
    header = "| Chỉ số | Nhóm | " + " | ".join(periods) + " | Công thức |"
    sep = "|" + "---|" * (len(periods) + 3)
    rows = [header, sep]
    for name in names:
        meta: dict[str, Any] = {}
        cells = []
        for p in periods:
            r = (computed.get(p) or {}).get(name) or {}
            if r:
                meta = r
            cells.append(fmt_ratio(r.get("value"), r.get("unit", "ratio")))
        rows.append(f"| {meta.get('name_vi', name)} | {meta.get('group', '')} | "
                    + " | ".join(cells) + f" | {meta.get('formula', '')} |")
    return "\n".join(rows)


def render_appendix_data(state: FinAgentState) -> str:
    parts = []
    for key, label in [("balance_sheet", "Bảng cân đối kế toán"),
                       ("income_statement", "Báo cáo kết quả kinh doanh"),
                       ("cash_flow_statement", "Báo cáo lưu chuyển tiền tệ")]:
        data = state.get(key) or {}
        periods = [p for p in (state.get("periods") or []) if p in data]
        if not periods:
            continue
        fields: list[str] = []
        for p in periods:
            for f in (data.get(p) or {}):
                if f not in fields:
                    fields.append(f)
        rows = [f"### {label}",
                "| Chỉ tiêu | " + " | ".join(periods) + " | Nguồn |",
                "|" + "---|" * (len(periods) + 2)]
        for field in fields:
            cells, source = [], ""
            for p in periods:
                fact = (data.get(p) or {}).get(field) or {}
                cells.append(fmt_money(fact.get("value")))
                src = fact.get("source") or {}
                if src and not source:
                    source = f"{src.get('document_name', '')} tr.{src.get('page_number', '?')}"
            rows.append(f"| {field} | " + " | ".join(cells) + f" | {source} |")
        parts.append("\n".join(rows))
    return "\n\n".join(parts) or "_Không có dữ liệu._"


def render_appendix_sources(state: FinAgentState) -> str:
    lines = ["### Nguồn dữ liệu"]
    for doc in state.get("raw_documents") or []:
        lines.append(f"- Tài liệu người dùng cung cấp: **{doc.get('name', doc.get('path'))}**")
    if state.get("market_data"):
        lines.append(f"- Dữ liệu thị trường: vnstock (VCI) — giá ngày "
                     f"{state['market_data'].get('price_date', '?')}")
    lines.append("- Benchmark ngành: ước tính nội bộ (KHÔNG phải số liệu chính thức)")
    lines.append("")
    lines.append("### Giới hạn phân tích")
    lines.append(f"- Chất lượng trích xuất dữ liệu: {state.get('extraction_quality', 0):.0%}")
    for issue in (state.get("extraction_issues") or [])[:15]:
        lines.append(f"- {issue}")
    for warning in (state.get("warnings") or [])[:15]:
        lines.append(f"- {warning}")
    lines.append("- Phân tích chỉ dựa trên dữ liệu được cung cấp; không thay thế "
                 "thẩm định độc lập đầy đủ.")
    lines.append("")
    lines.append("### Ghi chú tính toán")
    for note in (state.get("computation_notes") or [])[:20]:
        lines.append(f"- {note}")
    return "\n".join(lines)


DETERMINISTIC_RENDERERS = {
    "appendix_ratios": render_appendix_ratios,
    "appendix_data": render_appendix_data,
    "appendix_sources": render_appendix_sources,
}


# ---------------------------------------------------------------------------
# Output sanitising — Gemini tends to prepend a chatty preamble ("Chắc chắn
# rồi, đây là...") and address the user in the second person ("dữ liệu bạn
# cung cấp"), which reads as unprofessional in a corporate report. Prompt rules
# reduce this but don't eliminate it, so we strip it deterministically.
# ---------------------------------------------------------------------------
_CHATTY_OPENER = re.compile(
    r"^\s*(chắc chắn(\s+rồi)?|tất nhiên(\s+rồi)?|dĩ nhiên(\s+rồi)?|được(\s+thôi|\s+rồi)?"
    r"|vâng|dạ|okay|ok|chào bạn|tuyệt vời|hẳn rồi|dưới đây (là|chính là)"
    r"|sau đây (là|chính là)|đây (là|chính là))\b",
    re.IGNORECASE)
# markers proving a leading sentence is meta-commentary, not analysis content
_META_MARKER = re.compile(
    r"(bạn\s+(đã\s+|vừa\s+)?cung cấp|quý vị\s+(đã\s+|vừa\s+)?cung cấp"
    r"|theo (yêu cầu|đúng yêu cầu)|tuân thủ|như (bạn\s+|)yêu cầu"
    r"|dựa trên (dữ liệu|thông tin)\s+(bạn|quý vị|được|đã)"
    r"|đây là (phần|báo cáo|nội dung|bản))",
    re.IGNORECASE)
_LEADING_RULE = re.compile(r"^\s*([*\-_]){3,}\s*(\n|$)")
_SECOND_PERSON = [
    (re.compile(r"\b(dữ liệu|số liệu|thông tin)\s+(mà\s+)?(bạn|quý vị)\s+"
                r"(đã\s+|vừa\s+)?cung cấp", re.IGNORECASE), r"\1 được cung cấp"),
    (re.compile(r"\b(bạn|quý vị)\s+(đã\s+|vừa\s+)?cung cấp", re.IGNORECASE),
     "được cung cấp"),
]


def _strip_preamble(text: str) -> str:
    """Remove conversational preamble, stray leading rules, and second-person
    references to the reader from an LLM-generated section."""
    text = text.strip()
    for _ in range(3):                      # peel at most a few leading layers
        text = text.strip()
        m = _LEADING_RULE.match(text)
        if m:                               # drop a leading "***" / "---" line
            text = text[m.end():]
            continue
        para, _sep, rest = text.partition("\n\n")
        first = para.strip()
        # a leading paragraph is a preamble when it opens conversationally AND
        # either carries meta-markers, ends with a colon, or is followed by a
        # heading/rule (so we never eat a genuine analytical sentence).
        if _CHATTY_OPENER.match(first) and (
                _META_MARKER.search(first) or first.endswith(":")
                or rest.lstrip().startswith(("#", "***", "---", "___"))):
            text = rest
            continue
        break
    for pattern, repl in _SECOND_PERSON:
        text = pattern.sub(repl, text)
    return text.strip()


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------
async def generate_section(spec: SectionSpec, blocks: dict[str, str],
                           state: FinAgentState,
                           token_sink: list[dict]) -> str:
    if spec.deterministic:
        return DETERMINISTIC_RENDERERS[spec.key](state)

    settings = get_settings()
    llm = get_llm()
    context = "\n\n".join(blocks[k] for k in spec.context_keys if k in blocks)
    prompt = (f"{spec.prompt}\n{COMMON_RULES}\n"
              f"=== DỮ LIỆU ĐẦU VÀO (nguồn số liệu duy nhất được phép dùng) ===\n{context}")
    system = ("Bạn là chuyên gia viết báo cáo phân tích tài chính chuyên nghiệp "
              "bằng tiếng Việt. Chỉ dùng số liệu trong dữ liệu đầu vào. "
              "Viết văn phong báo cáo doanh nghiệp khách quan, ngôi thứ ba; "
              "bắt đầu ngay bằng nội dung, TUYỆT ĐỐI không có câu dẫn nhập hội thoại "
              "và không xưng hô với người đọc.")

    response = await llm.generate(prompt, system=system, tier=spec.tier,
                                  temperature=0.2,
                                  max_tokens=settings.max_tokens_per_section)
    token_sink.append(response.usage_record(f"report:{spec.key}"))
    text = _strip_preamble(response.text)

    word_count = len(text.split())
    if spec.min_words and word_count < spec.min_words * 0.8:
        logger.info(f"Section {spec.key} too short ({word_count} words) — retrying")
        retry_prompt = prompt + RETRY_SUFFIX.format(
            word_count=word_count, min_words=spec.min_words)
        response = await llm.generate(retry_prompt, system=system, tier=spec.tier,
                                      temperature=0.25,
                                      max_tokens=settings.max_tokens_per_section)
        token_sink.append(response.usage_record(f"report:{spec.key}:retry"))
        retry_text = _strip_preamble(response.text)
        if len(retry_text.split()) > word_count:
            text = retry_text
    return text


async def generate_report(state: FinAgentState,
                          progress=None) -> tuple[dict[str, str], str, list[dict], list[str]]:
    """Returns (sections, full_markdown, token_records, grounding_warnings)."""
    use_case = state.get("use_case", "health_check")
    specs = REPORT_TEMPLATES[use_case]
    blocks = build_context_blocks(state)
    token_records: list[dict] = []
    sections: dict[str, str] = {}

    for i, spec in enumerate(specs, 1):
        if progress:
            progress("report_generation", "info",
                     f"Đang viết mục {i}/{len(specs)}: {spec.title_vi}")
        try:
            sections[spec.key] = await generate_section(spec, blocks, state, token_records)
        except Exception as exc:
            logger.exception(f"Section {spec.key} failed")
            sections[spec.key] = f"_Không tạo được nội dung mục này ({exc})._"

    # Tier-2 grounding of generated narrative
    warnings: list[str] = []
    index = KnownValueIndex()
    index.add_from_facts([state.get("balance_sheet"), state.get("income_statement"),
                          state.get("cash_flow_statement")])
    index.add_from_ratios(state.get("computed_ratios") or {})
    index.add_from_scores(state.get("computed_scores") or {})
    index.add_from_scores(state.get("market_data") or {})
    for key in ("bull_case", "bear_case", "synthesis"):
        index.add_from_scores((state.get(key) or {}).get("data") or {})
    # Numbers the LLM legitimately copies from the deterministic valuation /
    # stress-test blocks (e.g. peer P/E, DCF fair value) must count as grounded.
    for block_key in ("valuation", "stress_test"):
        for value, _unit in extract_numeric_claims(blocks.get(block_key, "")):
            index.add(value)
    for spec in specs:
        if spec.deterministic:
            continue
        result = ground_narrative(sections.get(spec.key, ""), index)
        if result["grounding_rate"] < 0.85 and result["ungrounded_claims"]:
            sample = ", ".join(str(c["value"]) for c in result["ungrounded_claims"][:5])
            warnings.append(
                f"Báo cáo mục '{spec.title_vi}': {len(result['ungrounded_claims'])} "
                f"con số chưa truy được nguồn (VD: {sample}) — cần rà soát")

    markdown = assemble_markdown(state, specs, sections)
    return sections, markdown, token_records, warnings


def assemble_markdown(state: FinAgentState, specs: list[SectionSpec],
                      sections: dict[str, str]) -> str:
    synthesis = (state.get("synthesis") or {}).get("data") or {}
    title = USE_CASE_TITLES.get(state.get("use_case", ""), "BÁO CÁO PHÂN TÍCH")
    header = [
        f"# {title}",
        f"## {state.get('company_name', '')}"
        + (f" ({state['company_code']})" if state.get("company_code") else ""),
        "",
        f"**Ngày phân tích:** {state.get('analysis_date', datetime.now().date().isoformat())}  ",
        f"**Hệ thống:** FinAgent v0.1 — phân tích đa tác nhân  ",
        f"**Khuyến nghị:** {synthesis.get('recommendation', 'N/A')}  ",
        f"**Độ tin cậy:** {synthesis.get('confidence', 0):.0%}  " if synthesis.get("confidence") is not None else "",
        f"**Mức rủi ro:** {((state.get('risk_analysis') or {}).get('data') or {}).get('overall_risk_level', 'N/A')}",
        "",
        "> ⚠️ Báo cáo được tạo tự động bởi hệ thống AI đa tác nhân, phục vụ mục đích "
        "tham khảo/nghiên cứu. Không phải khuyến nghị đầu tư/tín dụng chính thức.",
        "",
        "## Mục lục",
    ]
    for i, spec in enumerate(specs, 1):
        header.append(f"{i}. {spec.title_vi}")
    body = []
    for i, spec in enumerate(specs, 1):
        body.append(f"\n\n## {i}. {spec.title_vi}\n")
        body.append(sections.get(spec.key, "_(trống)_"))
    return "\n".join(header) + "".join(body)
