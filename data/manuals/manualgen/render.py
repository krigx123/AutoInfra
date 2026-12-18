"""ReportLab renderer for model.Document (layout only; no technical content lives here).

Typography: Bitstream Vera (shipped with ReportLab, embedded as a subset, so the PDFs are
searchable and look the same on every machine). Body 9.6/13.4 pt, headings in Vera Bold.
Every page carries a running header (document title, code) and a footer (provenance note,
page x of y). Headings feed the table of contents and the PDF outline.
"""
from __future__ import annotations

import math
import os
from typing import List

import reportlab
from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepTogether, NextPageTemplate,
                                PageBreak, PageTemplate, Paragraph, Spacer, Table as RLTable, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

from . import model as m

# ---------------------------------------------------------------- fonts and palette

_FONT_DIR = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
_REGISTERED = False


def _register_fonts() -> None:
    global _REGISTERED
    if _REGISTERED:
        return
    for name, fn in (("Vera", "Vera.ttf"), ("Vera-Bold", "VeraBd.ttf"),
                     ("Vera-Italic", "VeraIt.ttf"), ("Vera-BoldItalic", "VeraBI.ttf")):
        pdfmetrics.registerFont(TTFont(name, os.path.join(_FONT_DIR, fn)))
    pdfmetrics.registerFontFamily("Vera", normal="Vera", bold="Vera-Bold", italic="Vera-Italic",
                                  boldItalic="Vera-BoldItalic")
    _REGISTERED = True


INK = colors.HexColor("#1d2327")
MUTED = colors.HexColor("#5b6670")
RULE = colors.HexColor("#b9c2c9")
HEAD_FILL = colors.HexColor("#e7ecef")
ACCENT = colors.HexColor("#1f4e79")
CALLOUT = {
    "warning": (colors.HexColor("#b3261e"), colors.HexColor("#fbeceb"), "WARNING"),
    "caution": (colors.HexColor("#9a6700"), colors.HexColor("#fdf5e3"), "CAUTION"),
    "note": (ACCENT, colors.HexColor("#eaf1f8"), "NOTE"),
    "unverified": (colors.HexColor("#6b4c9a"), colors.HexColor("#f2eef8"), "UNVERIFIED"),
    "illustrative": (colors.HexColor("#3d6b4f"), colors.HexColor("#ecf4ef"), "ILLUSTRATIVE"),
}

PAGE_W, PAGE_H = A4
MARGIN_X = 20 * mm
MARGIN_TOP = 24 * mm
MARGIN_BOTTOM = 22 * mm
TEXT_W = PAGE_W - 2 * MARGIN_X


def _styles():
    base = dict(fontName="Vera", fontSize=9.6, leading=13.4, textColor=INK, alignment=TA_LEFT)
    return {
        "body": ParagraphStyle("body", spaceAfter=5, **base),
        "cell": ParagraphStyle("cell", **{**base, "fontSize": 8.4, "leading": 10.8}),
        "cellh": ParagraphStyle("cellh", **{**base, "fontName": "Vera-Bold", "fontSize": 8.4, "leading": 10.8}),
        "bullet": ParagraphStyle("bullet", leftIndent=14, bulletIndent=3, spaceAfter=2.5, **base),
        "h1": ParagraphStyle("h1", fontName="Vera-Bold", fontSize=14, leading=18, textColor=ACCENT,
                             spaceBefore=10, spaceAfter=6),
        "h2": ParagraphStyle("h2", fontName="Vera-Bold", fontSize=11, leading=14.5, textColor=INK,
                             spaceBefore=8, spaceAfter=4),
        "h3": ParagraphStyle("h3", fontName="Vera-Bold", fontSize=10, leading=13, textColor=INK,
                             spaceBefore=6, spaceAfter=3),
        "caption": ParagraphStyle("caption", **{**base, "fontName": "Vera-Italic", "fontSize": 8,
                                                "leading": 10.5, "textColor": MUTED}),
        "formula": ParagraphStyle("formula", **{**base, "fontName": "Vera-Italic", "leftIndent": 18,
                                                "spaceAfter": 1}),
        "cover_title": ParagraphStyle("cover_title", fontName="Vera-Bold", fontSize=22, leading=27, textColor=INK),
        "cover_sub": ParagraphStyle("cover_sub", fontName="Vera", fontSize=12, leading=16, textColor=MUTED),
        "cover_meta": ParagraphStyle("cover_meta", fontName="Vera", fontSize=9.5, leading=14, textColor=INK),
        "toc_title": ParagraphStyle("toc_title", fontName="Vera-Bold", fontSize=14, leading=18, textColor=ACCENT,
                                    spaceAfter=10),
        "toc1": ParagraphStyle("toc1", fontName="Vera-Bold", fontSize=9.6, leading=12.6, leftIndent=0),
        "toc2": ParagraphStyle("toc2", fontName="Vera", fontSize=9, leading=11.4, leftIndent=16),
    }


# ---------------------------------------------------------------- document template

class _Heading(Paragraph):
    """A heading paragraph that knows its TOC level and outline key."""

    def __init__(self, text, style, level, key):
        super().__init__(text, style)
        self.toc_level = level
        self.outline_key = key


class _DocTemplate(BaseDocTemplate):
    def __init__(self, filename, doc: m.Document, **kw):
        super().__init__(filename, pagesize=A4, leftMargin=MARGIN_X, rightMargin=MARGIN_X,
                         topMargin=MARGIN_TOP, bottomMargin=MARGIN_BOTTOM,
                         title=f"{doc.title} ({doc.code})", author="AutoInfra project (compiled reference)",
                         subject=doc.subtitle, keywords=doc.keywords, creator="AutoInfra manualgen", **kw)
        self.model_doc = doc
        frame = Frame(MARGIN_X, MARGIN_BOTTOM, TEXT_W, PAGE_H - MARGIN_TOP - MARGIN_BOTTOM, id="body",
                      leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates([
            PageTemplate("cover", [frame], onPage=self._cover_page),
            PageTemplate("body", [frame], onPage=self._body_page),
        ])

    def afterFlowable(self, flowable):
        if isinstance(flowable, _Heading):
            text = flowable.getPlainText()
            self.notify("TOCEntry", (flowable.toc_level, text, self.page, flowable.outline_key))
            self.canv.bookmarkPage(flowable.outline_key)
            self.canv.addOutlineEntry(text, flowable.outline_key, level=flowable.toc_level, closed=True)

    # Cover: footer only.
    def _cover_page(self, canv, _doc):
        self._footer(canv)

    def _body_page(self, canv, _doc):
        d = self.model_doc
        canv.saveState()
        canv.setFont("Vera", 7.6)
        canv.setFillColor(MUTED)
        y = PAGE_H - 13 * mm
        canv.drawString(MARGIN_X, y, d.title)
        canv.drawRightString(PAGE_W - MARGIN_X, y, f"{d.code}  Rev. {d.revision}")
        canv.setStrokeColor(RULE)
        canv.setLineWidth(0.5)
        canv.line(MARGIN_X, y - 2.5 * mm, PAGE_W - MARGIN_X, y - 2.5 * mm)
        canv.restoreState()
        self._footer(canv)

    def _footer(self, canv):
        canv.saveState()
        canv.setStrokeColor(RULE)
        canv.setLineWidth(0.5)
        y = 13 * mm
        canv.line(MARGIN_X, y + 4 * mm, PAGE_W - MARGIN_X, y + 4 * mm)
        canv.setFont("Vera", 7.2)
        canv.setFillColor(MUTED)
        canv.drawString(MARGIN_X, y, self.model_doc.footer_note)
        canv.drawRightString(PAGE_W - MARGIN_X, y, f"Page {canv.getPageNumber()} of {{TOTAL}}")
        canv.restoreState()


def _page_count_canvas():
    """Canvas that replaces {TOTAL} after the last page is known (two-pass via saved states)."""
    from reportlab.pdfgen import canvas

    class NumberedCanvas(canvas.Canvas):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._pending_total = []
            self._startPage()

        def drawRightString(self, x, y, text, *a, **kw):
            if "{TOTAL}" in text:
                self._pending_total = getattr(self, "_pending_total", []) + [(x, y, text)]
                return None
            return super().drawRightString(x, y, text, *a, **kw)

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                pending = state.pop("_pending_total", [])
                self.__dict__.update(state)
                self._pending_total = []
                self.setFont("Vera", 7.2)
                self.setFillColor(MUTED)
                for x, y, text in pending:
                    canvas.Canvas.drawRightString(self, x, y, text.replace("{TOTAL}", str(total)))
                super().showPage()
            super().save()

    return NumberedCanvas


# ---------------------------------------------------------------- diagrams

def _label(d, x, y, text, size=7.4, anchor="start", color=INK, font="Vera"):
    d.add(String(x, y, text, fontName=font, fontSize=size, fillColor=color, textAnchor=anchor))


def bearing_cross_section(width=TEXT_W, height=200, rollers=16, **_):
    """Front view of a double-row spherical roller bearing (schematic, not to scale)."""
    d = Drawing(width, height)
    cx, cy = width * 0.36, height / 2
    r_out, r_out_in, r_in_out, r_bore = 88, 72, 46, 32
    d.add(Circle(cx, cy, r_out, fillColor=colors.HexColor("#d6dde2"), strokeColor=INK, strokeWidth=0.8))
    d.add(Circle(cx, cy, r_out_in, fillColor=colors.white, strokeColor=INK, strokeWidth=0.6))
    d.add(Circle(cx, cy, (r_out_in + r_in_out) / 2, fillColor=None, strokeColor=MUTED, strokeWidth=0.6,
                 strokeDashArray=[2, 2]))
    rr = (r_out_in - r_in_out) / 2 - 1.5
    rp = (r_out_in + r_in_out) / 2
    for i in range(rollers):
        a = 2 * math.pi * i / rollers
        d.add(Circle(cx + rp * math.cos(a), cy + rp * math.sin(a), rr, fillColor=colors.HexColor("#8fa3b1"),
                     strokeColor=INK, strokeWidth=0.5))
    d.add(Circle(cx, cy, r_in_out, fillColor=colors.HexColor("#d6dde2"), strokeColor=INK, strokeWidth=0.6))
    d.add(Circle(cx, cy, r_bore, fillColor=colors.white, strokeColor=INK, strokeWidth=0.8))
    # leader lines and labels
    lx = width * 0.66
    items = [
        ("Outer ring (stationary in the housing)", (cx + 0.72 * r_out, cy + 0.69 * r_out), height - 26),
        ("Rolling element (one row of rollers shown)", (cx + rp * math.cos(0.4), cy + rp * math.sin(0.4)), height - 62),
        ("Cage (separates and guides the rollers)", (cx + rp * math.cos(-0.2), cy + rp * math.sin(-0.2)), height - 98),
        ("Inner ring (rotates with the shaft)", (cx + 0.8 * r_in_out, cy - 0.6 * r_in_out), height - 134),
        ("Bore (shaft or adapter sleeve seat)", (cx, cy - r_bore + 6), height - 170),
    ]
    for text, (px, py), ty in items:
        d.add(Line(px, py, lx - 4, ty + 3, strokeColor=MUTED, strokeWidth=0.5))
        d.add(Circle(px, py, 1.4, fillColor=INK, strokeColor=None))
        _label(d, lx, ty, text)
    _label(d, cx, 6, "Schematic front view, not to scale", 7, "middle", MUTED, "Vera-Italic")
    return d


def iso_zone_chart(width=TEXT_W, height=150, rows=(), max_v=12.0, **_):
    """Horizontal zone bars; rows = [(label, b_ab, b_bc, b_cd)] in mm/s."""
    d = Drawing(width, height)
    x0, x1 = 150, width - 10
    scale = (x1 - x0) / max_v
    fills = [colors.HexColor("#cfe3d4"), colors.HexColor("#e6efc9"), colors.HexColor("#f6e2b8"),
             colors.HexColor("#f2c4bf")]
    bar_h, gap = 18, 10
    top = height - 22
    for i, (label, ab, bc, cd) in enumerate(rows):
        y = top - i * (bar_h + gap) - bar_h
        edges = [0.0, ab, bc, cd, max_v]
        for z in range(4):
            d.add(Rect(x0 + edges[z] * scale, y, (edges[z + 1] - edges[z]) * scale, bar_h,
                       fillColor=fills[z], strokeColor=colors.white, strokeWidth=1))
            _label(d, x0 + (edges[z] + edges[z + 1]) / 2 * scale, y + 6, "ABCD"[z], 7.5, "middle", INK, "Vera-Bold")
        for v in (ab, bc, cd):
            _label(d, x0 + v * scale, y + bar_h + 2, f"{v:g}", 6.8, "middle", MUTED)
        _label(d, x0 - 6, y + 6, label, 7.6, "end")
    axis_y = top - len(rows) * (bar_h + gap) + 2
    d.add(Line(x0, axis_y, x1, axis_y, strokeColor=MUTED, strokeWidth=0.5))
    for v in range(0, int(max_v) + 1, 2):
        d.add(Line(x0 + v * scale, axis_y, x0 + v * scale, axis_y - 3, strokeColor=MUTED, strokeWidth=0.5))
        _label(d, x0 + v * scale, axis_y - 11, str(v), 6.8, "middle", MUTED)
    _label(d, (x0 + x1) / 2, axis_y - 22, "Broadband RMS velocity, mm/s", 7.2, "middle", MUTED)
    return d


def signal_metrics(width=TEXT_W, height=170, **_):
    """Synthetic impulsive waveform with RMS, peak and peak-to-peak marked (illustrative)."""
    import random

    rnd = random.Random(7)
    n = 400
    sig = []
    for i in range(n):
        v = rnd.gauss(0, 0.18)
        k = i % 80
        if k < 10:
            v += 1.6 * math.exp(-k / 2.2) * math.sin(2 * math.pi * k / 4.0)
        sig.append(v)
    rms = math.sqrt(sum(v * v for v in sig) / n)
    pk = max(abs(v) for v in sig)
    hi, lo = max(sig), min(sig)
    d = Drawing(width, height)
    x0, x1, y0, y1 = 40, width - 120, 20, height - 14
    yc = (y0 + y1) / 2
    ys = (y1 - y0) / 2 / (pk * 1.08)
    pts = []
    for i, v in enumerate(sig):
        pts += [x0 + (x1 - x0) * i / (n - 1), yc + v * ys]
    d.add(Line(x0, yc, x1, yc, strokeColor=RULE, strokeWidth=0.5))
    d.add(PolyLine(pts, strokeColor=ACCENT, strokeWidth=0.55))
    for val, text, dash in ((rms, "+RMS", [3, 2]), (-rms, "-RMS", [3, 2]), (hi, "positive peak", [1, 2]),
                            (lo, "negative peak", [1, 2])):
        y = yc + val * ys
        d.add(Line(x0, y, x1, y, strokeColor=MUTED, strokeWidth=0.6, strokeDashArray=dash))
        _label(d, x1 + 6, y - 2.5, text, 7)
    xa = x1 + 86
    d.add(Line(xa, yc + lo * ys, xa, yc + hi * ys, strokeColor=INK, strokeWidth=0.7))
    _label(d, xa - 3, yc - 2.5, "p-p", 7, "end")
    _label(d, x0, 4, "Synthetic illustrative signal (periodic impacts in noise), not measured data", 7, "start",
           MUTED, "Vera-Italic")
    return d


def measurement_directions(width=TEXT_W, height=150, **_):
    """Bearing housing with horizontal, vertical and axial measurement directions."""
    d = Drawing(width, height)
    cx, cy = width * 0.32, height * 0.5
    d.add(Rect(cx - 55, cy - 40, 110, 70, fillColor=colors.HexColor("#d6dde2"), strokeColor=INK, strokeWidth=0.7))
    d.add(Rect(cx - 75, cy - 48, 150, 10, fillColor=colors.HexColor("#b7c3cb"), strokeColor=INK, strokeWidth=0.6))
    d.add(Circle(cx, cy - 2, 24, fillColor=colors.white, strokeColor=INK, strokeWidth=0.7))
    d.add(Circle(cx, cy - 2, 9, fillColor=colors.HexColor("#8fa3b1"), strokeColor=INK, strokeWidth=0.6))

    def arrow(x0, y0, x1, y1, text, tx, ty):
        d.add(Line(x0, y0, x1, y1, strokeColor=colors.HexColor("#b3261e"), strokeWidth=1.2))
        ang = math.atan2(y1 - y0, x1 - x0)
        h = 6
        d.add(Polygon([x1, y1, x1 - h * math.cos(ang - 0.4), y1 - h * math.sin(ang - 0.4),
                       x1 - h * math.cos(ang + 0.4), y1 - h * math.sin(ang + 0.4)],
                      fillColor=colors.HexColor("#b3261e"), strokeColor=None))
        _label(d, tx, ty, text, 7.4)

    arrow(cx + 55, cy - 2, cx + 95, cy - 2, "H  horizontal radial", cx + 100, cy - 5)
    arrow(cx, cy + 30, cx, cy + 62, "V  vertical radial", cx + 6, cy + 60)
    arrow(cx - 30, cy - 2, cx - 70, cy + 22, "A  axial (along the shaft)", cx - 150, cy + 30)
    _label(d, cx, 6, "Schematic: measure on the bearing housing, as close to the load zone as practical",
           7, "middle", MUTED, "Vera-Italic")
    return d


def workflow(width=TEXT_W, height=70, steps=(), **_):
    """Left-to-right chain of boxes."""
    d = Drawing(width, height)
    n = max(1, len(steps))
    gap = 12
    bw = (width - gap * (n - 1)) / n
    for i, text in enumerate(steps):
        x = i * (bw + gap)
        d.add(Rect(x, 14, bw, 40, fillColor=colors.HexColor("#eaf1f8"), strokeColor=ACCENT, strokeWidth=0.7))
        words, lines, cur = text.split(), [], ""
        for w in words:
            if pdfmetrics.stringWidth((cur + " " + w).strip(), "Vera", 7.2) > bw - 8:
                lines.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        lines.append(cur)
        for j, ln in enumerate(lines[:3]):
            _label(d, x + bw / 2, 40 - j * 9 + (len(lines[:3]) - 1) * 4, ln, 7.2, "middle")
        if i < n - 1:
            d.add(Line(x + bw, 34, x + bw + gap, 34, strokeColor=ACCENT, strokeWidth=0.8))
    return d


DIAGRAMS = {
    "bearing_cross_section": bearing_cross_section,
    "iso_zone_chart": iso_zone_chart,
    "signal_metrics": signal_metrics,
    "measurement_directions": measurement_directions,
    "workflow": workflow,
}


# ---------------------------------------------------------------- blocks

class _DrawingFlowable(Flowable):
    def __init__(self, drawing):
        super().__init__()
        self.drawing = drawing
        self.width, self.height = drawing.width, drawing.height

    def wrap(self, *_):
        return self.width, self.height

    def draw(self):
        from reportlab.graphics import renderPDF

        renderPDF.draw(self.drawing, self.canv, 0, 0)


def _table(block: m.Table, st) -> List[Flowable]:
    n = len(block.header)
    widths = block.widths or [1.0 / n] * n
    data = [[Paragraph(h, st["cellh"]) for h in block.header]]
    data += [[Paragraph(str(c), st["cell"]) for c in row] for row in block.rows]
    t = RLTable(data, colWidths=[w * TEXT_W for w in widths], repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_FILL),
        ("GRID", (0, 0), (-1, -1), 0.45, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]))
    out: List[Flowable] = [Spacer(1, 2), t]
    if block.caption:
        out += [Spacer(1, 2), Paragraph(block.caption, st["caption"])]
    out.append(Spacer(1, 6))
    return out


def _callout(block: m.Callout, st) -> List[Flowable]:
    edge, fill, word = CALLOUT.get(block.kind, CALLOUT["note"])
    p = Paragraph(f"<b>{word}: {block.title}.</b> {block.text}", st["body"])
    t = RLTable([[p]], colWidths=[TEXT_W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), fill),
        ("LINEBEFORE", (0, 0), (0, -1), 3, edge),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))
    return [Spacer(1, 2), t, Spacer(1, 7)]


def _block(block, st) -> List[Flowable]:
    if isinstance(block, m.P):
        return [Paragraph(block.text, st["body"])]
    if isinstance(block, m.Bullets):
        out = []
        for i, item in enumerate(block.items, 1):
            out.append(Paragraph(item, st["bullet"], bulletText=f"{i}." if block.ordered else "•"))
        return out + [Spacer(1, 4)]
    if isinstance(block, m.Table):
        return _table(block, st)
    if isinstance(block, m.Callout):
        return _callout(block, st)
    if isinstance(block, m.Formula):
        out = [Paragraph(line, st["formula"]) for line in block.lines]
        if block.where:
            out.append(Paragraph(block.where, st["caption"]))
        return out + [Spacer(1, 6)]
    if isinstance(block, m.Figure):
        drawing = DIAGRAMS[block.name](**block.args)
        return [KeepTogether([_DrawingFlowable(drawing), Spacer(1, 3), Paragraph(block.caption, st["caption"]),
                              Spacer(1, 8)])]
    raise TypeError(f"unknown block {type(block).__name__}")


def _section(sec: m.Section, st, depth: int, counter: List[int]) -> List[Flowable]:
    counter[0] += 1
    key = f"s{counter[0]}"
    style = st["h1"] if depth == 0 else st["h2"] if depth == 1 else st["h3"]
    head = _Heading(f"{sec.number} {sec.title}", style, min(depth, 1), key)
    body: List[Flowable] = []
    for b in sec.blocks:
        body += _block(b, st)
    out: List[Flowable] = []
    if depth == 0:
        out.append(CondPageBreak(60 * mm))
    # keep a heading with its first block so it never ends a page alone
    first = body[:1]
    out.append(KeepTogether([head] + first))
    out += body[1:]
    for sub in sec.subsections:
        out += _section(sub, st, depth + 1, counter)
    return out


# ---------------------------------------------------------------- document

def build_pdf(doc: m.Document, path: str) -> str:
    _register_fonts()
    st = _styles()
    story: List[Flowable] = []

    # Cover. The first lines double as machine-readable metadata for rag.chunker.
    story += [Spacer(1, 34 * mm), Paragraph(doc.title, st["cover_title"]), Spacer(1, 6),
              Paragraph(doc.subtitle, st["cover_sub"]), Spacer(1, 18 * mm)]
    meta = [("DOCUMENT CODE", doc.code), ("REVISION", doc.revision), ("DOCUMENT TYPE", doc.document_type),
            ("EQUIPMENT TYPE", doc.equipment_type), ("ISSUED", doc.issued)]
    story += [Paragraph(f"{k}: {v}", st["cover_meta"]) for k, v in meta]
    story += [Spacer(1, 14 * mm)]
    story += _callout(m.Callout("caution", "About this document", doc.disclaimer), st)
    story += [NextPageTemplate("body"), PageBreak()]

    toc = TableOfContents(dotsMinLevel=0)
    toc.levelStyles = [st["toc1"], st["toc2"]]
    story += [Paragraph("Contents", st["toc_title"]), toc, PageBreak()]

    counter = [0]
    for sec in doc.sections:
        story += _section(sec, st, 0, counter)

    n = len(doc.sections)
    gloss = m.Section(str(n + 1), "Glossary", [m.Table(("Term", "Meaning"), doc.glossary, (0.24, 0.76))])
    refs = m.Section(str(n + 2), "References", [m.Bullets([f"[{i}] {r}" for i, r in enumerate(doc.references, 1)])])
    story += _section(gloss, st, 0, counter) + _section(refs, st, 0, counter)

    tmpl = _DocTemplate(path, doc)
    tmpl.multiBuild(story, canvasmaker=_page_count_canvas())
    return path
