"""Synthetic 3-year financials of a plausible VN manufacturing company.

Values in VND. Internally consistent: balance sheet balances, margins sane.
Used by calculator tests and the end-to-end workflow smoke test.
"""

from __future__ import annotations

B = 1e9  # tỷ VND

SAMPLE_FINANCIALS: dict[str, dict[str, float]] = {
    "2021": {
        # balance sheet
        "total_current_assets": 520 * B, "cash_and_equivalents": 80 * B,
        "short_term_investments": 40 * B, "accounts_receivable": 150 * B,
        "inventory": 220 * B, "other_current_assets": 30 * B,
        "total_long_term_assets": 480 * B, "fixed_assets": 400 * B,
        "total_assets": 1000 * B,
        "total_liabilities": 550 * B, "total_current_liabilities": 350 * B,
        "accounts_payable": 120 * B, "short_term_debt": 150 * B,
        "total_long_term_liabilities": 200 * B, "long_term_debt": 180 * B,
        "equity": 450 * B, "charter_capital": 300 * B, "retained_earnings": 100 * B,
        "shares_outstanding": 30_000_000,
        # income statement
        "revenue": 1200 * B, "cogs": 960 * B, "gross_profit": 240 * B,
        "selling_expenses": 60 * B, "admin_expenses": 50 * B,
        "financial_income": 8 * B, "financial_expenses": 30 * B,
        "interest_expense": 28 * B, "operating_profit": 108 * B,
        "ebt": 110 * B, "net_profit": 88 * B,
        # cash flow
        "cfo": 95 * B, "capex": -70 * B, "cfi": -75 * B, "cff": -15 * B,
        "depreciation": 45 * B, "debt_repayment": -60 * B, "dividends_paid": -20 * B,
    },
    "2022": {
        "total_current_assets": 580 * B, "cash_and_equivalents": 90 * B,
        "short_term_investments": 45 * B, "accounts_receivable": 175 * B,
        "inventory": 240 * B, "other_current_assets": 30 * B,
        "total_long_term_assets": 520 * B, "fixed_assets": 430 * B,
        "total_assets": 1100 * B,
        "total_liabilities": 590 * B, "total_current_liabilities": 380 * B,
        "accounts_payable": 130 * B, "short_term_debt": 165 * B,
        "total_long_term_liabilities": 210 * B, "long_term_debt": 190 * B,
        "equity": 510 * B, "charter_capital": 300 * B, "retained_earnings": 150 * B,
        "shares_outstanding": 30_000_000,
        "revenue": 1350 * B, "cogs": 1090 * B, "gross_profit": 260 * B,
        "selling_expenses": 65 * B, "admin_expenses": 55 * B,
        "financial_income": 9 * B, "financial_expenses": 33 * B,
        "interest_expense": 30 * B, "operating_profit": 116 * B,
        "ebt": 118 * B, "net_profit": 94 * B,
        "cfo": 100 * B, "capex": -80 * B, "cfi": -85 * B, "cff": -10 * B,
        "depreciation": 48 * B, "debt_repayment": -65 * B, "dividends_paid": -22 * B,
    },
    "2023": {
        "total_current_assets": 640 * B, "cash_and_equivalents": 105 * B,
        "short_term_investments": 50 * B, "accounts_receivable": 190 * B,
        "inventory": 260 * B, "other_current_assets": 35 * B,
        "total_long_term_assets": 560 * B, "fixed_assets": 460 * B,
        "total_assets": 1200 * B,
        "total_liabilities": 620 * B, "total_current_liabilities": 400 * B,
        "accounts_payable": 140 * B, "short_term_debt": 170 * B,
        "total_long_term_liabilities": 220 * B, "long_term_debt": 200 * B,
        "equity": 580 * B, "charter_capital": 300 * B, "retained_earnings": 210 * B,
        "shares_outstanding": 30_000_000,
        "revenue": 1500 * B, "cogs": 1200 * B, "gross_profit": 300 * B,
        "selling_expenses": 72 * B, "admin_expenses": 60 * B,
        "financial_income": 10 * B, "financial_expenses": 36 * B,
        "interest_expense": 33 * B, "operating_profit": 142 * B,
        "ebt": 145 * B, "net_profit": 116 * B,
        "cfo": 125 * B, "capex": -90 * B, "cfi": -95 * B, "cff": -12 * B,
        "depreciation": 52 * B, "debt_repayment": -70 * B, "dividends_paid": -25 * B,
    },
}

PERIODS = ["2021", "2022", "2023"]

# Vietnamese labels + TT200 codes, used to build a realistic Excel fixture
EXCEL_ROWS_BS = [
    ("A. TÀI SẢN NGẮN HẠN", "100", "total_current_assets"),
    ("I. Tiền và các khoản tương đương tiền", "110", "cash_and_equivalents"),
    ("II. Đầu tư tài chính ngắn hạn", "120", "short_term_investments"),
    ("III. Các khoản phải thu ngắn hạn", "130", "accounts_receivable"),
    ("IV. Hàng tồn kho", "140", "inventory"),
    ("B. TÀI SẢN DÀI HẠN", "200", "total_long_term_assets"),
    ("II. Tài sản cố định", "220", "fixed_assets"),
    ("TỔNG CỘNG TÀI SẢN", "270", "total_assets"),
    ("C. NỢ PHẢI TRẢ", "300", "total_liabilities"),
    ("I. Nợ ngắn hạn", "310", "total_current_liabilities"),
    ("Phải trả người bán ngắn hạn", "311", "accounts_payable"),
    ("Vay và nợ thuê tài chính ngắn hạn", "320", "short_term_debt"),
    ("II. Nợ dài hạn", "330", "total_long_term_liabilities"),
    ("Vay và nợ thuê tài chính dài hạn", "338", "long_term_debt"),
    ("D. VỐN CHỦ SỞ HỮU", "400", "equity"),
    ("Vốn góp của chủ sở hữu", "411", "charter_capital"),
    ("Lợi nhuận sau thuế chưa phân phối", "421", "retained_earnings"),
]
EXCEL_ROWS_IS = [
    ("Doanh thu thuần về bán hàng và cung cấp dịch vụ", "10", "revenue"),
    ("Giá vốn hàng bán", "11", "cogs"),
    ("Lợi nhuận gộp về bán hàng và cung cấp dịch vụ", "20", "gross_profit"),
    ("Doanh thu hoạt động tài chính", "21", "financial_income"),
    ("Chi phí tài chính", "22", "financial_expenses"),
    ("Trong đó: Chi phí lãi vay", "23", "interest_expense"),
    ("Chi phí bán hàng", "25", "selling_expenses"),
    ("Chi phí quản lý doanh nghiệp", "26", "admin_expenses"),
    ("Lợi nhuận thuần từ hoạt động kinh doanh", "30", "operating_profit"),
    ("Tổng lợi nhuận kế toán trước thuế", "50", "ebt"),
    ("Lợi nhuận sau thuế thu nhập doanh nghiệp", "60", "net_profit"),
]
EXCEL_ROWS_CF = [
    ("Khấu hao TSCĐ và BĐSĐT", "02", "depreciation"),
    ("Lưu chuyển tiền thuần từ hoạt động kinh doanh", "20", "cfo"),
    ("Tiền chi để mua sắm, xây dựng TSCĐ và các tài sản dài hạn khác", "21", "capex"),
    ("Lưu chuyển tiền thuần từ hoạt động đầu tư", "30", "cfi"),
    ("Tiền trả nợ gốc vay", "34", "debt_repayment"),
    ("Cổ tức, lợi nhuận đã trả cho chủ sở hữu", "36", "dividends_paid"),
    ("Lưu chuyển tiền thuần từ hoạt động tài chính", "40", "cff"),
]


def build_excel_fixture(path, periods: list[str] | None = None) -> None:
    """Write a realistic 2-sheet-per-statement BCTC Excel file (triệu đồng)."""
    import openpyxl

    periods = periods or PERIODS
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    sheets = [
        ("Bảng cân đối kế toán", EXCEL_ROWS_BS),
        ("Báo cáo kết quả kinh doanh", EXCEL_ROWS_IS),
        ("Báo cáo lưu chuyển tiền tệ", EXCEL_ROWS_CF),
    ]
    for sheet_name, rows in sheets:
        ws = wb.create_sheet(sheet_name)
        ws.append([sheet_name])
        ws.append(["Đơn vị tính: triệu đồng"])
        ws.append(["Chỉ tiêu", "Mã số"] + [f"Năm {p}" for p in periods])
        for label, code, field in rows:
            values = []
            for p in periods:
                v = SAMPLE_FINANCIALS[p].get(field)
                values.append(round(v / 1e6) if v is not None else None)
            ws.append([label, code] + values)
    wb.save(str(path))
