"""EVAL 1b — Independent accuracy cross-check.

EVAL 1 proper reproduces every ratio with the SAME calculator (a regression /
reproducibility check → ~100%). This module is the INDEPENDENT check: it
compares FinAgent's computed ratios against ratios published by a reputable
third party (stockbiz.vn) that FinAgent never touches. Because the external
source reports TTM/MRQ (not fiscal-year) and uses some different definitions
(see external_ratios.json → definition_note), we DO NOT pass/fail on a hard
threshold — we report the signed % difference per ratio with an explanation,
which is the honest way to state independent agreement.

Run:
    python -m finagent.evaluation.independent_eval
"""

from __future__ import annotations

import json
from pathlib import Path

DATASET_DIR = Path(__file__).resolve().parent / "datasets"
FIN_DIR = DATASET_DIR / "real_financials"

# external metric key -> (FinAgent ratio name, human label)
METRIC_MAP = {
    "roe": ("roe", "ROE"),
    "roa": ("roa", "ROA"),
    "gross_profit_margin": ("gross_profit_margin", "Biên LN gộp"),
    "net_profit_margin": ("net_profit_margin", "Biên LN ròng"),
    "current_ratio": ("current_ratio", "Thanh toán hiện hành"),
    "quick_ratio": ("quick_ratio", "Thanh toán nhanh"),
    "debt_to_equity": ("debt_to_equity", "Nợ/VCSH"),
    "eps": ("eps", "EPS"),
}


def _our_latest(ticker: str) -> tuple[str, dict[str, float]]:
    record = json.loads((FIN_DIR / f"{ticker}.json").read_text(encoding="utf-8"))
    latest = record["periods"][-1]
    ratios = record["computed_ratios"][latest]
    return latest, {name: (ratios.get(name) or {}).get("value") for name in
                    {v[0] for v in METRIC_MAP.values()}}


def evaluate(external_path: str | Path | None = None) -> dict:
    external_path = Path(external_path or DATASET_DIR / "external_ratios.json")
    data = json.loads(external_path.read_text(encoding="utf-8"))
    meta = data.get("_meta", {})
    report: dict = {"source": meta.get("source"), "accessed": meta.get("accessed"),
                    "companies": {}}
    for ticker, spec in data.items():
        if ticker.startswith("_"):
            continue
        period, ours = _our_latest(ticker)
        rows = []
        for ext_key, ext_val in spec["ratios"].items():
            our_name, label = METRIC_MAP[ext_key]
            our_val = ours.get(our_name)
            diff_pct = (None if our_val is None or ext_val in (None, 0)
                        else (our_val - ext_val) / abs(ext_val))
            rows.append({"metric": label, "finagent": our_val,
                         "external": ext_val, "diff_pct": diff_pct})
        report["companies"][ticker] = {"finagent_period": period,
                                       "external_period": spec.get("period_label"),
                                       "url": spec.get("url"), "rows": rows}
    return report


def _fmt(v, pct=False):
    if v is None:
        return "n/a"
    return f"{v:.2%}" if pct else f"{v:,.4g}"


def main() -> None:
    report = evaluate()
    print(f"EVAL 1b — Đối chiếu độc lập với {report['source']} "
          f"(truy cập {report['accessed']})\n")
    for ticker, c in report["companies"].items():
        print(f"### {ticker}  (FinAgent kỳ {c['finagent_period']} vs "
              f"{c['external_period']})")
        print(f"    Nguồn: {c['url']}")
        print(f"    {'Chỉ số':<22}{'FinAgent':>14}{'stockbiz':>14}{'Chênh %':>12}")
        for r in c["rows"]:
            print(f"    {r['metric']:<22}{_fmt(r['finagent']):>14}"
                  f"{_fmt(r['external']):>14}{_fmt(r['diff_pct'], pct=True):>12}")
        print()


if __name__ == "__main__":
    main()
