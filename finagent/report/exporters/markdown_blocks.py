"""Shared light-weight markdown block parser for the PDF/DOCX exporters.

Handles the subset our generator emits: #..#### headings, bullet lists,
pipe tables, blockquotes, bold/italic inline, plain paragraphs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Block:
    kind: str                      # heading | paragraph | bullet | table | quote
    text: str = ""
    level: int = 0                 # heading level
    rows: list[list[str]] = field(default_factory=list)


_TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:\-|]+\|?\s*$")


def parse_markdown_blocks(markdown: str) -> list[Block]:
    blocks: list[Block] = []
    lines = markdown.splitlines()
    i = 0
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            blocks.append(Block("paragraph", " ".join(paragraph).strip()))
            paragraph.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
        elif stripped.startswith("#"):
            flush_paragraph()
            level = len(stripped) - len(stripped.lstrip("#"))
            blocks.append(Block("heading", stripped.lstrip("#").strip(), level=level))
        elif stripped.startswith(("- ", "* ", "+ ")) or re.match(r"^\d+\.\s", stripped):
            flush_paragraph()
            text = re.sub(r"^(\-|\*|\+|\d+\.)\s+", "", stripped)
            blocks.append(Block("bullet", text))
        elif stripped.startswith(">"):
            flush_paragraph()
            blocks.append(Block("quote", stripped.lstrip("> ").strip()))
        elif stripped.startswith("|") and "|" in stripped[1:]:
            flush_paragraph()
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row_line = lines[i].strip()
                if not _TABLE_SEP_RE.match(row_line):
                    cells = [c.strip() for c in row_line.strip("|").split("|")]
                    rows.append(cells)
                i += 1
            if rows:
                width = max(len(r) for r in rows)
                rows = [r + [""] * (width - len(r)) for r in rows]
                blocks.append(Block("table", rows=rows))
            continue
        else:
            paragraph.append(stripped)
        i += 1
    flush_paragraph()
    return blocks


def strip_inline(text: str) -> str:
    """Remove inline markdown markers for plain-text targets."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"\*(.+?)\*", r"\1", text)
    text = re.sub(r"`(.+?)`", r"\1", text)
    return text


def inline_to_reportlab(text: str) -> str:
    """Markdown inline → reportlab Paragraph mini-HTML (with escaping)."""
    text = (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
    text = re.sub(r"`(.+?)`", r"<font face='Courier'>\1</font>", text)
    return text
