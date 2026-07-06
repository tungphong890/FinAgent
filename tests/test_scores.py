"""Tests for Altman Z, Beneish M and Piotroski F score models."""

from __future__ import annotations

import pytest

from finagent.calculators.altman_zscore import compute_altman
from finagent.calculators.beneish_mscore import compute_beneish
from finagent.calculators.piotroski_fscore import compute_piotroski
from tests.fixtures.sample_company import SAMPLE_FINANCIALS


class TestAltman:
    def test_private_manufacturer_uses_z_prime(self):
        result = compute_altman(SAMPLE_FINANCIALS["2023"], is_listed=False,
                                is_manufacturing=True)
        assert result["selected_variant"] == "z_prime"
        assert result["score"] is not None

    def test_healthy_sample_not_distressed(self):
        result = compute_altman(SAMPLE_FINANCIALS["2023"], is_manufacturing=True)
        assert result["zone"] in ("safe", "grey_zone")

    def test_non_manufacturer_uses_z_double_prime(self):
        result = compute_altman(SAMPLE_FINANCIALS["2023"], is_manufacturing=False)
        assert result["selected_variant"] == "z_double_prime"

    def test_listed_needs_market_cap_for_original_z(self):
        with_cap = compute_altman(SAMPLE_FINANCIALS["2023"], is_listed=True,
                                  is_manufacturing=True, market_cap=900e9)
        assert with_cap["selected_variant"] == "z"
        without = compute_altman(SAMPLE_FINANCIALS["2023"], is_listed=True,
                                 is_manufacturing=True, market_cap=None)
        assert without["selected_variant"] == "z_prime"  # graceful fallback

    def test_distress_zone(self):
        bad = {"total_assets": 100.0, "total_liabilities": 95.0,
               "total_current_assets": 20.0, "total_current_liabilities": 60.0,
               "retained_earnings": -30.0, "ebt": -12.0, "interest_expense": 5.0,
               "equity": 5.0, "revenue": 40.0}
        result = compute_altman(bad, is_manufacturing=True)
        assert result["zone"] == "distress"


class TestBeneish:
    def test_requires_two_periods(self):
        result = compute_beneish(SAMPLE_FINANCIALS["2023"], None)
        assert result["score"] is None

    def test_full_indices_on_sample(self):
        result = compute_beneish(SAMPLE_FINANCIALS["2023"], SAMPLE_FINANCIALS["2022"])
        assert result["score"] is not None
        assert set(result["indices"]) == {"DSRI", "GMI", "AQI", "SGI",
                                          "DEPI", "SGAI", "TATA", "LVGI"}
        # steady sample company should not scream manipulation
        assert result["signal"] in ("no_manipulation_signal", "possible_manipulation")

    def test_too_many_missing_gives_none(self):
        cur = {"total_assets": 100.0}
        prev = {"total_assets": 90.0}
        result = compute_beneish(cur, prev)
        assert result["score"] is None
        assert len(result["substituted"]) > 3


class TestPiotroski:
    def test_requires_two_periods(self):
        assert compute_piotroski(SAMPLE_FINANCIALS["2023"], None)["score"] is None

    def test_healthy_sample_scores_high(self):
        result = compute_piotroski(SAMPLE_FINANCIALS["2023"], SAMPLE_FINANCIALS["2022"])
        assert result["max_possible"] == 9
        assert result["score"] >= 6

    def test_missing_components_reported(self):
        cur = {"net_profit": 10.0, "total_assets": 100.0, "cfo": 12.0}
        prev = {"net_profit": 8.0, "total_assets": 90.0, "cfo": 9.0}
        result = compute_piotroski(cur, prev)
        assert result["max_possible"] < 9
        assert "Thiếu dữ liệu" in result["note"]
