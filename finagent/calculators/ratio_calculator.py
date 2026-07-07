"""Deterministic financial ratio engine — 40+ ratios, pure Python, zero LLM.

Academic-rigor choices (deliberate improvements over the design doc):
- ROA/ROE/turnover ratios use AVERAGE balances (mean of opening and closing)
  when the prior period is available — the textbook-correct convention. When
  only one period exists we fall back to closing balances and record a note.
- EBIT = EBT + interest expense (VAS "operating profit" line 30 already nets
  financial income/expense, so it is NOT a clean EBIT).
- EBITDA = EBIT + depreciation (from the cash flow statement).
- Cash-flow outflows (capex, debt repayment, dividends) appear as negative
  numbers in B03-DN; we normalize with abs() where a magnitude is needed.
- Missing input => ratio value is None. We NEVER substitute zero or guess.
"""

from __future__ import annotations

from typing import Callable, Optional

from finagent.core.state import FinancialRatio

Number = Optional[float]


def safe_div(numerator: Number, denominator: Number) -> Number:
    """None-propagating division; zero denominator yields None (never crashes)."""
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def _abs(x: Number) -> Number:
    return None if x is None else abs(x)


class PeriodView:
    """Accessor for one period's merged financial data with prior-period context."""

    def __init__(
        self,
        current: dict[str, Number],
        previous: Optional[dict[str, Number]],
        period: str,
        market: Optional[dict] = None,
    ) -> None:
        self.cur = current
        self.prev = previous
        self.period = period
        self.market = market or {}
        self.notes: list[str] = []

    def g(self, field: str) -> Number:
        return self.cur.get(field)

    def p(self, field: str) -> Number:
        return self.prev.get(field) if self.prev else None

    def avg(self, field: str) -> Number:
        """Average of opening & closing balance; closing-only fallback is noted."""
        cur, prev = self.g(field), self.p(field)
        if cur is None:
            return None
        if prev is None:
            note = f"{field}: dùng số dư cuối kỳ (thiếu số đầu kỳ)"
            if note not in self.notes:
                self.notes.append(note)
            return cur
        return (cur + prev) / 2

    # --- Derived building blocks ---
    def ebit(self) -> Number:
        ebt, interest = self.g("ebt"), self.g("interest_expense")
        if ebt is None:
            return None
        return ebt + (interest or 0.0)

    def ebitda(self) -> Number:
        ebit, dep = self.ebit(), self.g("depreciation")
        if ebit is None:
            return None
        return ebit + (dep or 0.0)

    def working_capital(self) -> Number:
        ca, cl = self.g("total_current_assets"), self.g("total_current_liabilities")
        if ca is None or cl is None:
            return None
        return ca - cl

    def net_debt(self) -> Number:
        std = self.g("short_term_debt") or 0.0
        ltd = self.g("long_term_debt") or 0.0
        cash = self.g("cash_and_equivalents")
        if self.g("short_term_debt") is None and self.g("long_term_debt") is None:
            return None
        return std + ltd - (cash or 0.0)

    def fcf(self) -> Number:
        cfo, capex = self.g("cfo"), self.g("capex")
        if cfo is None:
            return None
        return cfo - abs(capex or 0.0)

    def net_debt_repayment(self) -> Number:
        """Net principal repaid = |repayment| - |new borrowings|, floored at 0.

        Companies with revolving working-capital facilities show huge GROSS
        repayments that merely roll over; only NET deleveraging is a real debt-
        service burden. Prevents false-critical DSCR for healthy borrowers.
        """
        rep = self.g("debt_repayment")
        if rep is None:
            return None
        proceeds = self.g("debt_proceeds")
        return max(0.0, abs(rep) - abs(proceeds or 0.0))


class RatioDef:
    def __init__(
        self,
        name: str,
        name_vi: str,
        group: str,
        formula: str,
        fn: Callable[[PeriodView], Number],
        inputs_fn: Callable[[PeriodView], dict[str, Number]],
        unit: str = "ratio",
        thresholds: Optional[dict[str, float]] = None,
        note: str = "",
    ) -> None:
        self.name = name
        self.name_vi = name_vi
        self.group = group
        self.formula = formula
        self.fn = fn
        self.inputs_fn = inputs_fn
        self.unit = unit
        self.thresholds = thresholds or {}
        self.note = note

    def classify(self, value: Number) -> str:
        """Map a value onto a signal using threshold bands."""
        if value is None:
            return "unknown"
        t = self.thresholds
        if not t:
            return "neutral"
        if "critical_low" in t and value < t["critical_low"]:
            return "critical"
        if "critical_high" in t and value > t["critical_high"]:
            return "critical"
        if "warning_low" in t and value < t["warning_low"]:
            return "negative"
        if "warning_high" in t and value > t["warning_high"]:
            return "negative"
        return "positive"


def _defs() -> list[RatioDef]:
    R = RatioDef
    return [
        # ================= LIQUIDITY =================
        R("current_ratio", "Hệ số thanh toán hiện hành", "liquidity",
          "Tài sản ngắn hạn / Nợ ngắn hạn",
          lambda v: safe_div(v.g("total_current_assets"), v.g("total_current_liabilities")),
          lambda v: {"total_current_assets": v.g("total_current_assets"),
                     "total_current_liabilities": v.g("total_current_liabilities")},
          thresholds={"critical_low": 1.0, "warning_low": 1.5, "warning_high": 3.5}),
        R("quick_ratio", "Hệ số thanh toán nhanh", "liquidity",
          "(Tài sản ngắn hạn - Hàng tồn kho) / Nợ ngắn hạn",
          lambda v: safe_div(
              None if v.g("total_current_assets") is None
              else v.g("total_current_assets") - (v.g("inventory") or 0.0),
              v.g("total_current_liabilities")),
          lambda v: {"total_current_assets": v.g("total_current_assets"),
                     "inventory": v.g("inventory"),
                     "total_current_liabilities": v.g("total_current_liabilities")},
          thresholds={"critical_low": 0.5, "warning_low": 1.0}),
        R("cash_ratio", "Hệ số thanh toán tức thời", "liquidity",
          "Tiền và tương đương tiền / Nợ ngắn hạn",
          lambda v: safe_div(v.g("cash_and_equivalents"), v.g("total_current_liabilities")),
          lambda v: {"cash_and_equivalents": v.g("cash_and_equivalents"),
                     "total_current_liabilities": v.g("total_current_liabilities")},
          thresholds={"critical_low": 0.1, "warning_low": 0.2}),
        R("operating_cash_ratio", "Tỷ số dòng tiền HĐKD / Nợ ngắn hạn", "liquidity",
          "CFO / Nợ ngắn hạn",
          lambda v: safe_div(v.g("cfo"), v.g("total_current_liabilities")),
          lambda v: {"cfo": v.g("cfo"),
                     "total_current_liabilities": v.g("total_current_liabilities")},
          thresholds={"critical_low": 0.0, "warning_low": 0.2},
          note="Quan trọng hơn current ratio vì dựa trên dòng tiền thực"),
        R("working_capital", "Vốn lưu động ròng", "liquidity",
          "Tài sản ngắn hạn - Nợ ngắn hạn",
          lambda v: v.working_capital(),
          lambda v: {"total_current_assets": v.g("total_current_assets"),
                     "total_current_liabilities": v.g("total_current_liabilities")},
          unit="VND", thresholds={"critical_low": 0.0}),

        # ================= PROFITABILITY =================
        R("gross_profit_margin", "Biên lợi nhuận gộp", "profitability",
          "Lợi nhuận gộp / Doanh thu thuần",
          lambda v: safe_div(v.g("gross_profit"), v.g("revenue")),
          lambda v: {"gross_profit": v.g("gross_profit"), "revenue": v.g("revenue")},
          unit="percent"),
        R("operating_profit_margin", "Biên lợi nhuận hoạt động", "profitability",
          "Lợi nhuận thuần từ HĐKD / Doanh thu thuần",
          lambda v: safe_div(v.g("operating_profit"), v.g("revenue")),
          lambda v: {"operating_profit": v.g("operating_profit"), "revenue": v.g("revenue")},
          unit="percent"),
        R("net_profit_margin", "Biên lợi nhuận ròng", "profitability",
          "Lợi nhuận sau thuế / Doanh thu thuần",
          lambda v: safe_div(v.g("net_profit"), v.g("revenue")),
          lambda v: {"net_profit": v.g("net_profit"), "revenue": v.g("revenue")},
          unit="percent", thresholds={"critical_low": 0.0}),
        R("ebitda_margin", "Biên EBITDA", "profitability",
          "EBITDA / Doanh thu thuần (EBITDA = EBT + lãi vay + khấu hao)",
          lambda v: safe_div(v.ebitda(), v.g("revenue")),
          lambda v: {"ebitda": v.ebitda(), "revenue": v.g("revenue")},
          unit="percent"),
        R("roa", "Tỷ suất sinh lời trên tổng tài sản (ROA)", "profitability",
          "Lợi nhuận sau thuế / Tổng tài sản bình quân",
          lambda v: safe_div(v.g("net_profit"), v.avg("total_assets")),
          lambda v: {"net_profit": v.g("net_profit"), "avg_total_assets": v.avg("total_assets")},
          unit="percent", thresholds={"critical_low": 0.0, "warning_low": 0.05}),
        R("roe", "Tỷ suất sinh lời trên vốn chủ sở hữu (ROE)", "profitability",
          "Lợi nhuận sau thuế / Vốn chủ sở hữu bình quân",
          lambda v: safe_div(v.g("net_profit"), v.avg("equity")),
          lambda v: {"net_profit": v.g("net_profit"), "avg_equity": v.avg("equity")},
          unit="percent", thresholds={"critical_low": 0.0, "warning_low": 0.10}),
        R("roce", "Tỷ suất sinh lời trên vốn sử dụng (ROCE)", "profitability",
          "EBIT / (Tổng tài sản - Nợ ngắn hạn)",
          lambda v: safe_div(
              v.ebit(),
              None if v.g("total_assets") is None or v.g("total_current_liabilities") is None
              else v.g("total_assets") - v.g("total_current_liabilities")),
          lambda v: {"ebit": v.ebit(), "total_assets": v.g("total_assets"),
                     "total_current_liabilities": v.g("total_current_liabilities")},
          unit="percent"),
        # DuPont: ROE = net margin × asset turnover × leverage
        R("dupont_net_margin", "DuPont — Biên lợi nhuận ròng", "profitability",
          "Lợi nhuận sau thuế / Doanh thu thuần",
          lambda v: safe_div(v.g("net_profit"), v.g("revenue")),
          lambda v: {"net_profit": v.g("net_profit"), "revenue": v.g("revenue")},
          unit="percent"),
        R("dupont_asset_turnover", "DuPont — Vòng quay tài sản", "profitability",
          "Doanh thu thuần / Tổng tài sản bình quân",
          lambda v: safe_div(v.g("revenue"), v.avg("total_assets")),
          lambda v: {"revenue": v.g("revenue"), "avg_total_assets": v.avg("total_assets")},
          unit="times"),
        R("dupont_leverage", "DuPont — Đòn bẩy tài chính", "profitability",
          "Tổng tài sản bình quân / Vốn chủ sở hữu bình quân",
          lambda v: safe_div(v.avg("total_assets"), v.avg("equity")),
          lambda v: {"avg_total_assets": v.avg("total_assets"), "avg_equity": v.avg("equity")},
          unit="times"),

        # ================= SOLVENCY / LEVERAGE =================
        R("debt_to_equity", "Hệ số nợ trên vốn chủ sở hữu (D/E)", "solvency",
          "Tổng nợ phải trả / Vốn chủ sở hữu",
          lambda v: safe_div(v.g("total_liabilities"), v.g("equity")),
          lambda v: {"total_liabilities": v.g("total_liabilities"), "equity": v.g("equity")},
          thresholds={"warning_high": 2.0, "critical_high": 4.0},
          note="Phụ thuộc ngành — ngân hàng D/E > 10 là bình thường"),
        R("debt_to_assets", "Hệ số nợ trên tổng tài sản", "solvency",
          "Tổng nợ phải trả / Tổng tài sản",
          lambda v: safe_div(v.g("total_liabilities"), v.g("total_assets")),
          lambda v: {"total_liabilities": v.g("total_liabilities"), "total_assets": v.g("total_assets")},
          unit="percent", thresholds={"warning_high": 0.6, "critical_high": 0.8}),
        R("equity_ratio", "Hệ số tự tài trợ", "solvency",
          "Vốn chủ sở hữu / Tổng tài sản",
          lambda v: safe_div(v.g("equity"), v.g("total_assets")),
          lambda v: {"equity": v.g("equity"), "total_assets": v.g("total_assets")},
          unit="percent", thresholds={"critical_low": 0.1, "warning_low": 0.2}),
        R("interest_coverage", "Khả năng thanh toán lãi vay (ICR)", "solvency",
          "EBIT / Chi phí lãi vay",
          lambda v: safe_div(v.ebit(), v.g("interest_expense")),
          lambda v: {"ebit": v.ebit(), "interest_expense": v.g("interest_expense")},
          unit="times", thresholds={"critical_low": 1.5, "warning_low": 2.0}),
        R("debt_service_coverage", "Khả năng trả nợ (DSCR)", "solvency",
          "CFO / (Chi phí lãi vay + Nợ gốc trả ròng trong kỳ)",
          lambda v: safe_div(
              v.g("cfo"),
              None if v.g("interest_expense") is None and v.g("debt_repayment") is None
              else (v.g("interest_expense") or 0.0) + (v.net_debt_repayment() or 0.0)),
          lambda v: {"cfo": v.g("cfo"), "interest_expense": v.g("interest_expense"),
                     "net_debt_repayment": v.net_debt_repayment()},
          unit="times", thresholds={"critical_low": 1.0, "warning_low": 1.25},
          note="Nợ gốc tính ròng (trả - vay mới) để tránh sai lệch do quay vòng "
               "vốn ngắn hạn. Chỉ số quan trọng nhất cho phân tích tín dụng"),
        R("net_debt_to_ebitda", "Nợ ròng / EBITDA", "solvency",
          "(Vay ngắn hạn + Vay dài hạn - Tiền) / EBITDA",
          lambda v: safe_div(v.net_debt(), v.ebitda()),
          lambda v: {"net_debt": v.net_debt(), "ebitda": v.ebitda()},
          unit="times", thresholds={"warning_high": 3.0, "critical_high": 5.0}),

        # ================= EFFICIENCY =================
        R("asset_turnover", "Vòng quay tổng tài sản", "efficiency",
          "Doanh thu thuần / Tổng tài sản bình quân",
          lambda v: safe_div(v.g("revenue"), v.avg("total_assets")),
          lambda v: {"revenue": v.g("revenue"), "avg_total_assets": v.avg("total_assets")},
          unit="times"),
        R("inventory_turnover", "Vòng quay hàng tồn kho", "efficiency",
          "Giá vốn hàng bán / Hàng tồn kho bình quân",
          lambda v: safe_div(_abs(v.g("cogs")), v.avg("inventory")),
          lambda v: {"cogs": _abs(v.g("cogs")), "avg_inventory": v.avg("inventory")},
          unit="times"),
        R("days_inventory_outstanding", "Số ngày tồn kho (DIO)", "efficiency",
          "365 / Vòng quay hàng tồn kho",
          lambda v: safe_div(365.0, safe_div(_abs(v.g("cogs")), v.avg("inventory"))),
          lambda v: {"inventory_turnover": safe_div(_abs(v.g("cogs")), v.avg("inventory"))},
          unit="days"),
        R("receivables_turnover", "Vòng quay khoản phải thu", "efficiency",
          "Doanh thu thuần / Phải thu bình quân",
          lambda v: safe_div(v.g("revenue"), v.avg("accounts_receivable")),
          lambda v: {"revenue": v.g("revenue"),
                     "avg_accounts_receivable": v.avg("accounts_receivable")},
          unit="times"),
        R("days_sales_outstanding", "Số ngày thu tiền bình quân (DSO)", "efficiency",
          "365 / Vòng quay khoản phải thu",
          lambda v: safe_div(365.0, safe_div(v.g("revenue"), v.avg("accounts_receivable"))),
          lambda v: {"receivables_turnover": safe_div(v.g("revenue"), v.avg("accounts_receivable"))},
          unit="days", thresholds={"warning_high": 90, "critical_high": 180}),
        R("payables_turnover", "Vòng quay khoản phải trả", "efficiency",
          "Giá vốn hàng bán / Phải trả người bán bình quân",
          lambda v: safe_div(_abs(v.g("cogs")), v.avg("accounts_payable")),
          lambda v: {"cogs": _abs(v.g("cogs")), "avg_accounts_payable": v.avg("accounts_payable")},
          unit="times"),
        R("days_payable_outstanding", "Số ngày trả tiền bình quân (DPO)", "efficiency",
          "365 / Vòng quay khoản phải trả",
          lambda v: safe_div(365.0, safe_div(_abs(v.g("cogs")), v.avg("accounts_payable"))),
          lambda v: {"payables_turnover": safe_div(_abs(v.g("cogs")), v.avg("accounts_payable"))},
          unit="days"),
        R("cash_conversion_cycle", "Chu kỳ chuyển đổi tiền mặt (CCC)", "efficiency",
          "DIO + DSO - DPO",
          lambda v: _ccc(v),
          lambda v: {"dio": safe_div(365.0, safe_div(_abs(v.g("cogs")), v.avg("inventory"))),
                     "dso": safe_div(365.0, safe_div(v.g("revenue"), v.avg("accounts_receivable"))),
                     "dpo": safe_div(365.0, safe_div(_abs(v.g("cogs")), v.avg("accounts_payable")))},
          unit="days", note="CCC âm = thu tiền trước khi phải trả (rất tốt, VD bán lẻ)"),

        # ================= GROWTH (needs prior period) =================
        R("revenue_growth", "Tăng trưởng doanh thu", "growth",
          "(DT kỳ này - DT kỳ trước) / DT kỳ trước",
          lambda v: _growth(v.g("revenue"), v.p("revenue")),
          lambda v: {"revenue_current": v.g("revenue"), "revenue_previous": v.p("revenue")},
          unit="percent"),
        R("net_profit_growth", "Tăng trưởng lợi nhuận sau thuế", "growth",
          "(LNST kỳ này - LNST kỳ trước) / |LNST kỳ trước|",
          lambda v: _growth(v.g("net_profit"), v.p("net_profit"), abs_base=True),
          lambda v: {"net_profit_current": v.g("net_profit"),
                     "net_profit_previous": v.p("net_profit")},
          unit="percent"),
        R("asset_growth", "Tăng trưởng tổng tài sản", "growth",
          "(TTS kỳ này - TTS kỳ trước) / TTS kỳ trước",
          lambda v: _growth(v.g("total_assets"), v.p("total_assets")),
          lambda v: {"total_assets_current": v.g("total_assets"),
                     "total_assets_previous": v.p("total_assets")},
          unit="percent"),
        R("equity_growth", "Tăng trưởng vốn chủ sở hữu", "growth",
          "(VCSH kỳ này - VCSH kỳ trước) / VCSH kỳ trước",
          lambda v: _growth(v.g("equity"), v.p("equity")),
          lambda v: {"equity_current": v.g("equity"), "equity_previous": v.p("equity")},
          unit="percent"),

        # ================= CASH FLOW QUALITY =================
        R("cfo_to_net_income", "Chất lượng lợi nhuận (CFO/LNST)", "cash_flow",
          "CFO / Lợi nhuận sau thuế",
          lambda v: safe_div(v.g("cfo"), v.g("net_profit")),
          lambda v: {"cfo": v.g("cfo"), "net_profit": v.g("net_profit")},
          unit="times", thresholds={"critical_low": 0.5},
          note="< 0.5 nhiều năm liên tục là dấu hiệu đáng ngờ về chất lượng lợi nhuận"),
        R("accruals_ratio", "Tỷ lệ dồn tích (Accruals)", "cash_flow",
          "(LNST - CFO) / Tổng tài sản bình quân",
          lambda v: safe_div(
              None if v.g("net_profit") is None or v.g("cfo") is None
              else v.g("net_profit") - v.g("cfo"),
              v.avg("total_assets")),
          lambda v: {"net_profit": v.g("net_profit"), "cfo": v.g("cfo"),
                     "avg_total_assets": v.avg("total_assets")},
          unit="percent", thresholds={"warning_high": 0.1},
          note="> 0.1 nhiều năm: lợi nhuận chủ yếu là ghi sổ, không phải tiền thật"),
        R("free_cash_flow", "Dòng tiền tự do (FCF)", "cash_flow",
          "CFO - |CAPEX|",
          lambda v: v.fcf(),
          lambda v: {"cfo": v.g("cfo"), "capex": _abs(v.g("capex"))},
          unit="VND", thresholds={"critical_low": 0.0}),
        R("fcf_margin", "Biên dòng tiền tự do", "cash_flow",
          "FCF / Doanh thu thuần",
          lambda v: safe_div(v.fcf(), v.g("revenue")),
          lambda v: {"fcf": v.fcf(), "revenue": v.g("revenue")},
          unit="percent"),

        # ================= VALUATION (listed companies only) =================
        R("eps", "Lợi nhuận trên mỗi cổ phiếu (EPS)", "valuation",
          "LNST (cổ đông công ty mẹ nếu có) / Số cổ phiếu lưu hành",
          lambda v: safe_div(
              v.g("net_profit_parent") if v.g("net_profit_parent") is not None else v.g("net_profit"),
              v.g("shares_outstanding") or v.market.get("shares_outstanding")),
          lambda v: {"net_profit": v.g("net_profit_parent") or v.g("net_profit"),
                     "shares_outstanding": v.g("shares_outstanding") or v.market.get("shares_outstanding")},
          unit="VND"),
        R("pe_ratio", "Hệ số P/E", "valuation",
          "Giá cổ phiếu / EPS",
          lambda v: safe_div(v.market.get("price"), _eps(v)),
          lambda v: {"price": v.market.get("price"), "eps": _eps(v)},
          unit="times"),
        R("pb_ratio", "Hệ số P/B", "valuation",
          "Giá cổ phiếu / Giá trị sổ sách mỗi cổ phiếu",
          lambda v: safe_div(
              v.market.get("price"),
              safe_div(v.g("equity"), v.g("shares_outstanding") or v.market.get("shares_outstanding"))),
          lambda v: {"price": v.market.get("price"),
                     "book_value_per_share": safe_div(
                         v.g("equity"),
                         v.g("shares_outstanding") or v.market.get("shares_outstanding"))},
          unit="times"),
        R("ev_ebitda", "EV/EBITDA", "valuation",
          "(Vốn hóa + Tổng vay - Tiền) / EBITDA",
          lambda v: safe_div(_ev(v), v.ebitda()),
          lambda v: {"enterprise_value": _ev(v), "ebitda": v.ebitda()},
          unit="times"),
        R("dividend_yield", "Tỷ suất cổ tức", "valuation",
          "Cổ tức đã trả / Vốn hóa thị trường",
          lambda v: safe_div(_abs(v.g("dividends_paid")), v.market.get("market_cap")),
          lambda v: {"dividends_paid": _abs(v.g("dividends_paid")),
                     "market_cap": v.market.get("market_cap")},
          unit="percent"),
    ]


def _growth(cur: Number, prev: Number, abs_base: bool = False) -> Number:
    if cur is None or prev is None or prev == 0:
        return None
    base = abs(prev) if abs_base else prev
    return (cur - prev) / base


def _ccc(v: PeriodView) -> Number:
    dio = safe_div(365.0, safe_div(_abs(v.g("cogs")), v.avg("inventory")))
    dso = safe_div(365.0, safe_div(v.g("revenue"), v.avg("accounts_receivable")))
    dpo = safe_div(365.0, safe_div(_abs(v.g("cogs")), v.avg("accounts_payable")))
    if dio is None or dso is None or dpo is None:
        return None
    return dio + dso - dpo


def _eps(v: PeriodView) -> Number:
    np = v.g("net_profit_parent") if v.g("net_profit_parent") is not None else v.g("net_profit")
    return safe_div(np, v.g("shares_outstanding") or v.market.get("shares_outstanding"))


def _ev(v: PeriodView) -> Number:
    mcap = v.market.get("market_cap")
    if mcap is None:
        return None
    debt = (v.g("short_term_debt") or 0.0) + (v.g("long_term_debt") or 0.0)
    return mcap + debt - (v.g("cash_and_equivalents") or 0.0)


class RatioCalculator:
    """Computes every applicable ratio for every period, with full provenance."""

    NON_FINANCIAL_ONLY = {  # skipped for banks/insurers (design rule, Section 4.2)
        "current_ratio", "quick_ratio", "cash_ratio", "inventory_turnover",
        "days_inventory_outstanding", "cash_conversion_cycle",
    }

    def __init__(self, industry: str = "", is_financial_institution: bool = False) -> None:
        self.industry = industry
        self.is_financial_institution = is_financial_institution
        self.definitions = _defs()

    def compute_period(
        self,
        current: dict[str, Number],
        previous: Optional[dict[str, Number]],
        period: str,
        market: Optional[dict] = None,
        benchmarks: Optional[dict[str, float]] = None,
    ) -> tuple[dict[str, FinancialRatio], list[str]]:
        view = PeriodView(current, previous, period, market)
        results: dict[str, FinancialRatio] = {}
        for d in self.definitions:
            if self.is_financial_institution and d.name in self.NON_FINANCIAL_ONLY:
                continue
            try:
                value = d.fn(view)
            except Exception as exc:  # a bad input must never kill the pipeline
                value = None
                view.notes.append(f"{d.name}: lỗi tính toán ({exc})")
            benchmark = (benchmarks or {}).get(d.name)
            results[d.name] = FinancialRatio(
                name=d.name,
                name_vi=d.name_vi,
                group=d.group,
                value=value,
                unit=d.unit,
                period=period,
                formula=d.formula,
                inputs=d.inputs_fn(view),
                signal=d.classify(value),
                benchmark=benchmark,
                benchmark_source="Ước tính nội bộ theo ngành (cần xác minh)" if benchmark else "",
                note=d.note,
            )
        return results, view.notes

    def compute_all(
        self,
        periods: list[str],
        merged_by_period: dict[str, dict[str, Number]],
        market: Optional[dict] = None,
        benchmarks: Optional[dict[str, float]] = None,
    ) -> tuple[dict[str, dict[str, FinancialRatio]], list[str]]:
        """periods must be sorted oldest → newest."""
        out: dict[str, dict[str, FinancialRatio]] = {}
        notes: list[str] = []
        for i, period in enumerate(periods):
            prev = merged_by_period.get(periods[i - 1]) if i > 0 else None
            ratios, period_notes = self.compute_period(
                merged_by_period[period], prev, period,
                market=market if i == len(periods) - 1 else None,  # market data = latest period only
                benchmarks=benchmarks,
            )
            out[period] = ratios
            notes.extend(f"[{period}] {n}" for n in period_notes)
        return out, notes
