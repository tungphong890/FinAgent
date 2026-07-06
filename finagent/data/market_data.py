"""Market data for listed companies via the `vnstock` library.

Chosen over a hand-written CafeF/VNDirect crawler (design deviation, agreed
with the user): scraping endpoints break without notice; vnstock wraps
maintained public APIs (VCI/TCBS). All calls are wrapped so a network or
library failure degrades to `None` — the pipeline continues without market
data and simply skips valuation ratios.

vnstock is synchronous; calls are pushed to a thread via asyncio.to_thread.
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from typing import Any, Optional

from loguru import logger

from finagent.core.state import SourceReference

SOURCE_NAME = "vnstock (VCI)"


def _fetch_market_snapshot_sync(ticker: str) -> Optional[dict[str, Any]]:
    try:
        from vnstock import Vnstock
    except ImportError:
        logger.warning("vnstock chưa được cài — bỏ qua dữ liệu thị trường")
        return None

    try:
        stock = Vnstock().stock(symbol=ticker.upper(), source="VCI")

        end = date.today()
        start = end - timedelta(days=400)
        history = stock.quote.history(
            start=start.isoformat(), end=end.isoformat(), interval="1D")
        if history is None or history.empty:
            return None

        price = float(history["close"].iloc[-1])
        # VCI returns prices in thousands of VND
        if price < 500:
            price *= 1000

        snapshot: dict[str, Any] = {
            "ticker": ticker.upper(),
            "price": price,
            "price_date": str(history.index[-1] if history.index.name else history["time"].iloc[-1]),
            "price_52w_high": float(history["high"].max()) * (1000 if price >= 500 and float(history["high"].max()) < 500 else 1),
            "price_52w_low": float(history["low"].min()) * (1000 if price >= 500 and float(history["low"].min()) < 500 else 1),
            "avg_volume_3m": float(history["volume"].tail(66).mean()),
            "shares_outstanding": None,
            "market_cap": None,
            "source": SourceReference(
                document_name=SOURCE_NAME, section="quote.history",
                line_item=f"close {ticker.upper()}", raw_value=price, unit="VND",
            ).model_dump(),
        }

        try:
            overview = stock.company.overview()
            if overview is not None and not overview.empty:
                row = overview.iloc[0]
                for col in ("issue_share", "outstanding_share", "issueShare"):
                    if col in overview.columns and row[col]:
                        shares = float(row[col])
                        # some sources report in millions
                        if shares < 1e7:
                            shares *= 1e6
                        snapshot["shares_outstanding"] = shares
                        break
        except Exception as exc:
            logger.debug(f"vnstock overview failed: {exc}")

        if snapshot["shares_outstanding"]:
            snapshot["market_cap"] = snapshot["shares_outstanding"] * price
        return snapshot
    except Exception as exc:
        logger.warning(f"vnstock fetch failed for {ticker}: {exc}")
        return None


def _fetch_peer_ratios_sync(ticker: str) -> Optional[dict[str, Any]]:
    """Industry/peer multiples for comparable valuation, best-effort."""
    try:
        from vnstock import Vnstock
        stock = Vnstock().stock(symbol=ticker.upper(), source="TCBS")
        ratios = stock.finance.ratio(period="year", lang="vi")
        if ratios is None or ratios.empty:
            return None
        latest = ratios.iloc[0].to_dict()
        return {"raw_latest_ratios": {k: v for k, v in latest.items()
                                      if isinstance(v, (int, float))},
                "source": SOURCE_NAME}
    except Exception as exc:
        logger.debug(f"vnstock peer ratios failed for {ticker}: {exc}")
        return None


async def fetch_market_data(ticker: Optional[str]) -> Optional[dict[str, Any]]:
    if not ticker:
        return None
    return await asyncio.to_thread(_fetch_market_snapshot_sync, ticker)


async def fetch_peer_data(ticker: Optional[str]) -> Optional[dict[str, Any]]:
    if not ticker:
        return None
    return await asyncio.to_thread(_fetch_peer_ratios_sync, ticker)
