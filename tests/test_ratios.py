"""Unit tests for the deterministic ratio calculator (design rule: ≥1 test/ratio group)."""

from __future__ import annotations

import pytest

from finagent.calculators.ratio_calculator import RatioCalculator, safe_div
from tests.fixtures.sample_company import PERIODS, SAMPLE_FINANCIALS

B = 1e9


@pytest.fixture(scope="module")
def computed():
    calc = RatioCalculator(industry="manufacturing")
    ratios, notes = calc.compute_all(PERIODS, SAMPLE_FINANCIALS)
    return ratios


def val(computed, period, name):
    return computed[period][name].value


class TestSafeDiv:
    def test_none_numerator(self):
        assert safe_div(None, 5) is None

    def test_none_denominator(self):
        assert safe_div(5, None) is None

    def test_zero_denominator(self):
        assert safe_div(5, 0) is None

    def test_normal(self):
        assert safe_div(10, 4) == 2.5


class TestLiquidity:
    def test_current_ratio(self, computed):
        assert val(computed, "2023", "current_ratio") == pytest.approx(640 / 400)

    def test_quick_ratio_excludes_inventory(self, computed):
        assert val(computed, "2023", "quick_ratio") == pytest.approx((640 - 260) / 400)

    def test_cash_ratio(self, computed):
        assert val(computed, "2023", "cash_ratio") == pytest.approx(105 / 400)

    def test_working_capital(self, computed):
        assert val(computed, "2023", "working_capital") == pytest.approx(240 * B)


class TestProfitability:
    def test_gross_margin(self, computed):
        assert val(computed, "2023", "gross_profit_margin") == pytest.approx(300 / 1500)

    def test_roe_uses_average_equity(self, computed):
        # 2023: NP 116 / avg(510, 580) = 116/545
        assert val(computed, "2023", "roe") == pytest.approx(116 / 545)

    def test_roe_first_period_falls_back_to_closing(self, computed):
        # 2021 has no prior period → closing equity 450
        assert val(computed, "2021", "roe") == pytest.approx(88 / 450)

    def test_roa_uses_average_assets(self, computed):
        assert val(computed, "2023", "roa") == pytest.approx(116 / ((1100 + 1200) / 2))

    def test_dupont_identity(self, computed):
        roe = val(computed, "2023", "roe")
        product = (val(computed, "2023", "dupont_net_margin")
                   * val(computed, "2023", "dupont_asset_turnover")
                   * val(computed, "2023", "dupont_leverage"))
        assert product == pytest.approx(roe, rel=1e-9)


class TestSolvency:
    def test_debt_to_equity(self, computed):
        assert val(computed, "2023", "debt_to_equity") == pytest.approx(620 / 580)

    def test_interest_coverage_uses_ebit(self, computed):
        # EBIT = EBT + interest = 145 + 33
        assert val(computed, "2023", "interest_coverage") == pytest.approx(178 / 33)

    def test_dscr_handles_negative_repayment_convention(self, computed):
        # debt_repayment stored as -70 (outflow), no proceeds → denom = 33 + 70
        assert val(computed, "2023", "debt_service_coverage") == pytest.approx(
            125 / (33 + 70))

    def test_dscr_uses_net_repayment_for_revolving_debt(self):
        # A company that rolls over working-capital debt: huge gross repayment
        # but offset by new borrowings → net principal burden ~0, DSCR healthy.
        calc = RatioCalculator()
        data = {"cfo": 100.0, "interest_expense": 10.0,
                "debt_repayment": -900.0, "debt_proceeds": 880.0}
        ratios, _ = calc.compute_period(data, None, "2023")
        # net repayment = max(0, 900 - 880) = 20 → DSCR = 100 / (10 + 20)
        assert ratios["debt_service_coverage"].value == pytest.approx(100 / 30)
        # NOT the false-critical 100/(10+900) that gross repayment would give
        assert ratios["debt_service_coverage"].value > 1.0


class TestEfficiency:
    def test_inventory_turnover_average(self, computed):
        assert val(computed, "2023", "inventory_turnover") == pytest.approx(
            1200 / ((240 + 260) / 2))

    def test_ccc_composition(self, computed):
        dio = val(computed, "2023", "days_inventory_outstanding")
        dso = val(computed, "2023", "days_sales_outstanding")
        dpo = val(computed, "2023", "days_payable_outstanding")
        assert val(computed, "2023", "cash_conversion_cycle") == pytest.approx(
            dio + dso - dpo)


class TestGrowth:
    def test_revenue_growth(self, computed):
        assert val(computed, "2023", "revenue_growth") == pytest.approx(150 / 1350)

    def test_growth_none_for_first_period(self, computed):
        assert val(computed, "2021", "revenue_growth") is None


class TestCashFlow:
    def test_fcf_uses_abs_capex(self, computed):
        # capex stored as -90 → FCF = 125 - 90
        assert val(computed, "2023", "free_cash_flow") == pytest.approx(35 * B)

    def test_cfo_to_net_income(self, computed):
        assert val(computed, "2023", "cfo_to_net_income") == pytest.approx(125 / 116)


class TestMissingData:
    def test_missing_input_gives_none_not_zero(self):
        calc = RatioCalculator()
        ratios, _ = calc.compute_period(
            {"total_current_assets": 100.0}, None, "2023")
        assert ratios["current_ratio"].value is None
        assert ratios["current_ratio"].signal == "unknown"

    def test_financial_institution_skips_current_ratio(self):
        calc = RatioCalculator(is_financial_institution=True)
        ratios, _ = calc.compute_period(
            {"total_current_assets": 100.0, "total_current_liabilities": 50.0},
            None, "2023")
        assert "current_ratio" not in ratios


class TestSignals:
    def test_critical_low_current_ratio(self):
        calc = RatioCalculator()
        ratios, _ = calc.compute_period(
            {"total_current_assets": 50.0, "total_current_liabilities": 100.0},
            None, "2023")
        assert ratios["current_ratio"].signal == "critical"
