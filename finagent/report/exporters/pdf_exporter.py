"""Markdown report → PDF via ReportLab.

Vietnamese text needs a Unicode TTF — we register the first available font
from a candidate list (Windows ships Arial/Times with full Vietnamese glyphs).
"""

from __future__ import annotations

from pathlib import Path

from loguru import logger
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from finagent.report.exporters.markdown_blocks import (
    inline_to_reportlab, parse_markdown_blocks, strip_inline,
)

_FONT_CANDIDATES = [
    ("FinAgentFont", r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
    ("FinAgentFont", r"C:\Windows\Fonts\times.ttf", r"C:\Windows\Fonts\timesbd.ttf"),
    ("FinAgentFont", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]

_registered: dict[str, str] = {}


def _ensure_fonts() -> tuple[str, str]:
    if _registered:
        return _registered["regular"], _registered["bold"]
    for name, regular, bold in _FONT_CANDIDATES:
        if Path(regular).exists():
            try:
                pdfmetrics.registerFont(TTFont(name, regular))
                bold_name = name + "-Bold"
                if Path(bold).exists():
                    pdfmetrics.registerFont(TTFont(bold_name, bold))
                else:
                    bold_name = name
                _registered.update({"regular": name, "bold": bold_name})
                return name, bold_name
            except Exception as exc:
                logger.warning(f"Font registration failed for {regular}: {exc}")
    logger.warning("Không tìm thấy font Unicode — PDF có thể lỗi dấu tiếng Việt")
    _registered.update({"regular": "Helvetica", "bold": "Helvetica-Bold"})
    return "Helvetica", "Helvetica-Bold"


def export_pdf(markdown: str, output_path: str | Path) -> Path:
    regular, bold = _ensure_fonts()
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    styles = {
        1: ParagraphStyle("h1", fontName=bold, fontSize=17, leading=22,
                          spaceBefore=12, spaceAfter=8),
        2: ParagraphStyle("h2", fontName=bold, fontSize=14, leading=18,
                          spaceBefore=10, spaceAfter=6),
        3: ParagraphStyle("h3", fontName=bold, fontSize=12, leading=15,
                          spaceBefore=8, spaceAfter=4),
        4: ParagraphStyle("h4", fontName=bold, fontSize=11, leading=14,
                          spaceBefore=6, spaceAfter=3),
    }
    body = ParagraphStyle("body", fontName=regular, fontSize=10, leading=14,
                          spaceAfter=5)
    bullet = ParagraphStyle("bullet", parent=body, leftIndent=8 * mm,
                            bulletIndent=3 * mm)
    quote = ParagraphStyle("quote", parent=body, leftIndent=6 * mm,
                           textColor=colors.HexColor("#555555"),
                           borderPadding=4)
    cell_style = ParagraphStyle("cell", fontName=regular, fontSize=8, leading=10)
    cell_bold = ParagraphStyle("cellb", parent=cell_style, fontName=bold)

    story = []
    for block in parse_markdown_blocks(markdown):
        if block.kind == "heading":
            style = styles.get(min(block.level, 4), styles[4])
            story.append(Paragraph(inline_to_reportlab(block.text), style))
        elif block.kind == "paragraph":
            story.append(Paragraph(inline_to_reportlab(block.text), body))
        elif block.kind == "bullet":
            story.append(Paragraph(inline_to_reportlab(block.text), bullet,
                                   bulletText="•"))
        elif block.kind == "quote":
            story.append(Paragraph(inline_to_reportlab(block.text), quote))
        elif block.kind == "table" and block.rows:
            data = [[Paragraph(inline_to_reportlab(strip_inline(c)),
                               cell_bold if r == 0 else cell_style)
                     for c in row]
                    for r, row in enumerate(block.rows)]
            table = Table(data, repeatRows=1, hAlign="LEFT")
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a3a5c")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cccccc")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1),
                 [colors.white, colors.HexColor("#f4f7fa")]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(Spacer(1, 3))
            story.append(table)
            story.append(Spacer(1, 5))

    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=16 * mm, bottomMargin=16 * mm,
        title="FinAgent Report",
    )
    doc.build(story)
    return output_path
