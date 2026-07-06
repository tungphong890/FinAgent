"""Piotroski F-Score — fundamental strength, 9 binary signals (Piotroski 2000).

Each computable signal contributes 0/1; signals with missing data are excluded
and reported, so the result is (score, max_possible, detail). A 7/8 is more
informative than silently scoring 7/9.
"""

from __future__ import annotations

from typing import Optional

from finagent.calculators.ratio_calculator import Number, safe_div


def compute_piotroski(cur: dict[str, Number], prev: Optional[dict[str, Number]]) -> dict:
    if prev is None:
        return {"model": "piotroski_fscore", "score": None, "max_possible": 0,
                "components": {}, "note": "Cần tối thiểu 2 kỳ dữ liệu liên tiếp"}

    def roa(d: dict[str, Number]) -> Number:
        return safe_div(d.get("net_profit"), d.get("total_assets"))

    def leverage(d: dict[str, Number]) -> Number:
        return safe_div(d.get("long_term_debt"), d.get("total_assets"))

    def current_ratio(d: dict[str, Number]) -> Number:
        return safe_div(d.get("total_current_assets"), d.get("total_current_liabilities"))

    def gross_margin(d: dict[str, Number]) -> Number:
        return safe_div(d.get("gross_profit"), d.get("revenue"))

    def asset_turnover(d: dict[str, Number]) -> Number:
        return safe_div(d.get("revenue"), d.get("total_assets"))

    checks: dict[str, tuple[Number, Number, str]] = {
        # name: (left, right, relation)  — pass if relation holds
        "roa_positive": (roa(cur), 0.0, ">"),
        "cfo_positive": (cur.get("cfo"), 0.0, ">"),
        "roa_increasing": (roa(cur), roa(prev), ">"),
        "accruals_quality": (safe_div(cur.get("cfo"), cur.get("total_assets")), roa(cur), ">"),
        "leverage_decreasing": (leverage(cur), leverage(prev), "<="),
        "liquidity_increasing": (current_ratio(cur), current_ratio(prev), ">"),
        "no_dilution": (cur.get("shares_outstanding"), prev.get("shares_outstanding"), "<="),
        "margin_increasing": (gross_margin(cur), gross_margin(prev), ">"),
        "turnover_increasing": (asset_turnover(cur), asset_turnover(prev), ">"),
    }

    components: dict[str, Optional[bool]] = {}
    score = 0
    max_possible = 0
    for name, (left, right, rel) in checks.items():
        if left is None or right is None:
            components[name] = None
            continue
        passed = left > right if rel == ">" else left <= right
        components[name] = passed
        max_possible += 1
        score += int(passed)

    if max_possible >= 8:
        strength = "strong" if score >= 8 else ("weak" if score <= 4 else "neutral")
    elif max_possible > 0:
        ratio = score / max_possible
        strength = "strong" if ratio >= 0.85 else ("weak" if ratio <= 0.45 else "neutral")
    else:
        strength = "unknown"

    missing = [k for k, v in components.items() if v is None]
    return {
        "model": "piotroski_fscore",
        "score": score,
        "max_possible": max_possible,
        "strength": strength,
        "components": components,
        "note": (f"Thiếu dữ liệu cho: {', '.join(missing)}" if missing
                 else "Đủ 9/9 tiêu chí"),
    }
