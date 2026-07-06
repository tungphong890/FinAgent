"""Altman Z-Score — bankruptcy prediction, all three published variants.

Variant selection (Altman 1968; Altman 1983; Altman, Hartzell & Peck 1995):
- Z   : listed manufacturing firms (X4 uses MARKET value of equity)
- Z'  : private firms             (X4 uses BOOK value of equity)
- Z'' : non-manufacturers / emerging markets (4 variables, no X5)

Not applicable to banks/financial institutions — caller must skip them.
"""

from __future__ import annotations

from typing import Optional

from finagent.calculators.ratio_calculator import Number, safe_div


ZONES = {
    "z":       {"safe": 2.99, "distress": 1.81},
    "z_prime": {"safe": 2.90, "distress": 1.23},
    "z_double_prime": {"safe": 2.60, "distress": 1.10},
}


def _zone(variant: str, score: Number) -> str:
    if score is None:
        return "unknown"
    z = ZONES[variant]
    if score > z["safe"]:
        return "safe"
    if score < z["distress"]:
        return "distress"
    return "grey_zone"


def compute_altman(
    data: dict[str, Number],
    is_listed: bool = False,
    is_manufacturing: bool = True,
    market_cap: Optional[float] = None,
) -> dict:
    """Compute the appropriate Altman variant(s) for one period.

    `data` is the merged (BS + IS + CF) dict for the period.
    Returns a dict with the selected variant, score, zone and all inputs.
    """
    ta = data.get("total_assets")
    tl = data.get("total_liabilities")
    wc = None
    if data.get("total_current_assets") is not None and data.get("total_current_liabilities") is not None:
        wc = data["total_current_assets"] - data["total_current_liabilities"]
    re = data.get("retained_earnings")
    ebit = None
    if data.get("ebt") is not None:
        ebit = data["ebt"] + (data.get("interest_expense") or 0.0)
    eq = data.get("equity")
    rev = data.get("revenue")

    x1 = safe_div(wc, ta)
    x2 = safe_div(re, ta)
    x3 = safe_div(ebit, ta)
    x4_book = safe_div(eq, tl)
    x4_market = safe_div(market_cap, tl)
    x5 = safe_div(rev, ta)

    def w(coeffs: list[float], xs: list[Number]) -> Number:
        if any(x is None for x in xs):
            return None
        return sum(c * x for c, x in zip(coeffs, xs))

    z = w([1.2, 1.4, 3.3, 0.6, 1.0], [x1, x2, x3, x4_market, x5])
    z_prime = w([0.717, 0.847, 3.107, 0.420, 0.998], [x1, x2, x3, x4_book, x5])
    z_double = w([6.56, 3.26, 6.72, 1.05], [x1, x2, x3, x4_book])

    if is_listed and is_manufacturing and z is not None:
        selected, sel_name = z, "z"
    elif is_manufacturing and z_prime is not None:
        selected, sel_name = z_prime, "z_prime"
    else:
        selected, sel_name = z_double, "z_double_prime"

    return {
        "model": "altman_zscore",
        "selected_variant": sel_name,
        "score": selected,
        "zone": _zone(sel_name, selected),
        "all_variants": {
            "z": {"score": z, "zone": _zone("z", z)},
            "z_prime": {"score": z_prime, "zone": _zone("z_prime", z_prime)},
            "z_double_prime": {"score": z_double, "zone": _zone("z_double_prime", z_double)},
        },
        "inputs": {
            "X1_working_capital_to_assets": x1,
            "X2_retained_earnings_to_assets": x2,
            "X3_ebit_to_assets": x3,
            "X4_book_equity_to_liabilities": x4_book,
            "X4_market_equity_to_liabilities": x4_market,
            "X5_revenue_to_assets": x5,
        },
        "note": (
            "Không áp dụng cho ngân hàng/tổ chức tài chính. "
            "Zones: safe > {safe}, distress < {distress} (biến thể {v})".format(
                safe=ZONES[sel_name]["safe"], distress=ZONES[sel_name]["distress"], v=sel_name)
        ),
    }
