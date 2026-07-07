"""Listed-company data via the `vnstock` library (new `vnstock.api`).

Provides three things for a ticker, all best-effort (any failure → None so the
pipeline continues):
  1. fetch_financial_statements — full BS/IS/CF mapped to the canonical schema
     as FinancialFact dicts per year. This means a listed company can be
     analysed with NO uploaded PDF.
  2. fetch_market_data — latest price, shares outstanding, market cap.
  3. fetch_peer_data — TCBS ratio snapshot for peer/industry context.

Notes
-----
- vnstock 4.x prints a Unicode banner that crashes on Windows cp1252 stdout;
  every call is wrapped in `_quiet()` which redirects stdout during import/use.
- Sign convention: vnstock uses accounting signs (costs negative). We normalise
  the fields our calculators expect as positive magnitudes (interest, COGS,
  opex, tax); cash-flow outflows keep their native negative sign because the
  calculators abs() them (matching the test fixture convention).
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import re
from datetime import date, timedelta
from typing import Any, Optional

from loguru import logger

from finagent.core.state import FinancialFact, SourceReference

SOURCE_NAME = "vnstock (VCI)"

# vnstock item_id  ->  canonical schema field
BS_MAP = {
    "current_assets": "total_current_assets",
    "cash_and_cash_equivalents": "cash_and_equivalents",
    "short_term_investments": "short_term_investments",
    "accounts_receivable": "accounts_receivable",
    "trade_accounts_receivable": "receivable_from_customers",
    "inventories_net": "inventory",
    "other_current_assets": "other_current_assets",
    "long_term_assets": "total_long_term_assets",
    "fixed_assets": "fixed_assets",
    "investment_properties": "investment_property",
    "long_term_investments": "long_term_investments",
    "goodwill": "goodwill",
    "total_assets": "total_assets",
    "liabilities": "total_liabilities",
    "current_liabilities": "total_current_liabilities",
    "trade_accounts_payable": "accounts_payable",
    "short_term_borrowings": "short_term_debt",
    "long_term_liabilities": "total_long_term_liabilities",
    "long_term_borrowings": "long_term_debt",
    "owners_equity": "equity",
    "paid_in_capital": "charter_capital",
    "undistributed_earnings_after_tax": "retained_earnings",
    "undistributed_earnings": "retained_earnings",
}
IS_MAP = {
    "sales": "gross_revenue",
    "sales_deductions": "revenue_deductions",
    "net_sales": "revenue",
    "cost_of_sales": "cogs",
    "gross_profit": "gross_profit",
    "financial_income": "financial_income",
    "financial_expenses": "financial_expenses",
    "interest_expenses": "interest_expense",
    "selling_expenses": "selling_expenses",
    "general_and_admin_expenses": "admin_expenses",
    "operating_profit_loss": "operating_profit",
    "net_other_income_expenses": "other_profit",
    "net_accounting_profit_loss_before_tax": "ebt",
    "corporate_income_tax_expenses": "tax_expense",
    "net_profit_loss_after_tax": "net_profit",
    "attributable_to_parent_company": "net_profit_parent",
    "eps_basic_vnd": "basic_eps",
}
CF_MAP = {
    "depreciation_and_amortization": "depreciation",
    "net_cash_inflows_outflows_from_operating_activities": "cfo",
    "purchases_of_fixed_assets_and_other_long_term_assets": "capex",
    "net_cash_inflows_outflows_from_investing_activities": "cfi",
    "proceeds_from_loans": "debt_proceeds",
    "repayment_of_loans": "debt_repayment",
    "dividends_paid": "dividends_paid",
    "net_cash_inflows_outflows_from_financing_activities": "cff",
    "net_increase_in_cash_and_cash_equivalents": "net_cash_change",
    "cash_and_cash_equivalents_at_the_end_of_period": "cash_end_of_period",
}
# fields our calculators expect as positive magnitudes
POSITIVE_MAGNITUDE = {"cogs", "interest_expense", "selling_expenses",
                      "admin_expenses", "tax_expense", "financial_expenses"}

_STATEMENT_KIND = {"balance_sheet": "balance_sheet",
                   "income_statement": "income_statement",
                   "cash_flow": "cash_flow"}


@contextlib.contextmanager
def _quiet():
    """Suppress vnstock's noisy Unicode banner (crashes Windows cp1252 stdout)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        yield


def _year_columns(df) -> list[str]:
    return [c for c in df.columns if re.fullmatch(r"20\d{2}", str(c))]


def _map_statement(df, mapping: dict[str, str], kind: str, ticker: str,
                   section: str) -> dict[str, dict[str, dict]]:
    """Long-format vnstock df → {year: {field: FinancialFact dump}}."""
    out: dict[str, dict[str, dict]] = {}
    years = _year_columns(df)
    for _, row in df.iterrows():
        item_id = str(row.get("item_id"))
        field = mapping.get(item_id)
        if not field:
            continue
        for year in years:
            raw = row.get(year)
            if raw is None:
                continue
            try:
                value = float(raw)
            except (TypeError, ValueError):
                continue
            bucket = out.setdefault(year, {})
            if field in bucket:  # first mapped occurrence wins
                continue
            if field in POSITIVE_MAGNITUDE:
                value = abs(value)
            bucket[field] = FinancialFact(
                name=field, value=value, unit="VND", period=year,
                source=SourceReference(
                    document_name=SOURCE_NAME, section=section,
                    line_item=str(row.get("item", "")), raw_value=value, unit="VND"),
                confidence=0.95,
            ).model_dump()
    return out


def _fetch_statements_sync(ticker: str) -> Optional[dict[str, Any]]:
    try:
        with _quiet():
            from vnstock.api.financial import Finance
            fin = Finance(symbol=ticker.upper(), source="VCI")
            bs = fin.balance_sheet(period="year", lang="en")
            inc = fin.income_statement(period="year", lang="en")
            cf = fin.cash_flow(period="year", lang="en")
    except Exception as exc:
        logger.warning(f"vnstock financials failed for {ticker}: {exc}")
        return None

    balance = _map_statement(bs, BS_MAP, "balance_sheet", ticker,
                             "Bảng cân đối kế toán (vnstock)")
    income = _map_statement(inc, IS_MAP, "income_statement", ticker,
                            "Báo cáo KQKD (vnstock)")
    cashflow = _map_statement(cf, CF_MAP, "cash_flow", ticker,
                              "Báo cáo LCTT (vnstock)")
    periods = sorted(set(balance) | set(income) | set(cashflow))
    if not periods:
        return None
    return {"balance_sheet": balance, "income_statement": income,
            "cash_flow_statement": cashflow, "periods": periods}


def _fetch_market_sync(ticker: str) -> Optional[dict[str, Any]]:
    try:
        with _quiet():
            from vnstock.api.quote import Quote
            end = date.today()
            start = end - timedelta(days=400)
            q = Quote(symbol=ticker.upper(), source="VCI")
            history = q.history(start=start.isoformat(), end=end.isoformat(),
                                interval="1D")
    except Exception as exc:
        logger.warning(f"vnstock price failed for {ticker}: {exc}")
        return None
    if history is None or history.empty:
        return None

    close = history["close"]
    price = float(close.iloc[-1])
    scale = 1000 if price < 500 else 1  # VCI quotes in thousand VND
    snapshot: dict[str, Any] = {
        "ticker": ticker.upper(),
        "price": price * scale,
        "price_date": str(history["time"].iloc[-1] if "time" in history
                          else history.index[-1]),
        "price_52w_high": float(history["high"].max()) * scale,
        "price_52w_low": float(history["low"].min()) * scale,
        "avg_volume_3m": float(history["volume"].tail(66).mean()),
        "shares_outstanding": None,
        "market_cap": None,
        "source": SourceReference(
            document_name=SOURCE_NAME, section="quote.history",
            line_item=f"close {ticker.upper()}", raw_value=price * scale,
            unit="VND").model_dump(),
    }
    try:
        with _quiet():
            from vnstock.api.company import Company
            overview = Company(symbol=ticker.upper(), source="VCI").overview()
        if overview is not None and not overview.empty:
            row = overview.iloc[0]
            for col in ("issue_share", "outstanding_share", "issueShare"):
                if col in overview.columns and row.get(col):
                    shares = float(row[col])
                    if shares < 1e7:      # some sources report in millions
                        shares *= 1e6
                    snapshot["shares_outstanding"] = shares
                    snapshot["market_cap"] = shares * snapshot["price"]
                    break
    except Exception as exc:
        logger.debug(f"vnstock overview failed for {ticker}: {exc}")
    return snapshot


def _fetch_peer_sync(ticker: str) -> Optional[dict[str, Any]]:
    try:
        with _quiet():
            from vnstock.api.financial import Finance
            ratios = Finance(symbol=ticker.upper(), source="TCBS").ratio(
                period="year", lang="vi")
        if ratios is None or ratios.empty:
            return None
        latest = ratios.iloc[0].to_dict()
        return {"raw_latest_ratios": {k: v for k, v in latest.items()
                                      if isinstance(v, (int, float))},
                "source": SOURCE_NAME}
    except Exception as exc:
        logger.debug(f"vnstock peer ratios failed for {ticker}: {exc}")
        return None


# --- async wrappers (vnstock is synchronous → run in a thread) ---
async def fetch_financial_statements(ticker: Optional[str]) -> Optional[dict[str, Any]]:
    if not ticker:
        return None
    return await asyncio.to_thread(_fetch_statements_sync, ticker)


async def fetch_market_data(ticker: Optional[str]) -> Optional[dict[str, Any]]:
    if not ticker:
        return None
    return await asyncio.to_thread(_fetch_market_sync, ticker)


async def fetch_peer_data(ticker: Optional[str]) -> Optional[dict[str, Any]]:
    if not ticker:
        return None
    return await asyncio.to_thread(_fetch_peer_sync, ticker)
