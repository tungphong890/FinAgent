"""Static VN industry benchmarks — clearly labelled ESTIMATES.

There is no free authoritative benchmark database for Vietnam. These reference
ranges come from the design doc (Section 4.5) plus common sell-side research
conventions. Every report MUST cite them as "ước tính nội bộ, cần xác minh".
When peer data is available (vnstock), live medians override these numbers.
"""

from __future__ import annotations

from typing import Optional

BENCHMARK_SOURCE_LABEL = "Ước tính nội bộ theo ngành (tham khảo, cần xác minh)"

# midpoint values per industry for ratio comparison
INDUSTRY_BENCHMARKS: dict[str, dict[str, float]] = {
    "retail": {  # bán lẻ
        "gross_profit_margin": 0.25, "roe": 0.15, "current_ratio": 1.4,
        "debt_to_equity": 1.0, "days_inventory_outstanding": 45.0,
        "net_profit_margin": 0.04,
    },
    "manufacturing": {  # sản xuất
        "gross_profit_margin": 0.20, "roe": 0.12, "current_ratio": 1.8,
        "debt_to_equity": 1.2, "days_inventory_outstanding": 75.0,
        "net_profit_margin": 0.07,
    },
    "real_estate": {  # bất động sản
        "gross_profit_margin": 0.32, "roe": 0.11, "current_ratio": 1.6,
        "debt_to_equity": 2.0, "net_profit_margin": 0.15,
    },
    "construction": {  # xây dựng
        "gross_profit_margin": 0.11, "roe": 0.10, "current_ratio": 1.3,
        "debt_to_equity": 2.2, "days_sales_outstanding": 120.0,
        "net_profit_margin": 0.03,
    },
    "technology": {  # công nghệ
        "gross_profit_margin": 0.40, "roe": 0.20, "current_ratio": 2.5,
        "debt_to_equity": 0.6, "net_profit_margin": 0.12,
    },
    "seafood": {  # thủy sản
        "gross_profit_margin": 0.18, "roe": 0.13, "current_ratio": 1.5,
        "debt_to_equity": 1.3, "days_inventory_outstanding": 75.0,
        "net_profit_margin": 0.05,
    },
    "food_beverage": {
        "gross_profit_margin": 0.30, "roe": 0.16, "current_ratio": 1.6,
        "debt_to_equity": 0.9, "net_profit_margin": 0.08,
    },
    "energy_utilities": {
        "gross_profit_margin": 0.18, "roe": 0.12, "current_ratio": 1.2,
        "debt_to_equity": 1.5, "net_profit_margin": 0.09,
    },
    "logistics": {
        "gross_profit_margin": 0.15, "roe": 0.13, "current_ratio": 1.4,
        "debt_to_equity": 1.1, "net_profit_margin": 0.07,
    },
    "pharmaceutical": {
        "gross_profit_margin": 0.35, "roe": 0.15, "current_ratio": 2.2,
        "debt_to_equity": 0.5, "net_profit_margin": 0.10,
    },
}

# Vietnamese labels users may type → canonical industry keys
INDUSTRY_ALIASES: dict[str, str] = {
    "bán lẻ": "retail", "ban le": "retail", "retail": "retail",
    "sản xuất": "manufacturing", "san xuat": "manufacturing",
    "manufacturing": "manufacturing", "công nghiệp": "manufacturing",
    "bất động sản": "real_estate", "bat dong san": "real_estate",
    "real estate": "real_estate", "bđs": "real_estate",
    "xây dựng": "construction", "xay dung": "construction",
    "construction": "construction",
    "công nghệ": "technology", "cong nghe": "technology",
    "technology": "technology", "cntt": "technology", "phần mềm": "technology",
    "thủy sản": "seafood", "thuy san": "seafood", "seafood": "seafood",
    "thực phẩm": "food_beverage", "đồ uống": "food_beverage",
    "f&b": "food_beverage",
    "điện": "energy_utilities", "năng lượng": "energy_utilities",
    "logistics": "logistics", "vận tải": "logistics",
    "dược": "pharmaceutical", "dược phẩm": "pharmaceutical",
}

FINANCIAL_INDUSTRY_KEYWORDS = ["ngân hàng", "bank", "bảo hiểm", "insurance",
                               "chứng khoán", "securities", "tài chính"]


def resolve_industry(user_input: str) -> Optional[str]:
    key = (user_input or "").strip().lower()
    if key in INDUSTRY_ALIASES:
        return INDUSTRY_ALIASES[key]
    for alias, canonical in INDUSTRY_ALIASES.items():
        if alias in key:
            return canonical
    return None


def is_financial_institution(user_input: str) -> bool:
    key = (user_input or "").strip().lower()
    return any(k in key for k in FINANCIAL_INDUSTRY_KEYWORDS)


def get_benchmarks(industry_input: str) -> tuple[dict[str, float], str]:
    """Returns (benchmark dict, source label). Empty dict when unknown industry."""
    canonical = resolve_industry(industry_input)
    if canonical is None:
        return {}, ""
    return INDUSTRY_BENCHMARKS.get(canonical, {}), BENCHMARK_SOURCE_LABEL
