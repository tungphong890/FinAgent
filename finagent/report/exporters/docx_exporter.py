"""Markdown report → Word (.docx) via python-docx."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Pt

from finagent.report.exporters.markdown_blocks import parse_markdown_blocks, strip_inline


def _add_runs(paragraph, text: str) -> None:
    """Render **bold** segments as bold runs."""
    import re
    pos = 0
    for m in re.finditer(r"\*\*(.+?)\*\*", text):
        if m.start() > pos:
            paragraph.add_run(strip_inline(text[pos:m.start()]))
        run = paragraph.add_run(m.group(1))
        run.bold = True
        pos = m.end()
    if pos < len(text):
        paragraph.add_run(strip_inline(text[pos:]))


def export_docx(markdown: str, output_path: str | Path) -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(11)

    for block in parse_markdown_blocks(markdown):
        if block.kind == "heading":
            doc.add_heading(strip_inline(block.text), level=min(block.level, 4))
        elif block.kind == "paragraph":
            _add_runs(doc.add_paragraph(), block.text)
        elif block.kind == "bullet":
            _add_runs(doc.add_paragraph(style="List Bullet"), block.text)
        elif block.kind == "quote":
            _add_runs(doc.add_paragraph(style="Intense Quote"), block.text)
        elif block.kind == "table" and block.rows:
            table = doc.add_table(rows=len(block.rows), cols=len(block.rows[0]))
            table.style = "Light Grid Accent 1"
            table.alignment = WD_TABLE_ALIGNMENT.LEFT
            for r, row in enumerate(block.rows):
                for c, cell_text in enumerate(row):
                    cell = table.cell(r, c)
                    cell.text = ""
                    p = cell.paragraphs[0]
                    _add_runs(p, cell_text)
                    if r == 0:
                        for run in p.runs:
                            run.bold = True

    doc.save(str(output_path))
    return output_path
