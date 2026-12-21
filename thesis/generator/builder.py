"""Збирає пояснювальну записку (.docx) за вимогами методичних вказівок ЛНТУ 2026.

Елементи вмісту (списки кортежів у content_*.py):
  ("h1", "РОЗДІЛ 1\nНАЗВА")      заголовок розділу / структурного елемента (з нової сторінки)
  ("h2", "1.1 Назва")            підрозділ
  ("h3", "2.2.1 Назва")          пункт
  ("p", "текст")                 абзац; **жирний**, [[заповнити]] — жовте виділення
  ("ul", [..])                   перелік з тире
  ("ol", [..])                   нумерований перелік «1)»
  ("fig", "file.png", "Рисунок 2.1 – Назва", width_cm)
  ("table", "Таблиця 2.1 – Назва", [header], [[row], ...], [col widths cm] | None)
  ("code", "Лістинг 2.1 – Назва", "код", "2.1")
  ("pb",)                        розрив сторінки
"""
import re
import sys

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_COLOR_INDEX, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Mm, Pt

FONT = "Times New Roman"
CODE_FONT = "Consolas"


def set_font(run, name=FONT, size=14, bold=None, italic=None):
    run.font.name = name
    run.font.size = Pt(size)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(a), name)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def fmt(p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, indent=1.25, spacing=1.5, before=0, after=0, keep_next=False):
    pf = p.paragraph_format
    pf.alignment = align
    pf.first_line_indent = Cm(indent) if indent else Cm(0)
    pf.left_indent = Cm(0)
    pf.line_spacing = spacing
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.keep_with_next = keep_next
    pf.widow_control = True
    return p


def add_runs(p, text, size=14, bold=False, italic=False, font=FONT):
    """**жирний** і [[заповнити]] (жовте виділення)."""
    tokens = re.split(r"(\*\*.+?\*\*|\[\[.+?\]\])", text)
    for t in tokens:
        if not t:
            continue
        if t.startswith("**"):
            r = p.add_run(t[2:-2])
            set_font(r, font, size, bold=True, italic=italic)
        elif t.startswith("[["):
            r = p.add_run(t[2:-2])
            set_font(r, font, size, bold=bold, italic=italic)
            r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        else:
            r = p.add_run(t)
            set_font(r, font, size, bold=bold, italic=italic)


def para(doc, text="", **kw):
    size = kw.pop("size", 14)
    bold = kw.pop("bold", False)
    italic = kw.pop("italic", False)
    p = fmt(doc.add_paragraph(), **kw)
    if text:
        add_runs(p, text, size=size, bold=bold, italic=italic)
    return p


def empty(doc, spacing=1.5):
    return fmt(doc.add_paragraph(), indent=0, spacing=spacing)


def page_break(doc):
    p = doc.add_paragraph()
    fmt(p, indent=0)
    p.add_run().add_break(WD_BREAK.PAGE)


def bottom_border(p):
    ppr = p._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    b = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", "000000")):
        b.set(qn(k), v)
    bdr.append(b)
    ppr.append(bdr)


def heading(doc, text, level):
    style = doc.styles[f"Heading {level}"]
    p = doc.add_paragraph(style=style)
    if level == 1:
        fmt(p, align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, after=0, keep_next=True)
        p.paragraph_format.page_break_before = True
        lines = text.split("\n")
        for i, line in enumerate(lines):
            r = p.add_run(line if text.startswith("Додаток") else line.upper())
            set_font(r, size=14, bold=True)
            r.font.color.rgb = None
            if i < len(lines) - 1:
                r.add_break()
        empty(doc)
    else:
        if level == 2:
            empty(doc)
        fmt(p, align=WD_ALIGN_PARAGRAPH.LEFT, indent=1.25, keep_next=True)
        r = p.add_run(text)
        set_font(r, size=14, bold=True)
        if level == 2:
            empty(doc)
    return p


def figure(doc, path, caption, width_cm=16):
    empty(doc)
    p = fmt(doc.add_paragraph(), align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, spacing=1.0, keep_next=True)
    p.add_run().add_picture(path, width=Cm(width_cm))
    c = fmt(doc.add_paragraph(), align=WD_ALIGN_PARAGRAPH.CENTER, indent=0)
    add_runs(c, caption)
    empty(doc)


def set_cell_borders(table):
    tbl = table._tbl
    tblPr = tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        for k, v in (("w:val", "single"), ("w:sz", "4"), ("w:space", "0"), ("w:color", "000000")):
            e.set(qn(k), v)
        borders.append(e)
    tblPr.append(borders)


def table(doc, caption, header, rows, widths=None):
    if caption:
        c = fmt(doc.add_paragraph(), align=WD_ALIGN_PARAGRAPH.LEFT, indent=1.25, keep_next=True)
        add_runs(c, caption)
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_cell_borders(t)
    t.autofit = False
    if not widths:
        widths = [16.8 / len(header)] * len(header)
    for j, w in enumerate(widths):
        t.columns[j].width = Cm(w)
    for i, row in enumerate([header] + rows):
        for j, val in enumerate(row):
            cell = t.cell(i, j)
            cell.text = ""
            p = cell.paragraphs[0]
            fmt(p, align=WD_ALIGN_PARAGRAPH.CENTER if i == 0 else WD_ALIGN_PARAGRAPH.LEFT, indent=0, spacing=1.0)
            add_runs(p, str(val), size=12, bold=(i == 0))
            if widths:
                cell.width = Cm(widths[j])
    # повторювати шапку на кожній сторінці
    trPr = t.rows[0]._tr.get_or_add_trPr()
    h = OxmlElement("w:tblHeader")
    h.set(qn("w:val"), "true")
    trPr.append(h)
    empty(doc)


def listing(doc, caption, code, number):
    empty(doc)
    c = fmt(doc.add_paragraph(), align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, keep_next=True)
    add_runs(c, caption)
    bottom_border(c)
    lines = code.strip("\n").split("\n")
    for i, line in enumerate(lines):
        p = fmt(doc.add_paragraph(), align=WD_ALIGN_PARAGRAPH.LEFT, indent=0, spacing=1.0)
        p.paragraph_format.keep_together = True
        r = p.add_run(line if line else " ")
        set_font(r, CODE_FONT, 12)
        if i == len(lines) - 1:
            bottom_border(p)
    e = fmt(doc.add_paragraph(), align=WD_ALIGN_PARAGRAPH.CENTER, indent=0)
    add_runs(e, f"Кінець лістингу {number}")
    empty(doc)


def equation(doc, text, number):
    from docx.enum.text import WD_TAB_ALIGNMENT
    empty(doc)
    p = fmt(doc.add_paragraph(), align=WD_ALIGN_PARAGRAPH.LEFT, indent=0)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(8.5), WD_TAB_ALIGNMENT.CENTER)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(17), WD_TAB_ALIGNMENT.RIGHT)
    r = p.add_run("\t")
    set_font(r)
    add_runs(p, text, italic=True)
    r = p.add_run(f"\t({number})")
    set_font(r)
    empty(doc)


def bullets(doc, items, numbered=False):
    for i, it in enumerate(items):
        prefix = f"{i + 1}) " if numbered else "– "
        para(doc, prefix + it)


def toc(doc):
    p = fmt(doc.add_paragraph(), indent=0)
    r = p.add_run()
    for tag, text in (("begin", None), (None, 'TOC \\o "1-2" \\h \\z \\u'), ("separate", None)):
        if tag:
            f = OxmlElement("w:fldChar")
            f.set(qn("w:fldCharType"), tag)
            if tag == "begin":
                f.set(qn("w:dirty"), "true")
            r._r.append(f)
        else:
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = text
            r._r.append(it)
    r2 = p.add_run("Зміст оновлюється у Word: клацніть тут і натисніть F9 (або «Оновити таблицю»).")
    set_font(r2, size=14)
    r3 = p.add_run()
    f = OxmlElement("w:fldChar")
    f.set(qn("w:fldCharType"), "end")
    r3._r.append(f)


def page_number_header(section):
    section.different_first_page_header_footer = True
    hp = section.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = hp.add_run()
    for tag, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if tag:
            f = OxmlElement("w:fldChar")
            f.set(qn("w:fldCharType"), tag)
            r._r.append(f)
        else:
            it = OxmlElement("w:instrText")
            it.text = text
            r._r.append(it)
    set_font(r, size=12)


def setup(doc):
    s = doc.sections[0]
    s.page_width, s.page_height = Mm(210), Mm(297)
    s.left_margin, s.right_margin = Mm(30), Mm(10)
    s.top_margin, s.bottom_margin = Mm(20), Mm(20)
    s.header_distance, s.footer_distance = Mm(10), Mm(10)
    page_number_header(s)
    st = doc.styles["Normal"]
    st.font.name = FONT
    st.font.size = Pt(14)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    st.paragraph_format.line_spacing = 1.5
    st.paragraph_format.space_after = Pt(0)
    for lvl in (1, 2, 3):
        hs = doc.styles[f"Heading {lvl}"]
        hs.font.name = FONT
        hs.font.size = Pt(14)
        hs.font.bold = True
        hs.font.italic = False
        hs.font.color.rgb = None
        rpr = hs.element.get_or_add_rPr()
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rpr.insert(0, rf)
        for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            rf.set(qn(a), FONT)
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
            if rf.get(qn(a)) is not None:
                del rf.attrib[qn(a)]
        hs.paragraph_format.space_before = Pt(0)
        hs.paragraph_format.space_after = Pt(0)
    # Word оновить поле змісту при відкритті
    upd = OxmlElement("w:updateFields")
    upd.set(qn("w:val"), "true")
    doc.settings.element.append(upd)


def render(doc, items, figdir):
    for it in items:
        kind = it[0]
        if kind == "h1":
            heading(doc, it[1], 1)
        elif kind == "h2":
            heading(doc, it[1], 2)
        elif kind == "h3":
            heading(doc, it[1], 3)
        elif kind == "p":
            para(doc, it[1])
        elif kind == "ul":
            bullets(doc, it[1])
        elif kind == "ol":
            bullets(doc, it[1], numbered=True)
        elif kind == "fig":
            path = it[1] if it[1].startswith("/") else f"{figdir}/{it[1]}"
            figure(doc, path, it[2], it[3] if len(it) > 3 else 16)
        elif kind == "table":
            table(doc, it[1], it[2], it[3], it[4] if len(it) > 4 else None)
        elif kind == "code":
            listing(doc, it[1], it[2], it[3])
        elif kind == "apptitle":
            page_break(doc)
            for _ in range(12):
                empty(doc)
            p = doc.add_paragraph(style=doc.styles["Heading 1"])
            fmt(p, align=WD_ALIGN_PARAGRAPH.CENTER, indent=0)
            set_font(p.add_run("ДОДАТКИ"), size=14, bold=True)
        elif kind == "eq":
            equation(doc, it[1], it[2])
        elif kind == "pb":
            page_break(doc)
        elif kind == "raw":
            it[1](doc)
        else:
            raise ValueError(kind)
