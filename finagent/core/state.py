"""Data contracts shared by every agent — the backbone of the system.

Design rules enforced here:
- Every financial number carries a SourceReference (traceable to a BCTC line).
- Every agent returns an AgentOutput with reasoning_chain + confidence.
- LangGraph state uses additive reducers so parallel agents can append
  errors/warnings/events without clobbering each other.
"""

from __future__ import annotations

import operator
from enum import Enum
from typing import Annotated, Any, Literal, Optional, TypedDict

from pydantic import BaseModel, Field


class UseCase(str, Enum):
    CREDIT_ANALYSIS = "credit_analysis"
    INVESTMENT_ANALYSIS = "investment_analysis"
    HEALTH_CHECK = "health_check"


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class Recommendation(str, Enum):
    # Credit analysis
    APPROVE = "APPROVE"
    APPROVE_WITH_CONDITIONS = "APPROVE_WITH_CONDITIONS"
    REJECT = "REJECT"
    # Investment analysis
    BUY = "BUY"
    HOLD = "HOLD"
    SELL = "SELL"
    # Health check
    HEALTHY = "HEALTHY"
    MONITOR = "MONITOR"
    URGENT_ACTION = "URGENT_ACTION"


RECOMMENDATIONS_BY_USE_CASE: dict[UseCase, list[Recommendation]] = {
    UseCase.CREDIT_ANALYSIS: [
        Recommendation.APPROVE,
        Recommendation.APPROVE_WITH_CONDITIONS,
        Recommendation.REJECT,
    ],
    UseCase.INVESTMENT_ANALYSIS: [
        Recommendation.BUY,
        Recommendation.HOLD,
        Recommendation.SELL,
    ],
    UseCase.HEALTH_CHECK: [
        Recommendation.HEALTHY,
        Recommendation.MONITOR,
        Recommendation.URGENT_ACTION,
    ],
}


class SourceReference(BaseModel):
    """Traceability of a single number back to the original document line."""

    document_name: str = ""            # "BCTC_2023_VCB.pdf" | "vnstock:VCI"
    page_number: Optional[int] = None
    section: str = ""                  # "Bảng cân đối kế toán"
    line_item: str = ""                # "Tiền và các khoản tương đương tiền"
    code: Optional[str] = None         # TT200 line code, e.g. "110"
    raw_value: Optional[float] = None  # value as it appeared in the document
    unit: str = "VND"

    def cite(self) -> str:
        """Human-readable citation used inside reports."""
        parts = [self.document_name or "?"]
        if self.page_number:
            parts.append(f"tr.{self.page_number}")
        if self.section:
            parts.append(self.section)
        if self.code:
            parts.append(f"mã {self.code}")
        return ", ".join(parts)


class FinancialFact(BaseModel):
    """One verified financial data point."""

    name: str                          # canonical field name, e.g. "total_assets"
    value: Optional[float] = None      # normalized to VND; None = not found (NEVER 0)
    unit: str = "VND"
    period: str = ""                   # "2023", "Q3/2024"
    source: Optional[SourceReference] = None
    confidence: float = 1.0


class FinancialRatio(BaseModel):
    """One deterministically computed financial ratio."""

    name: str
    name_vi: str = ""
    group: str = ""                    # liquidity | profitability | solvency | ...
    value: Optional[float] = None      # None = inputs missing, never guessed
    unit: str = "ratio"                # ratio | percent | times | days | VND | score
    period: str = ""
    formula: str = ""
    inputs: dict[str, Optional[float]] = Field(default_factory=dict)
    sources: list[SourceReference] = Field(default_factory=list)
    interpretation: str = ""
    benchmark: Optional[float] = None
    benchmark_source: str = ""
    signal: Literal["positive", "neutral", "negative", "critical", "unknown"] = "unknown"
    confidence: float = 1.0
    note: str = ""                     # e.g. "dùng số dư cuối kỳ do thiếu năm trước"


class RiskFlag(BaseModel):
    """One detected risk warning."""

    flag_id: str                       # e.g. "A3", "B7"
    category: str                      # going_concern | fraud_indicator | structural | business
    severity: RiskLevel
    title: str = ""
    description: str
    evidence: list[SourceReference] = Field(default_factory=list)
    evidence_values: dict[str, Any] = Field(default_factory=dict)
    recommendation: str = ""
    management_question: str = ""      # question management should answer
    confidence: float = 0.5


class AgentOutput(BaseModel):
    """Standard envelope returned by every agent."""

    agent_name: str
    status: Literal["success", "partial", "failed"] = "success"
    data: dict[str, Any] = Field(default_factory=dict)
    reasoning_chain: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    confidence_score: float = 0.0
    processing_time_seconds: float = 0.0
    token_count: int = 0


class ProgressEvent(BaseModel):
    """Realtime event streamed to the UI (SSE)."""

    node: str
    status: Literal["started", "finished", "failed", "info"]
    message: str = ""
    elapsed_seconds: float = 0.0


def merge_dicts(left: dict | None, right: dict | None) -> dict:
    """Reducer: shallow-merge dict updates from parallel nodes."""
    return {**(left or {}), **(right or {})}


class FinAgentState(TypedDict, total=False):
    """LangGraph shared state. Keys written by parallel nodes use reducers."""

    # --- INPUT ---
    analysis_id: str
    use_case: str                       # UseCase value
    company_name: str
    company_code: Optional[str]         # ticker if listed
    company_industry: str
    analysis_date: str                  # ISO date
    raw_documents: list[dict]           # [{type, path, name}]
    user_notes: str                     # free-form context from the user
    vnstock_statements: Optional[dict]  # BS/IS/CF pre-fetched from vnstock (listed cos)

    # --- EXTRACTED DATA (per-year dicts of FinancialFact dumps) ---
    periods: list[str]                  # e.g. ["2021", "2022", "2023"] oldest→newest
    balance_sheet: dict[str, dict]      # {period: {field: FinancialFact dict}}
    income_statement: dict[str, dict]
    cash_flow_statement: dict[str, dict]
    notes_data: dict[str, Any]          # free-text notes (thuyết minh) per topic
    market_data: Optional[dict]         # price, shares, market cap (listed only)
    news_data: Optional[list[dict]]
    peer_data: Optional[dict]
    extraction_quality: float
    extraction_issues: list[str]

    # --- DETERMINISTIC COMPUTATION (pure Python, pre-LLM) ---
    computed_ratios: dict[str, dict]    # {period: {ratio_name: FinancialRatio dump}}
    computed_scores: dict[str, Any]     # altman/beneish/piotroski per period
    computation_notes: Annotated[list[str], operator.add]

    # --- ANALYSIS OUTPUTS (each agent writes exactly one key → parallel-safe) ---
    ratio_analysis: Optional[dict]      # AgentOutput dump
    liquidity_analysis: Optional[dict]
    risk_analysis: Optional[dict]
    peer_analysis: Optional[dict]
    sentiment_analysis: Optional[dict]
    validation_result: Optional[dict]
    validation_retries: int

    # --- DELIBERATION ---
    bull_case: Optional[dict]
    bear_case: Optional[dict]
    synthesis: Optional[dict]

    # --- FINAL OUTPUT ---
    final_recommendation: Optional[str]
    final_confidence: Optional[float]
    risk_level: Optional[str]
    report_sections: Annotated[dict, merge_dicts]   # {section_name: markdown}
    report_markdown: Optional[str]
    report_paths: Optional[dict]        # {"pdf": ..., "docx": ..., "md": ...}

    # --- METADATA (additive: parallel nodes append safely) ---
    errors: Annotated[list[str], operator.add]
    warnings: Annotated[list[str], operator.add]
    token_usage: Annotated[list[dict], operator.add]  # per-call usage records
    total_processing_time: float
