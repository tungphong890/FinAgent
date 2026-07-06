"""Valuation toolkit for the investment use case — deterministic, assumption-explicit.

Two methods, both returning every assumption used so the report (and the
thesis committee) can audit them:
1. Two-stage FCFF DCF — base FCF from the latest period, stage-1 growth
   tapering to a terminal growth rate.
2. Comparable multiples — implied values from peer/industry P/E and P/B.

These are decision-support estimates, NOT precise price targets; the report
must always present them as a range with the assumptions attached.
"""

from __future__ import annotations

from typing import Optional

from finagent.calculators.ratio_calculator import Number, safe_div

DEFAULT_ASSUMPTIONS = {
    "discount_rate": 0.13,        # VN equity: rf ~3-4% + ERP ~9-10%
    "stage1_years": 5,
    "terminal_growth": 0.03,
    "max_stage1_growth": 0.20,    # cap: no company grows 40%/yr for 5 years
    "min_stage1_growth": 0.0,
}


def dcf_valuation(
    fcf_base: Number,
    revenue_growth_history: list[float],
    shares_outstanding: Number,
    net_debt: Number,
    assumptions: Optional[dict] = None,
) -> dict:
    a = {**DEFAULT_ASSUMPTIONS, **(assumptions or {})}
    if fcf_base is None or fcf_base <= 0:
        return {"method": "dcf_fcff", "value_per_share": None, "assumptions": a,
                "note": "FCF cơ sở âm hoặc thiếu — DCF không áp dụng được, "
                        "dùng phương pháp so sánh (comparables) thay thế"}

    hist = [g for g in revenue_growth_history if g is not None]
    raw_growth = sum(hist) / len(hist) if hist else 0.05
    g1 = max(a["min_stage1_growth"], min(a["max_stage1_growth"], raw_growth))
    r, n, gt = a["discount_rate"], a["stage1_years"], a["terminal_growth"]

    pv_stage1 = 0.0
    fcf = fcf_base
    for year in range(1, n + 1):
        # linear taper from g1 to terminal growth across stage 1
        g_year = g1 + (gt - g1) * (year - 1) / max(1, n - 1)
        fcf *= 1 + g_year
        pv_stage1 += fcf / (1 + r) ** year

    terminal_value = fcf * (1 + gt) / (r - gt)
    pv_terminal = terminal_value / (1 + r) ** n
    enterprise_value = pv_stage1 + pv_terminal
    equity_value = enterprise_value - (net_debt or 0.0)
    value_per_share = safe_div(equity_value, shares_outstanding)

    return {
        "method": "dcf_fcff",
        "enterprise_value": enterprise_value,
        "equity_value": equity_value,
        "value_per_share": value_per_share,
        "pv_stage1": pv_stage1,
        "pv_terminal": pv_terminal,
        "terminal_share_of_value": safe_div(pv_terminal, enterprise_value),
        "assumptions": {**a, "stage1_growth_used": g1,
                        "historical_growth_avg": raw_growth,
                        "fcf_base": fcf_base, "net_debt": net_debt},
        "note": "Định giá 2 giai đoạn FCFF; mọi giả định hiển thị bên trên và phải "
                "được nêu rõ trong báo cáo.",
    }


def comparable_valuation(
    eps: Number,
    book_value_per_share: Number,
    peer_pe: Number,
    peer_pb: Number,
) -> dict:
    implied_pe = None if eps is None or peer_pe is None or eps <= 0 else eps * peer_pe
    implied_pb = (None if book_value_per_share is None or peer_pb is None
                  else book_value_per_share * peer_pb)
    values = [x for x in (implied_pe, implied_pb) if x is not None]
    return {
        "method": "comparables",
        "implied_value_pe": implied_pe,
        "implied_value_pb": implied_pb,
        "implied_value_avg": sum(values) / len(values) if values else None,
        "assumptions": {"eps": eps, "book_value_per_share": book_value_per_share,
                        "peer_pe": peer_pe, "peer_pb": peer_pb},
        "note": "Giá trị hàm ý theo bội số P/E và P/B của nhóm ngành; "
                "độ tin cậy phụ thuộc chất lượng dữ liệu peer.",
    }


def valuation_summary(dcf: dict, comps: dict, current_price: Number) -> dict:
    candidates = [v for v in (dcf.get("value_per_share"),
                              comps.get("implied_value_avg")) if v is not None]
    fair_low = min(candidates) if candidates else None
    fair_high = max(candidates) if candidates else None
    upside = None
    if candidates and current_price:
        mid = sum(candidates) / len(candidates)
        upside = (mid - current_price) / current_price
    return {
        "fair_value_low": fair_low,
        "fair_value_high": fair_high,
        "current_price": current_price,
        "upside_to_midpoint": upside,
        "methods_used": [m["method"] for m in (dcf, comps) if m.get("value_per_share") or m.get("implied_value_avg")],
    }
