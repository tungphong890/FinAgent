"""End-to-end workflow smoke test — full graph on the Excel fixture, offline
(MockProvider). Verifies: extraction → computation → parallel agents →
validation → deliberation → synthesis → report, with no crash and a coherent
final state.
"""

from __future__ import annotations

import pytest

import finagent.core.llm as llm_module
from finagent.core.config import get_settings
from finagent.core.llm import MockProvider
from finagent.workflow.graph import build_graph
from tests.fixtures.sample_company import build_excel_fixture


@pytest.fixture()
def mock_llm(monkeypatch, tmp_path):
    monkeypatch.setenv("FINAGENT_LLM_PROVIDER", "mock")
    monkeypatch.setenv("FINAGENT_OUTPUT_DIR", str(tmp_path / "outputs"))
    monkeypatch.setenv("FINAGENT_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("FINAGENT_DB_PATH", str(tmp_path / "test.db"))
    get_settings.cache_clear()
    llm_module.reset_llm()
    client = llm_module.get_llm()
    assert isinstance(client.provider, MockProvider)
    yield client.provider
    get_settings.cache_clear()
    llm_module.reset_llm()


@pytest.mark.asyncio
async def test_full_pipeline_credit_analysis(mock_llm, tmp_path):
    excel_path = tmp_path / "bctc_3nam.xlsx"
    build_excel_fixture(excel_path)

    # give the synthesis agent a realistic canned decision
    mock_llm.respond_with("TRƯỞNG BỘ PHẬN PHÂN TÍCH", {
        "recommendation": "APPROVE_WITH_CONDITIONS",
        "confidence": 0.72,
        "rationale": "Doanh nghiệp có DSCR ổn nhưng đòn bẩy tăng.",
        "agreements": ["CFO dương và tăng trưởng"],
        "disagreements": [],
        "conditions": ["Duy trì DSCR >= 1.2"],
        "scenarios": {"base": {"description": "ổn định", "probability": 0.6},
                      "bull": {"description": "tăng trưởng", "probability": 0.2},
                      "bear": {"description": "suy giảm", "probability": 0.2}},
        "needs_more_info": [],
    })

    state = {
        "analysis_id": "test001",
        "use_case": "credit_analysis",
        "company_name": "CTCP Mẫu Thử",
        "company_code": None,          # unlisted: no vnstock calls
        "company_industry": "sản xuất",
        "analysis_date": "2024-06-30",
        "raw_documents": [{"type": "xlsx", "path": str(excel_path),
                           "name": "bctc_3nam.xlsx"}],
        "user_notes": "",
        "validation_retries": 0,
        "errors": [], "warnings": [], "token_usage": [],
        "computation_notes": [], "report_sections": {},
    }

    graph = build_graph()
    final = await graph.ainvoke(state, config={"recursion_limit": 50})

    # extraction & computation
    assert final["periods"] == ["2021", "2022", "2023"]
    assert final["extraction_quality"] > 0.9
    ratios_2023 = final["computed_ratios"]["2023"]
    assert ratios_2023["current_ratio"]["value"] == pytest.approx(640 / 400)
    assert final["computed_scores"]["altman"]["score"] is not None

    # all five parallel agents produced output envelopes
    for key in ("ratio_analysis", "liquidity_analysis", "risk_analysis",
                "peer_analysis", "sentiment_analysis"):
        assert final.get(key), f"missing {key}"
        assert final[key]["agent_name"]

    # deterministic risk engine ran (sample company is healthy → few/no flags)
    assert "overall_risk_level" in final["risk_analysis"]["data"]

    # deliberation & synthesis
    assert final["final_recommendation"] in (
        "APPROVE", "APPROVE_WITH_CONDITIONS", "REJECT")
    assert final["final_confidence"] is not None

    # report generated with deterministic appendices
    assert final["report_markdown"]
    assert "Phụ lục A" in final["report_markdown"]
    assert final["report_paths"].get("md")


@pytest.mark.asyncio
async def test_pipeline_aborts_gracefully_without_documents(mock_llm, tmp_path):
    state = {
        "analysis_id": "test002",
        "use_case": "health_check",
        "company_name": "Không Có Tài Liệu",
        "company_code": None,
        "company_industry": "",
        "analysis_date": "2024-06-30",
        "raw_documents": [],
        "user_notes": "",
        "validation_retries": 0,
        "errors": [], "warnings": [], "token_usage": [],
        "computation_notes": [], "report_sections": {},
    }
    graph = build_graph()
    final = await graph.ainvoke(state, config={"recursion_limit": 50})
    # degraded path: still terminates with a cautious recommendation
    assert final["final_recommendation"] == "MONITOR"
    assert final["final_confidence"] <= 0.5
