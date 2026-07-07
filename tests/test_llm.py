"""Tests for the LLM layer: robust JSON parsing / truncation repair."""

from __future__ import annotations

import pytest

from finagent.core.exceptions import LLMOutputParseError
from finagent.core.llm import parse_json_response


class TestCleanParsing:
    def test_plain_object(self):
        assert parse_json_response('{"a": 1}') == {"a": 1}

    def test_code_fenced(self):
        assert parse_json_response('```json\n{"a": 1}\n```') == {"a": 1}

    def test_prose_wrapped(self):
        assert parse_json_response('Đây là kết quả:\n{"a": 1}\nHết.') == {"a": 1}

    def test_top_level_array(self):
        assert parse_json_response('[1, 2, 3]') == [1, 2, 3]


class TestTruncationRepair:
    def test_truncated_in_value_string(self):
        r = parse_json_response('{"recommendation": "HOLD", "rationale": "Quyết định vì l')
        assert r["recommendation"] == "HOLD"

    def test_truncated_nested_object(self):
        r = parse_json_response('{"narratives": {"profitability": "tốt", "liquidity": "kh')
        assert r["narratives"]["profitability"] == "tốt"

    def test_truncated_in_array(self):
        r = parse_json_response('{"key_findings": ["a", "b", "c chưa xong')
        assert r["key_findings"][:2] == ["a", "b"]

    def test_inner_array_not_mistaken_for_whole(self):
        # a complete inner array must NOT be returned as the whole document
        r = parse_json_response('{"a": 1, "b": [1,2,3], "c": {"d": 5}, "e": "tr')
        assert isinstance(r, dict)
        assert r["b"] == [1, 2, 3] and r["a"] == 1

    def test_unrepairable_raises(self):
        with pytest.raises(LLMOutputParseError):
            parse_json_response("hoàn toàn không phải json")
