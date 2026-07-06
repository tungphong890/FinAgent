"""Maps raw Vietnamese BCTC line labels onto canonical schema fields.

Two-stage strategy (deterministic, auditable — no embeddings needed):
1. Exact match on the TT200 line code ("Mã số" column) — most reliable.
2. Fuzzy match on the diacritic-normalized Vietnamese label (rapidfuzz).

A match below MIN_SCORE returns None: an unmapped line is better than a
wrongly mapped one (it will lower extraction_quality and be flagged).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

from rapidfuzz import fuzz

from finagent.core.financial_schema import ALL_SCHEMAS

MIN_SCORE = 87.0

_PREFIX_RE = re.compile(
    r"^\s*(?:[IVX]+|[A-DĐ]|\d+(?:\.\d+)*)\s*[\.\)\-–:]\s*", re.IGNORECASE
)


def normalize_label(label: str) -> str:
    """Lowercase, strip diacritics, drop 'I.' / '1.' / 'A -' style prefixes."""
    s = _PREFIX_RE.sub("", label.strip())
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.replace("đ", "d").replace("Đ", "D")
    s = re.sub(r"[^a-z0-9 ]", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


class LineMatcher:
    def __init__(self, statement: Optional[str] = None) -> None:
        """statement: restrict to one schema ('balance_sheet' | 'income_statement'
        | 'cash_flow') or None for all."""
        self._by_code: dict[tuple[str, str], str] = {}
        self._aliases: list[tuple[str, str, str]] = []  # (normalized_alias, stmt, field)
        schemas = (
            {statement: ALL_SCHEMAS[statement]} if statement else ALL_SCHEMAS
        )
        for stmt, schema in schemas.items():
            for field, spec in schema.items():
                code = spec.get("code")
                if code:
                    self._by_code[(stmt, code)] = field
                for alias in spec.get("vi_names", []):
                    self._aliases.append((normalize_label(alias), stmt, field))

    def match_code(self, code: str, statement: str) -> Optional[str]:
        return self._by_code.get((statement, code.strip().lstrip("0") or "0")) \
            or self._by_code.get((statement, code.strip()))

    def match_label(self, label: str, statement: Optional[str] = None) -> Optional[tuple[str, str, float]]:
        """Returns (statement, field, score) or None."""
        norm = normalize_label(label)
        if not norm:
            return None
        best: Optional[tuple[str, str, float]] = None
        for alias, stmt, field in self._aliases:
            if statement and stmt != statement:
                continue
            score = fuzz.token_sort_ratio(norm, alias)
            # exact containment of a long alias is a strong signal
            if alias and (alias == norm):
                score = 100.0
            if best is None or score > best[2]:
                best = (stmt, field, score)
        if best and best[2] >= MIN_SCORE:
            return best
        return None

    def match(self, label: str, code: Optional[str] = None,
              statement: Optional[str] = None) -> Optional[tuple[str, str, float]]:
        """Code match wins; falls back to fuzzy label match."""
        if code and statement:
            field = self.match_code(code, statement)
            if field:
                return (statement, field, 100.0)
        if code and not statement:
            for stmt in ("balance_sheet", "income_statement", "cash_flow"):
                field = self.match_code(code, stmt)
                if field:
                    return (stmt, field, 100.0)
        return self.match_label(label, statement)
