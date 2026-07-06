"""Builds compact Vietnamese context strings from state for LLM prompts.

Centralised so every agent presents identical, pre-computed numbers — an LLM
never sees raw statements it could re-derive (wrongly) from. Formatting rules:
- money in tỷ VND with 1 decimal, ratios 2 decimals, percents 1 decimal
- every line carries the period label
"""

from __future__ import annotations

from typing import Any, Optional

from finagent.core.state import FinAgentState


def fmt_money(value: Optional[float]) -> str:
    if value is None:
        return "n/a"
    return f"{value / 1e9:,.1f} tỷ"


def fmt_ratio(value: Optional[float], unit: str = "ratio") -> str:
    if value is None:
        return "n/a"
    if unit == "percent":
        return f"{value * 100:.1f}%"
    if unit == "days":
        return f"{value:.0f} ngày"
    if unit == "VND":
        return fmt_money(value)
    return f"{value:.2f}"


def latest_period(state: FinAgentState) -> str:
    periods = state.get("periods") or []
    return periods[-1] if periods else ""


def ratio_lines(state: FinAgentState, groups: Optional[list[str]] = None) -> str:
    """One line per ratio per period: name = value [signal] (vs benchmark)."""
    computed = state.get("computed_ratios") or {}
    periods = state.get("periods") or sorted(computed.keys())
    lines: list[str] = []
    for name in _ratio_names(computed):
        series = []
        meta: dict[str, Any] = {}
        for period in periods:
            ratio = (computed.get(period) or {}).get(name)
            if not ratio:
                continue
            meta = ratio
            series.append(f"{period}: {fmt_ratio(ratio.get('value'), ratio.get('unit', 'ratio'))}")
        if not meta:
            continue
        if groups and meta.get("group") not in groups:
            continue
        line = f"- {meta.get('name_vi', name)} ({name}): " + " | ".join(series)
        latest = (computed.get(periods[-1]) or {}).get(name) or {}
        if latest.get("signal") not in (None, "unknown", "neutral"):
            line += f" [{latest['signal']}]"
        if latest.get("benchmark") is not None:
            line += f" (benchmark ngành ~{fmt_ratio(latest['benchmark'], latest.get('unit', 'ratio'))})"
        lines.append(line)
    return "\n".join(lines)


def _ratio_names(computed: dict[str, dict]) -> list[str]:
    names: list[str] = []
    for ratios in computed.values():
        for name in ratios:
            if name not in names:
                names.append(name)
    return names


def facts_summary(state: FinAgentState) -> str:
    """Key absolute figures per period."""
    KEY_FIELDS = [
        ("revenue", "Doanh thu thuần"), ("net_profit", "LNST"),
        ("total_assets", "Tổng tài sản"), ("equity", "Vốn CSH"),
        ("total_liabilities", "Tổng nợ phải trả"), ("cfo", "CFO"),
        ("cash_and_equivalents", "Tiền & tương đương"),
        ("short_term_debt", "Vay ngắn hạn"), ("long_term_debt", "Vay dài hạn"),
    ]
    periods = state.get("periods") or []
    merged = merged_statements(state)
    lines = []
    for field, label in KEY_FIELDS:
        series = [f"{p}: {fmt_money((merged.get(p) or {}).get(field))}" for p in periods]
        lines.append(f"- {label}: " + " | ".join(series))
    return "\n".join(lines)


def merged_statements(state: FinAgentState) -> dict[str, dict[str, Optional[float]]]:
    """{period: {field: plain value}} merged across the three statements."""
    out: dict[str, dict[str, Optional[float]]] = {}
    for key in ("balance_sheet", "income_statement", "cash_flow_statement"):
        for period, facts in (state.get(key) or {}).items():
            bucket = out.setdefault(period, {})
            for field, fact in (facts or {}).items():
                value = fact.get("value") if isinstance(fact, dict) else fact
                if value is not None:
                    bucket[field] = value
    return out


def scores_summary(state: FinAgentState) -> str:
    scores = state.get("computed_scores") or {}
    lines = []
    altman = scores.get("altman") or {}
    if altman.get("score") is not None:
        lines.append(f"- Altman Z-Score ({altman.get('selected_variant')}): "
                     f"{altman['score']:.2f} → vùng {altman.get('zone')}")
    beneish = scores.get("beneish") or {}
    if beneish.get("score") is not None:
        lines.append(f"- Beneish M-Score: {beneish['score']:.2f} → {beneish.get('signal')}")
    piotroski = scores.get("piotroski") or {}
    if piotroski.get("score") is not None:
        lines.append(f"- Piotroski F-Score: {piotroski['score']}/{piotroski.get('max_possible')}"
                     f" → {piotroski.get('strength')}")
    return "\n".join(lines) or "- Chưa tính được các mô hình điểm số"


def risk_flags_summary(state: FinAgentState) -> str:
    risk = state.get("risk_analysis") or {}
    flags = (risk.get("data") or {}).get("risk_flags") or []
    if not flags:
        return "- Không có cờ rủi ro nào được phát hiện"
    lines = []
    for f in flags:
        lines.append(f"- [{f.get('severity')}] {f.get('flag_id')} {f.get('title', '')}: "
                     f"{f.get('description', '')[:200]}")
    return "\n".join(lines)


def agent_findings_summary(state: FinAgentState) -> str:
    """Key findings from every analysis agent — input for deliberation."""
    parts = []
    for key, label in [
        ("ratio_analysis", "PHÂN TÍCH CHỈ SỐ"),
        ("liquidity_analysis", "THANH KHOẢN & DÒNG TIỀN"),
        ("risk_analysis", "RỦI RO"),
        ("peer_analysis", "SO SÁNH NGÀNH"),
        ("sentiment_analysis", "ĐỊNH TÍNH"),
    ]:
        agent_out = state.get(key) or {}
        data = agent_out.get("data") or {}
        findings = data.get("key_findings") or []
        if findings:
            parts.append(f"=== {label} ===")
            parts.extend(f"- {f}" for f in findings[:8])
    return "\n".join(parts) or "(chưa có kết quả phân tích)"


def company_header(state: FinAgentState) -> str:
    return (
        f"Công ty: {state.get('company_name', '?')}"
        f"{' (' + state['company_code'] + ')' if state.get('company_code') else ''} | "
        f"Ngành: {state.get('company_industry', 'chưa rõ')} | "
        f"Các kỳ dữ liệu: {', '.join(state.get('periods') or [])} | "
        f"Use case: {state.get('use_case', '')}"
    )
