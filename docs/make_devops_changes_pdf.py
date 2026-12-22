"""Build docs/devops_changes.pdf from docs/devops_changes.md, so the text exists only once.

Usage (from the project root):  uv run --with reportlab python docs/make_devops_changes_pdf.py
Reads the Markdown used in that file: headings, paragraphs, lists, tables, **bold**, `code` and <links>. A comment
<!-- diagram: name --> is replaced by the drawing of that name; the Mermaid block after it is for GitHub only.
"""
import re
from pathlib import Path

from make_deployment_pdf import (AMBER_BG, BLUE_BG, BODY, CELL, CELL_B, GREEN, GREEN_BG, GREY, GREY_BG, H1, H2, NAVY,
                                 RED, RED_BG, SUB, TITLE, WIDTH, arrow, box, label)
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import CondPageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

SOURCE = Path(__file__).resolve().parent / "devops_changes.md"
OUT = SOURCE.with_suffix(".pdf")
AMBER = colors.HexColor("#B26A00")

TOP = ParagraphStyle("Top", parent=H1, spaceBefore=14, spaceAfter=5)
H3 = ParagraphStyle("H3", parent=H2, fontSize=11, spaceBefore=7, spaceAfter=3)
ITEM = ParagraphStyle("Item", parent=BODY, leftIndent=16, bulletIndent=3, bulletFontSize=BODY.fontSize, spaceAfter=2.5)


def flow_with_check(steps, good, bad, check_at):
    """Boxes from left to right; at `check_at` the path splits into `good` (goes on) and `bad` (box below)."""
    gap = 13
    w = (WIDTH - gap * (len(steps) - 1)) / len(steps)
    d = Drawing(WIDTH, 142)
    d.hAlign = "CENTER"
    for i, lines in enumerate(steps):
        x = i * (w + gap)
        fill, stroke = ((AMBER_BG, AMBER) if i == check_at else (GREEN_BG, GREEN) if i > check_at else
                        (GREY_BG, GREY) if i == 0 else (BLUE_BG, NAVY))
        box(d, x, 78, w, 56, lines, fill=fill, stroke=stroke, size=7.6)
        if i:
            arrow(d, x - gap, 106, x, 106, color=GREEN if i > check_at else NAVY)
    middle = check_at * (w + gap) + w / 2
    box(d, middle - 105, 8, 210, 40, bad, fill=RED_BG, stroke=RED, size=7.8)
    arrow(d, middle, 78, middle, 48, color=RED)
    label(d, middle + 5, 60, "no", color=RED, anchor="start", bold=True)
    label(d, middle + w / 2 + gap / 2, 137, good, color=GREEN, bold=True)
    return d


DIAGRAMS = {
    "monthly": lambda: flow_with_check(
        [["Start", "every month", "or by button"], ["Download", "register, parking,", "OpenStreetMap"],
         ["Rebuild", "and score all", "candidate sites"], ["Check", "all checks", "passed?"],
         ["Update", "database and", "website"], ["Report", "message to", "the team"]],
        "yes", ["Old data stays online", "the team gets a message about the failure"], check_at=3),
    "code": lambda: flow_with_check(
        [["Pull request", "from a branch"], ["Test", "automatic,", "works today"], ["Merge", "after approval"],
         ["Build", "finished image"], ["Start", "new version", "answers?"], ["Online", "new version"]],
        "yes", ["Return to the previous version", "visitors keep a working website"], check_at=4),
}


def inline(text: str) -> str:
    """Markdown inside a line -> reportlab markup."""
    text = re.sub(r"<(https?://[^>]+)>", r"[[\1]]", text)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\[\[(.+?)\]\]", r'<link href="\1" color="#1F5FA8">\1</link>', text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return re.sub(r"`(.+?)`", r'<font face="Courier">\1</font>', text)


def table(rows: list[list[str]]) -> Table:
    """Column widths follow the text length, but every column fits its longest word."""
    columns = list(zip(*rows))
    plain = [[re.sub(r"[*`]", "", cell) for cell in column] for column in columns]
    smallest = [max(stringWidth(word, "Helvetica-Bold", CELL.fontSize) for cell in column for word in cell.split() or [""])
                + 14 for column in plain]
    weight = [max(len(cell) for cell in column) ** 0.7 for column in plain]
    spare = WIDTH - sum(smallest)
    if spare < 0:
        raise ValueError(f"table does not fit on the page: {rows[0]}")
    widths = [low + spare * share / sum(weight) for low, share in zip(smallest, weight)]
    cells = [[Paragraph(inline(cell), CELL_B if number == 0 else CELL) for cell in row] for number, row in enumerate(rows)]
    result = Table(cells, colWidths=widths, repeatRows=1, spaceBefore=3, spaceAfter=7)
    result.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C8CFD8")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, 0), BLUE_BG), ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]))
    return result


def story(markdown: str) -> list:
    out = []
    for block in re.split(r"\n\s*\n", markdown.strip()):
        diagram = re.match(r"<!-- diagram: (\w+) -->", block)
        heading = re.match(r"(#+) (.+)", block)
        if diagram:
            out += [Spacer(1, 4), DIAGRAMS[diagram[1]](), Spacer(1, 4)]
        elif heading and len(heading[1]) == 1:
            out += [Paragraph(inline(heading[2]), TITLE)]
        elif heading:
            level2 = len(heading[1]) == 2
            out += [CondPageBreak(4.5 * cm if level2 else 3.5 * cm), Paragraph(inline(heading[2]), TOP if level2 else H3)]
        elif block.startswith("|"):
            rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in block.splitlines()]
            out.append(table([rows[0], *rows[2:]]))
        elif re.match(r"(- |\d+\. )", block):
            for item in re.split(r"\n(?=- |\d+\. )", block):
                bullet, text = item.split(" ", 1)
                out.append(Paragraph(inline(" ".join(text.split())), ITEM, bulletText="\u2022" if bullet == "-" else bullet))
            out.append(Spacer(1, 4))
        else:
            first_line = len(out) == 1  # date and project under the title
            out.append(Paragraph(inline(" ".join(block.split())), SUB if first_line else BODY))
            if first_line:
                out.append(Spacer(1, 8))
    return out


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(GREY)
    canvas.drawString(2 * cm, 1.2 * cm, "Charging site recommender, Baden-Württemberg - automation and hosting")
    canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"page {doc.page}")
    canvas.restoreState()


if __name__ == "__main__":
    SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.7 * cm,
                      bottomMargin=1.9 * cm, title="Automation and hosting: what we changed and why",
                      author="Arun, Marko, Roland").build(story(SOURCE.read_text(encoding="utf-8")), onFirstPage=footer,
                                                          onLaterPages=footer)
    print(f"Saved {OUT}")
