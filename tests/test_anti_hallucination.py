"""Tests for the three-tier anti-hallucination system."""

from __future__ import annotations

import pytest

from finagent.core.anti_hallucination import (
    KnownValueIndex, compute_claim_confidence, extract_numeric_claims,
    ground_narrative, parse_vn_number, sanity_checks, verify_stored_ratios,
)


class TestParseVnNumber:
    @pytest.mark.parametrize("raw,expected", [
        ("1.234.567", 1234567.0),      # VN thousands
        ("1,234,567", 1234567.0),      # EN thousands
        ("12,5", 12.5),                # VN decimal
        ("12.5", 12.5),                # EN decimal
        ("1.234,56", 1234.56),         # VN full
        ("1,234.56", 1234.56),         # EN full
    ])
    def test_formats(self, raw, expected):
        assert parse_vn_number(raw) == pytest.approx(expected)


class TestExtractClaims:
    def test_percent_and_ty(self):
        claims = extract_numeric_claims("ROE đạt 18,5% và doanh thu 1.500 tỷ đồng")
        values = {(v, u) for v, u in claims}
        assert (18.5, "%") in values
        assert (1500e9, "VND") in values

    def test_years_skipped(self):
        claims = extract_numeric_claims("Trong năm 2023 công ty có 3 nhà máy")
        assert claims == []


class TestGrounding:
    def test_grounded_number_passes(self):
        index = KnownValueIndex()
        index.add(0.185)  # ROE as ratio
        result = ground_narrative("ROE đạt 18,5% trong kỳ", index)
        assert result["ungrounded_claims"] == []

    def test_fabricated_number_caught(self):
        index = KnownValueIndex()
        index.add(0.185)
        result = ground_narrative("ROE đạt 27,3% vượt trội", index)
        assert len(result["ungrounded_claims"]) == 1
        assert result["grounding_rate"] < 1.0

    def test_money_scaling_variants(self):
        index = KnownValueIndex()
        index.add(1500e9)  # stored in VND
        result = ground_narrative("Doanh thu 1.500 tỷ đồng", index)
        assert result["ungrounded_claims"] == []


class TestVerifyStoredRatios:
    def _ratio(self, value, num, den, num_key="net_profit", den_key="avg_equity"):
        return {"2023": {"roe": {"value": value, "unit": "percent",
                                 "inputs": {num_key: num, den_key: den}}}}

    def test_correct_ratio_passes(self):
        assert verify_stored_ratios(self._ratio(0.2, 100.0, 500.0)) == []

    def test_tampered_ratio_caught(self):
        mismatches = verify_stored_ratios(self._ratio(0.35, 100.0, 500.0))
        assert len(mismatches) == 1
        assert "roe" in mismatches[0]


class TestSanityChecks:
    def test_net_margin_above_gross_margin_flagged(self):
        ratios = {"2023": {
            "net_profit_margin": {"value": 0.30},
            "gross_profit_margin": {"value": 0.20},
        }}
        issues = sanity_checks(ratios, {})
        assert any("biên LN gộp" in i.lower() or "gộp" in i for i in issues)

    def test_negative_revenue_flagged(self):
        issues = sanity_checks({}, {"2023": {"revenue": -100.0}})
        assert any("Doanh thu" in i for i in issues)


class TestConfidence:
    def test_fully_verified_quantitative(self):
        score = compute_claim_confidence("quantitative", evidence_count=2,
                                         computation_verified=True,
                                         source_grounded=True)
        assert score == pytest.approx(1.0)

    def test_qualitative_base(self):
        assert compute_claim_confidence("qualitative") == pytest.approx(0.4)

    def test_estimated_benchmark_penalty(self):
        with_penalty = compute_claim_confidence(
            "quantitative", computation_verified=True, source_grounded=True,
            benchmark_estimated=True)
        assert with_penalty == pytest.approx(0.8)
