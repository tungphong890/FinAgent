"""Tests for Excel BCTC parsing (unit detection, codes, negatives)."""

from __future__ import annotations

import pytest

from finagent.data.document_processor import (
    detect_unit, parse_cell_number, process_excel,
)
from tests.fixtures.sample_company import build_excel_fixture


class TestParseCell:
    @pytest.mark.parametrize("raw,expected", [
        ("1.234.567", 1234567.0),
        ("(1.234)", -1234.0),
        ("(123,5)", -123.5),
        ("-", None),
        ("", None),
        (None, None),
        (1500, 1500.0),
    ])
    def test_cases(self, raw, expected):
        result = parse_cell_number(raw)
        if expected is None:
            assert result is None
        else:
            assert result == pytest.approx(expected)


class TestDetectUnit:
    def test_trieu_dong(self):
        assert detect_unit("Đơn vị tính: triệu đồng") == 1e6

    def test_ty_dong(self):
        assert detect_unit("đơn vị: tỷ đồng") == 1e9

    def test_default(self):
        assert detect_unit("không có thông tin") == 1.0


class TestExcelPipeline:
    def test_full_fixture(self, tmp_path):
        path = tmp_path / "bctc_sample.xlsx"
        build_excel_fixture(path)
        doc = process_excel(path)

        assert doc.unit_multiplier == 1e6
        assert doc.period_columns == ["2021", "2022", "2023"]
        assert doc.table_quality > 0.8

        # code column detected on a known row
        revenue_lines = [l for l in doc.lines if l.code == "10"
                         and l.section_hint == "income_statement"]
        assert revenue_lines, "revenue row (code 10) not parsed"
        # 1200 tỷ in triệu đồng = 1,200,000
        assert revenue_lines[0].values[0] == pytest.approx(1_200_000)

    def test_section_hint_from_sheet_name(self, tmp_path):
        path = tmp_path / "bctc.xlsx"
        build_excel_fixture(path)
        doc = process_excel(path)
        hints = {l.section_hint for l in doc.lines}
        assert {"balance_sheet", "income_statement", "cash_flow"} <= hints
