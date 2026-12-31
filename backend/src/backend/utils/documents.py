"""Turns resume text into a designed Word file.

Simple text rules:  # name   ## section   ### project or job   - bullet   anything else is a paragraph
"""

import re
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph

NAVY, TEAL, GRAY, BLACK = "1F3A5F", "2A7F86", "5B6573", "222222"
FONT = "Arial"


def is_hebrew(text: str) -> bool:
    return len(re.findall(r"[א-ת]", text)) > len(re.findall(r"[A-Za-z]", text)) / 2


def _flag(parent: BaseOxmlElement, name: str, **attributes: str) -> None:
    element = OxmlElement(name)
    for key, value in attributes.items():
        element.set(qn(f"w:{key}"), value)
    parent.append(element)


def _write(paragraph: Paragraph, text: str, rtl: bool, size: float, color: str, bold: bool = False) -> None:
    # Hebrew and English parts become separate runs, so mixed lines keep the right order.
    parts = re.split(r"([A-Za-z][A-Za-z0-9+#./@&'\- ]*[A-Za-z0-9+#]|[A-Za-z])", text) if rtl else [text]
    for index, part in enumerate(parts):
        if not part:
            continue
        run = paragraph.add_run(part)
        run.font.name, run.font.size, run.bold = FONT, Pt(size), bold
        run.font.color.rgb = RGBColor.from_string(color)
        properties = run._element.get_or_add_rPr()
        properties.rFonts.set(qn("w:cs"), FONT)
        if bold:
            _flag(properties, "w:bCs")
        _flag(properties, "w:szCs", val=str(int(size * 2)))
        if rtl and index % 2 == 0:
            _flag(properties, "w:rtl")


def save_resume(text: str, path: Path) -> None:
    rtl = is_hebrew(text)
    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2)
    section.top_margin = section.bottom_margin = Cm(1.6)
    after_name = False
    for line in (raw.strip().replace("**", "") for raw in text.splitlines()):
        if not line:
            continue
        paragraph = document.add_paragraph(style="List Bullet" if line.startswith("- ") else None)
        space = paragraph.paragraph_format
        space.space_before, space.space_after, space.line_spacing = Pt(0), Pt(3), 1.1
        if rtl:
            paragraph._p.get_or_add_pPr().insert_element_before(
                OxmlElement("w:bidi"), "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind", "w:jc", "w:rPr")
        if line.startswith("# "):
            _write(paragraph, line[2:], rtl, 24, NAVY, bold=True)
            space.space_after, after_name = Pt(0), True
            continue
        if line.startswith("## "):
            _write(paragraph, line[3:], rtl, 13, NAVY, bold=True)
            space.space_before, space.space_after, space.keep_with_next = Pt(11), Pt(5), True
            borders = OxmlElement("w:pBdr")
            _flag(borders, "w:bottom", val="single", sz="8", space="2", color=TEAL)
            paragraph._p.get_or_add_pPr().insert_element_before(
                borders, "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:bidi", "w:spacing", "w:ind", "w:jc", "w:rPr")
        elif line.startswith("### "):
            _write(paragraph, line[4:], rtl, 11.5, TEAL, bold=True)
            space.space_before, space.keep_with_next = Pt(6), True
        elif line.startswith("- "):
            _write(paragraph, line[2:], rtl, 11, BLACK)
        else:
            _write(paragraph, line, rtl, 11, GRAY if after_name else BLACK)
        after_name = after_name and not line.startswith("## ")
    document.save(path)


def read_document(path: Path) -> str:
    """Text of a .docx, .md or .txt file."""
    if path.suffix.lower() == ".docx":
        return "\n".join(p.text for p in Document(str(path)).paragraphs)
    if path.suffix.lower() in {".md", ".txt"}:
        return path.read_text(encoding="utf-8-sig")
    raise ValueError("Only .docx, .md and .txt files are supported")
