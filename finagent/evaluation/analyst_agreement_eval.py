"""EVAL 2 — Agreement with human analyst recommendations (SSI/VNDS/VCSC).

Dataset format (evaluation/datasets/analyst_reports.json):
[
  {"company": "VNM", "period": "2022",
   "analyst_recommendation": "BUY", "analyst_source": "SSI Research 2023-01",
   "finagent_recommendation": "HOLD"}
]

Metrics: exact agreement rate + weighted (ordinal) agreement — BUY vs HOLD is
closer than BUY vs SELL.
"""

from __future__ import annotations

import json
from pathlib import Path

_ORDER = {"BUY": 0, "HOLD": 1, "SELL": 2,
          "APPROVE": 0, "APPROVE_WITH_CONDITIONS": 1, "REJECT": 2,
          "HEALTHY": 0, "MONITOR": 1, "URGENT_ACTION": 2}

NORMALIZE = {
    "MUA": "BUY", "OUTPERFORM": "BUY", "OVERWEIGHT": "BUY", "ADD": "BUY",
    "KHẢ QUAN": "BUY", "TÍCH LŨY": "BUY",
    "GIỮ": "HOLD", "NEUTRAL": "HOLD", "TRUNG LẬP": "HOLD", "MARKET PERFORM": "HOLD",
    "BÁN": "SELL", "UNDERPERFORM": "SELL", "REDUCE": "SELL", "KÉM KHẢ QUAN": "SELL",
}


def normalize_recommendation(rec: str) -> str:
    rec = (rec or "").strip().upper()
    return NORMALIZE.get(rec, rec)


def weighted_agreement(a: str, b: str) -> float:
    """1.0 same, 0.5 adjacent (BUY↔HOLD), 0.0 opposite (BUY↔SELL)."""
    oa, ob = _ORDER.get(a), _ORDER.get(b)
    if oa is None or ob is None:
        return 0.0
    return {0: 1.0, 1: 0.5, 2: 0.0}[abs(oa - ob)]


def run(dataset_path: str | Path) -> dict:
    rows = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    if not rows:
        return {"n": 0, "agreement_rate": None, "weighted_agreement": None}
    exact = weighted = 0.0
    detail = []
    for row in rows:
        fa = normalize_recommendation(row["finagent_recommendation"])
        an = normalize_recommendation(row["analyst_recommendation"])
        e, w = float(fa == an), weighted_agreement(fa, an)
        exact += e
        weighted += w
        detail.append({**row, "normalized": [fa, an], "exact": e, "weighted": w})
    n = len(rows)
    return {"n": n, "agreement_rate": exact / n,
            "weighted_agreement": weighted / n, "detail": detail}
