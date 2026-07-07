"""Build real evaluation datasets from vnstock (no fabricated numbers).

Run (parent orchestrator — fetches every ticker in its OWN subprocess):
    python -m finagent.evaluation.dataset_builder

Why subprocesses: vnstock hard-exits the interpreter (`os._exit`) when the
public endpoint rate-limits it, which cannot be caught with try/except. Running
each ticker in an isolated child process means a hard-exit kills only that
child — the batch survives, and the parent simply retries or moves on. The
parent also RESUMES: any ticker whose cache file already exists is skipped.

Produces, under finagent/evaluation/datasets/:
  - real_financials/<TICKER>.json    cached BS/IS/CF + computed ratios (real data)
  - ground_truth_ratios_real.json    auto-computed ratios (reproducibility check;
    a hand-verified subset lives in independent_eval.py for the accuracy claim)
  - backtest_companies.json          curated distress cases (verify vs HNX/HOSE)
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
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
# `event_year` = the year the distress became public (delisting / warning /
# default). EVAL 3 runs the pipeline point-in-time using ONLY data <= event_year
# so the detection is not contaminated by hindsight (see backtest_eval.py).
# Event years and outcomes verified against press/exchange announcements
# (July 2026). `pit_cutoff` = last fiscal year used for the point-in-time run
# (strictly before the public event). EVAL 3 uses ONLY periods <= pit_cutoff.
BACKTEST_SEED = [
    {"company": "FLC Group", "ticker": "FLC", "use_case": "health_check",
     "industry": "bất động sản", "event_year": 2023, "pit_cutoff": 2021,
     "note": "Hủy niêm yết HOSE hiệu lực 20/02/2023 do vi phạm công bố thông tin "
             "(không nộp BCTC kiểm toán 2021/2022). CAVEAT: đây là sự kiện quản trị/"
             "công bố thông tin, mô hình dựa trên tỷ số tài chính khó bắt trực tiếp.",
     "source": "https://tuoitre.vn/co-phieu-flc-bi-huy-niem-yet-20230214130704228.htm",
     "ground_truth": {"hose_warning": True, "defaulted": False}},
    {"company": "Vietnam Airlines", "ticker": "HVN", "use_case": "health_check",
     "industry": "hàng không", "event_year": 2023, "pit_cutoff": 2022,
     "note": "Diện kiểm soát từ 2021 (âm vốn chủ sở hữu), hạn chế giao dịch 7/2023 "
             "do chậm nộp BCTC kiểm toán 2022.",
     "source": "https://forbes.vn/am-von-chu-so-huu-co-phieu-vietnam-airlines-bi-han-che-giao-dich/",
     "ground_truth": {"hose_warning": True, "defaulted": False}},
    {"company": "Pomina", "ticker": "POM", "use_case": "credit_analysis",
     "industry": "sản xuất", "event_year": 2024, "pit_cutoff": 2023,
     "note": "Hủy niêm yết bắt buộc HOSE 10/05/2024: lỗ 2 năm liên tiếp (2022, 2023), "
             "âm vốn chủ sở hữu, chậm nộp BCTC kiểm toán 3 năm.",
     "source": "https://baodautu.vn/co-phieu-thep-pomina-chinh-thuc-huy-niem-yet-bat-buoc-tu-ngay-105-d212745.html",
     "ground_truth": {"hose_warning": True, "defaulted": False}},
    {"company": "Novaland", "ticker": "NVL", "use_case": "credit_analysis",
     "industry": "bất động sản", "event_year": 2023, "pit_cutoff": 2022,
     "note": "Chậm/không thanh toán gốc-lãi nhiều lô trái phiếu trong 2023 "
             "(~5.900 tỷ), phải đàm phán gia hạn/tái cơ cấu nợ.",
     "source": "https://vneconomy.vn/nvl-tiep-tuc-cham-thanh-toan-goc-va-lai-cho-lo-trai-phieu-nvlh2124002.htm",
     "ground_truth": {"hose_warning": False, "defaulted": True}},
    {"company": "HAGL Agrico", "ticker": "HNG", "use_case": "health_check",
     "industry": "nông nghiệp", "event_year": 2023, "pit_cutoff": 2022,
     "note": "Diện kiểm soát 12/04/2023 (lỗ 2021-2022), hủy niêm yết bắt buộc "
             "6/9/2024 (lỗ 3 năm liên tiếp 2021-2023).",
     "source": "https://cafef.vn/hagl-agrico-hng-bi-huy-niem-yet-bat-buoc-188240727065922666.chn",
     "ground_truth": {"hose_warning": True, "defaulted": False}},
]

# Healthy controls (negative cases) for EVAL 3 — real HOSE companies that were
# NOT warned/delisted/defaulted. Point-in-time snapshot = FY2022 to match the
# distress cohort's dominant vintage. Gives a true confusion matrix (TP/FP/FN/TN).
BACKTEST_CONTROLS = [
    {"company": "CTCP FPT", "ticker": "FPT", "use_case": "health_check",
     "industry": "công nghệ", "pit_cutoff": 2022},
    {"company": "CTCP Sữa Việt Nam", "ticker": "VNM", "use_case": "health_check",
     "industry": "thực phẩm", "pit_cutoff": 2022},
    {"company": "CTCP Tập đoàn Hòa Phát", "ticker": "HPG", "use_case": "credit_analysis",
     "industry": "sản xuất", "pit_cutoff": 2022},
    {"company": "CTCP Cơ Điện Lạnh", "ticker": "REE", "use_case": "health_check",
     "industry": "năng lượng", "pit_cutoff": 2022},
    {"company": "CTCP Vàng bạc Đá quý Phú Nhuận", "ticker": "PNJ",
     "use_case": "health_check", "industry": "bán lẻ", "pit_cutoff": 2022},
]

# Everything the builder fetches: analysis universe + backtest cases. Both land
# in real_financials/; the backtest history (2021-2022) is needed by EVAL 3.
FETCH_TARGETS: dict[str, str] = {**UNIVERSE,
                                 **{c["ticker"]: c["industry"] for c in BACKTEST_SEED}}

WORKER_TIMEOUT_S = 180   # per-ticker subprocess wall-clock cap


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
    ratio the calculator produced — a reproducibility/regression check; the
    hand-verified subset for the thesis's independent-accuracy claim lives in
    `independent_eval.py`.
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


# --------------------------------------------------------------------------
# Worker: fetch ONE ticker in an isolated process, write its cache file.
# Invoked by the parent as:  python -m finagent.evaluation.dataset_builder
#     --worker <TICKER> <INDUSTRY>
# Exit 0 = cache written; exit 1 = no data; a hard os._exit from vnstock kills
# only this child, never the parent orchestrator.
# --------------------------------------------------------------------------
def _worker(ticker: str, industry: str) -> int:
    async def _run() -> int:
        try:
            record = await build_one(ticker, industry)
        except Exception as exc:            # noqa: BLE001 — isolate any failure
            logger.warning(f"{ticker}: {exc}")
            return 1
        if not record:
            return 1
        FIN_DIR.mkdir(parents=True, exist_ok=True)
        (FIN_DIR / f"{ticker}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=1, default=str),
            encoding="utf-8")
        logger.info(f"{ticker}: đã ghi {len(record['periods'])} kỳ "
                    f"({', '.join(record['periods'])})")
        return 0

    return asyncio.run(_run())


def _spawn_worker(ticker: str, industry: str) -> bool:
    """Run one ticker in a child process. Returns True if the cache was written."""
    env = {**os.environ, "PYTHONUTF8": "1"}   # vnstock banner needs UTF-8 stdout
    cmd = [sys.executable, "-m", "finagent.evaluation.dataset_builder",
           "--worker", ticker, industry]
    try:
        proc = subprocess.run(cmd, env=env, timeout=WORKER_TIMEOUT_S,
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace")
    except subprocess.TimeoutExpired:
        logger.warning(f"{ticker}: subprocess quá {WORKER_TIMEOUT_S}s — bỏ qua")
        return (FIN_DIR / f"{ticker}.json").exists()
    if proc.returncode not in (0, 1):
        # non-graceful exit (e.g. vnstock os._exit on rate-limit)
        logger.warning(f"{ticker}: subprocess thoát bất thường (code {proc.returncode}) "
                       f"— nhiều khả năng bị rate-limit")
    return (FIN_DIR / f"{ticker}.json").exists()


async def main() -> None:
    FIN_DIR.mkdir(parents=True, exist_ok=True)
    built = 0
    pending = [(t, ind) for t, ind in FETCH_TARGETS.items()
               if not (FIN_DIR / f"{t}.json").exists()]
    have = len(FETCH_TARGETS) - len(pending)
    logger.info(f"Đã có {have}/{len(FETCH_TARGETS)} công ty; cần lấy {len(pending)}")

    for ticker, industry in pending:
        logger.info(f"Fetching {ticker} ({industry}) trong subprocess…")
        ok = await asyncio.to_thread(_spawn_worker, ticker, industry)
        if ok:
            built += 1
            await asyncio.sleep(8)          # pace well under the public limit
        else:
            logger.warning(f"{ticker}: chưa lấy được — chạy lại builder để thử tiếp")
            await asyncio.sleep(45)         # likely rate-limited: back off harder

    total_cached = len(list(FIN_DIR.glob("*.json")))
    aggregate_ground_truth()
    logger.info(f"Xong phiên này: +{built} công ty (tổng cache {total_cached}/"
                f"{len(FETCH_TARGETS)}); ground_truth_ratios_real.json + "
                f"backtest_companies.json đã ghi")


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--worker":
        raise SystemExit(_worker(sys.argv[2], sys.argv[3]))
    asyncio.run(main())
