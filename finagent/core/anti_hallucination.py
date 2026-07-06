"""Three-tier anti-hallucination system — the thesis's core academic contribution.

Tier 1 — COMPUTATIONAL VERIFICATION
    Every ratio is computed by pure Python BEFORE any LLM runs (see the
    `computation` node). This module re-verifies each stored ratio against its
    own recorded inputs, so a code regression or a tampered value is caught.
    LLMs never do arithmetic in this system.

Tier 2 — SOURCE GROUNDING
    Numbers appearing in LLM-written narrative are extracted and checked
    against the universe of known values (extracted facts + computed ratios).
    Ungrounded numbers are flagged; the Validator agent demands their removal.

Tier 3 — CONSISTENCY CHECKING
    Cross-agent identity and sanity checks (accounting identities, margin
    hierarchy, impossible values).
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional

REL_TOLERANCE = 0.01  # 1 %

# Vietnamese number formats: "1.234,56", "1,234.56", "12,5%", "3.450 tỷ"
_NUMBER_RE = re.compile(r"(?<![\w/])(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)\s*(%|tỷ|tỉ|triệu|nghìn)?")


def parse_vn_number(raw: str) -> Optional[float]:
    """Parse a number written in Vietnamese or English convention."""
    s = raw.strip()
    if not s:
        return None
    if "," in s and "." in s:
        # last separator is the decimal mark
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        # "12,5" decimal vs "1,234" thousands — heuristic on group length
        head, _, tail = s.rpartition(",")
        s = head.replace(",", "") + "." + tail if len(tail) != 3 else s.replace(",", "")
    elif "." in s:
        head, _, tail = s.rpartition(".")
        # VN convention: "1.500" = 1500 (dot = thousands separator when the
        # tail has exactly 3 digits and the head isn't just "0")
        if s.count(".") > 1 or (len(tail) == 3 and head.replace(".", "") not in ("", "0")):
            s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def extract_numeric_claims(text: str) -> list[tuple[float, str]]:
    """Return (value, suffix) pairs for substantive numbers in narrative text.

    Skips years (1900-2100 integers) and trivially small counts, which are
    legitimate without a source.
    """
    claims: list[tuple[float, str]] = []
    for m in _NUMBER_RE.finditer(text):
        value = parse_vn_number(m.group(1))
        if value is None:
            continue
        suffix = (m.group(2) or "").lower()
        if not suffix and value == int(value) and (1900 <= value <= 2100 or value < 100):
            continue  # year / small count / list index
        if suffix == "%":
            claims.append((value, "%"))
        elif suffix in ("tỷ", "tỉ"):
            claims.append((value * 1e9, "VND"))
        elif suffix == "triệu":
            claims.append((value * 1e6, "VND"))
        elif suffix == "nghìn":
            claims.append((value * 1e3, "VND"))
        else:
            claims.append((value, ""))
    return claims


class KnownValueIndex:
    """Universe of legitimate numbers an LLM narrative may cite."""

    def __init__(self) -> None:
        self._values: list[float] = []

    def add(self, value: Optional[float]) -> None:
        if value is None:
            return
        v = float(value)
        variants = {v, abs(v)}
        # scaled representations commonly used in prose
        for scale in (1e3, 1e6, 1e9):
            variants.add(abs(v) / scale)
        # ratio ↔ percent representations
        if abs(v) < 1000:
            variants.add(abs(v) * 100)
            variants.add(abs(v) / 100)
        # rounded forms (prose rounds to 1-2 decimals)
        for var in list(variants):
            variants.add(round(var, 2))
            variants.add(round(var, 1))
            variants.add(round(var))
        self._values.extend(variants)

    def add_from_facts(self, statements: Iterable[dict]) -> None:
        """statements: per-period dicts of FinancialFact dumps."""
        for by_period in statements:
            for facts in (by_period or {}).values():
                for fact in (facts or {}).values():
                    if isinstance(fact, dict):
                        self.add(fact.get("value"))
                        src = fact.get("source") or {}
                        self.add(src.get("raw_value"))

    def add_from_ratios(self, computed_ratios: dict[str, dict]) -> None:
        for ratios in (computed_ratios or {}).values():
            for ratio in (ratios or {}).values():
                if isinstance(ratio, dict):
                    self.add(ratio.get("value"))
                    for iv in (ratio.get("inputs") or {}).values():
                        self.add(iv)
                    self.add(ratio.get("benchmark"))

    def add_from_scores(self, computed_scores: dict[str, Any]) -> None:
        def walk(obj: Any) -> None:
            if isinstance(obj, dict):
                for v in obj.values():
                    walk(v)
            elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
                self.add(float(obj))
        walk(computed_scores or {})

    def contains(self, value: float, rel_tol: float = REL_TOLERANCE) -> bool:
        for known in self._values:
            if known == value:
                return True
            denom = max(abs(known), abs(value), 1e-10)
            if abs(known - value) / denom <= rel_tol:
                return True
        return False


def ground_narrative(text: str, index: KnownValueIndex) -> dict:
    """Tier 2: check every substantive number in `text` against known values."""
    claims = extract_numeric_claims(text)
    ungrounded = [
        {"value": value, "unit": unit}
        for value, unit in claims
        if not index.contains(value)
    ]
    total = len(claims)
    return {
        "total_numeric_claims": total,
        "ungrounded_claims": ungrounded,
        "grounding_rate": 1.0 if total == 0 else 1 - len(ungrounded) / total,
    }


def verify_stored_ratios(computed_ratios: dict[str, dict]) -> list[str]:
    """Tier 1 self-check: recompute key ratios from their recorded inputs."""
    from finagent.calculators.ratio_calculator import safe_div

    RECOMPUTE = {
        "current_ratio": ("total_current_assets", "total_current_liabilities"),
        "roe": ("net_profit", "avg_equity"),
        "roa": ("net_profit", "avg_total_assets"),
        "debt_to_equity": ("total_liabilities", "equity"),
        "net_profit_margin": ("net_profit", "revenue"),
        "gross_profit_margin": ("gross_profit", "revenue"),
        "cfo_to_net_income": ("cfo", "net_profit"),
    }
    mismatches: list[str] = []
    for period, ratios in (computed_ratios or {}).items():
        for name, (num_key, den_key) in RECOMPUTE.items():
            ratio = ratios.get(name)
            if not ratio or ratio.get("value") is None:
                continue
            inputs = ratio.get("inputs") or {}
            expected = safe_div(inputs.get(num_key), inputs.get(den_key))
            if expected is None:
                continue
            stored = ratio["value"]
            denom = max(abs(expected), 1e-10)
            if abs(stored - expected) / denom > REL_TOLERANCE:
                mismatches.append(
                    f"[{period}] {name}: stored={stored:.6g} recomputed={expected:.6g}"
                )
    return mismatches


def sanity_checks(computed_ratios: dict[str, dict],
                  statements_by_period: dict[str, dict]) -> list[str]:
    """Tier 3: impossible-value and identity checks."""
    issues: list[str] = []
    for period, ratios in (computed_ratios or {}).items():
        def val(name: str) -> Optional[float]:
            r = ratios.get(name) or {}
            return r.get("value")

        cr = val("current_ratio")
        if cr is not None and cr < 0:
            issues.append(f"[{period}] Current ratio âm ({cr:.2f}) — impossible, lỗi dữ liệu")
        npm, gpm = val("net_profit_margin"), val("gross_profit_margin")
        if npm is not None and gpm is not None and npm > gpm + REL_TOLERANCE:
            issues.append(f"[{period}] Biên LN ròng ({npm:.2%}) > biên LN gộp ({gpm:.2%}) — bất thường, cần kiểm tra")
        roe = val("roe")
        if roe is not None and abs(roe) > 1.0:
            issues.append(f"[{period}] |ROE| = {roe:.1%} > 100% — rất bất thường, cần giải thích")

    for period, merged in (statements_by_period or {}).items():
        rev = merged.get("revenue")
        if rev is not None and rev < 0:
            issues.append(f"[{period}] Doanh thu thuần âm — không hợp lệ")
        # DuPont identity: ROE ≈ margin × turnover × leverage
        ratios = (computed_ratios or {}).get(period) or {}
        parts = [(ratios.get(k) or {}).get("value")
                 for k in ("dupont_net_margin", "dupont_asset_turnover", "dupont_leverage")]
        roe = (ratios.get("roe") or {}).get("value")
        if roe is not None and all(p is not None for p in parts):
            product = parts[0] * parts[1] * parts[2]
            denom = max(abs(roe), 1e-10)
            if abs(product - roe) / denom > 0.05:  # 5% slack (avg-balance nuances)
                issues.append(
                    f"[{period}] DuPont không khớp: margin×turnover×leverage={product:.4f} vs ROE={roe:.4f}"
                )
    return issues


def compute_claim_confidence(
    claim_type: str,
    evidence_count: int = 0,
    computation_verified: bool = False,
    source_grounded: bool = False,
    benchmark_estimated: bool = False,
) -> float:
    """Per-claim confidence score shown to the reader (design Section 6.2)."""
    base = 0.4 if claim_type == "qualitative" else 0.3
    score = base
    if computation_verified:
        score += 0.3
    if source_grounded:
        score += 0.3
    score += min(0.2, max(0, evidence_count - 1) * 0.1)
    if benchmark_estimated:
        score -= 0.1
    return max(0.0, min(1.0, score))
