"""Beneish M-Score — earnings-manipulation detection (Beneish 1999, 8-variable).

M = -4.84 + 0.920·DSRI + 0.528·GMI + 0.404·AQI + 0.892·SGI
    + 0.115·DEPI − 0.172·SGAI + 4.679·TATA − 0.327·LVGI

Interpretation: M > −2.22 → possible manipulation; M > −1.78 → strong signal.
Requires two consecutive periods. Missing sub-indices are substituted with
their neutral value (1.0, or 0.0 for TATA) and reported; if more than three
substitutions are needed the score is returned as None (not reliable).
"""

from __future__ import annotations

from typing import Optional

from finagent.calculators.ratio_calculator import Number, safe_div

COEFFS = {
    "DSRI": 0.920, "GMI": 0.528, "AQI": 0.404, "SGI": 0.892,
    "DEPI": 0.115, "SGAI": -0.172, "TATA": 4.679, "LVGI": -0.327,
}
INTERCEPT = -4.84
NEUTRAL = {"DSRI": 1.0, "GMI": 1.0, "AQI": 1.0, "SGI": 1.0,
           "DEPI": 1.0, "SGAI": 1.0, "TATA": 0.0, "LVGI": 1.0}
MAX_SUBSTITUTIONS = 3


def _indices(cur: dict[str, Number], prev: dict[str, Number]) -> dict[str, Number]:
    def gm(d: dict[str, Number]) -> Number:
        rev, cogs = d.get("revenue"), d.get("cogs")
        if rev is None or cogs is None or rev == 0:
            return None
        return (rev - abs(cogs)) / rev

    def asset_quality(d: dict[str, Number]) -> Number:
        # share of "soft" assets: 1 − (current assets + PPE) / total assets
        ta, ca, ppe = d.get("total_assets"), d.get("total_current_assets"), d.get("fixed_assets")
        if ta is None or ca is None or ppe is None or ta == 0:
            return None
        return 1.0 - (ca + ppe) / ta

    def dep_rate(d: dict[str, Number]) -> Number:
        dep, ppe = d.get("depreciation"), d.get("fixed_assets")
        if dep is None or ppe is None:
            return None
        dep = abs(dep)
        return safe_div(dep, dep + ppe)

    def sga_ratio(d: dict[str, Number]) -> Number:
        s, a, rev = d.get("selling_expenses"), d.get("admin_expenses"), d.get("revenue")
        if (s is None and a is None) or rev is None or rev == 0:
            return None
        return (abs(s or 0.0) + abs(a or 0.0)) / rev

    def leverage(d: dict[str, Number]) -> Number:
        cl, ltd, ta = d.get("total_current_liabilities"), d.get("long_term_debt"), d.get("total_assets")
        if cl is None or ta is None or ta == 0:
            return None
        return (cl + (ltd or 0.0)) / ta

    dsri = safe_div(
        safe_div(cur.get("accounts_receivable"), cur.get("revenue")),
        safe_div(prev.get("accounts_receivable"), prev.get("revenue")),
    )
    gmi = safe_div(gm(prev), gm(cur))
    aqi = safe_div(asset_quality(cur), asset_quality(prev))
    sgi = safe_div(cur.get("revenue"), prev.get("revenue"))
    depi = safe_div(dep_rate(prev), dep_rate(cur))
    sgai = safe_div(sga_ratio(cur), sga_ratio(prev))
    tata = safe_div(
        None if cur.get("net_profit") is None or cur.get("cfo") is None
        else cur["net_profit"] - cur["cfo"],
        cur.get("total_assets"),
    )
    lvgi = safe_div(leverage(cur), leverage(prev))

    return {"DSRI": dsri, "GMI": gmi, "AQI": aqi, "SGI": sgi,
            "DEPI": depi, "SGAI": sgai, "TATA": tata, "LVGI": lvgi}


def compute_beneish(cur: dict[str, Number], prev: Optional[dict[str, Number]]) -> dict:
    if prev is None:
        return {"model": "beneish_mscore", "score": None, "signal": "unknown",
                "indices": {}, "substituted": [],
                "note": "Cần tối thiểu 2 kỳ dữ liệu liên tiếp"}

    raw = _indices(cur, prev)
    substituted = [k for k, v in raw.items() if v is None]
    if len(substituted) > MAX_SUBSTITUTIONS:
        return {"model": "beneish_mscore", "score": None, "signal": "unknown",
                "indices": raw, "substituted": substituted,
                "note": f"Thiếu {len(substituted)}/8 chỉ số thành phần — kết quả không đáng tin cậy"}

    filled = {k: (v if v is not None else NEUTRAL[k]) for k, v in raw.items()}
    score = INTERCEPT + sum(COEFFS[k] * filled[k] for k in COEFFS)

    if score > -1.78:
        signal = "strong_manipulation_signal"
    elif score > -2.22:
        signal = "possible_manipulation"
    else:
        signal = "no_manipulation_signal"

    return {
        "model": "beneish_mscore",
        "score": score,
        "signal": signal,
        "indices": raw,
        "substituted": substituted,
        "note": (
            "Ngưỡng: M > -2.22 nghi ngờ, M > -1.78 tín hiệu mạnh. "
            + (f"Các chỉ số thay bằng giá trị trung tính: {', '.join(substituted)}."
               if substituted else "Đủ 8/8 chỉ số thành phần.")
        ),
    }
