"""EVAL 3 — point-in-time backtest runner.

Runs the FULL multi-agent analytical pipeline (real LLM) on distress cases and
healthy controls, using ONLY the financial data available BEFORE each company's
public distress event (point-in-time — no look-ahead). The distress signal
(`risk_level`) comes from the deterministic risk rule engine; the LLM adds the
recommendation, guardrailed by that risk level.

Design choices (documented in HISTORY.md):
- Report generation is SKIPPED — the backtest only needs the pipeline's decision
  (risk_level + recommendation), not the formatted narrative. We build a graph
  variant that ends at `synthesis`.
- Valuation/market data is DISABLED — a historical price is not point-in-time and
  distress detection is driven by statement-derived ratios + the rule engine.
- Point-in-time window per company = all annual periods <= `pit_cutoff` from the
  cached real_financials file (trimmed here before the pipeline sees them).

Run:
    python -m finagent.evaluation.backtest_runner
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date
from pathlib import Path
from typing import Any, Optional

from langgraph.graph import END, START, StateGraph
from loguru import logger

from finagent.core.state import FinAgentState
from finagent.evaluation import backtest_eval
from finagent.evaluation.dataset_builder import BACKTEST_CONTROLS, BACKTEST_SEED
from finagent.workflow.nodes import (
    bear_node, bull_node, computation_node, degraded_synthesis_node,
    extraction_node, ingestion_node, liquidity_node, peer_node, ratio_node,
    report_node, risk_node, sentiment_node, synthesis_node, validation_node,
)
from finagent.workflow.routers import route_after_extraction, route_after_validation

DATASET_DIR = Path(__file__).resolve().parent / "datasets"
FIN_DIR = DATASET_DIR / "real_financials"
ANALYSIS_NODES = ["ratio_analysis", "liquidity_analysis", "risk_detection",
                  "peer_comparison", "sentiment_analysis"]


def build_backtest_graph(checkpointer=None):
    """Same topology as the production graph but ending at `synthesis` — no
    report generation (irrelevant to the precision/recall metric, and the bulk
    of the LLM cost)."""
    wf = StateGraph(FinAgentState)
    wf.add_node("ingestion", ingestion_node)
    wf.add_node("extraction", extraction_node)
    wf.add_node("computation", computation_node)
    wf.add_node("ratio_analysis", ratio_node)
    wf.add_node("liquidity_analysis", liquidity_node)
    wf.add_node("risk_detection", risk_node)
    wf.add_node("peer_comparison", peer_node)
    wf.add_node("sentiment_analysis", sentiment_node)
    wf.add_node("validation", validation_node)
    wf.add_node("bull_analysis", bull_node)
    wf.add_node("bear_analysis", bear_node)
    wf.add_node("synthesis", synthesis_node)
    wf.add_node("degraded_synthesis", degraded_synthesis_node)

    wf.add_edge(START, "ingestion")
    wf.add_edge("ingestion", "extraction")
    wf.add_conditional_edges("extraction", route_after_extraction,
                             {"proceed": "computation", "aborted": "degraded_synthesis"})
    for node in ANALYSIS_NODES:
        wf.add_edge("computation", node)
    wf.add_edge(ANALYSIS_NODES, "validation")
    wf.add_conditional_edges("validation", route_after_validation, {
        "bull_analysis": "bull_analysis", "bear_analysis": "bear_analysis",
        "retry": "computation", "degraded": "degraded_synthesis"})
    wf.add_edge(["bull_analysis", "bear_analysis"], "synthesis")
    wf.add_edge("synthesis", END)
    wf.add_edge("degraded_synthesis", END)
    return wf.compile(checkpointer=checkpointer)


def _trim_to_pit(record: dict, cutoff: int) -> Optional[dict]:
    """Return the cached statements restricted to periods <= cutoff year."""
    periods = [p for p in record["periods"] if int(p) <= cutoff]
    if not periods:
        return None
    stmts = {}
    for key in ("balance_sheet", "income_statement", "cash_flow_statement"):
        stmts[key] = {p: record["statements"][key].get(p, {}) for p in periods
                      if p in record["statements"][key]}
    return {**stmts, "periods": periods}


async def run_one(row: dict) -> dict:
    ticker, cutoff = row["ticker"], row["pit_cutoff"]
    cache = FIN_DIR / f"{ticker}.json"
    if not cache.exists():
        logger.warning(f"{ticker}: chưa có cache — bỏ qua")
        return {**row, "finagent_risk_level": None, "finagent_recommendation": None,
                "error": "no cached financials"}
    record = json.loads(cache.read_text(encoding="utf-8"))
    seeded = _trim_to_pit(record, cutoff)
    if not seeded:
        return {**row, "finagent_risk_level": None, "finagent_recommendation": None,
                "error": f"no periods <= {cutoff}"}

    state: FinAgentState = {
        "analysis_id": uuid.uuid4().hex[:12],
        "use_case": row["use_case"],
        "company_name": row["company"],
        "company_code": ticker,               # kept so Altman uses listed variant
        "company_industry": row["industry"],
        "analysis_date": date.today().isoformat(),
        "raw_documents": [],
        "vnstock_statements": seeded,          # pre-seeded → ingestion skips live fetch
        "user_notes": (f"Backtest point-in-time: chỉ dùng dữ liệu đến hết năm "
                       f"{cutoff}. Không có dữ liệu thị trường (bỏ định giá)."),
        "validation_retries": 0,
        "errors": [], "warnings": [], "token_usage": [],
        "computation_notes": [], "report_sections": {},
    }
    logger.info(f"{ticker}: chạy pipeline point-in-time (kỳ {', '.join(seeded['periods'])})")
    graph = build_backtest_graph()
    final = await graph.ainvoke(state, config={"recursion_limit": 50})
    risk = ((final.get("risk_analysis") or {}).get("data") or {}).get("overall_risk_level")
    rec = final.get("final_recommendation")
    logger.info(f"{ticker}: risk={risk}, recommendation={rec}")
    return {**row, "point_in_time_periods": seeded["periods"],
            "finagent_risk_level": risk, "finagent_recommendation": rec}


async def main() -> None:
    rows = [{**c, "kind": "distress"} for c in BACKTEST_SEED] + \
           [{**c, "kind": "control",
             "ground_truth": {"hose_warning": False, "defaulted": False}}
            for c in BACKTEST_CONTROLS]

    results = []
    for row in rows:                            # sequential: respect LLM rate limit
        try:
            results.append(await run_one(row))
        except Exception as exc:
            logger.exception(f"{row['ticker']}: pipeline lỗi")
            results.append({**row, "finagent_risk_level": None,
                            "finagent_recommendation": None, "error": str(exc)})

    out = DATASET_DIR / "backtest_results.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1, default=str),
                   encoding="utf-8")
    metrics = backtest_eval.run(out)
    (DATASET_DIR / "backtest_metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=1), encoding="utf-8")

    logger.info("═══ EVAL 3 — KẾT QUẢ BACKTEST POINT-IN-TIME ═══")
    for r in results:
        gt = r.get("ground_truth", {})
        bad = "distress" if (gt.get("hose_warning") or gt.get("defaulted")) else "healthy"
        logger.info(f"  {r['ticker']:4} [{r.get('kind'):8}|thực tế:{bad:8}] "
                    f"→ risk={r.get('finagent_risk_level')}, rec={r.get('finagent_recommendation')}")
    rd = metrics["risk_detection"]
    logger.info(f"Confusion: TP={rd['tp']} FP={rd['fp']} FN={rd['fn']} TN={rd['tn']}")
    logger.info(f"Precision={rd['precision']}, Recall={rd['recall']}, F1={rd['f1']}")


if __name__ == "__main__":
    asyncio.run(main())
