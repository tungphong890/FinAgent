"""Tests for the Vietnamese line-item matcher (TT200 codes + fuzzy labels)."""

from __future__ import annotations

from finagent.data.line_matcher import LineMatcher, normalize_label


class TestNormalize:
    def test_strips_roman_prefix(self):
        assert normalize_label("I. Tiền và các khoản tương đương tiền") \
            == "tien va cac khoan tuong duong tien"

    def test_strips_letter_prefix(self):
        assert normalize_label("A. TÀI SẢN NGẮN HẠN") == "tai san ngan han"

    def test_strips_diacritics(self):
        assert normalize_label("Hàng tồn kho") == "hang ton kho"


class TestCodeMatch:
    def test_tt200_code_320_is_short_term_debt(self):
        # the design doc wrongly said 311 — verify the FIX
        m = LineMatcher()
        result = m.match("Vay và nợ thuê tài chính ngắn hạn", code="320",
                         statement="balance_sheet")
        assert result == ("balance_sheet", "short_term_debt", 100.0)

    def test_tt200_code_311_is_accounts_payable(self):
        m = LineMatcher()
        result = m.match("Phải trả người bán ngắn hạn", code="311",
                         statement="balance_sheet")
        assert result == ("balance_sheet", "accounts_payable", 100.0)

    def test_code_without_statement_searches_all(self):
        m = LineMatcher()
        result = m.match("Lưu chuyển tiền thuần từ hoạt động kinh doanh", code="20")
        # code 20 exists in several statements; label context resolves via any
        assert result is not None and result[2] == 100.0


class TestFuzzyMatch:
    def test_label_with_prefix(self):
        m = LineMatcher()
        result = m.match("IV. Hàng tồn kho")
        assert result is not None
        assert result[1] == "inventory"

    def test_label_variant(self):
        m = LineMatcher()
        result = m.match("TỔNG CỘNG TÀI SẢN")
        assert result is not None
        assert result[1] == "total_assets"

    def test_unrelated_label_returns_none(self):
        m = LineMatcher()
        assert m.match("Thuyết minh về các bên liên quan") is None

    def test_net_revenue(self):
        m = LineMatcher()
        result = m.match("Doanh thu thuần về bán hàng và cung cấp dịch vụ")
        assert result is not None
        assert result[1] == "revenue"
