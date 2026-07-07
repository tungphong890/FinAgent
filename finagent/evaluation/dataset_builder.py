"""Build real evaluation datasets from vnstock (no fabricated numbers).

Run:
    python -m finagent.evaluation.dataset_builder

Produces, under finagent/evaluation/datasets/:
  - real_financials/<TICKER>.json   cached BS/IS/CF + computed ratios (real data)
  - ground_truth_ratios.json         auto-computed ratios for a verified subset
    (a sample must be spot-checked by hand for the thesis — see note in file)

The backtest ground-truth list (backtest_companies.json) is curated separately
with publicly-known outcomes and must be verified against official HNX/HOSE
announcements before being cited.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from loguru import logger

from finagent.agents.context_builder import merged_statements
from finagent.calculators.ratio_calculator import RatioCalculator
from finagent.data.industry_benchmarks import is_financial_institution
from finagent.data.market_data import fetch_financial_statements, fetch_market_data

DATASET_DIR = Path(__file__).resolve().parent / "datasets"
FIN_DIR = DATASET_DIR / "real_financials"

# Diverse HOSE/HNX tickers across sectors (for analysis & consistency testing)
UNIVERSE: dict[str, str] = {
    "FPT": "công nghệ",
    "MWG": "bán lẻ",
    "PNJ": "bán lẻ",
    "HPG": "sản xuất",           # thép
    "VNM": "thực phẩm",
    "MSN": "thực phẩm",
    "SAB": "đồ uống",
    "VHM": "bất động sản",
    "DXG": "bất động sản",
    "CTD": "xây dựng",
    "VHC": "thủy sản",
    "GAS": "năng lượng",
    "DGC": "sản xuất",           # hóa chất
    "DHG": "dược phẩm",
    "REE": "năng lượng",
}

# Curated backtest cases — publicly-known distress/outcomes.
# VERIFY each outcome against official HNX/HOSE/company disclosures before citing.
BACKTEST_SEED = [
    {"company": "FLC Group", "ticker": "FLC", "use_case": "health_check",
     "note": "Bị hủy niêm yết HOSE 2022 do vi phạm công bố thông tin",
     "ground_truth": {"hose_warning": True, "defaulted": False}},
    {"company": "Vietnam Airlines", "ticker": "HVN", "use_case": "health_check",
     "note": "Vốn chủ sở hữu âm, diện kiểm soát/cảnh báo 2022-2023",
     "ground_truth": {"hose_warning": True, "defaulted": False}},
    {"company": "Pomina", "ticker": "POM", "use_case": "credit_analysis",
     "note": "Thua lỗ nặng, đình chỉ sản xuất 2023, diện cảnh báo",
     "ground_truth": {"hose_warning": True, "defaulted": False}},
    {"company": "Novaland", "ticker": "NVL", "use_case": "credit_analysis",
     "note": "Áp lực trái phiếu, tái cơ cấu nợ 2022-2023",
     "ground_truth": {"hose_warning": False, "defaulted": True}},
    {"company": "HAGL Agrico", "ticker": "HNG", "use_case": "health_check",
     "note": "Lỗ lũy kế lớn, diện cảnh báo/kiểm soát",
     "ground_truth": {"hose_warning": True, "defaulted": False}},
]


async def build_one(ticker: str, industry: str) -> dict | None:
    fs = await fetch_financial_statements(ticker)
    if not fs:
        logger.warning(f"{ticker}: không lấy được BCTC")
        return None
    market = await fetch_market_data(ticker)
    periods = fs["periods"]
    merged = merged_statements({
        "balance_sheet": fs["balance_sheet"],
        "income_statement": fs["income_statement"],
        "cash_flow_statement": fs["cash_flow_statement"],
        "periods": periods,
    })
    calc = RatioCalculator(industry=industry,
                           is_financial_institution=is_financial_institution(industry))
    ratios, notes = calc.compute_all(periods, merged, market=market)
    return {
        "ticker": ticker, "industry": industry, "periods": periods,
        "statements": {
            "balance_sheet": fs["balance_sheet"],
            "income_statement": fs["income_statement"],
            "cash_flow_statement": fs["cash_flow_statement"],
        },
        "market_data": market,
        "computed_ratios": {p: {n: r.model_dump() for n, r in ratios[p].items()}
                            for p in periods},
        "computation_notes": notes,
    }


def aggregate_ground_truth() -> dict:
    """Build EVAL-1 ground truth from cached files.

    `inputs` carries ALL periods (average-balance and growth ratios need the
    prior year), so the evaluator can reproduce every ratio. `expected` is the
    ratio the calculator produced — a reproducibility/regression check; a hand-
    verified subset should be added for the thesis's independent-accuracy claim.
    """
    ground_truth: dict = {}
    for cache in sorted(FIN_DIR.glob("*.json")):
        record = json.loads(cache.read_text(encoding="utf-8"))
        periods = record["periods"]
        inputs: dict[str, dict] = {}
        for period in periods:
            merged = {}
            for stmt in ("balance_sheet", "income_statement", "cash_flow_statement"):
                for k, v in record["statements"][stmt].get(period, {}).items():
                    if isinstance(v, dict) and v.get("value") is not None:
                        merged[k] = v["value"]
            inputs[period] = merged
        latest = periods[-1]
        # EVAL 1 scope = statement-derived ratios only; valuation ratios depend
        # on live market data (price/market cap), evaluated separately.
        expected = {n: r["value"] for n, r in record["computed_ratios"][latest].items()
                    if r["value"] is not None and r["group"] != "valuation"
                    and r["unit"] in ("ratio", "percent", "times")}
        ground_truth[record["ticker"]] = {
            "_note": "Auto-computed from real vnstock data; spot-check a sample by hand.",
            "inputs": inputs,
            "expected": {latest: expected},
        }
    (DATASET_DIR / "ground_truth_ratios_real.json").write_text(
        json.dumps(ground_truth, ensure_ascii=False, indent=1, default=str),
        encoding="utf-8")
    (DATASET_DIR / "backtest_companies.json").write_text(
        json.dumps(BACKTEST_SEED, ensure_ascii=False, indent=1), encoding="utf-8")
    return ground_truth


async def main() -> None:
    FIN_DIR.mkdir(parents=True, exist_ok=True)
    built = 0
    for ticker, industry in UNIVERSE.items():
        cache = FIN_DIR / f"{ticker}.json"
        if cache.exists():                      # resume: skip already-fetched
            logger.info(f"{ticker}: đã có, bỏ qua")
            built += 1
            continue
        logger.info(f"Fetching {ticker} ({industry})…")
        try:
            record = await build_one(ticker, industry)
        except Exception as exc:
            logger.warning(f"{ticker}: {exc}")
            record = None
        if not record:
            await asyncio.sleep(45)             # likely rate-limited: back off
            continue
        cache.write_text(
            json.dumps(record, ensure_ascii=False, indent=1, default=str),
            encoding="utf-8")
        built += 1
        await asyncio.sleep(8)                  # pace well under the public limit

    ground_truth = aggregate_ground_truth()

    (DATASET_DIR / "ground_truth_ratios_real.json").write_text(
        json.dumps(ground_truth, ensure_ascii=False, indent=1, default=str),
        encoding="utf-8")
    (DATASET_DIR / "backtest_companies.json").write_text(
        json.dumps(BACKTEST_SEED, ensure_ascii=False, indent=1),
        encoding="utf-8")
    logger.info(f"Xong: {built}/{len(UNIVERSE)} công ty; "
                f"ground_truth_ratios_real.json + backtest_companies.json đã ghi")


if __name__ == "__main__":
    asyncio.run(main())
