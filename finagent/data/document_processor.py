"""BCTC document processing — PDF (pdfplumber → PyMuPDF fallback) and Excel.

Output contract: a `RawDocument` holding
- `lines`: every table row as {label, code, values, page/sheet, section_hint}
- `text_by_page`: full text (LLM-extraction fallback + notes analysis)
- `unit_multiplier`: detected from headers like "Đơn vị tính: triệu đồng"

Deterministic table parsing is always attempted first; the LLM path (in the
Extraction Agent) is only used when table quality is too low. Vietnamese
conventions handled: negatives in parentheses, dot thousand-separators,
"Mã số" code column, multi-year columns.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from loguru import logger

from finagent.core.anti_hallucination import parse_vn_number
from finagent.core.exceptions import DocumentError
from finagent.core.financial_schema import UNIT_MULTIPLIERS

_CODE_RE = re.compile(r"^\s*0?\d{1,3}\s*$")
_YEAR_RE = re.compile(r"(20\d{2})")
_UNIT_RE = re.compile(
    r"đơn\s*vị(?:\s*tính)?\s*[:\-]?\s*(đồng|vnd|nghìn đồng|ngàn đồng|triệu đồng|tỷ đồng|tỉ đồng)",
    re.IGNORECASE,
)

SECTION_HINTS = {
    "balance_sheet": ["bảng cân đối kế toán", "cân đối kế toán", "tình hình tài chính"],
    "income_statement": ["kết quả hoạt động kinh doanh", "kết quả kinh doanh", "báo cáo kqkd"],
    "cash_flow": ["lưu chuyển tiền tệ", "luu chuyen tien te"],
    "notes": ["thuyết minh"],
}


@dataclass
class RawLine:
    label: str
    code: Optional[str]
    values: list[Optional[float]]      # one entry per detected period column
    page: Optional[int] = None
    sheet: Optional[str] = None
    section_hint: Optional[str] = None


@dataclass
class RawDocument:
    name: str
    kind: str                          # pdf | excel
    lines: list[RawLine] = field(default_factory=list)
    text_by_page: dict[int, str] = field(default_factory=dict)
    period_columns: list[str] = field(default_factory=list)   # e.g. ["2023", "2022"]
    unit_multiplier: float = 1.0
    table_quality: float = 0.0         # 0-1: share of rows parsed cleanly
    issues: list[str] = field(default_factory=list)

    path: Optional[str] = None         # source path (needed for OCR rendering)

    @property
    def full_text(self) -> str:
        return "\n".join(self.text_by_page[k] for k in sorted(self.text_by_page))

    @property
    def is_scanned(self) -> bool:
        """Heuristic: an image/scanned PDF yields almost no extractable text."""
        if self.kind != "pdf":
            return False
        chars = len(self.full_text.strip())
        pages = max(1, len(self.text_by_page))
        return not self.lines and (chars / pages) < 80


def parse_cell_number(cell: object) -> Optional[float]:
    """Parse one table cell: '(1.234.567)' → -1234567; '' → None."""
    if cell is None:
        return None
    if isinstance(cell, (int, float)):
        return float(cell)
    s = str(cell).strip()
    if not s or s in {"-", "–", "—"}:
        return None
    negative = s.startswith("(") and s.endswith(")")
    s = s.strip("()").strip()
    value = parse_vn_number(s)
    if value is None:
        return None
    return -value if negative else value


def detect_unit(text: str) -> float:
    m = _UNIT_RE.search(text or "")
    if m:
        return UNIT_MULTIPLIERS.get(m.group(1).lower(), 1.0)
    return 1.0


def detect_section(text: str) -> Optional[str]:
    lower = (text or "").lower()
    for section, hints in SECTION_HINTS.items():
        if any(h in lower for h in hints):
            return section
    return None


def _parse_table_rows(
    table: list[list], page: Optional[int], sheet: Optional[str],
    section_hint: Optional[str],
) -> tuple[list[RawLine], list[str], int, int]:
    """Returns (lines, period_labels, parsed_rows, total_rows)."""
    lines: list[RawLine] = []
    periods: list[str] = []
    parsed = total = 0

    for row in table:
        if not row:
            continue
        cells = ["" if c is None else str(c).strip() for c in row]
        joined = " ".join(cells)
        # header row: harvest period labels (years / dates)
        years = _YEAR_RE.findall(joined)
        numeric_cells = [parse_cell_number(c) for c in row]
        numbers = [v for v in numeric_cells if v is not None]
        if years and not any(abs(n) > 2100 for n in numbers):
            if len(years) >= 1 and not periods:
                periods = years
            continue
        # data row: label + optional code + numeric values
        label = cells[0]
        if not label or len(label) < 3:
            continue
        total += 1
        code = None
        for c in cells[1:3]:
            if _CODE_RE.match(c):
                code = c.strip()
                break
        values = [v for i, v in enumerate(numeric_cells)
                  if v is not None and i > 0 and not (code and cells[i] == code)]
        if not values:
            continue
        parsed += 1
        lines.append(RawLine(label=label, code=code, values=values,
                             page=page, sheet=sheet, section_hint=section_hint))
    return lines, periods, parsed, total


def process_pdf(pdf_path: str | Path) -> RawDocument:
    import pdfplumber

    path = Path(pdf_path)
    doc = RawDocument(name=path.name, kind="pdf", path=str(path))
    parsed_rows = total_rows = 0
    current_section: Optional[str] = None

    try:
        with pdfplumber.open(path) as pdf:
            for page_num, page in enumerate(pdf.pages, 1):
                text = page.extract_text() or ""
                doc.text_by_page[page_num] = text
                section = detect_section(text) or current_section
                current_section = section
                if doc.unit_multiplier == 1.0:
                    doc.unit_multiplier = detect_unit(text)
                for table in page.extract_tables() or []:
                    lines, periods, p, t = _parse_table_rows(
                        table, page_num, None, section)
                    doc.lines.extend(lines)
                    if periods and len(periods) > len(doc.period_columns):
                        doc.period_columns = periods
                    parsed_rows += p
                    total_rows += t
    except Exception as exc:
        logger.warning(f"pdfplumber failed on {path.name}: {exc}; trying PyMuPDF")
        _pymupdf_fallback(path, doc)

    if not doc.text_by_page:
        _pymupdf_fallback(path, doc)

    doc.table_quality = parsed_rows / total_rows if total_rows else 0.0
    if doc.is_scanned:
        # Not an error: the extraction agent will OCR this via Gemini vision.
        doc.issues.append("PDF không có text (scan/ảnh) — sẽ dùng OCR (Gemini vision)")
    elif not doc.lines and not doc.full_text.strip():
        raise DocumentError(f"{path.name}: không đọc được nội dung")
    return doc


def _pymupdf_fallback(path: Path, doc: RawDocument) -> None:
    try:
        import fitz  # PyMuPDF
        with fitz.open(path) as pdf:
            for page_num, page in enumerate(pdf, 1):
                if page_num not in doc.text_by_page or not doc.text_by_page[page_num]:
                    doc.text_by_page[page_num] = page.get_text()
        doc.issues.append("Dùng PyMuPDF fallback cho text extraction")
    except Exception as exc:
        doc.issues.append(f"PyMuPDF fallback thất bại: {exc}")


def render_pdf_pages(pdf_path: str | Path, max_pages: int = 12,
                     dpi: int = 150) -> list[bytes]:
    """Render PDF pages to PNG bytes for OCR (Gemini vision).

    Capped at max_pages to bound cost; BCTC core statements are early pages.
    """
    import fitz  # PyMuPDF

    images: list[bytes] = []
    zoom = dpi / 72.0
    matrix = fitz.Matrix(zoom, zoom)
    with fitz.open(pdf_path) as pdf:
        for page in pdf[:max_pages]:
            pix = page.get_pixmap(matrix=matrix)
            images.append(pix.tobytes("png"))
    return images


def process_excel(excel_path: str | Path) -> RawDocument:
    import openpyxl

    path = Path(excel_path)
    doc = RawDocument(name=path.name, kind="excel", path=str(path))
    parsed_rows = total_rows = 0
    try:
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    except Exception as exc:
        raise DocumentError(f"{path.name}: không mở được file Excel ({exc})") from exc

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = [[cell for cell in row] for row in ws.iter_rows(values_only=True)]
        header_text = " ".join(
            str(c) for row in rows[:10] for c in row if c is not None)
        section = detect_section(sheet_name) or detect_section(header_text)
        if doc.unit_multiplier == 1.0:
            doc.unit_multiplier = detect_unit(header_text)
        lines, periods, p, t = _parse_table_rows(rows, None, sheet_name, section)
        doc.lines.extend(lines)
        if periods and len(periods) > len(doc.period_columns):
            doc.period_columns = periods
        parsed_rows += p
        total_rows += t
        doc.text_by_page[len(doc.text_by_page) + 1] = header_text
    wb.close()

    doc.table_quality = parsed_rows / total_rows if total_rows else 0.0
    return doc


def process_document(file_path: str | Path) -> RawDocument:
    path = Path(file_path)
    if not path.exists():
        raise DocumentError(f"File không tồn tại: {path}")
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return process_pdf(path)
    if suffix in (".xlsx", ".xls", ".xlsm"):
        return process_excel(path)
    raise DocumentError(f"Định dạng không hỗ trợ: {suffix} (chỉ nhận PDF/Excel)")
