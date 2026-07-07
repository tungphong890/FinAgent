"""LangGraph node functions.

Architectural deviation from the design doc (improvement): a deterministic
`computation` node runs BEFORE any analysis agent — every ratio/score is pure
Python. The five analysis agents then run in TRUE PARALLEL (LangGraph fan-out),
each writing its own state key; Bull and Bear also run in parallel.

Progress events for the UI are emitted through an optional callback carried in
config["configurable"]["progress"] — signature (node, status, message).
"""

from __future__ import annotations

import re
import time
import unicodedata
from datetime import datetime
from typing import Any, Callable, Optional

from langchain_core.runnables import RunnableConfig
from loguru import logger

from finagent.agents.deliberation_agents import BearAgent, BullAgent, SynthesisAgent
from finagent.agents.extraction_agent import ExtractionAgent
from finagent.agents.liquidity_agent import LiquidityAgent
from finagent.agents.peer_agent import PeerAgent
from finagent.agents.ratio_agent import RatioAgent
from finagent.agents.risk_agent import RiskAgent
from finagent.agents.sentiment_agent import SentimentAgent
from finagent.agents.validator_agent import ValidatorAgent
from finagent.agents.context_builder import merged_statements
from finagent.calculators.altman_zscore import compute_altman
from finagent.calculators.beneish_mscore import compute_beneish
from finagent.calculators.piotroski_fscore import compute_piotroski
from finagent.calculators.ratio_calculator import RatioCalculator
from finagent.core.state import FinAgentState
from finagent.data.industry_benchmarks import get_benchmarks, is_financial_institution
from finagent.data.market_data import (
    fetch_financial_statements, fetch_market_data, fetch_peer_data,
)

Progress = Callable[[str, str, str], None]


def _progress(config: Optional[RunnableConfig]) -> Progress:
    cb = ((config or {}).get("configurable") or {}).get("progress")
    if cb is None:
        return lambda node, status, message: None
    return cb


# ---------------------------------------------------------------------------
async def ingestion_node(state: FinAgentState, config: RunnableConfig) -> dict:
    emit = _progress(config)
    emit("ingestion", "started", "Chuẩn bị dữ liệu đầu vào")
    updates: dict[str, Any] = {"warnings": [], "errors": []}

    ticker = state.get("company_code")
    warnings: list[str] = []
    # Point-in-time backtests (EVAL 3) pre-seed `vnstock_statements` with data
    # trimmed to before the distress event; skip the live fetch so today's
    # figures never leak in (look-ahead). `company_code` stays set so Altman
    # still selects the listed-company variant.
    if state.get("vnstock_statements"):
        emit("ingestion", "info",
             f"Dùng BCTC đã tiêm sẵn (point-in-time) — bỏ qua vnstock live")
        emit("ingestion", "finished", "Sẵn sàng trích xuất")
        return {"warnings": warnings}
    if ticker:
        emit("ingestion", "info", f"Lấy dữ liệu cho {ticker} từ vnstock")
        statements = await fetch_financial_statements(ticker)
        market = await fetch_market_data(ticker)
        peer = await fetch_peer_data(ticker)
        if statements:
            updates["vnstock_statements"] = statements
            emit("ingestion", "info",
                 f"BCTC {ticker} từ vnstock: các kỳ {', '.join(statements['periods'])}")
        else:
            warnings.append(f"Không lấy được BCTC từ vnstock cho {ticker} "
                            "— cần upload file BCTC")
        if market:
            updates["market_data"] = market
            emit("ingestion", "info", f"Giá {ticker}: {market.get('price'):,.0f} VND")
        else:
            warnings.append(f"Không lấy được giá thị trường cho {ticker} "
                            "— bỏ qua chỉ số định giá")
        if peer:
            updates["peer_data"] = peer

    updates["warnings"] = warnings
    emit("ingestion", "finished", "Sẵn sàng trích xuất")
    return updates


async def extraction_node(state: FinAgentState, config: RunnableConfig) -> dict:
    emit = _progress(config)
    emit("extraction", "started", "Trích xuất số liệu từ tài liệu BCTC")
    agent = ExtractionAgent()
    output = await agent.run(state)
    if output.status == "failed":
        emit("extraction", "failed", "; ".join(output.flags))
        return {"errors": [f"extraction: {'; '.join(output.flags)}"],
                "extraction_quality": 0.0}
    data = output.data
    emit("extraction", "finished",
         f"Các kỳ: {', '.join(data['periods'])} — quality {data['extraction_quality']:.0%}")
    return {
        "balance_sheet": data["balance_sheet"],
        "income_statement": data["income_statement"],
        "cash_flow_statement": data["cash_flow_statement"],
        "notes_data": {"raw_text": data["notes_text"]},
        "periods": data["periods"],
        "extraction_quality": data["extraction_quality"],
        "extraction_issues": data["extraction_issues"],
        "warnings": [w for w in data["extraction_issues"][:10]],
        "token_usage": [{"agent": "extraction", "model": "-",
                         "input_tokens": 0, "output_tokens": output.token_count,
                         "elapsed_seconds": output.processing_time_seconds}]
                        if output.token_count else [],
    }


async def computation_node(state: FinAgentState, config: RunnableConfig) -> dict:
    """Deterministic: all ratios + Altman/Beneish/Piotroski. No LLM."""
    emit = _progress(config)
    emit("computation", "started", "Tính toàn bộ chỉ số bằng Python (deterministic)")

    periods = state.get("periods") or []
    merged = merged_statements(state)
    industry = state.get("company_industry", "")
    benchmarks, _ = get_benchmarks(industry)
    fin_inst = is_financial_institution(industry)

    calculator = RatioCalculator(industry=industry, is_financial_institution=fin_inst)
    ratios, notes = calculator.compute_all(
        periods, merged, market=state.get("market_data"), benchmarks=benchmarks)

    computed_ratios = {
        period: {name: ratio.model_dump() for name, ratio in period_ratios.items()}
        for period, period_ratios in ratios.items()
    }

    scores: dict[str, Any] = {}
    if periods:
        latest = merged.get(periods[-1], {})
        prev = merged.get(periods[-2], {}) if len(periods) >= 2 else None
        market = state.get("market_data") or {}
        if not fin_inst:
            scores["altman"] = compute_altman(
                latest, is_listed=bool(state.get("company_code")),
                is_manufacturing="manufacturing" in (industry or "").lower()
                                 or "sản xuất" in (industry or "").lower(),
                market_cap=market.get("market_cap"))
        scores["beneish"] = compute_beneish(latest, prev)
        scores["piotroski"] = compute_piotroski(latest, prev)

    total = sum(len(r) for r in computed_ratios.values())
    emit("computation", "finished",
         f"Đã tính {total} giá trị chỉ số cho {len(periods)} kỳ + 3 mô hình điểm số")
    return {"computed_ratios": computed_ratios, "computed_scores": scores,
            "computation_notes": notes}


# ---------------------------------------------------------------------------
def _make_agent_node(agent_cls, state_key: str):
    async def node(state: FinAgentState, config: RunnableConfig) -> dict:
        emit = _progress(config)
        agent = agent_cls()
        emit(agent.name, "started", "")
        output = await agent.run(state)
        status = "finished" if output.status != "failed" else "failed"
        findings = (output.data or {}).get("key_findings") or []
        emit(agent.name, status,
             findings[0] if findings else (output.flags[0] if output.flags else ""))
        updates: dict[str, Any] = {state_key: output.model_dump()}
        if output.token_count:
            updates["token_usage"] = [{
                "agent": agent.name, "model": agent.tier,
                "input_tokens": 0, "output_tokens": output.token_count,
                "elapsed_seconds": output.processing_time_seconds}]
        if output.status == "failed":
            updates["warnings"] = [f"Agent {agent.name} thất bại: "
                                   + "; ".join(output.flags[:2])]
        return updates
    node.__name__ = f"{state_key}_node"
    return node


ratio_node = _make_agent_node(RatioAgent, "ratio_analysis")
liquidity_node = _make_agent_node(LiquidityAgent, "liquidity_analysis")
risk_node = _make_agent_node(RiskAgent, "risk_analysis")
peer_node = _make_agent_node(PeerAgent, "peer_analysis")
sentiment_node = _make_agent_node(SentimentAgent, "sentiment_analysis")
bull_node = _make_agent_node(BullAgent, "bull_case")
bear_node = _make_agent_node(BearAgent, "bear_case")


async def validation_node(state: FinAgentState, config: RunnableConfig) -> dict:
    emit = _progress(config)
    emit("validation", "started", "Kiểm tra 3 tầng anti-hallucination")
    agent = ValidatorAgent()
    output = await agent.run(state)
    passed = (output.data or {}).get("validation_passed", False)
    n_err = len((output.data or {}).get("errors") or [])
    n_warn = len((output.data or {}).get("warnings") or [])
    emit("validation", "finished" if passed else "failed",
         f"{'PASSED' if passed else 'FAILED'} — {n_err} lỗi, {n_warn} cảnh báo")
    return {
        "validation_result": output.model_dump(),
        "validation_retries": state.get("validation_retries", 0) + (0 if passed else 1),
        "warnings": [str(w) for w in ((output.data or {}).get("warnings") or [])[:10]],
    }


async def synthesis_node(state: FinAgentState, config: RunnableConfig) -> dict:
    emit = _progress(config)
    emit("synthesis", "started", "Tổng hợp bull/bear và ra quyết định")
    agent = SynthesisAgent()
    output = await agent.run(state)
    data = output.data or {}
    emit("synthesis", "finished" if output.status != "failed" else "failed",
         f"{data.get('recommendation', '?')} (tin cậy {data.get('confidence', 0):.0%})")
    updates: dict[str, Any] = {
        "synthesis": output.model_dump(),
        "final_recommendation": data.get("recommendation"),
        "final_confidence": data.get("confidence"),
        "risk_level": ((state.get("risk_analysis") or {}).get("data") or {})
                      .get("overall_risk_level"),
    }
    if output.token_count:
        updates["token_usage"] = [{"agent": "synthesis", "model": "smart",
                                   "input_tokens": 0,
                                   "output_tokens": output.token_count,
                                   "elapsed_seconds": output.processing_time_seconds}]
    return updates


async def degraded_synthesis_node(state: FinAgentState, config: RunnableConfig) -> dict:
    """Fallback when validation failed beyond retry: honest degraded output."""
    emit = _progress(config)
    emit("synthesis", "info", "Validation thất bại — tạo kết luận suy giảm (degraded)")
    errors = ((state.get("validation_result") or {}).get("data") or {}).get("errors") or []
    use_case = state.get("use_case", "health_check")
    fallback_rec = {"credit_analysis": "REJECT",
                    "investment_analysis": "HOLD",
                    "health_check": "MONITOR"}[use_case]
    rationale = ("Hệ thống không vượt qua bước kiểm định tính nhất quán "
                 f"({len(errors)} lỗi) nên không đưa ra khuyến nghị đầy đủ. "
                 "Báo cáo chỉ trình bày số liệu đã xác minh; khuyến nghị mặc định "
                 "thận trọng và cần con người thẩm định lại.")
    return {
        "synthesis": {"agent_name": "synthesis", "status": "partial",
                      "data": {"recommendation": fallback_rec, "confidence": 0.3,
                               "rationale": rationale,
                               "needs_more_info": [str(e.get("detail", e)) for e in errors[:5]],
                               "scenarios": {}, "conditions": [], "agreements": [],
                               "disagreements": [], "guardrail_notes":
                               ["Degraded mode: validation failed"]},
                      "reasoning_chain": [rationale], "flags": ["degraded"],
                      "confidence_score": 0.3, "processing_time_seconds": 0.0,
                      "token_count": 0},
        "final_recommendation": fallback_rec,
        "final_confidence": 0.3,
        "risk_level": ((state.get("risk_analysis") or {}).get("data") or {})
                      .get("overall_risk_level"),
        "warnings": ["Báo cáo ở chế độ suy giảm do validation thất bại"],
    }


_USE_CASE_SLUG = {"credit_analysis": "tin-dung",
                  "investment_analysis": "dau-tu",
                  "health_check": "suc-khoe"}


def _slugify(text: str, max_len: int = 24) -> str:
    """ASCII, filesystem-safe slug (strips Vietnamese diacritics)."""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")
    return text[:max_len].strip("-") or "cty"


def _report_stem(state: FinAgentState) -> str:
    """Human-readable report filename: <TICKER|company>_<loại>_<ngày>_<giờ>.

    e.g. FPT_dau-tu_2026-07-07_1530. The trailing time keeps repeated runs of
    the same company/date from overwriting each other while staying readable.
    """
    code = (state.get("company_code") or "").strip() or _slugify(
        state.get("company_name", ""))
    use_case = _USE_CASE_SLUG.get(state.get("use_case", ""), "bao-cao")
    day = state.get("analysis_date") or datetime.now().date().isoformat()
    return f"{code}_{use_case}_{day}_{datetime.now().strftime('%H%M')}"


async def report_node(state: FinAgentState, config: RunnableConfig) -> dict:
    from finagent.core.config import get_settings
    from finagent.report.generator import generate_report
    from finagent.report.exporters.docx_exporter import export_docx
    from finagent.report.exporters.pdf_exporter import export_pdf

    emit = _progress(config)
    emit("report_generation", "started", "Sinh báo cáo theo từng mục (chunked)")
    start = time.monotonic()

    sections, markdown, token_records, ground_warnings = await generate_report(
        state, progress=emit)

    settings = get_settings()
    out_dir = settings.resolve(settings.output_dir)
    stem = _report_stem(state)
    paths: dict[str, str] = {}
    md_path = out_dir / f"{stem}.md"
    md_path.write_text(markdown, encoding="utf-8")
    paths["md"] = str(md_path)
    try:
        paths["pdf"] = str(export_pdf(markdown, out_dir / f"{stem}.pdf"))
    except Exception as exc:
        logger.exception("PDF export failed")
        ground_warnings.append(f"Xuất PDF thất bại: {exc}")
    try:
        paths["docx"] = str(export_docx(markdown, out_dir / f"{stem}.docx"))
    except Exception as exc:
        logger.exception("DOCX export failed")
        ground_warnings.append(f"Xuất Word thất bại: {exc}")

    emit("report_generation", "finished",
         f"Báo cáo {len(markdown.split())} từ, {len(sections)} mục "
         f"({time.monotonic() - start:.0f}s)")
    return {
        "report_sections": sections,
        "report_markdown": markdown,
        "report_paths": paths,
        "token_usage": token_records,
        "warnings": ground_warnings,
    }
