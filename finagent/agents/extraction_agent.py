"""Extraction Agent — PDF/Excel BCTC → normalized FinancialFact dicts.

Strategy (deterministic-first, per design Section 4.1):
1. Parse tables with the document processor.
2. Map every parsed row onto the canonical schema via LineMatcher
   (code match → fuzzy label match). Attach a SourceReference to every value.
3. Only if too few required fields were found, fall back to LLM extraction
   over the raw text (strict JSON, "null not 0", no guessing).
4. Balance-sheet identity check + quality score.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from loguru import logger

from finagent.agents.base_agent import BaseAgent
from finagent.core.financial_schema import ALL_SCHEMAS, REQUIRED_FIELDS, balance_check
from finagent.core.state import AgentOutput, FinAgentState, FinancialFact, SourceReference
from finagent.data.document_processor import RawDocument, process_document
from finagent.data.line_matcher import LineMatcher

EXTRACTION_SYSTEM_PROMPT = """
Bạn là chuyên gia trích xuất dữ liệu báo cáo tài chính Việt Nam.

QUY TẮC TUYỆT ĐỐI:
1. CHỈ trích xuất số liệu CÓ TRONG tài liệu. KHÔNG suy đoán, KHÔNG tự điền.
2. Không tìm thấy chỉ tiêu → null. TUYỆT ĐỐI KHÔNG đặt 0 thay cho thiếu.
3. Số âm ký hiệu bằng ngoặc đơn: (123) nghĩa là -123.
4. Giữ nguyên đơn vị gốc trong tài liệu, ghi rõ vào trường "unit_multiplier"
   (đồng=1, nghìn=1000, triệu=1000000, tỷ=1000000000).
5. Mỗi số liệu ghi kèm số trang (nếu biết) và tên dòng gốc.

OUTPUT: JSON đúng schema sau, không thêm text ngoài JSON:
{
  "unit_multiplier": 1000000,
  "periods": ["2022", "2023"],
  "balance_sheet": {"2023": {"<field>": {"value": 123, "page": 5, "line": "tên dòng gốc"}}},
  "income_statement": {...},
  "cash_flow": {...},
  "issues": ["mô tả vấn đề gặp phải"]
}
Trong đó <field> phải thuộc danh sách chuẩn: {field_list}
"""


class ExtractionAgent(BaseAgent):
    name = "extraction"
    temperature = 0.0
    max_tokens = 8192

    def __init__(self, llm=None) -> None:
        super().__init__(llm)
        self.matcher = LineMatcher()

    async def _run(self, state: FinAgentState, output: AgentOutput) -> None:
        documents = state.get("raw_documents") or []
        if not documents:
            raise ValueError("Không có tài liệu đầu vào")

        statements: dict[str, dict[str, dict[str, dict]]] = {
            "balance_sheet": {}, "income_statement": {}, "cash_flow": {},
        }
        issues: list[str] = []
        notes_text_parts: list[str] = []

        for doc_info in documents:
            path = doc_info.get("path")
            output.reasoning_chain.append(f"Đọc tài liệu: {doc_info.get('name', path)}")
            raw = process_document(path)
            issues.extend(f"[{raw.name}] {i}" for i in raw.issues)

            mapped = self._deterministic_map(raw, statements)
            output.reasoning_chain.append(
                f"[{raw.name}] table_quality={raw.table_quality:.2f}, "
                f"map được {mapped} dòng vào schema chuẩn")

            notes_text_parts.append(self._collect_notes_text(raw))

            if mapped < 5 and raw.full_text.strip():
                output.reasoning_chain.append(
                    f"[{raw.name}] quá ít dòng map được → dùng LLM extraction fallback")
                await self._llm_fallback(raw, statements, issues, output)

        periods = self._collect_periods(statements)
        if not periods:
            raise ValueError(
                "Không xác định được kỳ báo cáo nào từ tài liệu — kiểm tra lại file đầu vào")

        quality, quality_notes = self._quality_score(statements, periods)
        issues.extend(quality_notes)
        output.reasoning_chain.append(
            f"Các kỳ: {periods}; extraction_quality={quality:.2f}")

        output.data = {
            "balance_sheet": statements["balance_sheet"],
            "income_statement": statements["income_statement"],
            "cash_flow_statement": statements["cash_flow"],
            "notes_text": "\n\n".join(p for p in notes_text_parts if p)[:20000],
            "periods": periods,
            "extraction_quality": quality,
            "extraction_issues": issues,
        }
        output.confidence_score = quality
        if quality < 0.5:
            output.status = "partial"

    # ------------------------------------------------------------------
    def _deterministic_map(
        self, raw: RawDocument,
        statements: dict[str, dict[str, dict[str, dict]]],
    ) -> int:
        period_labels = self._resolve_period_labels(raw)
        mapped = 0
        for line in raw.lines:
            match = self.matcher.match(line.label, code=line.code,
                                       statement=line.section_hint)
            if not match:
                continue
            stmt, field, score = match
            if stmt not in statements:
                continue
            for idx, value in enumerate(line.values[:len(period_labels)]):
                if value is None:
                    continue
                period = period_labels[idx]
                bucket = statements[stmt].setdefault(period, {})
                # first (highest-confidence) mapping wins; codes beat fuzzy labels
                if field in bucket and bucket[field].get("_match_score", 0) >= score:
                    continue
                fact = FinancialFact(
                    name=field,
                    value=value * raw.unit_multiplier,
                    unit="VND",
                    period=period,
                    source=SourceReference(
                        document_name=raw.name,
                        page_number=line.page,
                        section=self._section_label(stmt),
                        line_item=line.label,
                        code=line.code,
                        raw_value=value,
                        unit=f"x{raw.unit_multiplier:g}",
                    ),
                    confidence=score / 100.0,
                ).model_dump()
                fact["_match_score"] = score
                bucket[field] = fact
                mapped += 1
        return mapped

    def _resolve_period_labels(self, raw: RawDocument) -> list[str]:
        """BCTC columns run newest→oldest left-to-right; keep as parsed."""
        if raw.period_columns:
            return raw.period_columns
        return ["current", "previous", "previous_2"]

    @staticmethod
    def _section_label(stmt: str) -> str:
        return {
            "balance_sheet": "Bảng cân đối kế toán",
            "income_statement": "Báo cáo kết quả kinh doanh",
            "cash_flow": "Báo cáo lưu chuyển tiền tệ",
        }.get(stmt, stmt)

    @staticmethod
    def _collect_notes_text(raw: RawDocument) -> str:
        """Pages that look like thuyết minh — input for the Sentiment Agent."""
        parts = []
        for page, text in sorted(raw.text_by_page.items()):
            if text and "thuyết minh" in text.lower():
                parts.append(f"[{raw.name} tr.{page}]\n{text}")
        return "\n\n".join(parts)

    # ------------------------------------------------------------------
    async def _llm_fallback(
        self, raw: RawDocument,
        statements: dict[str, dict[str, dict[str, dict]]],
        issues: list[str], output: AgentOutput,
    ) -> None:
        field_list = ", ".join(
            f for schema in ("balance_sheet", "income_statement", "cash_flow")
            for f in ALL_SCHEMAS[schema]
        )
        system = EXTRACTION_SYSTEM_PROMPT.replace("{field_list}", field_list)
        text = raw.full_text[:45000]
        try:
            parsed = await self.ask_json(
                f"Tài liệu ({raw.name}):\n\n{text}\n\nExtract JSON:", system, output)
        except Exception as exc:
            issues.append(f"[{raw.name}] LLM extraction thất bại: {exc}")
            return

        multiplier = float(parsed.get("unit_multiplier") or raw.unit_multiplier or 1.0)
        for stmt_key, stmt_name in [("balance_sheet", "balance_sheet"),
                                    ("income_statement", "income_statement"),
                                    ("cash_flow", "cash_flow")]:
            for period, fields in (parsed.get(stmt_key) or {}).items():
                bucket = statements[stmt_name].setdefault(str(period), {})
                for field, item in (fields or {}).items():
                    if field not in ALL_SCHEMAS[stmt_name] or not isinstance(item, dict):
                        continue
                    value = item.get("value")
                    if value is None or field in bucket:
                        continue
                    fact = FinancialFact(
                        name=field,
                        value=float(value) * multiplier,
                        unit="VND",
                        period=str(period),
                        source=SourceReference(
                            document_name=raw.name,
                            page_number=item.get("page"),
                            section=self._section_label(stmt_name),
                            line_item=str(item.get("line", "")),
                            raw_value=float(value),
                            unit=f"x{multiplier:g}",
                        ),
                        confidence=0.75,  # LLM-extracted: lower than table-parsed
                    ).model_dump()
                    fact["_match_score"] = 75.0
                    bucket[field] = fact
        issues.extend(str(i) for i in (parsed.get("issues") or []))

    # ------------------------------------------------------------------
    @staticmethod
    def _collect_periods(statements: dict) -> list[str]:
        periods: set[str] = set()
        for stmt in statements.values():
            periods.update(stmt.keys())
        # sort year-like labels numerically oldest→newest, others last
        def key(p: str) -> tuple[int, str]:
            m = re.search(r"(20\d{2})", p)
            return (int(m.group(1)) if m else 9999, p)
        return sorted(periods, key=key)

    @staticmethod
    def _quality_score(statements: dict, periods: list[str]) -> tuple[float, list[str]]:
        notes: list[str] = []
        latest = periods[-1]
        found = 0
        for stmt, field in REQUIRED_FIELDS:
            key = "cash_flow" if stmt == "cash_flow" else stmt
            bucket = statements.get(key, {}).get(latest, {})
            if bucket.get(field, {}).get("value") is not None:
                found += 1
            else:
                notes.append(f"Thiếu chỉ tiêu bắt buộc [{latest}]: {field}")
        score = found / len(REQUIRED_FIELDS) if REQUIRED_FIELDS else 0.0

        for period in periods:
            bs = {f: (v or {}).get("value")
                  for f, v in statements.get("balance_sheet", {}).get(period, {}).items()}
            balanced, gap = balance_check(bs)
            if bs.get("total_assets") is not None and not balanced:
                notes.append(
                    f"[{period}] CĐKT không cân bằng (lệch {gap:.1%}): "
                    "Tổng TS ≠ Nợ + Vốn CSH")
                score -= 0.1
        return max(0.0, min(1.0, score)), notes
