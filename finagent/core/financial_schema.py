"""Canonical Vietnamese financial statement schema (Thông tư 200/2014/TT-BTC).

Maps the many naming variants found in real BCTC documents onto canonical
English field names. Line codes ("Mã số") follow the official B01-DN, B02-DN,
B03-DN forms — these were verified against TT200 and CORRECT several errors in
the original design doc (e.g. short-term borrowings are code 320, NOT 311;
311 is trade payables).

Matching strategy (see finagent/data/line_matcher.py):
1. Exact match on line code — most reliable, BCTC tables carry a "Mã số" column.
2. Fuzzy match on Vietnamese names (rapidfuzz, diacritic-normalized).
"""

from __future__ import annotations

from typing import Optional, TypedDict


class FieldSpec(TypedDict, total=False):
    vi_names: list[str]
    code: Optional[str]     # TT200 line code; None for derived fields
    statement: str          # balance_sheet | income_statement | cash_flow
    required: bool          # counts toward extraction quality score
    description: str


# ============================================================================
# BALANCE SHEET — Bảng cân đối kế toán (B01-DN)
# ============================================================================
BALANCE_SHEET_SCHEMA: dict[str, FieldSpec] = {
    # --- CURRENT ASSETS ---
    "total_current_assets": {
        "vi_names": ["TÀI SẢN NGẮN HẠN", "A. Tài sản ngắn hạn", "Tổng tài sản ngắn hạn"],
        "code": "100", "statement": "balance_sheet", "required": True,
    },
    "cash_and_equivalents": {
        "vi_names": ["Tiền và các khoản tương đương tiền", "I. Tiền và tương đương tiền", "Tiền"],
        "code": "110", "statement": "balance_sheet", "required": True,
    },
    "short_term_investments": {
        "vi_names": ["Đầu tư tài chính ngắn hạn", "Các khoản đầu tư tài chính ngắn hạn"],
        "code": "120", "statement": "balance_sheet", "required": False,
    },
    "accounts_receivable": {
        "vi_names": ["Các khoản phải thu ngắn hạn", "Phải thu ngắn hạn"],
        "code": "130", "statement": "balance_sheet", "required": True,
    },
    "receivable_from_customers": {
        "vi_names": ["Phải thu ngắn hạn của khách hàng"],
        "code": "131", "statement": "balance_sheet", "required": False,
    },
    "inventory": {
        "vi_names": ["Hàng tồn kho"],
        "code": "140", "statement": "balance_sheet", "required": True,
    },
    "other_current_assets": {
        "vi_names": ["Tài sản ngắn hạn khác"],
        "code": "150", "statement": "balance_sheet", "required": False,
    },
    # --- LONG-TERM ASSETS ---
    "total_long_term_assets": {
        "vi_names": ["TÀI SẢN DÀI HẠN", "B. Tài sản dài hạn", "Tổng tài sản dài hạn"],
        "code": "200", "statement": "balance_sheet", "required": False,
    },
    "long_term_receivables": {
        "vi_names": ["Các khoản phải thu dài hạn", "Phải thu dài hạn"],
        "code": "210", "statement": "balance_sheet", "required": False,
    },
    "fixed_assets": {
        "vi_names": ["Tài sản cố định"],
        "code": "220", "statement": "balance_sheet", "required": False,
    },
    "investment_property": {
        "vi_names": ["Bất động sản đầu tư"],
        "code": "230", "statement": "balance_sheet", "required": False,
    },
    "construction_in_progress": {
        "vi_names": ["Tài sản dở dang dài hạn", "Chi phí xây dựng cơ bản dở dang"],
        "code": "240", "statement": "balance_sheet", "required": False,
    },
    "long_term_investments": {
        "vi_names": ["Đầu tư tài chính dài hạn", "Các khoản đầu tư tài chính dài hạn"],
        "code": "250", "statement": "balance_sheet", "required": False,
    },
    "goodwill": {
        "vi_names": ["Lợi thế thương mại"],
        "code": "269", "statement": "balance_sheet", "required": False,
    },
    "total_assets": {
        "vi_names": ["TỔNG CỘNG TÀI SẢN", "Tổng tài sản", "TỔNG TÀI SẢN"],
        "code": "270", "statement": "balance_sheet", "required": True,
    },
    # --- LIABILITIES ---
    "total_liabilities": {
        "vi_names": ["NỢ PHẢI TRẢ", "C. Nợ phải trả", "Tổng nợ phải trả", "TỔNG CỘNG NỢ PHẢI TRẢ"],
        "code": "300", "statement": "balance_sheet", "required": True,
    },
    "total_current_liabilities": {
        "vi_names": ["Nợ ngắn hạn", "I. Nợ ngắn hạn", "Tổng nợ ngắn hạn"],
        "code": "310", "statement": "balance_sheet", "required": True,
    },
    "accounts_payable": {
        # TT200: code 311 = trade payables (design doc wrongly said 312)
        "vi_names": ["Phải trả người bán ngắn hạn", "Phải trả cho người bán"],
        "code": "311", "statement": "balance_sheet", "required": False,
    },
    "customer_advances": {
        "vi_names": ["Người mua trả tiền trước ngắn hạn", "Người mua trả tiền trước"],
        "code": "312", "statement": "balance_sheet", "required": False,
    },
    "short_term_debt": {
        # TT200: code 320 = short-term borrowings (design doc wrongly said 311)
        "vi_names": ["Vay và nợ thuê tài chính ngắn hạn", "Vay ngắn hạn", "Vay và nợ ngắn hạn"],
        "code": "320", "statement": "balance_sheet", "required": False,
    },
    "total_long_term_liabilities": {
        "vi_names": ["Nợ dài hạn", "II. Nợ dài hạn", "Tổng nợ dài hạn"],
        "code": "330", "statement": "balance_sheet", "required": False,
    },
    "long_term_debt": {
        "vi_names": ["Vay và nợ thuê tài chính dài hạn", "Vay dài hạn", "Vay và nợ dài hạn"],
        "code": "338", "statement": "balance_sheet", "required": False,
    },
    # --- EQUITY ---
    "equity": {
        "vi_names": ["VỐN CHỦ SỞ HỮU", "D. Vốn chủ sở hữu", "Vốn chủ sở hữu"],
        "code": "400", "statement": "balance_sheet", "required": True,
    },
    "charter_capital": {
        "vi_names": ["Vốn góp của chủ sở hữu", "Vốn điều lệ", "Vốn cổ phần"],
        "code": "411", "statement": "balance_sheet", "required": False,
    },
    "retained_earnings": {
        "vi_names": ["Lợi nhuận sau thuế chưa phân phối", "LNST chưa phân phối"],
        "code": "421", "statement": "balance_sheet", "required": False,
    },
}

# ============================================================================
# INCOME STATEMENT — Báo cáo kết quả hoạt động kinh doanh (B02-DN)
# ============================================================================
INCOME_STATEMENT_SCHEMA: dict[str, FieldSpec] = {
    "gross_revenue": {
        "vi_names": ["Doanh thu bán hàng và cung cấp dịch vụ"],
        "code": "01", "statement": "income_statement", "required": False,
    },
    "revenue_deductions": {
        "vi_names": ["Các khoản giảm trừ doanh thu"],
        "code": "02", "statement": "income_statement", "required": False,
    },
    "revenue": {
        "vi_names": [
            "Doanh thu thuần về bán hàng và cung cấp dịch vụ",
            "Doanh thu thuần",
        ],
        "code": "10", "statement": "income_statement", "required": True,
    },
    "cogs": {
        "vi_names": ["Giá vốn hàng bán"],
        "code": "11", "statement": "income_statement", "required": True,
    },
    "gross_profit": {
        "vi_names": ["Lợi nhuận gộp về bán hàng và cung cấp dịch vụ", "Lợi nhuận gộp"],
        "code": "20", "statement": "income_statement", "required": True,
    },
    "financial_income": {
        "vi_names": ["Doanh thu hoạt động tài chính"],
        "code": "21", "statement": "income_statement", "required": False,
    },
    "financial_expenses": {
        "vi_names": ["Chi phí tài chính"],
        "code": "22", "statement": "income_statement", "required": False,
    },
    "interest_expense": {
        "vi_names": ["Trong đó: Chi phí lãi vay", "Chi phí lãi vay"],
        "code": "23", "statement": "income_statement", "required": False,
    },
    "selling_expenses": {
        "vi_names": ["Chi phí bán hàng"],
        "code": "25", "statement": "income_statement", "required": False,
    },
    "admin_expenses": {
        "vi_names": ["Chi phí quản lý doanh nghiệp"],
        "code": "26", "statement": "income_statement", "required": False,
    },
    "operating_profit": {
        "vi_names": ["Lợi nhuận thuần từ hoạt động kinh doanh"],
        "code": "30", "statement": "income_statement", "required": True,
    },
    "other_profit": {
        "vi_names": ["Lợi nhuận khác"],
        "code": "40", "statement": "income_statement", "required": False,
    },
    "ebt": {
        "vi_names": ["Tổng lợi nhuận kế toán trước thuế", "Lợi nhuận trước thuế"],
        "code": "50", "statement": "income_statement", "required": True,
    },
    "tax_expense": {
        "vi_names": ["Chi phí thuế TNDN hiện hành", "Chi phí thuế thu nhập doanh nghiệp hiện hành"],
        "code": "51", "statement": "income_statement", "required": False,
    },
    "net_profit": {
        "vi_names": [
            "Lợi nhuận sau thuế thu nhập doanh nghiệp",
            "Lợi nhuận sau thuế TNDN",
            "Lợi nhuận sau thuế",
        ],
        "code": "60", "statement": "income_statement", "required": True,
    },
    "net_profit_parent": {
        "vi_names": ["Lợi nhuận sau thuế của cổ đông của công ty mẹ", "LNST của cổ đông công ty mẹ"],
        "code": "62", "statement": "income_statement", "required": False,
    },
    "basic_eps": {
        "vi_names": ["Lãi cơ bản trên cổ phiếu", "Lãi cơ bản trên cổ phiếu (VND)"],
        "code": "70", "statement": "income_statement", "required": False,
    },
}

# ============================================================================
# CASH FLOW STATEMENT — Báo cáo lưu chuyển tiền tệ (B03-DN, indirect method)
# ============================================================================
CASH_FLOW_SCHEMA: dict[str, FieldSpec] = {
    "depreciation": {
        "vi_names": ["Khấu hao TSCĐ và BĐSĐT", "Khấu hao tài sản cố định", "Khấu hao TSCĐ"],
        "code": "02", "statement": "cash_flow", "required": False,
    },
    "cfo": {
        "vi_names": [
            "Lưu chuyển tiền thuần từ hoạt động kinh doanh",
            "Lưu chuyển tiền thuần từ HĐKD",
        ],
        "code": "20", "statement": "cash_flow", "required": True,
    },
    "capex": {
        # B03-DN code 21 (design doc wrongly said 211)
        "vi_names": [
            "Tiền chi để mua sắm, xây dựng TSCĐ và các tài sản dài hạn khác",
            "Tiền chi mua sắm, xây dựng TSCĐ",
        ],
        "code": "21", "statement": "cash_flow", "required": False,
    },
    "cfi": {
        "vi_names": [
            "Lưu chuyển tiền thuần từ hoạt động đầu tư",
            "Lưu chuyển tiền thuần từ HĐĐT",
        ],
        "code": "30", "statement": "cash_flow", "required": False,
    },
    "debt_proceeds": {
        "vi_names": ["Tiền thu từ đi vay"],
        "code": "33", "statement": "cash_flow", "required": False,
    },
    "debt_repayment": {
        # B03-DN code 34 (design doc wrongly said 44)
        "vi_names": ["Tiền trả nợ gốc vay", "Tiền chi trả nợ gốc vay"],
        "code": "34", "statement": "cash_flow", "required": False,
    },
    "dividends_paid": {
        # B03-DN code 36 (design doc wrongly said 46)
        "vi_names": ["Cổ tức, lợi nhuận đã trả cho chủ sở hữu", "Tiền chi trả cổ tức"],
        "code": "36", "statement": "cash_flow", "required": False,
    },
    "cff": {
        "vi_names": [
            "Lưu chuyển tiền thuần từ hoạt động tài chính",
            "Lưu chuyển tiền thuần từ HĐTC",
        ],
        "code": "40", "statement": "cash_flow", "required": False,
    },
    "net_cash_change": {
        "vi_names": ["Lưu chuyển tiền thuần trong kỳ", "Lưu chuyển tiền thuần trong năm"],
        "code": "50", "statement": "cash_flow", "required": False,
    },
    "cash_end_of_period": {
        "vi_names": ["Tiền và tương đương tiền cuối kỳ", "Tiền và tương đương tiền cuối năm"],
        "code": "70", "statement": "cash_flow", "required": False,
    },
}

# Extra facts not on the three statements (from notes / market data)
SUPPLEMENTARY_SCHEMA: dict[str, FieldSpec] = {
    "shares_outstanding": {
        "vi_names": ["Số lượng cổ phiếu đang lưu hành", "Cổ phiếu phổ thông đang lưu hành"],
        "code": None, "statement": "supplementary", "required": False,
        "description": "Needed for EPS / P/E / P/B — missing from original design schema.",
    },
}

ALL_SCHEMAS: dict[str, dict[str, FieldSpec]] = {
    "balance_sheet": BALANCE_SHEET_SCHEMA,
    "income_statement": INCOME_STATEMENT_SCHEMA,
    "cash_flow": CASH_FLOW_SCHEMA,
    "supplementary": SUPPLEMENTARY_SCHEMA,
}

# Fields that must be present for a usable analysis (drives extraction_quality)
REQUIRED_FIELDS: list[tuple[str, str]] = [
    (stmt, field)
    for stmt, schema in ALL_SCHEMAS.items()
    for field, spec in schema.items()
    if spec.get("required")
]

# Unit multipliers commonly declared in BCTC headers
UNIT_MULTIPLIERS: dict[str, float] = {
    "đồng": 1.0,
    "vnd": 1.0,
    "nghìn đồng": 1e3,
    "ngàn đồng": 1e3,
    "triệu đồng": 1e6,
    "tỷ đồng": 1e9,
    "tỉ đồng": 1e9,
}


def balance_check(bs: dict[str, Optional[float]], tolerance: float = 0.01) -> tuple[bool, float]:
    """Accounting identity: Total Assets = Liabilities + Equity.

    Returns (is_balanced, relative_gap). Gap > tolerance must be flagged
    by the extraction agent (design rule 6, Section 4.1).
    """
    ta = bs.get("total_assets")
    tl = bs.get("total_liabilities")
    eq = bs.get("equity")
    if ta is None or tl is None or eq is None or ta == 0:
        return False, float("nan")
    gap = abs(ta - (tl + eq)) / abs(ta)
    return gap <= tolerance, gap
