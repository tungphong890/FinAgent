"""EVAL 2 — Agreement with human analyst recommendations (point-in-time).

For each company we recorded a real, sourced brokerage recommendation (SSI /
VNDirect / VCSC, 2024 vintage → based on FY2023). To compare fairly we run the
FinAgent investment pipeline POINT-IN-TIME: statements trimmed to <= FY2023 and
the share price AS OF end-2023 (fetched from vnstock history), so the valuation
(P/E, P/B, DCF vs price) — which drives a BUY/HOLD/SELL — is contemporaneous
with the analyst call, not contaminated by hindsight.

Run:
    python -m finagent.evaluation.eval2_runner
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import uuid
from datetime import date
from pathlib import Path
from typing import Optional

from loguru import logger

from finagent.core.state import FinAgentState, SourceReference
from finagent.evaluation import analyst_agreement_eval
from finagent.evaluation.backtest_runner import _trim_to_pit, build_backtest_graph, FIN_DIR
from finagent.evaluation.dataset_builder import UNIVERSE

DATASET_DIR = Path(__file__).resolve().parent / "datasets"
PIT_PRICE_WINDOW = ("2023-11-15", "2023-12-31")   # last close of FY2023


@contextlib.contextmanager
def _quiet():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        yield


def fetch_pit_price(ticker: str) -> Optional[float]:
    """Closing price at end of FY2023 (point-in-time), scaled to VND."""
    try:
        with _quiet():
            from vnstock.api.quote import Quote
            hist = Quote(symbol=ticker.upper(), source="VCI").history(
                start=PIT_PRICE_WINDOW[0], end=PIT_PRICE_WINDOW[1], interval="1D")
    except Exception as exc:
        logger.warning(f"{ticker}: không lấy được giá cuối 2023: {exc}")
        return None
    if hist is None or hist.empty:
        return None
    price = float(hist["close"].iloc[-1])
    return price * (1000 if price < 500 else 1)   # VCI quotes in thousand VND


def _pit_market(ticker: str, record: dict) -> Optional[dict]:
    price = fetch_pit_price(ticker)
    if price is None:
        return None
    shares = (record.get("market_data") or {}).get("shares_outstanding")
    return {
        "ticker": ticker, "price": price, "price_date": "2023-12-29 (point-in-time)",
        "shares_outstanding": shares,
        "market_cap": shares * price if shares else None,
        "source": SourceReference(document_name="vnstock (VCI) lịch sử",
                                  section="quote.history", line_item=f"close {ticker} cuối 2023",
                                  raw_value=price, unit="VND").model_dump(),
    }


async def run_one(row: dict) -> dict:
    ticker, cutoff = row["ticker"], row["pit_cutoff"]
    record = json.loads((FIN_DIR / f"{ticker}.json").read_text(encoding="utf-8"))
    seeded = _trim_to_pit(record, cutoff)
    market = _pit_market(ticker, record)
    state: FinAgentState = {
        "analysis_id": uuid.uuid4().hex[:12], "use_case": "investment_analysis",
        "company_name": row["company"], "company_code": ticker,
        "company_industry": UNIVERSE.get(ticker, ""),
        "analysis_date": date.today().isoformat(), "raw_documents": [],
        "vnstock_statements": seeded,
        "market_data": market,                       # point-in-time price → valuation works
        "user_notes": f"Point-in-time đến hết {cutoff}; giá cổ phiếu tại cuối năm {cutoff}.",
        "validation_retries": 0, "errors": [], "warnings": [],
        "token_usage": [], "computation_notes": [], "report_sections": {},
    }
    logger.info(f"{ticker}: pipeline đầu tư point-in-time (kỳ {seeded['periods']}, "
                f"giá cuối 2023={market.get('price') if market else None})")
    final = await build_backtest_graph().ainvoke(state, config={"recursion_limit": 50})
    rec = final.get("final_recommendation")
    logger.info(f"{ticker}: analyst={row['analyst_recommendation']} → finagent={rec}")
    return {**row, "finagent_recommendation": rec,
            "finagent_pit_periods": seeded["periods"]}


async def main() -> None:
    rows = json.loads((DATASET_DIR / "analyst_reports.json").read_text(encoding="utf-8"))
    out = []
    for row in rows:                                 # sequential: respect LLM rate limit
        try:
            out.append(await run_one(row))
        except Exception as exc:
            logger.exception(f"{row['ticker']}: lỗi")
            out.append({**row, "finagent_recommendation": None, "error": str(exc)})

    (DATASET_DIR / "analyst_reports.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    metrics = analyst_agreement_eval.run(DATASET_DIR / "analyst_reports.json")
    (DATASET_DIR / "analyst_agreement_metrics.json").write_text(
        json.dumps({k: v for k, v in metrics.items() if k != "detail"},
                   ensure_ascii=False, indent=1), encoding="utf-8")

    logger.info("═══ EVAL 2 — AGREEMENT VỚI KHUYẾN NGHỊ ANALYST (point-in-time) ═══")
    for d in metrics["detail"]:
        logger.info(f"  {d['ticker']:4} analyst={d['normalized'][1]:5} "
                    f"finagent={d['normalized'][0]:5} khớp={d['exact']:.0f} "
                    f"(có trọng số {d['weighted']:.1f})")
    logger.info(f"n={metrics['n']}, khớp tuyệt đối={metrics['agreement_rate']:.0%}, "
                f"đồng thuận có trọng số={metrics['weighted_agreement']:.0%}")


if __name__ == "__main__":
    asyncio.run(main())
