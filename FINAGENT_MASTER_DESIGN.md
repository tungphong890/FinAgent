# FINAGENT — HỆ THỐNG PHÂN TÍCH TÀI CHÍNH ĐA TÁC NHÂN
## Master Design Document — Dành cho Claude Code Implementation
### Phiên bản: 1.0 | Ngôn ngữ: Python | Framework: LangGraph

---

> **HƯỚNG DẪN CHO CLAUDE CODE:**
> Đây là tài liệu thiết kế đầy đủ cho toàn bộ hệ thống. Đọc kỹ từ đầu đến cuối trước khi viết bất kỳ dòng code nào.
> Mỗi section được đánh dấu rõ scope, priority và dependency.
> Khi implement, luôn follow đúng data contract giữa các agent — đây là xương sống của hệ thống.

---

## MỤC LỤC

1. [Tổng Quan Hệ Thống](#1-tổng-quan-hệ-thống)
2. [Kiến Trúc Tổng Thể](#2-kiến-trúc-tổng-thể)
3. [Data Model & State Schema](#3-data-model--state-schema)
4. [Chi Tiết Từng Agent](#4-chi-tiết-từng-agent)
5. [LangGraph Workflow](#5-langgraph-workflow)
6. [Anti-Hallucination System](#6-anti-hallucination-system)
7. [Report Generation Engine](#7-report-generation-engine)
8. [Evaluation Framework](#8-evaluation-framework)
9. [Data Pipeline](#9-data-pipeline)
10. [Cấu Trúc Project](#10-cấu-trúc-project)
11. [Thư Viện & Dependencies](#11-thư-viện--dependencies)
12. [Roadmap Implement](#12-roadmap-implement)
13. [Câu Hỏi Phản Biện & Trả Lời Mẫu](#13-câu-hỏi-phản-biện--trả-lời-mẫu)

---

## 1. TỔNG QUAN HỆ THỐNG

### 1.1 Tên Đề Tài
**"FinAgent: Hệ Thống Phân Tích Báo Cáo Tài Chính Tự Động Dựa Trên Kiến Trúc Đa Tác Nhân và Large Language Model"**

### 1.2 Ba Use Case Cốt Lõi

```
USE CASE 1 — CREDIT ANALYSIS (Phân tích tín dụng)
  Input:  BCTC 3 năm gần nhất + thông tin doanh nghiệp
  Output: Báo cáo khả năng trả nợ + credit score + điều kiện vay khuyến nghị
  Người dùng: Ngân hàng, tổ chức tín dụng, cán bộ thẩm định

USE CASE 2 — INVESTMENT ANALYSIS (Phân tích đầu tư)
  Input:  BCTC + giá cổ phiếu + dữ liệu ngành (công ty niêm yết)
  Output: Báo cáo đầu tư + định giá + khuyến nghị Mua/Giữ/Bán
  Người dùng: Nhà đầu tư cá nhân, quỹ đầu tư, CTCK

USE CASE 3 — FINANCIAL HEALTH CHECK (Kiểm tra sức khỏe tài chính)
  Input:  BCTC 1-3 năm (doanh nghiệp bất kỳ, kể cả chưa niêm yết)
  Output: Báo cáo sức khỏe tài chính + cảnh báo rủi ro + khuyến nghị cải thiện
  Người dùng: Ban lãnh đạo, kế toán trưởng, chủ doanh nghiệp SME
```

### 1.3 Điểm Khác Biệt Cốt Lõi So Với Các Hệ Thống Hiện Có

| Tiêu chí | ChatGPT/Claude thông thường | Bloomberg GPT | FinAgent (hệ thống này) |
|---|---|---|---|
| Tự crawl dữ liệu | ❌ | ❌ (proprietary) | ✅ CafeF, HOSE, VNDirect |
| Source tracing | ❌ | Một phần | ✅ Đến từng dòng BCTC |
| Multi-agent deliberation | ❌ | ❌ | ✅ Bull/Bear debate |
| Tối ưu tiếng Việt | ❌ | ❌ | ✅ Thuyết minh BCTC VN |
| Evaluation framework | ❌ | Không public | ✅ Backtest + analyst comparison |
| Confidence scoring | ❌ | Không public | ✅ Per-claim confidence |
| Báo cáo dài, có cấu trúc | Bị truncate | Không rõ | ✅ Chunked generation, không giới hạn |

---

## 2. KIẾN TRÚC TỔNG THỂ

### 2.1 Sơ Đồ Hệ Thống

```
┌─────────────────────────────────────────────────────────────────────┐
│                           USER INTERFACE                            │
│              (FastAPI + Simple Web UI / CLI)                        │
└─────────────────────────┬───────────────────────────────────────────┘
                          │ Input: PDF/Excel BCTC + Use case selection
                          ▼
┌─────────────────────────────────────────────────────────────────────┐
│                       INGESTION LAYER                               │
│  ┌─────────────┐  ┌──────────────┐  ┌───────────────────────────┐  │
│  │ PDF Parser  │  │ Excel Parser │  │   Web Crawler Agent       │  │
│  │ (pdfplumber)│  │  (openpyxl)  │  │ (CafeF/HOSE/VNDirect)    │  │
│  └──────┬──────┘  └──────┬───────┘  └─────────────┬─────────────┘  │
│         └────────────────┴──────────────────────────┘               │
│                          │                                          │
│              ┌───────────▼──────────┐                               │
│              │  EXTRACTION AGENT    │                               │
│              │ Chuẩn hóa → JSON     │                               │
│              └───────────┬──────────┘                               │
└──────────────────────────┼──────────────────────────────────────────┘
                           │ Structured Financial Data
                           ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    LANGGRAPH ORCHESTRATION LAYER                    │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │                   ORCHESTRATOR AGENT                        │   │
│  │         Điều phối, quản lý state, routing                   │   │
│  └───┬─────────┬──────────┬──────────┬──────────┬─────────────┘   │
│      │         │          │          │          │                   │
│  ┌───▼───┐ ┌───▼───┐ ┌────▼───┐ ┌───▼────┐ ┌──▼────────┐         │
│  │RATIO  │ │LIQUID.│ │ RISK   │ │ PEER   │ │ SENTIMENT │         │
│  │AGENT  │ │AGENT  │ │ AGENT  │ │ AGENT  │ │ AGENT     │         │
│  └───┬───┘ └───┬───┘ └────┬───┘ └───┬────┘ └──┬────────┘         │
│      └─────────┴──────────┴─────────┴──────────┘                   │
│                           │ Analysis Results                        │
│  ┌────────────────────────▼────────────────────────────────────┐   │
│  │                  VALIDATOR AGENT                            │   │
│  │    Kiểm tra tính nhất quán, source tracing, flag errors     │   │
│  └────────────────────────┬────────────────────────────────────┘   │
│                           │ Validated Results                       │
│  ┌────────────────────────▼────────────────────────────────────┐   │
│  │              DELIBERATION LAYER                             │   │
│  │   ┌─────────────────┐    ┌─────────────────┐               │   │
│  │   │  BULL AGENT     │    │  BEAR AGENT     │               │   │
│  │   │  (Lạc quan)     │◄──►│  (Thận trọng)   │               │   │
│  │   └────────┬────────┘    └────────┬────────┘               │   │
│  │            └──────────┬───────────┘                        │   │
│  │            ┌──────────▼──────────┐                         │   │
│  │            │  SYNTHESIS AGENT    │                         │   │
│  │            │  Kết luận cuối      │                         │   │
│  │            └──────────┬──────────┘                         │   │
│  └───────────────────────┼─────────────────────────────────────┘   │
│                          │                                          │
│  ┌───────────────────────▼─────────────────────────────────────┐   │
│  │                  REPORT AGENT                               │   │
│  │     Chunked generation → PDF/Word/JSON output               │   │
│  └─────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘
                           │
                           ▼
              ┌────────────────────────┐
              │   EVALUATION MODULE    │
              │  Backtest + Comparison │
              └────────────────────────┘
```

### 2.2 Technology Stack

```
Core Framework:     Python 3.11+
Agent Orchestration: LangGraph (langgraph>=0.2.0)
LLM:                Google Gemini 1.5 Flash (free tier) — primary
                    Gemini 1.5 Pro — cho synthesis và report generation
                    (Fallback: Groq/Llama3 nếu quota limit)
Embeddings:         sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
Vector DB:          ChromaDB (local, không cần server)
PDF Parsing:        pdfplumber + PyMuPDF (fallback)
Excel Parsing:      openpyxl + pandas
Web Scraping:       httpx + BeautifulSoup4 + Playwright (JS sites)
API Framework:      FastAPI + uvicorn
Database:           SQLite (lưu lịch sử phân tích, ground truth)
Report Export:      ReportLab (PDF) + python-docx (Word)
Testing:            pytest + pytest-asyncio
```

---

## 3. DATA MODEL & STATE SCHEMA

### 3.1 Shared State (LangGraph GraphState)

```python
# finagent/core/state.py

from typing import TypedDict, Optional, List, Dict, Any, Literal
from dataclasses import dataclass, field
from enum import Enum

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
    # Credit
    APPROVE = "APPROVE"
    APPROVE_WITH_CONDITIONS = "APPROVE_WITH_CONDITIONS"
    REJECT = "REJECT"
    # Investment
    BUY = "BUY"
    HOLD = "HOLD"
    SELL = "SELL"
    # Health
    HEALTHY = "HEALTHY"
    MONITOR = "MONITOR"
    URGENT_ACTION = "URGENT_ACTION"

@dataclass
class SourceReference:
    """Truy xuất nguồn gốc đến từng dòng BCTC"""
    document_name: str       # "BCTC_Q3_2024_VCB.pdf"
    page_number: int         # Số trang
    section: str             # "Bảng cân đối kế toán"
    line_item: str           # "Tiền và tương đương tiền"
    raw_value: float         # Giá trị gốc lấy ra
    unit: str                # "VND", "tỷ VND"

@dataclass
class FinancialFact:
    """Một sự kiện tài chính đã được xác minh"""
    name: str
    value: float
    unit: str
    period: str              # "2023", "Q3/2024"
    source: SourceReference
    confidence: float        # 0.0 - 1.0

@dataclass
class FinancialRatio:
    """Một chỉ số tài chính đã tính toán"""
    name: str
    value: float
    formula: str             # "Current Assets / Current Liabilities"
    inputs: Dict[str, float] # {"current_assets": 500e9, ...}
    sources: List[SourceReference]
    interpretation: str      # Nhận xét ngắn
    benchmark: Optional[float]  # Giá trị ngành trung bình
    benchmark_source: str
    signal: Literal["positive", "neutral", "negative", "critical"]
    confidence: float

@dataclass
class RiskFlag:
    """Một cờ cảnh báo rủi ro"""
    flag_id: str
    category: str            # "liquidity", "solvency", "fraud_indicator", "going_concern"
    severity: RiskLevel
    description: str
    evidence: List[SourceReference]
    recommendation: str
    confidence: float

@dataclass
class AgentOutput:
    """Output chuẩn của mỗi agent"""
    agent_name: str
    status: Literal["success", "partial", "failed"]
    data: Dict[str, Any]
    reasoning_chain: List[str]   # Chain of thought steps
    flags: List[str]             # Warnings, anomalies
    confidence_score: float
    processing_time_seconds: float
    token_count: int

class FinAgentState(TypedDict):
    """State chính của toàn bộ LangGraph workflow"""

    # --- INPUT ---
    use_case: UseCase
    company_name: str
    company_code: Optional[str]     # Mã CK nếu niêm yết
    company_industry: str
    analysis_date: str
    raw_documents: List[Dict]       # List of {type, path, content}

    # --- EXTRACTED DATA ---
    balance_sheet: Dict[str, Any]       # Bảng CĐKT theo năm
    income_statement: Dict[str, Any]    # Báo cáo KQKD theo năm
    cash_flow_statement: Dict[str, Any] # Báo cáo LCTT theo năm
    notes_data: Dict[str, Any]          # Thuyết minh BCTC
    market_data: Optional[Dict]         # Giá CK, volume (nếu niêm yết)
    news_data: Optional[List[Dict]]     # Tin tức liên quan
    peer_data: Optional[Dict]           # Dữ liệu ngành, đối thủ
    extraction_quality: float           # Điểm chất lượng extraction

    # --- ANALYSIS OUTPUTS (từ mỗi agent) ---
    ratio_analysis: Optional[AgentOutput]
    liquidity_analysis: Optional[AgentOutput]
    risk_analysis: Optional[AgentOutput]
    peer_analysis: Optional[AgentOutput]
    sentiment_analysis: Optional[AgentOutput]
    validation_result: Optional[AgentOutput]

    # --- DELIBERATION ---
    bull_case: Optional[Dict]
    bear_case: Optional[Dict]
    synthesis: Optional[Dict]

    # --- FINAL OUTPUT ---
    final_recommendation: Optional[Recommendation]
    final_confidence: Optional[float]
    risk_level: Optional[RiskLevel]
    report_sections: Optional[List[Dict]]   # Từng section của báo cáo
    report_path: Optional[str]

    # --- METADATA ---
    errors: List[str]
    warnings: List[str]
    total_processing_time: float
```

### 3.2 Financial Data Schema (Chuẩn hóa BCTC Việt Nam)

```python
# finagent/core/financial_schema.py
# Mapping từ các cách đặt tên BCTC khác nhau về chuẩn chung

BALANCE_SHEET_SCHEMA = {
    # TÀI SẢN NGẮN HẠN
    "cash_and_equivalents": {
        "vi_names": ["Tiền và các khoản tương đương tiền", "I. Tiền và tương đương tiền"],
        "code": "110",
        "unit": "VND"
    },
    "short_term_investments": {
        "vi_names": ["Đầu tư tài chính ngắn hạn", "II. Đầu tư tài chính ngắn hạn"],
        "code": "120",
        "unit": "VND"
    },
    "accounts_receivable": {
        "vi_names": ["Phải thu ngắn hạn", "III. Các khoản phải thu ngắn hạn"],
        "code": "130",
        "unit": "VND"
    },
    "inventory": {
        "vi_names": ["Hàng tồn kho", "IV. Hàng tồn kho"],
        "code": "140",
        "unit": "VND"
    },
    "other_current_assets": {
        "vi_names": ["Tài sản ngắn hạn khác"],
        "code": "150",
        "unit": "VND"
    },
    "total_current_assets": {
        "vi_names": ["Tổng tài sản ngắn hạn", "A. TÀI SẢN NGẮN HẠN"],
        "code": "100",
        "unit": "VND"
    },
    # TÀI SẢN DÀI HẠN
    "fixed_assets": {
        "vi_names": ["Tài sản cố định", "II. Tài sản cố định"],
        "code": "220",
        "unit": "VND"
    },
    "long_term_investments": {
        "vi_names": ["Đầu tư tài chính dài hạn"],
        "code": "250",
        "unit": "VND"
    },
    "total_assets": {
        "vi_names": ["TỔNG CỘNG TÀI SẢN", "Tổng tài sản"],
        "code": "270",
        "unit": "VND"
    },
    # NỢ PHẢI TRẢ
    "short_term_debt": {
        "vi_names": ["Vay và nợ thuê tài chính ngắn hạn", "Nợ ngắn hạn"],
        "code": "311",
        "unit": "VND"
    },
    "accounts_payable": {
        "vi_names": ["Phải trả người bán ngắn hạn"],
        "code": "312",
        "unit": "VND"
    },
    "total_current_liabilities": {
        "vi_names": ["Tổng nợ ngắn hạn", "I. Nợ ngắn hạn"],
        "code": "310",
        "unit": "VND"
    },
    "long_term_debt": {
        "vi_names": ["Vay và nợ thuê tài chính dài hạn", "Nợ dài hạn"],
        "code": "338",
        "unit": "VND"
    },
    "total_liabilities": {
        "vi_names": ["TỔNG CỘNG NỢ PHẢI TRẢ", "Tổng nợ phải trả"],
        "code": "300",
        "unit": "VND"
    },
    "equity": {
        "vi_names": ["Vốn chủ sở hữu", "B. VỐN CHỦ SỞ HỮU"],
        "code": "400",
        "unit": "VND"
    },
    "charter_capital": {
        "vi_names": ["Vốn điều lệ", "Vốn góp của chủ sở hữu"],
        "code": "411",
        "unit": "VND"
    },
    "retained_earnings": {
        "vi_names": ["Lợi nhuận sau thuế chưa phân phối"],
        "code": "421",
        "unit": "VND"
    },
}

INCOME_STATEMENT_SCHEMA = {
    "revenue": {
        "vi_names": ["Doanh thu thuần về bán hàng và cung cấp dịch vụ", "Doanh thu thuần"],
        "code": "10",
        "unit": "VND"
    },
    "cogs": {
        "vi_names": ["Giá vốn hàng bán"],
        "code": "11",
        "unit": "VND"
    },
    "gross_profit": {
        "vi_names": ["Lợi nhuận gộp về bán hàng và cung cấp dịch vụ"],
        "code": "20",
        "unit": "VND"
    },
    "selling_expenses": {
        "vi_names": ["Chi phí bán hàng"],
        "code": "25",
        "unit": "VND"
    },
    "admin_expenses": {
        "vi_names": ["Chi phí quản lý doanh nghiệp"],
        "code": "26",
        "unit": "VND"
    },
    "operating_profit": {
        "vi_names": ["Lợi nhuận thuần từ hoạt động kinh doanh"],
        "code": "30",
        "unit": "VND"
    },
    "financial_income": {
        "vi_names": ["Doanh thu hoạt động tài chính"],
        "code": "21",
        "unit": "VND"
    },
    "financial_expenses": {
        "vi_names": ["Chi phí tài chính", "Trong đó: Chi phí lãi vay"],
        "code": "22",
        "unit": "VND"
    },
    "interest_expense": {
        "vi_names": ["Chi phí lãi vay"],
        "code": "23",
        "unit": "VND"
    },
    "ebt": {
        "vi_names": ["Tổng lợi nhuận kế toán trước thuế"],
        "code": "50",
        "unit": "VND"
    },
    "tax": {
        "vi_names": ["Chi phí thuế thu nhập doanh nghiệp"],
        "code": "51",
        "unit": "VND"
    },
    "net_profit": {
        "vi_names": ["Lợi nhuận sau thuế thu nhập doanh nghiệp"],
        "code": "60",
        "unit": "VND"
    },
    "ebitda": {
        "vi_names": [],  # Calculated
        "formula": "operating_profit + depreciation_amortization",
        "unit": "VND"
    }
}

CASH_FLOW_SCHEMA = {
    "cfo": {
        "vi_names": ["Lưu chuyển tiền thuần từ hoạt động kinh doanh"],
        "code": "20",
        "unit": "VND"
    },
    "cfi": {
        "vi_names": ["Lưu chuyển tiền thuần từ hoạt động đầu tư"],
        "code": "30",
        "unit": "VND"
    },
    "cff": {
        "vi_names": ["Lưu chuyển tiền thuần từ hoạt động tài chính"],
        "code": "40",
        "unit": "VND"
    },
    "net_cash_change": {
        "vi_names": ["Lưu chuyển tiền thuần trong kỳ"],
        "code": "50",
        "unit": "VND"
    },
    "depreciation": {
        "vi_names": ["Khấu hao tài sản cố định"],
        "code": "02",
        "unit": "VND"
    },
    "capex": {
        "vi_names": ["Tiền chi để mua sắm, xây dựng TSCĐ"],
        "code": "211",
        "unit": "VND"
    },
    "debt_repayment": {
        "vi_names": ["Tiền chi trả nợ gốc vay"],
        "code": "44",
        "unit": "VND"
    },
    "dividends_paid": {
        "vi_names": ["Tiền chi trả cổ tức, lợi nhuận cho chủ sở hữu"],
        "code": "46",
        "unit": "VND"
    },
}
```

---

## 4. CHI TIẾT TỪNG AGENT

### 4.1 EXTRACTION AGENT

**Vai trò:** Chuyển đổi PDF/Excel BCTC thô thành JSON có cấu trúc, gắn source reference cho mỗi số liệu.

**Nhiệm vụ cụ thể:**
1. Nhận diện loại tài liệu (BCTC, BCKQKD, BCLCTT, Thuyết minh)
2. Extract số liệu theo Financial Schema ở trên
3. Gắn SourceReference cho từng con số
4. Phát hiện và flag dữ liệu bất thường (số âm, số thiếu)
5. Tính điểm extraction_quality

```python
# finagent/agents/extraction_agent.py

EXTRACTION_SYSTEM_PROMPT = """
Bạn là chuyên gia phân tích báo cáo tài chính Việt Nam với 20 năm kinh nghiệm.
Nhiệm vụ của bạn là TRÍCH XUẤT CHÍNH XÁC số liệu từ báo cáo tài chính.

QUY TẮC TUYỆT ĐỐI:
1. CHỈ trích xuất số liệu có trong tài liệu gốc. KHÔNG suy đoán, KHÔNG điền thêm.
2. Với mỗi số liệu, ghi rõ: tên mục, số trang, section, giá trị, đơn vị.
3. Nếu không tìm thấy một chỉ tiêu → đặt null, KHÔNG đặt 0.
4. Nếu đơn vị là "triệu đồng" → nhân 1,000,000; "tỷ đồng" → nhân 1,000,000,000.
5. Số âm trong BCTC Việt Nam thường được ký hiệu bằng dấu ngoặc (): (123) = -123.
6. Kiểm tra tính cân bằng: Tổng TS = Nợ + Vốn CSH. Nếu lệch > 1% → flag ngay.

OUTPUT FORMAT: JSON thuần túy theo schema sau:
{
  "balance_sheet": {
    "2023": {
      "cash_and_equivalents": {
        "value": 1234567890,
        "unit": "VND",
        "source": {"page": 5, "section": "Bảng cân đối kế toán", "line": "I.1 Tiền"}
      },
      ...
    }
  },
  "income_statement": {...},
  "cash_flow_statement": {...},
  "notes": {...},
  "extraction_issues": ["Mô tả các vấn đề gặp phải khi extract"],
  "quality_score": 0.0  // 0.0 - 1.0
}

CÁCH TÍNH quality_score:
- Số chỉ tiêu bắt buộc tìm thấy / Tổng số chỉ tiêu bắt buộc
- Bắt buộc: total_assets, total_liabilities, equity, revenue, net_profit, cfo
- Bị trừ điểm nếu: không cân bằng CĐKT, thiếu > 30% chỉ tiêu, phát hiện số nghi ngờ
"""

EXTRACTION_USER_PROMPT = """
Hãy extract toàn bộ số liệu tài chính từ tài liệu sau.
Tài liệu: {document_content}

Công ty: {company_name}
Kỳ báo cáo: {reporting_period}

Hãy extract TỪNG DÒNG, TỪNG MỤC một cách cẩn thận. Đây là bước quan trọng nhất.
Output JSON:
"""
```

**Xử lý PDF đặc biệt:**
```python
def extract_from_pdf(pdf_path: str) -> dict:
    """
    Chiến lược extract PDF theo thứ tự ưu tiên:
    1. pdfplumber — tốt nhất cho table-based PDF
    2. PyMuPDF (fitz) — backup cho PDF phức tạp
    3. LLM vision — last resort cho PDF scan/image
    """
    # Thử pdfplumber trước
    tables = extract_tables_pdfplumber(pdf_path)
    if tables_quality(tables) > 0.7:
        return process_tables(tables)

    # Fallback: PyMuPDF
    text = extract_text_pymupdf(pdf_path)
    return send_to_llm_extraction(text)
```

---

### 4.2 RATIO ANALYSIS AGENT

**Vai trò:** Tính toán 40+ chỉ số tài chính có cấu trúc, có source, có benchmark ngành.

**Danh sách chỉ số (đầy đủ):**

```python
# finagent/agents/ratio_agent.py

FINANCIAL_RATIOS_DEFINITIONS = {
    # ====== NHÓM 1: THANH KHOẢN (Liquidity) ======
    "current_ratio": {
        "name_vi": "Hệ số thanh toán hiện hành",
        "formula": "total_current_assets / total_current_liabilities",
        "interpretation": {
            "critical_low": 1.0,    # < 1.0: nguy hiểm
            "warning_low": 1.5,     # < 1.5: cần theo dõi
            "good": 2.0,            # ~ 2.0: tốt
            "warning_high": 3.5,    # > 3.5: có thể đang giữ tiền mặt không hiệu quả
        },
        "vn_industry_avg": {
            "manufacturing": 1.8,
            "retail": 1.4,
            "real_estate": 1.6,
            "banking": None,        # Ngân hàng dùng chỉ số khác
            "technology": 2.2,
        }
    },
    "quick_ratio": {
        "name_vi": "Hệ số thanh toán nhanh",
        "formula": "(total_current_assets - inventory) / total_current_liabilities",
        "interpretation": {"critical_low": 0.5, "warning_low": 1.0, "good": 1.2},
    },
    "cash_ratio": {
        "name_vi": "Hệ số thanh toán tức thời",
        "formula": "cash_and_equivalents / total_current_liabilities",
        "interpretation": {"critical_low": 0.1, "warning_low": 0.2, "good": 0.5},
    },
    "operating_cash_ratio": {
        "name_vi": "Tỷ số tiền mặt từ hoạt động kinh doanh",
        "formula": "cfo / total_current_liabilities",
        "note": "Quan trọng hơn current_ratio vì dựa trên dòng tiền thực"
    },

    # ====== NHÓM 2: KHẢ NĂNG SINH LỜI (Profitability) ======
    "gross_profit_margin": {
        "name_vi": "Biên lợi nhuận gộp",
        "formula": "gross_profit / revenue",
        "unit": "percent"
    },
    "operating_profit_margin": {
        "name_vi": "Biên lợi nhuận hoạt động",
        "formula": "operating_profit / revenue",
        "unit": "percent"
    },
    "net_profit_margin": {
        "name_vi": "Biên lợi nhuận ròng",
        "formula": "net_profit / revenue",
        "unit": "percent"
    },
    "ebitda_margin": {
        "name_vi": "Biên EBITDA",
        "formula": "ebitda / revenue",
        "unit": "percent"
    },
    "roa": {
        "name_vi": "Tỷ suất lợi nhuận trên tổng tài sản (ROA)",
        "formula": "net_profit / total_assets",
        "unit": "percent",
        "interpretation": {"warning_low": 0.05, "good": 0.1}
    },
    "roe": {
        "name_vi": "Tỷ suất lợi nhuận trên vốn chủ sở hữu (ROE)",
        "formula": "net_profit / equity",
        "unit": "percent",
        "interpretation": {"warning_low": 0.10, "good": 0.15, "excellent": 0.20}
    },
    "roce": {
        "name_vi": "Tỷ suất lợi nhuận trên vốn sử dụng (ROCE)",
        "formula": "operating_profit / (total_assets - total_current_liabilities)",
        "unit": "percent"
    },
    # Dupont Analysis
    "dupont_net_margin": {
        "name_vi": "DuPont - Hiệu quả lợi nhuận",
        "formula": "net_profit / revenue"
    },
    "dupont_asset_turnover": {
        "name_vi": "DuPont - Hiệu quả sử dụng tài sản",
        "formula": "revenue / total_assets"
    },
    "dupont_leverage": {
        "name_vi": "DuPont - Đòn bẩy tài chính",
        "formula": "total_assets / equity"
    },
    # ROE = dupont_net_margin * dupont_asset_turnover * dupont_leverage

    # ====== NHÓM 3: ĐÒN BẨY / CẤU TRÚC VỐN (Solvency) ======
    "debt_to_equity": {
        "name_vi": "Hệ số nợ trên vốn chủ sở hữu (D/E)",
        "formula": "total_liabilities / equity",
        "interpretation": {
            "warning_high": 2.0,
            "critical_high": 4.0,
            "note": "Phụ thuộc ngành — ngân hàng D/E > 10 là bình thường"
        }
    },
    "debt_to_assets": {
        "name_vi": "Hệ số nợ trên tổng tài sản",
        "formula": "total_liabilities / total_assets",
        "interpretation": {"warning_high": 0.6, "critical_high": 0.8}
    },
    "equity_ratio": {
        "name_vi": "Hệ số tự tài trợ",
        "formula": "equity / total_assets",
        "interpretation": {"warning_low": 0.2, "good": 0.4}
    },
    "interest_coverage": {
        "name_vi": "Khả năng trả lãi vay (ICR)",
        "formula": "operating_profit / interest_expense",
        "interpretation": {"critical_low": 1.5, "warning_low": 2.0, "good": 3.0}
    },
    "debt_service_coverage": {
        "name_vi": "Khả năng trả nợ (DSCR)",
        "formula": "cfo / (interest_expense + debt_repayment)",
        "interpretation": {"critical_low": 1.0, "warning_low": 1.25, "good": 1.5},
        "note": "Chỉ số quan trọng nhất để đánh giá khả năng trả nợ vay"
    },
    "net_debt_to_ebitda": {
        "name_vi": "Nợ ròng trên EBITDA",
        "formula": "(total_liabilities - cash_and_equivalents) / ebitda",
        "interpretation": {"warning_high": 3.0, "critical_high": 5.0}
    },

    # ====== NHÓM 4: HIỆU QUẢ HOẠT ĐỘNG (Efficiency) ======
    "asset_turnover": {
        "name_vi": "Vòng quay tổng tài sản",
        "formula": "revenue / total_assets",
        "unit": "times"
    },
    "inventory_turnover": {
        "name_vi": "Vòng quay hàng tồn kho",
        "formula": "cogs / inventory",
        "unit": "times"
    },
    "days_inventory_outstanding": {
        "name_vi": "Số ngày tồn kho (DIO)",
        "formula": "365 / inventory_turnover",
        "unit": "days"
    },
    "receivables_turnover": {
        "name_vi": "Vòng quay khoản phải thu",
        "formula": "revenue / accounts_receivable",
        "unit": "times"
    },
    "days_sales_outstanding": {
        "name_vi": "Số ngày thu tiền bình quân (DSO)",
        "formula": "365 / receivables_turnover",
        "unit": "days",
        "interpretation": {"warning_high": 90, "critical_high": 180}
    },
    "payables_turnover": {
        "name_vi": "Vòng quay khoản phải trả",
        "formula": "cogs / accounts_payable",
        "unit": "times"
    },
    "days_payable_outstanding": {
        "name_vi": "Số ngày trả tiền bình quân (DPO)",
        "formula": "365 / payables_turnover",
        "unit": "days"
    },
    "cash_conversion_cycle": {
        "name_vi": "Chu kỳ chuyển đổi tiền mặt (CCC)",
        "formula": "DIO + DSO - DPO",
        "unit": "days",
        "note": "CCC âm = thu tiền trước khi phải trả, rất tốt (VD: siêu thị)"
    },

    # ====== NHÓM 5: TĂNG TRƯỞNG (Growth) ======
    "revenue_growth": {
        "name_vi": "Tăng trưởng doanh thu",
        "formula": "(revenue_current - revenue_previous) / revenue_previous",
        "unit": "percent"
    },
    "net_profit_growth": {
        "name_vi": "Tăng trưởng lợi nhuận ròng",
        "formula": "(net_profit_current - net_profit_previous) / abs(net_profit_previous)",
        "unit": "percent"
    },
    "asset_growth": {
        "name_vi": "Tăng trưởng tổng tài sản",
        "formula": "(total_assets_current - total_assets_previous) / total_assets_previous",
        "unit": "percent"
    },
    "equity_growth": {
        "name_vi": "Tăng trưởng vốn chủ sở hữu",
        "formula": "(equity_current - equity_previous) / equity_previous",
        "unit": "percent"
    },

    # ====== NHÓM 6: DÒNG TIỀN (Cash Flow Quality) ======
    "cfo_to_net_income": {
        "name_vi": "Chất lượng lợi nhuận (CFO/NI)",
        "formula": "cfo / net_profit",
        "interpretation": {
            "critical_low": 0.5,    # Lợi nhuận không chuyển thành tiền → rủi ro
            "good": 1.0,            # CFO ~ NI: bình thường
            "excellent": 1.5,       # CFO > NI: rất tốt
            "note": "< 0.5 nhiều năm liên tục là dấu hiệu đáng ngờ"
        }
    },
    "free_cash_flow": {
        "name_vi": "Dòng tiền tự do (FCF)",
        "formula": "cfo - capex",
        "unit": "VND",
        "note": "FCF dương = doanh nghiệp tạo ra tiền thực sự"
    },
    "fcf_yield": {
        "name_vi": "FCF Yield (chỉ dùng cho công ty niêm yết)",
        "formula": "free_cash_flow / market_cap",
        "unit": "percent"
    },

    # ====== NHÓM 7: MÔ HÌNH PHÁT HIỆN RỦI RO ======
    "altman_z_score": {
        "name_vi": "Altman Z-Score (Dự báo phá sản)",
        "formula": "1.2*X1 + 1.4*X2 + 3.3*X3 + 0.6*X4 + 1.0*X5",
        "variables": {
            "X1": "working_capital / total_assets",
            "X2": "retained_earnings / total_assets",
            "X3": "ebit / total_assets",
            "X4": "equity / total_liabilities",
            "X5": "revenue / total_assets"
        },
        "interpretation": {
            "safe": "> 2.99",
            "grey_zone": "1.81 - 2.99",
            "distress": "< 1.81"
        },
        "note": "Áp dụng cho công ty phi tài chính. Dùng Z'-Score cho công ty tư nhân"
    },
    "piotroski_f_score": {
        "name_vi": "Piotroski F-Score (Chất lượng tài chính)",
        "range": "0-9",
        "components": {
            "ROA_positive": "net_profit / total_assets > 0",
            "CFO_positive": "cfo > 0",
            "ROA_increasing": "roa_current > roa_previous",
            "accrual": "cfo / total_assets > roa",
            "leverage_decreasing": "debt_ratio_current < debt_ratio_previous",
            "liquidity_increasing": "current_ratio_current > current_ratio_previous",
            "no_dilution": "shares_current <= shares_previous",
            "margin_increasing": "gross_margin_current > gross_margin_previous",
            "turnover_increasing": "asset_turnover_current > asset_turnover_previous"
        },
        "interpretation": {"strong": "8-9", "neutral": "5-7", "weak": "0-4"}
    },

    # ====== NHÓM 8: ĐỊNH GIÁ (chỉ dùng cho UC2 - Investment) ======
    "pe_ratio": {
        "name_vi": "Hệ số P/E",
        "formula": "stock_price / eps",
        "note": "Cần dữ liệu thị trường"
    },
    "pb_ratio": {
        "name_vi": "Hệ số P/B",
        "formula": "stock_price / book_value_per_share",
    },
    "ev_ebitda": {
        "name_vi": "EV/EBITDA",
        "formula": "(market_cap + total_debt - cash) / ebitda",
    },
    "eps": {
        "name_vi": "Lợi nhuận trên mỗi cổ phiếu (EPS)",
        "formula": "net_profit / shares_outstanding",
    },
    "dividend_yield": {
        "name_vi": "Tỷ suất cổ tức",
        "formula": "dividend_per_share / stock_price",
        "unit": "percent"
    },
}

RATIO_AGENT_SYSTEM_PROMPT = """
Bạn là chuyên gia phân tích tài chính với chuyên môn sâu về thị trường Việt Nam.

NHIỆM VỤ: Tính toán và giải thích các chỉ số tài chính dựa trên dữ liệu đã extract.

QUY TẮC TUYỆT ĐỐI VỀ TÍNH TOÁN:
1. Mỗi chỉ số phải đính kèm công thức rõ ràng VÀ các giá trị đầu vào cụ thể.
2. Giá trị đầu vào phải truy xuất được về SourceReference trong BCTC gốc.
3. KHÔNG tự suy diễn hoặc ước tính khi thiếu dữ liệu → đặt null và giải thích lý do.
4. Khi tính %, phải nói rõ tử số và mẫu số là gì.
5. Kết quả phải nhất quán: nếu ROE = net_profit/equity thì số dùng phải đúng với số trong BCTC.

QUY TẮC VỀ NHẬN XÉT:
1. So sánh với benchmark ngành (nêu rõ nguồn benchmark).
2. So sánh với năm trước (trend quan trọng hơn giá trị tuyệt đối).
3. Phân loại: Tốt / Cần theo dõi / Đáng lo ngại / Nguy hiểm.
4. Giải thích ý nghĩa kinh doanh thực tế, không chỉ là con số.
5. Nêu rõ mức độ tự tin của nhận xét (cao/trung bình/thấp) và lý do.

CHÚ Ý ĐẶC BIỆT:
- Doanh nghiệp ngân hàng: KHÔNG áp dụng Current Ratio, Altman Z-Score. Dùng CAR, NIM, NPL thay thế.
- Doanh nghiệp bất động sản: Inventory rất cao là bình thường, không phải dấu hiệu xấu.
- Doanh nghiệp mới thành lập (<3 năm): Growth ratios có thể misleading.

OUTPUT: JSON với đầy đủ tất cả chỉ số, nhận xét, source, confidence.
"""
```

---

### 4.3 LIQUIDITY & CASH FLOW AGENT

**Vai trò:** Phân tích sâu dòng tiền — thứ mà mọi ngân hàng quan tâm nhất.

```python
LIQUIDITY_AGENT_SYSTEM_PROMPT = """
Bạn là chuyên gia phân tích dòng tiền và thanh khoản doanh nghiệp.

NHIỆM VỤ: Phân tích chuyên sâu khả năng thanh khoản và chất lượng dòng tiền.

FRAMEWORK PHÂN TÍCH 5 CHIỀU:

1. THANH KHOẢN NGẮN HẠN (0-12 tháng)
   - Khả năng thanh toán các khoản nợ đến hạn trong 12 tháng tới
   - So sánh: (Cash + STI + Receivables due in 90d) vs (Debt due in 12m + AP)
   - Xem xét: Hạn mức tín dụng chưa sử dụng (từ thuyết minh)

2. CHẤT LƯỢNG LỢI NHUẬN
   - CFO/Net Income: Lợi nhuận kế toán có chuyển thành tiền không?
   - Accruals ratio: (Net Income - CFO) / Total Assets — nếu > 0.1 nhiều năm: đáng ngờ
   - Revenue quality: Doanh thu có thực hay chỉ là ghi sổ?

3. XU HƯỚNG DÒNG TIỀN (3 năm)
   - CFO trend: tăng/giảm/biến động
   - FCF trend: Doanh nghiệp có đang tạo ra giá trị thực không?
   - Cơ cấu dòng tiền: CFO+/CFI-/CFF- = lý tưởng nhất

4. CẤU TRÚC NỢ & KHẢ NĂNG TRẢ NỢ
   - Phân tích kỳ hạn nợ: ngắn hạn vs dài hạn
   - Lịch trả nợ nếu có trong thuyết minh
   - Khả năng tái tài trợ (refinancing risk)

5. RỦI RO THANH KHOẢN NGOẠI SINH
   - Phụ thuộc vào 1-2 khách hàng lớn (từ thuyết minh)
   - Ngành có tính mùa vụ cao
   - Rủi ro tỷ giá nếu có nợ ngoại tệ

OUTPUT FORMAT:
{
  "liquidity_score": 0.0-10.0,
  "short_term_liquidity": {...},
  "cashflow_quality": {...},
  "debt_structure": {...},
  "liquidity_risks": [...],
  "cash_runway_months": null or number,  // Có thể hoạt động bao nhiêu tháng nếu không có doanh thu mới
  "key_findings": [...]
}
"""
```

---

### 4.4 RISK DETECTION AGENT

**Vai trò:** Phát hiện red flags, gian lận tài chính, và rủi ro going concern.

```python
RISK_AGENT_SYSTEM_PROMPT = """
Bạn là chuyên gia kiểm toán và phát hiện rủi ro tài chính. 
Nhiệm vụ là tìm BẤT KỲ dấu hiệu bất thường nào trong BCTC.

DANH MỤC RỦI RO CẦN KIỂM TRA:

═══ NHÓM A: RỦI RO GOING CONCERN ═══
A1. Vốn lưu động âm nhiều năm liên tục
A2. Lỗ lũy kế vượt quá 50% vốn điều lệ
A3. CFO âm 3 năm liên tục
A4. Altman Z-Score < 1.81 (vùng nguy hiểm)
A5. Không đáp ứng được covenant điều kiện vay
A6. Kiểm toán phát hành ý kiến không phải "chấp nhận toàn phần"

═══ NHÓM B: DẤU HIỆU NGHI NGỜ GIAN LẬN (Beneish M-Score) ═══
B1. Days Sales Receivable Index > 1.465 (tăng mạnh số ngày thu tiền)
B2. Gross Margin Index < 1 (biên lợi nhuận gộp giảm mạnh)
B3. Asset Quality Index > 1.254 (tài sản phi hiện vật tăng bất thường)
B4. Sales Growth Index > 1.607 (doanh thu tăng quá mạnh bất thường)
B5. Total Accruals to Total Assets > 0.031 (accruals cao)
B6. Doanh thu tăng nhưng CFO không tăng tương ứng
B7. Khoản phải thu tăng nhanh hơn doanh thu
B8. Hàng tồn kho tăng nhanh hơn giá vốn

═══ NHÓM C: RỦI RO CẤU TRÚC ═══
C1. Phụ thuộc quá mức vào nợ ngắn hạn tài trợ tài sản dài hạn
C2. D/E tăng liên tục qua các năm
C3. ICR giảm xuống gần ngưỡng an toàn (< 2.0)
C4. Tập trung khách hàng: 1 KH chiếm > 30% doanh thu

═══ NHÓM D: RỦI RO KINH DOANH ═══
D1. Biên lợi nhuận gộp giảm liên tục (cạnh tranh tăng / chi phí tăng)
D2. Doanh thu giảm trong khi ngành tăng trưởng
D3. CAPEX thấp bất thường (underinvestment)
D4. Vòng quay tài sản giảm (hiệu quả sử dụng tài sản kém đi)

QUY TẮC:
1. Mỗi rủi ro phát hiện phải có: bằng chứng cụ thể (số liệu + nguồn), mức độ nghiêm trọng, giải thích tại sao đây là rủi ro.
2. KHÔNG phát hiện rủi ro giả tạo. Chỉ flag khi có bằng chứng thực sự.
3. Phân biệt rõ: "Dấu hiệu nguy hiểm" vs "Điểm cần theo dõi" vs "Rủi ro bình thường của ngành".
4. Với mỗi rủi ro: đề xuất câu hỏi giám đốc nên trả lời để giải thích.

OUTPUT:
{
  "overall_risk_level": "LOW|MEDIUM|HIGH|CRITICAL",
  "risk_flags": [...list of RiskFlag objects...],
  "beneish_m_score": null or float,
  "altman_z_score": null or float,
  "going_concern_probability": "LOW|MEDIUM|HIGH",
  "critical_questions": [...]  // Câu hỏi cần hỏi ban lãnh đạo
}
"""
```

---

### 4.5 PEER COMPARISON AGENT

**Vai trò:** So sánh với trung bình ngành và đối thủ cạnh tranh.

```python
PEER_AGENT_SYSTEM_PROMPT = """
Bạn là chuyên gia phân tích ngành và định vị cạnh tranh.

NHIỆM VỤ: So sánh doanh nghiệp với ngành và các đối thủ chính.

FRAMEWORK SO SÁNH:

1. XÁC ĐỊNH NGÀNH VÀ BENCHMARK
   - Ngành theo VSIC (Hệ thống ngành kinh tế Việt Nam)
   - So sánh với top 3-5 công ty cùng ngành niêm yết
   - Sử dụng dữ liệu peer từ tool crawl hoặc dữ liệu đã cung cấp

2. RADAR CHART DATA (8 chiều)
   - Thanh khoản (Current Ratio)
   - Sinh lời (ROE)
   - Đòn bẩy (D/E, đảo ngược)
   - Tăng trưởng (Revenue growth)
   - Hiệu quả (Asset turnover)
   - Chất lượng dòng tiền (CFO/NI)
   - Chất lượng tài sản (Asset quality)
   - Định giá (P/E nếu niêm yết)

3. POSITIONING STATEMENT
   - Công ty đang ở đâu trong ngành (top/middle/bottom)?
   - Lợi thế cạnh tranh về mặt tài chính là gì?
   - Điểm yếu tài chính so với đối thủ?

4. NGÀNH CỤ THỂ VIỆT NAM — BENCHMARK THAM KHẢO:
   Dữ liệu này là tham khảo, luôn nêu rõ là ước tính và cần xác minh lại
   - Bán lẻ: GPM ~20-30%, ROE ~12-18%, Current Ratio ~1.2-1.8
   - Sản xuất: GPM ~15-25%, ROE ~10-15%, Current Ratio ~1.5-2.5
   - Bất động sản: GPM ~25-40%, ROE ~8-15%, D/E ~1.5-3.0
   - Xây dựng: GPM ~8-15%, ROE ~8-12%, Current Ratio ~1.1-1.5
   - Công nghệ: GPM ~30-60%, ROE ~15-25%, Current Ratio ~2.0-4.0
   - Thủy sản: GPM ~15-22%, ROE ~10-16%, Inventory DO ~60-90 ngày

OUTPUT: Bảng so sánh đầy đủ + nhận xét định vị + nguồn dữ liệu rõ ràng.
"""
```

---

### 4.6 SENTIMENT ANALYSIS AGENT

**Vai trò:** Phân tích tin tức và thuyết minh BCTC.

```python
SENTIMENT_AGENT_SYSTEM_PROMPT = """
Bạn là chuyên gia phân tích thông tin định tính tài chính.

NHIỆM VỤ: Phân tích sentiment từ 2 nguồn:

NGUỒN 1: THUYẾT MINH BÁO CÁO TÀI CHÍNH
Tìm kiếm các tín hiệu trong phần thuyết minh:
- Ngôn ngữ mô tả rủi ro (cẩn thận vs né tránh)
- Thay đổi chính sách kế toán (đặc biệt nếu có lợi cho lợi nhuận)
- Số liệu "ngoài bảng cân đối" (off-balance-sheet items)
- Nghĩa vụ nợ tiềm ẩn, bảo lãnh
- Giao dịch với bên liên quan (related party transactions) — rủi ro cao
- Thay đổi đơn vị kiểm toán bất thường

NGUỒN 2: TIN TỨC GẦN ĐÂY (nếu có)
- Phân loại: Tích cực / Tiêu cực / Trung tính
- Mức độ ảnh hưởng: Cao / Trung bình / Thấp
- Tính xác thực của nguồn tin
- Tin tức về: ban lãnh đạo, tranh chấp pháp lý, M&A, thị trường

QUY TẮC:
1. Phân biệt rõ: "Nguồn: Thuyết minh BCTC trang X" vs "Nguồn: CafeF ngày Y"
2. KHÔNG suy diễn quá mức từ ngôn ngữ thông thường
3. Flag ngay nếu phát hiện: thay đổi chính sách kế toán tăng lợi nhuận, giao dịch bên liên quan lớn bất thường

OUTPUT:
{
  "notes_analysis": {...},
  "news_sentiment": {...},
  "qualitative_risk_score": 0.0-10.0,
  "key_qualitative_flags": [...]
}
"""
```

---

### 4.7 VALIDATOR AGENT

**Vai trò:** Kiểm tra tính nhất quán, phát hiện mâu thuẫn TRƯỚC khi vào deliberation.

```python
VALIDATOR_AGENT_SYSTEM_PROMPT = """
Bạn là kiểm toán viên độc lập kiểm tra lại kết quả phân tích của các agent khác.

NHIỆM VỤ: Phát hiện lỗi, mâu thuẫn, và hallucination trước khi ra báo cáo.

CHECKLIST KIỂM TRA:

✓ TÍNH NHẤT QUÁN SỐ LIỆU
  - Kiểm tra: ROE từ Ratio Agent = Net Profit (Income Statement) / Equity (Balance Sheet)?
  - Kiểm tra: Tất cả các chỉ số dùng cùng một kỳ dữ liệu
  - Kiểm tra: Không có chỉ số nào dùng số liệu từ hai năm khác nhau không đúng

✓ TÍNH HỢP LÝ (SANITY CHECKS)
  - ROE < -100% hoặc > 100%: rất bất thường, cần giải thích
  - Current Ratio < 0: impossible, phải là lỗi
  - Revenue < 0: không hợp lệ
  - Net Profit Margin > Gross Profit Margin: không thể

✓ KIỂM TRA HALLUCINATION
  - Có nhận xét nào không có dữ liệu hỗ trợ không?
  - Có con số nào xuất hiện không có trong SourceReference không?
  - Có kết luận nào mâu thuẫn với dữ liệu đầu vào không?

✓ KIỂM TRA COMPLETENESS
  - Các chỉ số bắt buộc đã được tính đủ chưa?
  - Có agent nào không hoàn thành task không?
  - Extraction quality > 0.7 chưa?

OUTPUT:
{
  "validation_passed": true/false,
  "errors": [...],         // Lỗi phải sửa
  "warnings": [...],       // Cảnh báo nên xem xét
  "corrected_values": {...} // Tự sửa nếu là lỗi nhỏ
}

Nếu validation_passed = false với lỗi nghiêm trọng:
→ Orchestrator sẽ re-run agent bị lỗi với thông tin bổ sung.
"""
```

---

### 4.8 BULL AGENT & BEAR AGENT (Deliberation Layer)

```python
BULL_AGENT_SYSTEM_PROMPT = """
Bạn đóng vai CHUYÊN GIA PHÂN TÍCH LẠC QUAN (Bull Analyst).

NHIỆM VỤ: Dựa trên kết quả phân tích, xây dựng luận điểm TỐT NHẤT có thể cho doanh nghiệp.

QUY TẮC:
1. Chỉ sử dụng dữ liệu đã được validate. KHÔNG bịa đặt.
2. Nhưng được phép: nhấn mạnh điểm tích cực, giải thích điểm tiêu cực theo hướng có lợi, đặt trong bối cảnh thuận lợi.
3. Phải trả lời câu hỏi: "Tại sao đây vẫn là một lựa chọn tốt/an toàn?"
4. Đánh giá: Luận điểm mạnh nhất là gì? Catalyst tăng trưởng?

KHÔNG ĐƯỢC:
- Bỏ qua rủi ro nghiêm trọng hoàn toàn (phải đề cập nhưng có thể giải thích giảm nhẹ)
- Dùng số liệu không có nguồn
"""

BEAR_AGENT_SYSTEM_PROMPT = """
Bạn đóng vai CHUYÊN GIA PHÂN TÍCH THẬN TRỌNG (Bear Analyst).

NHIỆM VỤ: Dựa trên kết quả phân tích, xây dựng luận điểm RỦI RO NHẤT có thể.

QUY TẮC:
1. Chỉ sử dụng dữ liệu đã được validate. KHÔNG bịa đặt.
2. Nhưng được phép: nhấn mạnh rủi ro, diễn giải các điểm không chắc chắn theo hướng tiêu cực.
3. Phải trả lời: "Điều gì có thể xảy ra trong kịch bản xấu nhất?"
4. Phân tích: Downside risk, risk of permanent capital loss.
"""

SYNTHESIS_AGENT_SYSTEM_PROMPT = """
Bạn là TRƯỞNG BỘ PHẬN PHÂN TÍCH — người đưa ra quyết định cuối cùng.

INPUT: Luận điểm từ Bull Analyst và Bear Analyst.

NHIỆM VỤ:
1. Đánh giá trọng lượng luận điểm của mỗi bên.
2. Xác định điểm nào hai bên ĐỒNG THUẬN (high confidence) vs TRANH LUẬN (lower confidence).
3. Đưa ra kết luận cuối với:
   - Recommendation rõ ràng (theo use case)
   - Confidence score (0.0-1.0) với giải thích
   - Key conditions/assumptions
   - Scenarios: Base case / Bull case / Bear case với xác suất ước tính

NGUYÊN TẮC RA QUYẾT ĐỊNH:
- Rủi ro nghiêm trọng (CRITICAL) → luôn ảnh hưởng đến recommendation dù bull case mạnh
- Nếu confidence < 0.6 → phải nêu rõ "Cần thêm thông tin: ..."
- KHÔNG bao giờ đưa recommendation APPROVE/BUY khi có going concern risk chưa được giải thích

OUTPUT: Final synthesis với đầy đủ reasoning, scenarios, và confidence.
"""
```

---

### 4.9 REPORT GENERATION AGENT

**Đây là agent quan trọng nhất về UX — giải quyết vấn đề báo cáo quá ngắn.**

```python
# finagent/agents/report_agent.py
# CHIẾN LƯỢC: Chunked generation — tạo từng section một, không giới hạn độ dài tổng

REPORT_SECTIONS_TEMPLATE = {
    "credit_analysis": [
        "executive_summary",       # 1-2 trang
        "company_overview",        # 1 trang
        "financial_performance",   # 3-5 trang (ratio analysis sâu)
        "liquidity_analysis",      # 2-3 trang
        "debt_serviceability",     # 2-3 trang (core của credit)
        "risk_assessment",         # 2-3 trang
        "peer_comparison",         # 1-2 trang
        "qualitative_factors",     # 1-2 trang
        "credit_decision",         # 1 trang (kết luận + conditions)
        "appendix_data_tables",    # Bảng số liệu đầy đủ
    ],
    "investment_analysis": [
        "executive_summary",
        "company_overview",
        "industry_analysis",
        "financial_performance",
        "valuation_analysis",      # DCF, Comparable, P/E, P/B
        "risk_factors",
        "bull_bear_cases",
        "investment_recommendation",
        "appendix_financial_statements",
        "appendix_assumptions",
    ],
    "health_check": [
        "executive_summary",
        "financial_scorecard",     # Dashboard điểm số
        "strengths_analysis",
        "weaknesses_analysis",
        "risks_and_warnings",
        "improvement_recommendations",
        "action_plan",             # 3-6 tháng
        "appendix_full_ratios",
    ]
}

SECTION_PROMPTS = {
    "executive_summary": """
Viết phần TÓM TẮT ĐIỀU HÀNH (Executive Summary) cho báo cáo phân tích {use_case}.

Đây là phần QUAN TRỌNG NHẤT — người đọc bận rộn sẽ chỉ đọc phần này.

YÊU CẦU ĐỊNH DẠNG:
- Độ dài: 400-600 từ
- Cấu trúc:
  1. Thông tin công ty (2-3 câu)
  2. Kết luận chính (1 câu rõ ràng, không mơ hồ)
  3. Lý do chính (3-5 bullet points có số liệu cụ thể)
  4. Rủi ro chính (2-3 bullet points)
  5. Điều kiện/Khuyến nghị cụ thể (nếu applicable)
  6. Độ tin cậy của phân tích này

TONE: Chuyên nghiệp, khách quan, không sử dụng ngôn ngữ mơ hồ như "có vẻ", "có thể cho thấy".
Thay vào đó: "ROE đạt X%, thấp hơn trung bình ngành Y% trong 3 năm liên tiếp."

DỮ LIỆU ĐẦU VÀO:
{synthesis_output}
{key_ratios}
{risk_flags}
""",

    "financial_performance": """
Viết phần PHÂN TÍCH HIỆU QUẢ TÀI CHÍNH cho báo cáo.

YÊU CẦU ĐỊNH DẠNG:
- Độ dài: 800-1200 từ
- Phải cover ĐỦ tất cả 4 nhóm chỉ số sau:

1. KHẢ NĂNG SINH LỜI (Profitability)
   - Mỗi chỉ số: giá trị, công thức, so sánh năm trước, so sánh ngành, nhận xét
   - Phân tích DuPont nếu ROE có biến động lớn
   - Trend 3 năm (tăng/giảm/ổn định) và lý do

2. THANH KHOẢN (Liquidity)
   - Current, Quick, Cash Ratio
   - Chất lượng dòng tiền từ hoạt động kinh doanh
   - Chu kỳ chuyển đổi tiền mặt

3. CẤU TRÚC VỐN VÀ ĐÒN BẨY (Leverage)
   - D/E, Debt/Assets, ICR, DSCR
   - Phân tích kỳ hạn nợ

4. HIỆU QUẢ HOẠT ĐỘNG (Efficiency)
   - Vòng quay tài sản, hàng tồn kho, phải thu, phải trả
   - CCC

QUAN TRỌNG: 
- Sau mỗi chỉ số, phải có NHẬN XÉT ý nghĩa thực tế (không chỉ là con số).
- Dùng ngôn ngữ tiếng Việt chuyên nghiệp.
- Cuối section: 3-5 nhận xét tổng hợp quan trọng nhất.

DỮ LIỆU ĐẦU VÀO:
{ratio_analysis}
{liquidity_analysis}
Thời gian phân tích: {years}
""",
    # ... thêm prompt cho mỗi section
}

def generate_report_chunked(state: FinAgentState, llm) -> str:
    """
    Chiến lược tránh báo cáo quá ngắn:
    1. Generate từng section riêng biệt → ghép lại
    2. Mỗi section có target word count
    3. Nếu section < 80% target → retry với instruction bổ sung
    4. Không bao giờ dùng max_tokens thấp cho report generation
    """
    sections = REPORT_SECTIONS_TEMPLATE[state["use_case"]]
    generated_sections = {}

    for section_name in sections:
        prompt = SECTION_PROMPTS[section_name].format(
            **prepare_section_context(state, section_name)
        )

        # Gemini 1.5 Pro: max_output_tokens = 8192 per section
        # Tổng báo cáo: 8-12 sections × 600-1200 từ = 5000-14000 từ (20-50 trang)
        response = llm.invoke(
            prompt,
            config={"max_output_tokens": 8192, "temperature": 0.2}
        )

        # Quality check
        word_count = len(response.content.split())
        min_expected = get_min_word_count(section_name)

        if word_count < min_expected * 0.8:
            # Retry với instruction bổ sung
            retry_prompt = f"""
{prompt}

CHÚ Ý: Phần trước quá ngắn ({word_count} từ, cần ít nhất {min_expected} từ).
Hãy viết ĐẦY ĐỦ hơn — đừng bỏ qua bất kỳ chỉ số hay nhận xét nào.
Với mỗi chỉ số tài chính, PHẢI có: (1) giá trị cụ thể, (2) công thức, (3) so sánh, (4) nhận xét ý nghĩa.
"""
            response = llm.invoke(retry_prompt, config={"max_output_tokens": 8192})

        generated_sections[section_name] = response.content

    return assemble_report(generated_sections, state)
```

---

## 5. LANGGRAPH WORKFLOW

```python
# finagent/workflow/graph.py

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.sqlite import SqliteSaver

def build_finagent_graph():
    workflow = StateGraph(FinAgentState)

    # Thêm nodes
    workflow.add_node("ingestion", ingestion_node)
    workflow.add_node("extraction", extraction_agent_node)
    workflow.add_node("ratio_analysis", ratio_agent_node)
    workflow.add_node("liquidity_analysis", liquidity_agent_node)
    workflow.add_node("risk_detection", risk_agent_node)
    workflow.add_node("peer_comparison", peer_agent_node)
    workflow.add_node("sentiment_analysis", sentiment_agent_node)
    workflow.add_node("validation", validator_agent_node)
    workflow.add_node("bull_analysis", bull_agent_node)
    workflow.add_node("bear_analysis", bear_agent_node)
    workflow.add_node("synthesis", synthesis_agent_node)
    workflow.add_node("report_generation", report_agent_node)
    workflow.add_node("handle_validation_failure", handle_failure_node)

    # Entry point
    workflow.set_entry_point("ingestion")

    # Flow chính
    workflow.add_edge("ingestion", "extraction")

    # Sau extraction: chạy song song 5 agent phân tích
    # LangGraph hỗ trợ parallel execution qua Send API
    workflow.add_conditional_edges(
        "extraction",
        route_after_extraction,
        {
            "quality_ok": "ratio_analysis",
            "quality_low": "handle_extraction_warning",  # Vẫn tiếp tục nhưng flag
        }
    )

    # Sau ratio: tiếp tục pipeline (parallel sẽ implement qua asyncio)
    workflow.add_edge("ratio_analysis", "liquidity_analysis")
    workflow.add_edge("liquidity_analysis", "risk_detection")
    workflow.add_edge("risk_detection", "peer_comparison")
    workflow.add_edge("peer_comparison", "sentiment_analysis")
    workflow.add_edge("sentiment_analysis", "validation")

    # Validation gate
    workflow.add_conditional_edges(
        "validation",
        route_after_validation,
        {
            "passed": "bull_analysis",
            "failed_retriable": "ratio_analysis",  # Re-run từ đầu
            "failed_critical": "handle_validation_failure",
        }
    )

    # Deliberation (Bull và Bear song song → Synthesis)
    workflow.add_edge("bull_analysis", "bear_analysis")
    workflow.add_edge("bear_analysis", "synthesis")
    workflow.add_edge("synthesis", "report_generation")
    workflow.add_edge("report_generation", END)

    # Compile với checkpointing
    memory = SqliteSaver.from_conn_string("finagent_checkpoints.db")
    return workflow.compile(checkpointer=memory)


def route_after_validation(state: FinAgentState) -> str:
    validation = state["validation_result"]
    if validation.data["validation_passed"]:
        return "passed"
    if len([e for e in validation.data["errors"] if e["severity"] == "critical"]) > 0:
        return "failed_critical"
    return "failed_retriable"
```

---

## 6. ANTI-HALLUCINATION SYSTEM

**Đây là đóng góp học thuật cốt lõi của đồ án.**

### 6.1 Ba Tầng Chống Hallucination

```python
# finagent/core/anti_hallucination.py

class AntiHallucinationSystem:
    """
    TẦNG 1: COMPUTATIONAL VERIFICATION
    - Mọi chỉ số tài chính đều tính lại độc lập bằng Python
    - So sánh kết quả Python vs LLM output
    - Nếu lệch > 1%: dùng kết quả Python, flag LLM error
    """
    def verify_ratio(self, ratio_name: str, llm_value: float,
                     inputs: dict, formula: str) -> tuple[float, bool]:
        python_value = RATIO_CALCULATORS[ratio_name](**inputs)
        match = abs(python_value - llm_value) / abs(python_value + 1e-10) < 0.01
        return python_value, match  # Luôn dùng python_value

    """
    TẦNG 2: SOURCE GROUNDING
    - Mỗi claim phải có SourceReference
    - Nếu LLM đưa ra con số không có trong extracted data → flag + remove
    - Áp dụng nguyên tắc: "Không có nguồn = không có trong báo cáo"
    """
    def validate_source_grounding(self, claim: str, value: float,
                                   extracted_data: dict) -> bool:
        # Tìm value trong extracted_data
        found = search_value_in_extracted(value, extracted_data)
        return found is not None

    """
    TẦNG 3: CONSISTENCY CHECKING
    - Cross-check giữa các agent
    - ROE từ Ratio Agent phải khớp với NP và Equity từ Extraction Agent
    - Net Profit từ Income Statement phải xuất hiện trong Cash Flow (adjustments)
    """
    def check_cross_agent_consistency(self, state: FinAgentState) -> List[str]:
        inconsistencies = []
        # Check 1: ROE consistency
        roe_ratio = state["ratio_analysis"].data["ratios"]["roe"]["value"]
        np_extracted = state["income_statement"]["net_profit"]
        eq_extracted = state["balance_sheet"]["equity"]
        roe_computed = np_extracted / eq_extracted
        if abs(roe_ratio - roe_computed) > 0.01:
            inconsistencies.append(f"ROE mismatch: ratio_agent={roe_ratio:.4f}, computed={roe_computed:.4f}")
        # ... thêm các check khác
        return inconsistencies
```

### 6.2 Confidence Scoring System

```python
def compute_claim_confidence(claim_type: str, evidence: list,
                              computation_verified: bool,
                              source_grounded: bool) -> float:
    """
    Tính confidence cho từng claim trong báo cáo.

    Factors:
    - Computation verified (Python): +0.3
    - Source grounded: +0.3
    - Multiple evidence: +0.1 per additional source (max +0.2)
    - Quantitative claim: base 0.6 (nếu đã verified)
    - Qualitative judgment: base 0.4
    - Industry comparison: -0.1 nếu benchmark từ ước tính
    """
    base = 0.4 if claim_type == "qualitative" else 0.3
    score = base
    if computation_verified: score += 0.3
    if source_grounded: score += 0.3
    score += min(0.2, len(evidence) * 0.1)
    return min(1.0, score)
```

### 6.3 Câu Trả Lời Cho Giám Khảo: "Làm Sao Biết Nó Đúng?"

```
TẦNG 1 — SỐ LIỆU (deterministic):
  "Chúng tôi tính lại tất cả 40+ chỉ số bằng Python thuần túy,
   độc lập với LLM. LLM chỉ viết phần diễn giải, không tính số.
   Độ chính xác của số liệu: 100% so với công thức chuẩn."

TẦNG 2 — NHẬN XÉT (validated):
  "Mỗi nhận xét định tính được gắn với SourceReference cụ thể.
   Nhận xét không có nguồn sẽ bị Validator Agent loại bỏ tự động.
   Confidence score được tính và hiển thị với người đọc."

TẦNG 3 — KẾT LUẬN (backtested):
  "Chúng tôi backtest recommendation trên 30 công ty niêm yết:
   - Dùng dữ liệu BCTC năm 2021-2022
   - So sánh recommendation với kết quả thực tế 2023
   - Và so sánh với rating của SSI Research / VNDS cùng thời điểm
   Kết quả đánh giá: [Precision/Recall/Agreement rate]"
```

---

## 7. REPORT GENERATION ENGINE

### 7.1 Cấu Trúc Báo Cáo Hoàn Chỉnh (Credit Analysis — ví dụ)

```
PHÂN TÍCH TÍN DỤNG — [TÊN CÔNG TY]
Ngày: [DATE] | Phân tích bởi: FinAgent v1.0 | Độ tin cậy: [SCORE]

═══════════════════════════════════════════════════════
PHẦN 1: TÓM TẮT ĐIỀU HÀNH
  1.1 Thông tin công ty
  1.2 Kết luận tín dụng
  1.3 Điều kiện đề xuất (nếu APPROVE_WITH_CONDITIONS)
  1.4 Các rủi ro chính cần lưu ý

PHẦN 2: TỔNG QUAN DOANH NGHIỆP
  2.1 Giới thiệu, lịch sử
  2.2 Mô hình kinh doanh
  2.3 Vị thế trong ngành
  2.4 Ban lãnh đạo và sở hữu

PHẦN 3: PHÂN TÍCH HIỆU QUẢ TÀI CHÍNH
  3.1 Phân tích khả năng sinh lời (Profitability)
      - Bảng chỉ số 3 năm
      - Phân tích DuPont
      - Nhận xét xu hướng
  3.2 Phân tích thanh khoản (Liquidity)
      - Chỉ số thanh khoản
      - Chất lượng dòng tiền
  3.3 Cấu trúc vốn và đòn bẩy (Leverage)
      - D/E, ICR, DSCR
      - Phân tích kỳ hạn nợ
  3.4 Hiệu quả hoạt động (Efficiency)
      - Vòng quay các chỉ số
      - Chu kỳ chuyển đổi tiền mặt

PHẦN 4: PHÂN TÍCH KHẢ NĂNG TRẢ NỢ
  4.1 DSCR phân tích chi tiết
  4.2 Kịch bản stress test
      - Base case: doanh thu -10%, -20%
      - Worst case: doanh thu -30%
  4.3 Phân tích dòng tiền dự phóng (ước tính)
  4.4 Tài sản đảm bảo (nếu có)

PHẦN 5: ĐÁNH GIÁ RỦI RO
  5.1 Rủi ro tài chính
  5.2 Rủi ro kinh doanh
  5.3 Rủi ro ngành
  5.4 Rủi ro quản trị (Governance)
  5.5 Ma trận rủi ro (tổng hợp)

PHẦN 6: SO SÁNH NGÀNH
  6.1 Bảng so sánh với peer group
  6.2 Định vị cạnh tranh

PHẦN 7: PHÂN TÍCH ĐỊNH TÍNH
  7.1 Phân tích thuyết minh BCTC
  7.2 Tin tức và sự kiện gần đây
  7.3 Chất lượng quản trị doanh nghiệp

PHẦN 8: KẾT LUẬN VÀ KHUYẾN NGHỊ TÍN DỤNG
  8.1 Bull Case (kịch bản lạc quan)
  8.2 Bear Case (kịch bản thận trọng)
  8.3 Quyết định tín dụng
  8.4 Điều kiện kèm theo (covenants đề xuất)
  8.5 Giới hạn và giả định của phân tích này

PHỤ LỤC A: BỘ CHỈ SỐ TÀI CHÍNH ĐẦY ĐỦ (40+ chỉ số)
PHỤ LỤC B: BẢNG SỐ LIỆU BCTC GỐC (đã chuẩn hóa)
PHỤ LỤC C: NGUỒN DỮ LIỆU VÀ GIỚI HẠN PHÂN TÍCH
═══════════════════════════════════════════════════════
```

### 7.2 Giải Quyết Vấn Đề Báo Cáo Quá Ngắn

```python
# Nguyên tắc thiết kế:

# 1. KHÔNG BAO GIỜ generate toàn bộ báo cáo trong 1 LLM call
#    → Luôn chunk theo section

# 2. Mỗi section có min_word_count
SECTION_MIN_WORDS = {
    "executive_summary": 400,
    "financial_performance": 800,
    "liquidity_analysis": 500,
    "debt_serviceability": 600,
    "risk_assessment": 500,
    "peer_comparison": 400,
    "qualitative_factors": 300,
    "credit_decision": 300,
    "appendix_data_tables": 0,  # Pure data, không count words
}

# 3. Quality gate: nếu section quá ngắn → retry với instruction cụ thể
def quality_gate_section(section_content: str, section_name: str) -> bool:
    word_count = len(section_content.split())
    return word_count >= SECTION_MIN_WORDS[section_name] * 0.8

# 4. Instruction chống ngắn:
SHORT_SECTION_RETRY_SUFFIX = """
Phần vừa viết quá ngắn và thiếu chi tiết. Hãy EXPAND với:
- Với MỖI chỉ số tài chính: thêm giải thích ý nghĩa kinh doanh thực tế
- Với MỖI nhận xét: thêm dữ liệu so sánh (năm trước, trung bình ngành)
- Với MỖI rủi ro: thêm evidence cụ thể và mức độ tác động ước tính
- Thêm nhận xét xu hướng 3 năm, không chỉ điểm hiện tại
Độ dài mục tiêu: {target_words} từ
"""

# 5. Sử dụng temperature thấp cho accuracy, cao hơn cho narrative
LLM_CONFIG_BY_TASK = {
    "extraction": {"temperature": 0.0, "max_tokens": 4096},
    "ratio_calculation": {"temperature": 0.0, "max_tokens": 2048},
    "risk_detection": {"temperature": 0.1, "max_tokens": 3000},
    "bull_bear": {"temperature": 0.3, "max_tokens": 2000},
    "report_narrative": {"temperature": 0.2, "max_tokens": 8192},  # Cao nhất cho report
}
```

---

## 8. EVALUATION FRAMEWORK

### 8.1 Ba Loại Evaluation

```python
# finagent/evaluation/

# ══ EVAL 1: COMPUTATIONAL ACCURACY ══
# So sánh Python-calculated ratios vs ground truth (công thức sách giáo khoa)
class ComputationalEvaluator:
    def evaluate(self, computed_ratios: dict, ground_truth: dict) -> dict:
        results = {}
        for ratio_name, gt_value in ground_truth.items():
            computed = computed_ratios.get(ratio_name)
            if computed:
                error_pct = abs(computed - gt_value) / abs(gt_value + 1e-10)
                results[ratio_name] = {
                    "computed": computed,
                    "ground_truth": gt_value,
                    "error_pct": error_pct,
                    "pass": error_pct < 0.01  # < 1% error
                }
        return results

# ══ EVAL 2: RECOMMENDATION AGREEMENT ══
# So sánh với báo cáo phân tích của SSI/VNDS/VCSC
class AnalystAgreementEvaluator:
    """
    Dataset: 30 báo cáo phân tích công ty niêm yết từ SSI Research (2022-2023)
    Metric:
    - Agreement rate: FinAgent recommendation vs Analyst recommendation
    - Weighted kappa score
    - Risk flag precision/recall (so với warning của HoSE)
    """
    def evaluate(self, finagent_output: dict, analyst_report: dict) -> dict:
        # Map recommendation categories
        fa_rec = normalize_recommendation(finagent_output["recommendation"])
        an_rec = normalize_recommendation(analyst_report["recommendation"])
        agreement = fa_rec == an_rec
        # Partial credit: BUY vs HOLD closer than BUY vs SELL
        weighted_score = weighted_agreement(fa_rec, an_rec)
        return {"agreement": agreement, "weighted_score": weighted_score}

# ══ EVAL 3: BACKTEST ══
class BacktestEvaluator:
    """
    Retrospective test:
    - Input: BCTC 2021-2022 của 30 công ty
    - FinAgent output: Recommendation + Risk Level
    - Ground truth 1: Giá cổ phiếu 12 tháng sau (cho investment recs)
    - Ground truth 2: Công ty bị HoSE cảnh báo/hủy niêm yết 2023 (cho risk flags)
    - Ground truth 3: Công ty chậm trả nợ trái phiếu 2023 (cho credit analysis)

    Metrics:
    - Investment: Precision@K, Return vs VN-Index benchmark
    - Credit: Precision/Recall of default detection
    - Risk: True Positive Rate của risk flags
    """
```

### 8.2 Evaluation Dataset

```
Dataset cho đồ án (sử dụng public data):

INVESTMENT USE CASE:
  - 30 công ty niêm yết HOSE/HNX, diverse ngành
  - BCTC 2021, 2022 (public)
  - Báo cáo phân tích SSI Research (public, tải từ SSI website)
  - Giá cổ phiếu 2023 (public, crawl từ VNDirect API)

CREDIT USE CASE:
  - 15 doanh nghiệp phát hành trái phiếu
  - BCTC trước khi chậm/vỡ nợ (2021-2022)
  - Ground truth: HNX công bố chậm trả lãi/gốc 2023

HEALTH CHECK USE CASE:
  - 20 công ty đa dạng
  - So sánh với ý kiến kiểm toán (qualified/unqualified)
  - Nếu kiểm toán viên cảnh báo going concern → high risk
```

---

## 9. DATA PIPELINE

### 9.1 Web Crawler Agent

```python
# finagent/data/crawler.py

class FinancialDataCrawler:
    """Crawl dữ liệu tài chính từ các nguồn public Việt Nam"""

    SOURCES = {
        "cafef": {
            "base_url": "https://cafef.vn",
            "financial_data": "/du-lieu/ajax/page-{page}/s-{ticker}/financial-reports.aspx",
            "news": "/thi-truong-chung-khoan/{ticker}.chn",
        },
        "vndirect": {
            "api_base": "https://finfo-api.vndirect.com.vn/v4",
            "ratios": "/ratios?q=floor:{ticker}&size=10&sort=reportDate:desc",
            "financials": "/financials?q=code:{ticker}&size=10",
        },
        "hose": {
            "disclosures": "https://www.hsx.vn/Modules/CMS/Web/AnnualReportSearch",
        },
        "ssi_research": {
            "reports": "https://www.ssi.com.vn/en/research/company-research",
            # Cần xử lý authentication
        }
    }

    async def crawl_company_data(self, ticker: str) -> dict:
        """Crawl toàn bộ dữ liệu cho một mã cổ phiếu"""
        tasks = [
            self.get_financial_statements(ticker),
            self.get_stock_price_history(ticker, days=365),
            self.get_recent_news(ticker, days=90),
            self.get_peer_data(ticker),
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        return self.merge_results(results)

    async def get_financial_statements(self, ticker: str) -> dict:
        """Ưu tiên: VNDirect API → CafeF → HOSE direct"""
        # Thử VNDirect trước (có API tương đối ổn định)
        try:
            return await self.fetch_vndirect_financials(ticker)
        except Exception:
            return await self.scrape_cafef_financials(ticker)
```

### 9.2 Document Processing Pipeline

```python
# finagent/data/document_processor.py

class BCTCProcessor:
    """Xử lý BCTC dạng PDF hoặc Excel"""

    def process(self, file_path: str) -> dict:
        file_ext = Path(file_path).suffix.lower()

        if file_ext == ".pdf":
            return self.process_pdf(file_path)
        elif file_ext in [".xlsx", ".xls"]:
            return self.process_excel(file_path)
        else:
            raise ValueError(f"Unsupported file type: {file_ext}")

    def process_pdf(self, pdf_path: str) -> dict:
        """Multi-strategy PDF extraction"""

        # Strategy 1: pdfplumber — tốt nhất cho table
        with pdfplumber.open(pdf_path) as pdf:
            all_tables = []
            all_text = []
            page_map = {}  # text/table → page number

            for page_num, page in enumerate(pdf.pages, 1):
                tables = page.extract_tables()
                text = page.extract_text()
                all_tables.extend([(t, page_num) for t in tables if t])
                all_text.append((text, page_num))
                page_map[page_num] = {"tables": tables, "text": text}

        if self.assess_table_quality(all_tables) > 0.7:
            return self.extract_from_tables(all_tables, page_map)

        # Strategy 2: Text-based extraction với LLM
        full_text = "\n".join([t for t, _ in all_text])
        return self.llm_extract(full_text, page_map)

    def process_excel(self, excel_path: str) -> dict:
        """Excel BCTC — thường từ các phần mềm kế toán"""
        wb = openpyxl.load_workbook(excel_path, data_only=True)
        sheets_data = {}
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            # Nhận diện sheet type: CĐKT, BCKQKD, BCLCTT
            sheet_type = self.identify_sheet_type(ws)
            if sheet_type:
                sheets_data[sheet_type] = self.extract_sheet(ws, sheet_type)
        return sheets_data
```

---

## 10. CẤU TRÚC PROJECT

```
finagent/
├── README.md
├── requirements.txt
├── .env.example
├── main.py                         # Entry point
├── api/
│   ├── __init__.py
│   ├── routes.py                   # FastAPI routes
│   └── schemas.py                  # Request/Response schemas
├── core/
│   ├── __init__.py
│   ├── state.py                    # FinAgentState, data models
│   ├── financial_schema.py         # BCTC field mappings
│   ├── anti_hallucination.py       # Verification system
│   └── config.py                   # Settings, constants
├── agents/
│   ├── __init__.py
│   ├── base_agent.py               # Base class cho tất cả agents
│   ├── extraction_agent.py
│   ├── ratio_agent.py
│   ├── liquidity_agent.py
│   ├── risk_agent.py
│   ├── peer_agent.py
│   ├── sentiment_agent.py
│   ├── validator_agent.py
│   ├── bull_agent.py
│   ├── bear_agent.py
│   ├── synthesis_agent.py
│   └── report_agent.py
├── calculators/
│   ├── __init__.py
│   ├── ratio_calculator.py         # Python implementations của 40+ ratios
│   ├── altman_zscore.py
│   ├── beneish_mscore.py
│   ├── piotroski_fscore.py
│   └── valuation.py               # DCF, comparable company analysis
├── data/
│   ├── __init__.py
│   ├── crawler.py                  # Web crawler
│   ├── document_processor.py       # PDF/Excel processing
│   ├── industry_benchmarks.py      # Benchmark data theo ngành
│   └── storage.py                  # SQLite operations
├── workflow/
│   ├── __init__.py
│   ├── graph.py                    # LangGraph workflow definition
│   ├── nodes.py                    # Node functions
│   └── routers.py                  # Conditional edge functions
├── report/
│   ├── __init__.py
│   ├── generator.py                # Chunked report generation
│   ├── templates/
│   │   ├── credit_analysis.md      # Report templates
│   │   ├── investment_analysis.md
│   │   └── health_check.md
│   ├── exporters/
│   │   ├── pdf_exporter.py         # ReportLab
│   │   └── docx_exporter.py        # python-docx
│   └── section_prompts.py          # Prompts cho từng section
├── evaluation/
│   ├── __init__.py
│   ├── computational_eval.py
│   ├── analyst_agreement_eval.py
│   ├── backtest_eval.py
│   └── datasets/
│       ├── ground_truth_ratios.json
│       ├── analyst_reports/        # Ground truth reports
│       └── backtest_companies.json
├── tests/
│   ├── test_extraction.py
│   ├── test_ratios.py
│   ├── test_risk.py
│   ├── test_workflow.py
│   └── fixtures/
│       └── sample_bctc.pdf
└── docs/
    ├── architecture.md
    ├── api_reference.md
    └── evaluation_results.md
```

---

## 11. THƯ VIỆN & DEPENDENCIES

```
# requirements.txt

# Core
python>=3.11
langgraph>=0.2.0
langchain>=0.2.0
langchain-google-genai>=1.0.0

# LLM Providers
google-generativeai>=0.7.0    # Gemini 1.5 Flash/Pro (free tier)
groq>=0.9.0                   # Backup: Llama3

# Document Processing
pdfplumber>=0.11.0
PyMuPDF>=1.24.0               # fitz
openpyxl>=3.1.0
pandas>=2.0.0

# Web Scraping
httpx>=0.27.0
beautifulsoup4>=4.12.0
playwright>=1.44.0            # JavaScript-rendered pages

# Vector DB & Embeddings
chromadb>=0.5.0
sentence-transformers>=3.0.0

# API & Web
fastapi>=0.111.0
uvicorn>=0.30.0
python-multipart>=0.0.9

# Report Generation
reportlab>=4.2.0
python-docx>=1.1.0

# Database
aiosqlite>=0.20.0

# Utilities
pydantic>=2.7.0
python-dotenv>=1.0.0
tenacity>=8.3.0               # Retry logic
loguru>=0.7.0                 # Logging

# Evaluation
scikit-learn>=1.4.0
numpy>=1.26.0
scipy>=1.13.0

# Testing
pytest>=8.2.0
pytest-asyncio>=0.23.0
```

---

## 12. ROADMAP IMPLEMENT

```
THÁNG 1 — FOUNDATION (Weeks 1-4)
  Week 1: Setup project, LangGraph basics, Gemini API
  Week 2: Extraction Agent + Document Processor (PDF/Excel)
  Week 3: Financial Schema + Ratio Calculator (Python, deterministic)
  Week 4: Ratio Agent + Basic LangGraph workflow (3 nodes)
  Milestone: Có thể nhập BCTC → ra bảng 40 chỉ số có source

THÁNG 2 — CORE AGENTS (Weeks 5-8)
  Week 5: Liquidity Agent + Risk Detection Agent
  Week 6: Validator Agent + Anti-Hallucination System
  Week 7: Bull/Bear/Synthesis Agents (Deliberation Layer)
  Week 8: Full LangGraph workflow hoạt động end-to-end
  Milestone: Pipeline hoàn chỉnh từ BCTC → recommendation

THÁNG 3 — REPORT & EVALUATION (Weeks 9-12)
  Week 9: Report Generator (chunked) + templates
  Week 10: Peer Comparison Agent + Web Crawler
  Week 11: Evaluation Framework + Dataset preparation
  Week 12: Backtest 30 công ty + compute metrics
  Milestone: Có evaluation results cụ thể

THÁNG 4 — POLISH & THESIS (Weeks 13-16)
  Week 13: UI đơn giản (FastAPI + HTML) + bug fixes
  Week 14: Sentiment Agent + News Crawler
  Week 15: Viết thesis
  Week 16: Thesis + Demo preparation
  Milestone: Sẵn sàng bảo vệ
```

---

## 13. CÂU HỎI PHẢN BIỆN & TRẢ LỜI MẪU

**Q: "Hệ thống này khác ChatGPT ở điểm nào?"**
> "ChatGPT là một LLM đơn lẻ, không có memory giữa các bước, không có source tracing, không tự crawl dữ liệu, và không có cơ chế evaluation độc lập. FinAgent là một hệ thống đa tác nhân với 10 agent chuyên biệt, mỗi agent có vai trò rõ ràng, có verification layer độc lập tính lại tất cả chỉ số bằng Python, và có evaluation framework backtest trên 30 công ty thực tế. ChatGPT không thể tạo ra báo cáo 30-50 trang với source tracing đến từng dòng BCTC."

**Q: "Tại sao cần nhiều agent? 1 agent không đủ sao?"**
> "Nghiên cứu về LLM (Park et al., 2023; Wu et al., 2023) cho thấy single-agent bị confirmation bias — LLM có xu hướng nhất quán với câu trả lời ban đầu. Multi-agent với Bull/Bear debate tạo ra adversarial pressure, buộc hệ thống phải xem xét cả hai chiều. Trong thực tế, các ngân hàng cũng có cấu trúc tương tự: bộ phận phân tích tín dụng riêng với bộ phận thẩm định rủi ro."

**Q: "Độ chính xác như thế nào?"**
> "Chúng tôi tách biệt 3 loại accuracy: (1) Computational: 100% — số liệu tính bằng Python, không phụ thuộc LLM; (2) Analytical: Agreement rate X% với báo cáo của SSI Research trên 30 công ty; (3) Predictive: True Positive Rate X% trong việc phát hiện công ty chậm trả nợ trái phiếu năm 2023 bằng dữ liệu 2021-2022. Chúng tôi không claim hệ thống perfect — confidence score và source tracing giúp người dùng biết khi nào cần skeptical."

**Q: "Có cần GPU không? Chi phí deploy?"**
> "Không cần GPU. Hệ thống dùng Gemini 1.5 Flash qua API (free tier, 1500 requests/day). Các model embedding chạy CPU. Chi phí infrastructure: $0 khi dùng free tier, <$10/tháng khi deploy production. Đây là lợi thế lớn so với Bloomberg Terminal ($25,000+/năm)."

**Q: "Rủi ro của hệ thống là gì?"**
> "Ba rủi ro chính: (1) Extraction quality phụ thuộc vào chất lượng PDF — BCTC scan hoặc có watermark sẽ extract kém hơn; (2) Benchmark ngành là ước tính, không có database chuẩn công khai cho thị trường Việt Nam; (3) Qualitative judgment của LLM có thể bị ảnh hưởng bởi cách viết thuyết minh. Hệ thống hiển thị confidence score để người dùng biết mức độ tin cậy của từng phần."

**Q: "Có thể deploy thật cho ngân hàng không?"**
> "Với thêm 2-3 tháng: (1) Fine-tune extraction trên corpus BCTC ngân hàng VN; (2) Tích hợp CIC API để pull credit history; (3) Thêm authentication và audit log. Hệ thống đã được thiết kế theo hướng production-ready với FastAPI, checkpointing, và error handling. Chi phí estimate: <$500/tháng cho 100 báo cáo/ngày."

---

## NOTES CHO CLAUDE CODE

### Thứ tự implement:

```
BƯỚC 1: Đọc toàn bộ file này
BƯỚC 2: Setup project structure (Section 10)
BƯỚC 3: Implement State schema (Section 3.1) — đây là foundation
BƯỚC 4: Implement Ratio Calculators (Section 4.2) — pure Python, không LLM
BƯỚC 5: Implement Extraction Agent (Section 4.1)
BƯỚC 6: Build LangGraph với 3 nodes đơn giản trước: extraction → ratio → report
BƯỚC 7: Thêm từng agent một
BƯỚC 8: Thêm Anti-Hallucination (Section 6)
BƯỚC 9: Thêm Report Generation chunked (Section 7.2)
BƯỚC 10: Thêm Evaluation (Section 8)
```

### Quy tắc code:

```
- Type hints EVERYWHERE
- Mỗi agent output PHẢI có reasoning_chain (list of strings)
- Mọi số liệu tài chính PHẢI có SourceReference
- Error handling: agent fail không được crash toàn bộ pipeline
- Log đầy đủ: mỗi agent log input size, output size, processing time, token count
- Test: ít nhất 1 unit test cho mỗi ratio calculator
- Dùng async/await cho crawler và LLM calls
- Gemini API: dùng tenacity để retry khi quota limit
```

### Biến môi trường cần thiết:

```bash
# .env
GOOGLE_API_KEY=your_gemini_api_key
GROQ_API_KEY=your_groq_api_key_optional
DATABASE_URL=sqlite:///finagent.db
LOG_LEVEL=INFO
MAX_REPORT_TOKENS_PER_SECTION=8192
CRAWL_DELAY_SECONDS=1.5    # Lịch sự với server
```

---

*Document version: 1.0*
*Cập nhật lần cuối: Khi bắt đầu implement, update HISTORY.md với các thay đổi thiết kế*
