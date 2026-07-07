"""Tests for report output sanitising (professional tone).

Gemini tends to prepend a chatty preamble and address the reader in the second
person. `_strip_preamble` removes both deterministically; genuine analytical
content must survive untouched.
"""

from __future__ import annotations

from finagent.report.generator import _strip_preamble


class TestStripPreamble:
    def test_removes_chatty_preamble_with_separator(self):
        raw = ("Chắc chắn rồi, đây là Tóm tắt Điều hành cho báo cáo phân tích "
               "tài chính của CTCP FPT, tuân thủ nghiêm ngặt các yêu cầu và chỉ "
               "sử dụng dữ liệu bạn đã cung cấp.\n\n***\n\n### Tóm tắt Điều hành\n"
               "CTCP FPT là tập đoàn công nghệ hàng đầu.")
        out = _strip_preamble(raw)
        assert out.startswith("### Tóm tắt Điều hành")
        assert "Chắc chắn rồi" not in out
        assert "***" not in out

    def test_removes_preamble_without_separator(self):
        raw = ("Chắc chắn rồi, đây là phần phân tích chi tiết về hiệu quả tài "
               "chính của CTCP FPT dựa trên dữ liệu bạn cung cấp.\n\n"
               "FPT duy trì khả năng sinh lời mạnh mẽ.")
        out = _strip_preamble(raw)
        assert out.startswith("FPT duy trì")
        assert "bạn cung cấp" not in out

    def test_rewrites_second_person_data_reference(self):
        raw = "Dựa trên số liệu mà bạn cung cấp, ROE đạt 28,7% năm 2024."
        out = _strip_preamble(raw)
        assert "bạn cung cấp" not in out
        assert "được cung cấp" in out
        assert "28,7%" in out

    def test_preserves_genuine_content_starting_with_day_la(self):
        # "Đây là" that is genuine analysis (no meta-marker, not a colon,
        # not followed by a heading) must NOT be stripped.
        raw = ("Đây là một dấu hiệu tích cực về chất lượng lợi nhuận. "
               "CFO/LNST đạt 1,24 năm 2024.")
        out = _strip_preamble(raw)
        assert out == raw

    def test_preserves_plain_analysis(self):
        raw = ("FPT duy trì ROE 28,7% năm 2024, cao hơn benchmark ngành 20,0%. "
               "Biên lợi nhuận ròng cải thiện lên 16,0%.")
        assert _strip_preamble(raw) == raw

    def test_strips_leading_horizontal_rule(self):
        raw = "***\n\n### Nội dung\nDoanh thu tăng 19,4%."
        out = _strip_preamble(raw)
        assert out.startswith("### Nội dung")
