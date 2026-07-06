"""LangGraph workflow assembly.

Topology (true parallelism — improvement over the sequential design draft):

  ingestion → extraction → computation ─┬→ ratio_analysis ──────┐
                                        ├→ liquidity_analysis ──┤
                                        ├→ risk_detection ──────┼→ validation
                                        ├→ peer_comparison ─────┤
                                        └→ sentiment_analysis ──┘
  validation ─(passed)→ [bull_analysis ∥ bear_analysis] → synthesis → report
             ─(retry)→ computation (re-fan-out, max N retries)
             ─(degraded)→ degraded_synthesis → report
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from finagent.core.state import FinAgentState
from finagent.workflow.nodes import (
    bear_node, bull_node, computation_node, degraded_synthesis_node,
    extraction_node, ingestion_node, liquidity_node, peer_node, ratio_node,
    report_node, risk_node, sentiment_node, synthesis_node, validation_node,
)
from finagent.workflow.routers import route_after_extraction, route_after_validation

ANALYSIS_NODES = ["ratio_analysis", "liquidity_analysis", "risk_detection",
                  "peer_comparison", "sentiment_analysis"]


def build_graph(checkpointer=None):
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
    wf.add_node("report_generation", report_node)

    wf.add_edge(START, "ingestion")
    wf.add_edge("ingestion", "extraction")
    wf.add_conditional_edges("extraction", route_after_extraction, {
        "proceed": "computation",
        "aborted": "degraded_synthesis",
    })

    # fan-out: five analysis agents in parallel
    for node in ANALYSIS_NODES:
        wf.add_edge("computation", node)
    # join: validation waits for ALL five
    wf.add_edge(ANALYSIS_NODES, "validation")

    wf.add_conditional_edges("validation", route_after_validation, {
        "bull_analysis": "bull_analysis",
        "bear_analysis": "bear_analysis",
        "retry": "computation",
        "degraded": "degraded_synthesis",
    })

    # join: synthesis waits for both debaters
    wf.add_edge(["bull_analysis", "bear_analysis"], "synthesis")
    wf.add_edge("synthesis", "report_generation")
    wf.add_edge("degraded_synthesis", "report_generation")
    wf.add_edge("report_generation", END)

    return wf.compile(checkpointer=checkpointer)
