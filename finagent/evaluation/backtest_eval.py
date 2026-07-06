"""EVAL 3 — Retrospective backtest.

Dataset format (evaluation/datasets/backtest_companies.json):
[
  {"company": "XYZ", "ticker": "XYZ", "use_case": "credit_analysis",
   "finagent_risk_level": "HIGH", "finagent_recommendation": "REJECT",
   "ground_truth": {
       "defaulted": true,                  # chậm trả gốc/lãi trái phiếu (HNX công bố)
       "hose_warning": false,              # bị cảnh báo/hạn chế giao dịch
       "price_return_12m": -0.35,          # lợi nhuận giá 12 tháng sau
       "vnindex_return_12m": 0.08
   }}
]

Metrics:
- Credit/risk: precision, recall, F1 of default detection
  (positive = REJECT or risk HIGH/CRITICAL)
- Investment: hit-rate of BUY beating VN-Index, avg excess return by bucket
"""

from __future__ import annotations

import json
from pathlib import Path

RISKY = {"HIGH", "CRITICAL"}
NEGATIVE_RECS = {"REJECT", "SELL", "URGENT_ACTION"}


def run(dataset_path: str | Path) -> dict:
    rows = json.loads(Path(dataset_path).read_text(encoding="utf-8"))

    # --- default / distress detection ---
    tp = fp = fn = tn = 0
    for row in rows:
        gt = row.get("ground_truth", {})
        actual_bad = bool(gt.get("defaulted") or gt.get("hose_warning"))
        predicted_bad = (row.get("finagent_risk_level") in RISKY
                         or row.get("finagent_recommendation") in NEGATIVE_RECS)
        if predicted_bad and actual_bad:
            tp += 1
        elif predicted_bad:
            fp += 1
        elif actual_bad:
            fn += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = (2 * precision * recall / (precision + recall)
          if precision and recall else None)

    # --- investment returns vs index ---
    buys = [r for r in rows
            if r.get("finagent_recommendation") == "BUY"
            and r.get("ground_truth", {}).get("price_return_12m") is not None]
    excess = [r["ground_truth"]["price_return_12m"]
              - r["ground_truth"].get("vnindex_return_12m", 0.0) for r in buys]
    hit_rate = (sum(1 for e in excess if e > 0) / len(excess)) if excess else None

    return {
        "n": len(rows),
        "risk_detection": {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
                           "precision": precision, "recall": recall, "f1": f1},
        "investment": {"n_buy": len(buys), "hit_rate_vs_index": hit_rate,
                       "avg_excess_return": (sum(excess) / len(excess)) if excess else None},
    }
