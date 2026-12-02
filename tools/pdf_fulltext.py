"""Make the "Full text" section of an article page from its published PDF.

Use this for older articles whose final Word file is lost (with the Word file, use tools/fulltext.py).

    python tools/pdf_fulltext.py 202503 "C:/path/Mycoasia202503.pdf"
    python tools/pdf_fulltext.py 202004 "C:/path/MycoAsia202004.pdf" --supp "C:/path/MycoAsia202004Supplementary.pdf"

--supp (repeatable) adds a "Supplementary material" section with the figures of a supplementary PDF
(one per page, captioned "Figure S1 ..." / "Table S1 ...").

Needs: pip install pymupdf pillow

Made for the MycoAsia PDF layout (one column, 12 pt body text, header with the logo and footer
with the page number). Text becomes paragraphs and headings; each figure is cut out of the page as
a picture; each table becomes an HTML table when it reads cleanly, otherwise a picture of the table.
Writes data/fulltext/<id>.html and assets/fulltext/<id>/*.webp, then run: python build.py
Always look at the result: PDF extraction is never perfect.
"""
import html
import io
import os
import re
import sys

import pymupdf
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DPI = 200
MAX_W = 1600
SKIP = {"abstract", "references", "reference", "literature cited"}
NAMED_H2 = re.compile(r"^(abstract|introduction|materials? and methods|methods|results|discussion|results and discussion|"
                      r"conclusions?|outlook|acknowledge?ments?|references|funding( sources)?|conflicts? of interest|"
                      r"competing interests?|declaration of .*|data availability.*|authors?[’']? contributions?|"
                      r"supplementary (material|data|information)|checklist( of .*)?|taxonomy)$", re.I)
FIGCAP = re.compile(r"^(Figs?\.?|Figures?)\s*\d+[A-Za-z]?(\s*[-–—.:|]|\s+(?=[A-Z(]))")
TABCAP = re.compile(r"^Table\s*\d+[A-Za-z]?\s*[-–—.:]?\s+[A-Z(]")


def slug(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:60] or "section"


def plain(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


# characters of the Symbol font that some PDFs store in the private-use area (U+F0xx)
SYMBOL = {0x61: "α", 0x62: "β", 0x63: "χ", 0x64: "δ", 0x65: "ε", 0x67: "γ", 0x6C: "λ", 0x6D: "µ", 0x70: "π", 0x73: "σ",
          0x74: "τ", 0x44: "Δ", 0x53: "Σ", 0x2D: "−", 0x2B: "+", 0x3D: "=", 0x3C: "<", 0x3E: ">", 0xA3: "≤", 0xB3: "≥",
          0xB0: "°", 0xB1: "±", 0xB4: "×", 0xB7: "•", 0xB8: "÷", 0xBB: "≈", 0xAE: "→", 0xA5: "∞", 0xD7: "·", 0x7E: "~"}
SYMBOL_TR = {0xF000 + k: v for k, v in SYMBOL.items()}


def span_html(spans):
    """Spans of one line (or cell) -> HTML with <em>, <strong>, <sup>."""
    out = []
    big = max((s.get("size", 0) for s in spans if s["text"].strip()), default=0)
    for s in spans:
        t = s["text"]
        if not t:
            continue
        t = t.translate(SYMBOL_TR)
        e = html.escape(t, quote=False)
        if not t.strip():
            out.append(e)
            continue
        f = s["font"]
        if s["flags"] & 1 and s.get("size", 0) < 0.9 * big:
            e = "<sup>%s</sup>" % e
        if "Italic" in f or "Oblique" in f:
            e = "<em>%s</em>" % e
        if "Bold" in f:
            e = "<strong>%s</strong>" % e
        out.append(e)
    h = "".join(out)
    for tag in ("em", "strong", "sup"):  # join neighbouring runs of the same style
        h = re.sub(r"</%s>(\s*)<%s>" % (tag, tag), r"\1", h)
    return h


def is_bold_line(spans):
    real = [s for s in spans if s["text"].strip()]
    return bool(real) and all("Bold" in s["font"] for s in real)


def inside(r, box, pad=2):
    return r[0] >= box[0] - pad and r[1] >= box[1] - pad and r[2] <= box[2] + pad and r[3] <= box[3] + pad


def line_text(ln):
    return "".join(s["text"] for s in ln[1])


def merge_pieces(lines):
    """Join the pieces of one printed line (justified text is often stored in several pieces)."""
    merged = []
    for ln in sorted(lines, key=lambda x: (x[0][3], x[0][0])):
        if merged:
            pb, ps, pz = merged[-1]
            if abs(pb[3] - ln[0][3]) < 2 and (abs(pz - ln[2]) < 0.6 or not pz or not ln[2]) and ln[0][0] >= pb[2] - 1:
                gap = {"text": " ", "font": ps[-1]["font"] if ps else "", "flags": 0, "size": pz, "bbox": pb}
                merged[-1] = ((pb[0], min(pb[1], ln[0][1]), ln[0][2], max(pb[3], ln[0][3])), ps + [gap] + ln[1], max(pz, ln[2]))
                continue
        merged.append(ln)
    return sorted(merged, key=lambda x: (round(x[0][1]), x[0][0]))


class Doc:
    """What is the same on every page: body text size, running header and footer."""

    def __init__(self, doc):
        import collections
        self.doc = doc
        self.raw = []    # per page: list of (bbox, spans, size)
        sizes = collections.Counter()
        for page in doc:
            lines = []
            for b in page.get_text("dict")["blocks"]:
                if b["type"] != 0:
                    continue
                for l in b["lines"]:
                    size = max((s["size"] for s in l["spans"] if s["text"].strip()), default=0)
                    lines.append((l["bbox"], l["spans"], size))
                    t = "".join(s["text"] for s in l["spans"]).strip()
                    if t:
                        sizes[round(size * 2) / 2] += len(t)
            self.raw.append(lines)
        self.body = sizes.most_common(1)[0][0] if sizes else 12
        self.body_min = self.body - 0.5
        # running header/footer: the same text (numbers ignored) near the top/bottom of many pages
        H = doc[0].rect.height
        keyc = collections.Counter()
        for lines in self.raw:
            keys = set()
            for bb, spans, size in lines:
                t = "".join(s["text"] for s in spans).strip()
                if t and (bb[3] < 0.14 * H or bb[1] > 0.86 * H):
                    keys.add(self.key(t))
            keyc.update(keys)
        n = len(doc)
        self.running = {k for k, c in keyc.items() if c >= max(2, 0.4 * n)} if n > 2 else set()
        self.running.add("#")  # a page number alone

        # two columns? decided for the whole article from the pages that are clearly one or the other
        votes, gutters = 0, []
        for pno in range(n):
            g = self.column_gutter(pno)
            if g == "few":
                continue
            votes += 1 if g else -1
            if g:
                gutters.append(g)
        self.gutter = sorted(gutters)[len(gutters) // 2] if votes > 0 and gutters else None

    def column_gutter(self, pno):
        top, bottom = self.limits(pno)
        body = [ln for ln in self.raw[pno] if line_text(ln).strip() and ln[2] >= self.body_min and top <= ln[0][1] and ln[0][3] <= bottom]
        if len(body) < 8:
            return "few"
        left = min(ln[0][0] for ln in body)
        right = max(ln[0][2] for ln in body)
        mid = (left + right) / 2
        in_left = [ln for ln in body if ln[0][2] < mid + 3]
        in_right = [ln for ln in body if ln[0][0] > mid - 3]
        crossing = [ln for ln in body if ln[0][0] < mid - 20 and ln[0][2] > mid + 20]
        if len(in_left) < 0.3 * len(body) or len(in_right) < 0.3 * len(body) or len(crossing) > 0.12 * len(body):
            return None
        return (max(ln[0][2] for ln in in_left) + min(ln[0][0] for ln in in_right)) / 2

    @staticmethod
    def key(t):
        return re.sub(r"\s+", " ", re.sub(r"\d+", "#", t.strip().lower()))[:60]

    def limits(self, pno):
        """Top and bottom of the text area on a page (inside the running header/footer)."""
        page = self.doc[pno]
        H = page.rect.height
        top, bottom = 0.045 * H, 0.955 * H
        for bb, spans, size in self.raw[pno]:
            t = "".join(s["text"] for s in spans).strip()
            if not t or self.key(t) not in self.running:
                continue
            if bb[3] < 0.14 * H:
                top = max(top, bb[3] + 0.5)
            elif bb[1] > 0.86 * H:
                bottom = min(bottom, bb[1] - 0.5)
        # pictures in the header area (the logo) end the header too
        for im in page.get_image_info():
            r = im["bbox"]
            if r[3] < 0.14 * H and r[3] - r[1] < 80:
                top = max(top, r[3] + 0.5)
        return top, bottom


class Page:
    """One text area of a page: the whole page, or one column of a two-column page."""

    def __init__(self, D, pno, rect, tables, ink):
        self.D = D
        self.page = D.doc[pno]
        self.rect = rect            # (x0, y0, x1, y1)
        self.ink_page = ink         # rendered page (72 dpi, grey) shared by the page's areas
        x0, y0, x1, y1 = rect
        lines = []
        for bb, spans, size in D.raw[pno]:
            cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
            if x0 <= cx <= x1 and y0 - 1 <= cy <= y1 + 1 and bb[1] >= y0 - 3 and bb[3] <= y1 + 3:
                lines.append((bb, spans, size))
        self.lines = merge_pieces(lines)
        # caption lines (any size): "Fig. 1 ..." / "Table 1 ..." and the lines that continue it
        self.caption = set()
        i = 0
        while i < len(self.lines):
            ln = self.lines[i]
            t = line_text(ln).strip()
            if FIGCAP.match(t) or (TABCAP.match(t) and ln[2] >= D.body_min - 1.5):
                self.caption.add(id(ln))
                j = i + 1
                while j < len(self.lines):
                    nx = self.lines[j]
                    if not line_text(nx).strip():
                        break
                    if abs(nx[2] - ln[2]) > 0.6 or nx[0][1] - self.lines[j - 1][0][3] > 0.5 * ln[2] or nx[0][1] < self.lines[j - 1][0][1] + 2:
                        break
                    self.caption.add(id(nx))
                    j += 1
                i = j
            else:
                i += 1
        body = [ln for ln in self.lines if line_text(ln).strip() and ln[2] >= D.body_min]
        self.left = min([ln[0][0] for ln in body] or [x0])
        self.right = max([ln[0][2] for ln in body] or [x1])
        boxes = []
        for im in self.page.get_image_info():
            r = im["bbox"]
            if r[3] > y0 and r[1] < y1 and r[2] > x0 and r[0] < x1:
                boxes.append((max(r[0], x0), max(r[1], y0), min(r[2], x1), min(r[3], y1)))
        self.frames = []   # drawn areas big enough to hold text: table frames, charts
        area = (x1 - x0) * (y1 - y0)
        for r in self.page.cluster_drawings():
            if r.y1 > y0 and r.y0 < y1 and r.x1 > x0 and r.x0 < x1 and not (r.height < 3 and r.width < 3):
                c = (max(r.x0, x0), max(r.y0, y0), min(r.x1, x1), min(r.y1, y1))
                boxes.append(c)
                if c[2] - c[0] > 60 and c[3] - c[1] > 20 and (c[2] - c[0]) * (c[3] - c[1]) < 0.7 * area:
                    self.frames.append(c)
        self.tables = [t for t in tables if x0 - 4 <= (t.bbox[0] + t.bbox[2]) / 2 <= x1 + 4 and y0 - 4 <= t.bbox[1] and t.bbox[3] <= y1 + 4]
        boxes += [t.bbox for t in self.tables]
        self.boxes = boxes

    def graphic_line(self, ln):
        """Text that belongs to a figure or table, not to the running text."""
        bb, spans, size = ln
        text = line_text(ln).strip()
        if not text:
            return False
        if id(ln) in self.caption and not any(inside(bb, t.bbox, 3) for t in self.tables):
            return False
        if size < self.D.body_min:
            return True
        if any(inside(bb, t.bbox, 3) for t in self.tables):
            return True
        if FIGCAP.match(text) or TABCAP.match(text):
            return False
        # a short label set inside a picture or chart (not starting at the left margin)
        return bb[0] > self.left + 18 and bb[2] - bb[0] < 0.55 * (self.right - self.left) and any(inside(bb, b) for b in self.boxes)

    def bands(self):
        """Areas taken by figures and tables, found from the ink on the rendered page once the
        running text is blanked out (picture sizes in the PDF include clipped-off parts)."""
        from PIL import ImageDraw
        x0, y0, x1, y1 = [int(round(v)) for v in self.rect]
        im = self.ink_page.copy()
        dr = ImageDraw.Draw(im)
        if y0 > 0:
            dr.rectangle((0, 0, im.width, y0 - 1), fill=255)
        if y1 + 1 < im.height:
            dr.rectangle((0, y1 + 1, im.width, im.height), fill=255)
        if x0 > 0:
            dr.rectangle((0, 0, x0 - 1, im.height), fill=255)
        if x1 + 1 < im.width:
            dr.rectangle((x1 + 1, 0, im.width, im.height), fill=255)
        body = []
        for ln in self.lines:
            if line_text(ln).strip() and not self.graphic_line(ln):
                a, b, c, d = ln[0]
                dr.rectangle((a - 1, b, c + 1, d), fill=255)
                body.append(ln[0])
        ink = im.point(lambda v: 255 if v < 190 else 0)
        rows = []
        for y in range(max(0, y0), min(y1, im.height)):
            if ink.crop((0, y, im.width, y + 1)).getbbox():
                rows.append(y)
        runs = []
        for y in rows:
            if runs and y - runs[-1][1] <= 24 and not any(t[1] >= runs[-1][1] - 1 and t[3] <= y + 1 for t in body):
                runs[-1][1] = y
            elif runs and y - runs[-1][1] <= 1:
                runs[-1][1] = y
            else:
                runs.append([y, y])
        bands = []
        for ry0, ry1 in runs:
            if ry1 - ry0 < 6:
                continue
            bx = ink.crop((0, ry0, im.width, ry1 + 1)).getbbox()
            if not bx or bx[2] - bx[0] < 30:
                continue
            if ry1 - ry0 < 14 and not any(b[1] < ry1 and b[3] > ry0 for b in self.boxes if b[3] - b[1] > 4)                     and not any(ln[0][1] < ry1 and ln[0][3] > ry0 and line_text(ln).strip() for ln in self.lines):
                continue  # a lone rule line
            bands.append([bx[0], ry0, bx[2], ry1 + 1])
        # a table found by PyMuPDF is always one band
        for t in self.tables:
            tb = t.bbox
            hit = [b for b in bands if b[1] < tb[3] and b[3] > tb[1]]
            for b in hit:
                bands.remove(b)
            bands.append([min([tb[0]] + [b[0] for b in hit]), min([tb[1]] + [b[1] for b in hit]),
                          max([tb[2]] + [b[2] for b in hit]), max([tb[3]] + [b[3] for b in hit])])
        bands.sort(key=lambda b: b[1])
        # only areas with a real picture, drawing or table are figures; plain small text stays text
        solid = [b for b in self.boxes if b[3] - b[1] > 8 and b[2] - b[0] > 8] + [t.bbox for t in self.tables]
        bands = [b for b in bands if any(r[1] < b[3] - 2 and r[3] > b[1] + 2 and r[0] < b[2] - 2 and r[2] > b[0] + 2 for r in solid)]
        # a thin strip holding a line of ordinary text (a stray reference line, a lone label) is text, not a figure
        def textstrip(b):
            if b[3] - b[1] >= 16 or any(inside(b, t.bbox, 3) for t in self.tables):
                return False
            return any(inside(ln[0], b, 3) and line_text(ln).strip() and ln[2] >= self.D.body_min - 1 for ln in self.lines) or b[3] - b[1] < 6
        bands = [b for b in bands if not textstrip(b)]
        # table notes set a little below the table are part of it
        out = []
        for b in bands:
            first = next((ln for ln in self.lines if inside(ln[0], b, 3) and line_text(ln).strip()), None)
            if out and first and b[1] - out[-1][3] < 28 and re.match(r"^\s*(Notes?\b|Source|\*|†|[a-z]\))", line_text(first)):
                o = out[-1]
                out[-1] = [min(o[0], b[0]), o[1], max(o[2], b[2]), b[3]]
                continue
            out.append(b)
        return out


def page_areas(D, pno):
    """Text areas of a page in reading order: the page itself, or for a two-column page the full-width
    strips and, between them, the left then the right column."""
    page = D.doc[pno]
    top, bottom = D.limits(pno)
    W = page.rect.width
    pix = page.get_pixmap(dpi=72, colorspace=pymupdf.csGRAY)
    ink = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    tables = [t for t in page.find_tables().tables if t.bbox[1] >= top - 4 and t.bbox[3] <= bottom + 4]
    # tables ruled only across (no column lines): columns from the text
    try:
        for t in page.find_tables(vertical_strategy="text", horizontal_strategy="lines").tables:
            b = t.bbox
            if b[1] < top - 4 or b[3] > bottom + 4 or b[3] - b[1] < 30 or t.row_count < 3 or t.col_count < 2:
                continue
            if any(o.bbox[0] < b[2] and o.bbox[2] > b[0] and o.bbox[1] < b[3] and o.bbox[3] > b[1] for o in tables):
                continue
            tables.append(t)
    except Exception:
        pass
    body = [ln for ln in D.raw[pno] if line_text(ln).strip() and ln[2] >= D.body_min and top <= ln[0][1] and ln[0][3] <= bottom]
    whole = (0, top, W, bottom)
    if D.gutter is None:
        return [whole], tables, ink
    gutter = D.gutter
    # full-width rows: text or pictures crossing the gutter
    from PIL import ImageDraw
    masked = ink.copy()
    dr = ImageDraw.Draw(masked)
    for ln in body:
        dr.rectangle((ln[0][0] - 1, ln[0][1], ln[0][2] + 1, ln[0][3]), fill=255)
    full_rows = set()
    g0, g1 = int(gutter) - 2, int(gutter) + 3
    for y in range(int(top), int(bottom)):
        if masked.crop((g0, y, g1, y + 1)).point(lambda v: 255 if v < 190 else 0).getbbox():
            full_rows.add(y)
    for ln in D.raw[pno]:
        if line_text(ln).strip() and ln[0][0] < gutter - 15 and ln[0][2] > gutter + 15 and top <= ln[0][1] and ln[0][3] <= bottom:
            full_rows.update(range(int(ln[0][1]), int(ln[0][3]) + 1))
    wide = [t.bbox for t in tables] + [tuple(r) for r in page.cluster_drawings() if r.height > 8] +         [im["bbox"] for im in page.get_image_info() if im["bbox"][3] - im["bbox"][1] > 8]
    for b in wide:
        if b[0] < gutter - 15 and b[2] > gutter + 15 and b[3] > top and b[1] < bottom:
            full_rows.update(range(int(max(b[1], top)), int(min(b[3], bottom)) + 1))
    strips = []
    for y in sorted(full_rows):
        if strips and y - strips[-1][1] <= 12:
            strips[-1][1] = y
        else:
            strips.append([y, y])
    strips = [s for s in strips if s[1] - s[0] >= 8]
    areas = []
    y = top
    for s0, s1 in strips + [[bottom + 1, bottom + 1]]:
        if s0 - y > 6:
            areas.append((0, y, gutter, s0 - 1))
            areas.append((gutter, y, W, s0 - 1))
        if s1 <= bottom:
            areas.append((0, max(y, s0 - 1), W, s1 + 1))
        y = s1 + 1
    return areas, tables, ink


def main(art_id, pdf, supp=None):
    if not re.fullmatch(r"\d{6}", art_id):
        sys.exit("The article id looks like 202503")
    img_dir = os.path.join(ROOT, "assets", "fulltext", art_id)
    os.makedirs(img_dir, exist_ok=True)
    for f in os.listdir(img_dir):
        os.remove(os.path.join(img_dir, f))
    # the abstract as the site shows it: its lines can sit beside the body on a two-column first page
    try:
        import json
        arts = json.load(open(os.path.join(ROOT, "data", "articles.json"), encoding="utf-8"))
        abstract = next((a.get("abstract") or "" for a in arts if a.get("id") == art_id), "")
    except Exception:
        abstract = ""
    norm = lambda t: re.sub(r"[^a-z0-9]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)).lower()).strip()
    if isinstance(abstract, list):
        abstract = " ".join(x if isinstance(x, str) else json.dumps(x) for x in abstract)
    abstract_n = " %s " % norm(abstract)
    in_abstract = lambda t: len(norm(t)) > 15 and " %s " % norm(t) in abstract_n
    doc = pymupdf.open(pdf)
    count = [0]

    def snapshot(P, rect, top_exact=False):
        page = P.page
        count[0] += 1
        clip = pymupdf.Rect(rect) + (-4, 0 if top_exact else -4, 4, 4)
        clip &= pymupdf.Rect(P.rect)
        for ln in P.lines:
            if not "".join(s["text"] for s in ln[1]).strip() or P.graphic_line(ln):
                continue
            bb = ln[0]
            if bb[3] <= rect[1] + 2:
                clip.y0 = max(clip.y0, bb[3] + 0.5)
            elif bb[1] >= rect[3] - 2:
                clip.y1 = min(clip.y1, bb[1] - 0.5)
        if clip.is_empty or clip.height < 8 or clip.width < 8:
            clip = pymupdf.Rect(rect) + (-2, -2, 2, 2)
        pix = page.get_pixmap(dpi=DPI, clip=clip)
        im = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
        if im.width > MAX_W:
            im = im.resize((MAX_W, round(im.height * MAX_W / im.width)), Image.LANCZOS)
        name = "fig-%d.webp" % count[0]
        im.save(os.path.join(img_dir, name), "WEBP", quality=86, method=6)
        # shown at about its printed size (1 pt = 1.5 px), never wider than the column
        return '<img loading="lazy" alt="%%s" src="/assets/fulltext/%s/%s" width="%d" height="%d" style="max-width:%dpx;margin:0 auto" />' % (
            art_id, name, im.width, im.height, round(clip.width * 1.5))

    # 1. Walk the pages into a stream of items: ("line", bbox, spans) / ("blank",) / ("graphic", html-maker)
    stream = []
    D = Doc(doc)
    for pno in range(len(doc)):
      areas, tables, ink = page_areas(D, pno)
      for ai, rect in enumerate(areas):
        P = Page(D, pno, rect, tables, ink)
        bands = P.bands()
        events = []
        abuf = ""
        for band in bands:
            events.append((band[1], "graphic", (P, band)))
        for ln in P.lines:
            if any(inside(ln[0], (0, b[1], 9999, b[3]), 3) for b in bands):
                continue  # text set inside a figure or table (labels, cells, small captions)
            if pno == 0 and P.rect[0] > 0 and line_text(ln).strip():
                # abstract lines carried into the second column of the first page
                t = (abuf + " " + line_text(ln)) if abuf else line_text(ln)
                if in_abstract(t):
                    abuf = t
                    continue
                abuf = ""
            events.append((ln[0][1], "line", ln))
        events.sort(key=lambda e: (e[0], 0 if e[1] == "graphic" else 1))
        for y, kind, obj in events:
            if kind == "graphic":
                stream.append(("graphic", (pno, ai), obj))
            else:
                bb, spans, size = obj
                if "".join(s["text"] for s in spans).strip():
                    stream.append(("line", (pno, ai), (bb, spans, size, P)))
                else:
                    stream.append(("blank", (pno, ai), obj))

    # 2. Lines -> paragraphs (blank line = new paragraph; a bold line on its own = heading)
    paras = []   # dicts: kind=p/head/graphic
    cur = []

    def flush():
        if cur:
            paras.append({"kind": "p", "lines": list(cur)})
            cur.clear()
    last = [None, None, None]  # area, bbox and size of the last running-text line
    for kind, pno, obj in stream:
        if kind == "blank":
            flush()
        elif kind == "graphic":
            if cur and last[0] == pno:
                flush()  # the paragraph ended above the figure on the same page
            paras.append({"kind": "graphic", "obj": obj, "pending_para": bool(cur)})
        else:
            bb, spans, size, P = obj
            obj = (bb, spans, size)
            text = "".join(s["text"] for s in spans).strip()
            if cur and last[0] == pno:
                pb = last[1]
                gap = bb[1] - pb[3]
                # a new paragraph: space above it, or a first-line indent after a line that ended short
                if gap > max(3.0, 0.3 * size) or (bb[0] > P.left + 8 and pb[0] < P.left + 3 and pb[2] < P.right - 20)                         or (bb[0] > P.left + 8 and pb[0] < P.left + 3 and re.search(r"[.:]\s*$", "".join(s["text"] for s in cur[-1][1])))                         or (pb[2] < P.right - 40 and re.search(r"[.:?)]\s*$", "".join(s["text"] for s in cur[-1][1]))):
                    flush()
            if is_bold_line(spans) and len(text) < 160 and not FIGCAP.match(text) and not TABCAP.match(text) \
                    and (re.match(r"^\d+(\.\d+)*\.?\s+\S", text) or NAMED_H2.match(text.rstrip(":")) or not cur):
                flush()
                prev = paras[-1] if paras else None
                if prev and prev["kind"] == "head" and prev["bbox"][2] > P.right - 55 and 0 <= bb[1] - prev["bbox"][3] < 6                         and not re.match(r"^\d+\.\d|^\d+\.\s", text):
                    prev["text"] += " " + text
                    prev["spans"] = prev["spans"] + [{"text": " ", "font": "", "flags": 0}] + spans
                    prev["bbox"] = bb
                    continue
                paras.append({"kind": "head", "text": text, "spans": spans, "bbox": bb})
                continue
            cur.append(obj)
            last[0], last[1], last[2] = pno, bb, size
    flush()

    # a heading split over two bold lines: join
    merged = []
    for p in paras:
        if p["kind"] == "head" and merged and merged[-1]["kind"] == "head" and not re.match(r"^\d", p["text"]) \
                and not NAMED_H2.match(p["text"]) and not merged[-1]["text"].endswith(".") \
                and re.match(r"^\d+(\.\d+)*\.?\s", merged[-1]["text"]) and p["text"][:1].islower():
            merged[-1]["text"] += " " + p["text"]
            merged[-1]["spans"] = merged[-1]["spans"] + [{"text": " ", "font": "", "flags": 0}] + p["spans"]
            continue
        merged.append(p)
    paras = merged

    # a bold line whose next line starts in bold too is the start of a run-in heading ("Study site: ..."), not a heading
    # and a paragraph cut at a column or page change (no closing punctuation, next starts in lower case) is joined
    joined = []
    for p in paras:
        prev = joined[-1] if joined else None
        if prev and p["kind"] == "p" and prev["kind"] == "head" and p["lines"] and not re.match(r"^\d", prev["text"])                 and not NAMED_H2.match(prev["text"].rstrip(":")) and p["lines"][0][1] and "Bold" in next((x["font"] for x in p["lines"][0][1] if x["text"].strip()), "")                 and 0 <= p["lines"][0][0][1] - prev["bbox"][3] < 4:
            joined[-1] = {"kind": "p", "lines": [(prev["bbox"], prev["spans"], 0)] + p["lines"]}
            continue
        if prev and p["kind"] == "p" and prev["kind"] == "p" and p["lines"] and prev["lines"]:
            a = "".join(x["text"] for x in prev["lines"][-1][1]).rstrip()
            b = "".join(x["text"] for x in p["lines"][0][1]).lstrip()
            if a and b and not re.search(r"[.?!:;]$", a) and re.match(r"[a-z(]", b) and not in_abstract(b):
                prev["lines"] = prev["lines"] + p["lines"]
                continue
        joined.append(p)
    paras = joined

    def para_html(lines):
        out = ""
        for bb, spans, size in lines:
            h = span_html(spans).strip()
            if not h:
                continue
            if not out:
                out = h
            elif re.search(r"[A-Za-z]-$", plain(out)):
                out += h
            else:
                out += " " + h
        out = re.sub(r"(</?(?:em|strong|sup)>)?\s{2,}", lambda m: (m.group(1) or "") + " ", out)
        for tag in ("em", "strong", "sup"):
            out = re.sub(r"</%s>(\s*)<%s>" % (tag, tag), r"\1", out)
        out = re.sub(r"(?<=\S) {2,}(?=\S)", " ", out)
        return out.strip()

    if os.environ.get("PDFFT_DEBUG"):
        sys.stdout.reconfigure(encoding="utf-8")
        for p in paras:
            if p["kind"] == "graphic":
                print("GRAPHIC page", p["obj"][0].page.number + 1, [round(v) for v in p["obj"][1]], "mid-para" if p["pending_para"] else "")
            elif p["kind"] == "head":
                print("HEAD", p["text"][:70], [round(v) for v in p["bbox"]])
            else:
                print("P", p["lines"][0][0][1] // 1, "-", p["lines"][-1][0][3] // 1, plain(para_html(p["lines"]))[:70])
    # 3. Pair graphics with captions: figure caption right below, table caption right above
    def first_line_y(p, last=False):
        ln = p["lines"][-1 if last else 0]
        return ln[0][3] if last else ln[0][1]

    for i, p in enumerate(paras):
        if p["kind"] != "graphic":
            continue
        P, band = p["obj"]
        # caption printed in small type inside the band (above a table / below a figure)
        inner = [ln for ln in P.lines if inside(ln[0], band, 3) and "".join(s["text"] for s in ln[1]).strip()]
        for top in (True, False):
            if not inner:
                break
            seq = inner if top else inner[::-1]
            first = seq[0]
            t = plain(span_html(first[1]))
            rx = TABCAP if top else FIGCAP
            if not (rx.match(t) or (top and FIGCAP.match(t))):
                continue
            if not top:
                continue  # a caption at the bottom of a band is rare; the 12 pt caption below is handled next
            cap_lines = [first]
            for ln in seq[1:]:  # following lines of the same caption: same size, directly below, same left edge region
                if abs(ln[2] - first[2]) < 0.3 and 0 <= ln[0][1] - cap_lines[-1][0][3] < 3                         and (abs(ln[0][0] - first[0][0]) < 12 and ln[0][2] - ln[0][0] > 0.5 * (first[0][2] - first[0][0])
                             or abs((ln[0][0] + ln[0][2]) - (first[0][0] + first[0][2])) < 30):  # or a centred second line
                    cap_lines.append(ln)
                else:
                    break
            p["caption"] = para_html(cap_lines)
            p["cap_kind"] = "table" if TABCAP.match(t) else "fig"
            band[1] = cap_lines[-1][0][3] + 1
            p["trimmed"] = True
            break
        if "caption" in p:
            continue
        # caption right after (figures)
        for j in range(i + 1, min(i + 3, len(paras))):
            q = paras[j]
            if q["kind"] == "p" and FIGCAP.match(plain(para_html(q["lines"][:1]))) and -4 <= first_line_y(q) - band[3] < 40:
                p["caption"] = para_html(q["lines"])
                p["cap_kind"] = "fig"
                q["kind"] = "used"
                break
            if q["kind"] != "used":
                break
        if "caption" in p:
            continue
        # caption right before (tables)
        for j in range(i - 1, max(i - 3, -1), -1):
            q = paras[j]
            if q["kind"] == "p" and TABCAP.match(plain(para_html(q["lines"][:1]))) and -4 <= band[1] - first_line_y(q, True) < 40:
                p["caption"] = para_html(q["lines"])
                p["cap_kind"] = "table"
                q["kind"] = "used"
                break
            if q["kind"] != "used":
                break

    # 4. Build the graphic HTML
    def table_html(P, band):
        """A clean HTML table when PyMuPDF reads one table filling the band; else None."""
        ts = [t for t in P.tables if inside(t.bbox, band, 4)]
        if len(ts) != 1:
            return None
        t = ts[0]
        tb = t.bbox
        if (tb[3] - tb[1]) < 0.55 * (band[3] - band[1]):
            return None
        cells = t.rows
        rows_html = []
        empty = total = 0
        words = P.page.get_text("dict", clip=pymupdf.Rect(tb))["blocks"]
        spans_all = [(s["bbox"], s) for b in words if b["type"] == 0 for l in b["lines"] for s in l["spans"]]
        for r in cells:
            tds = []
            for c in r.cells:
                total += 1
                if c is None:
                    empty += 1
                    continue
                inner = [s for bb, s in spans_all if c[0] <= (bb[0] + bb[2]) / 2 <= c[2] and c[1] <= (bb[1] + bb[3]) / 2 <= c[3]]
                lines = {}
                for s in inner:
                    lines.setdefault(round(s["bbox"][1]), []).append(s)
                h = " ".join(span_html(sorted(v, key=lambda s: s["bbox"][0])).strip() for k, v in sorted(lines.items()))
                h = re.sub(r"\s{2,}", " ", h).strip()
                texts = [" ".join(x["text"] for x in v).strip() for k, v in sorted(lines.items())]
                if len(texts) >= 3 and all(len(x) <= 8 for x in texts):
                    return None  # several rows read into one cell (no rules between rows): use a picture
                tds.append(h)
            if any(plain(x) for x in tds):
                rows_html.append(tds)
        if len(rows_html) < 5 or total == 0 or empty / total > 0.15:
            return None
        ncol = max(len(r) for r in rows_html)
        if ncol < 2 or any(len(r) != ncol for r in rows_html):
            return None
        head = "<thead><tr>%s</tr></thead>" % "".join("<th>%s</th>" % c for c in rows_html[0])
        body = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in r) for r in rows_html[1:])
        notes = []
        for ln in P.lines:
            if ln[0][1] >= tb[3] - 1 and ln[0][3] <= band[3] + 2 and "".join(s["text"] for s in ln[1]).strip():
                notes.append('<p class="tabnote">%s</p>' % span_html(ln[1]).strip())
        return "<table>%s<tbody>%s</tbody></table>" % (head, body), "".join(notes), rows_html[0]

    out = []
    pending = []   # graphics met in the middle of a paragraph are placed after it
    last_table = None
    last_label = None   # "Table 3" when the last thing placed was that table: a following picture with no caption continues it
    for p in paras:
        k = p["kind"]
        if k == "used":
            continue
        if k == "head":
            last_table = None
            last_label = None
            t = p["text"].rstrip(":").strip()
            if re.match(r"^\d+\.\d+\.\d+\.?\s", t):
                tag = "h4"
            elif re.match(r"^\d+\.\d+\.?\s", t):
                tag = "h3"
            elif re.match(r"^\d+\.?\s+\S", t) or NAMED_H2.match(t):
                tag = "h2"
            else:
                tag = "h4"
            out.append("<%s>%s</%s>" % (tag, re.sub(r"</?strong>", "", span_html(p["spans"])).strip(), tag))
            continue
        if k == "p":
            ph = para_html(p["lines"])
            if re.search(r"\w", plain(ph)):  # skip stray punctuation lines
                out.append("<p>%s</p>" % ph)
            out.extend(pending)
            pending.clear()
            last_table = None if p["lines"] else last_table
            last_label = None
            continue
        P, band = p["obj"]
        cap = p.get("caption", "")
        cont = ""
        if not cap and last_label:
            cont = "%s (continued)" % last_label
            p["cap_kind"] = "table"
        m = re.match(r"(Table\s*S?\d+)", plain(cap or cont))
        last_label = m.group(1) if m else None
        is_table = p.get("cap_kind") == "table" or (not cap and any(inside(t.bbox, band, 4) for t in P.tables))
        g = None
        if is_table:
            th = table_html(P, band)
            if th and last_table is not None and not cap and len(th[2]) == len(last_table["header"]):
                # continuation of the table on the previous page -> add the rows (a repeated header row is dropped)
                rows = re.search(r"<tbody>(.*)</tbody>", th[0]).group(1)
                if th[2] != last_table["header"]:
                    rows = "<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in th[2]) + rows
                prev = out[last_table["index"]] if not last_table["pending"] else pending[last_table["index"]]
                prev = prev.replace("</tbody></table>", rows + "</tbody></table>", 1)
                if last_table["pending"]:
                    pending[last_table["index"]] = prev
                else:
                    out[last_table["index"]] = prev
                continue
            cap = cap or cont
            if th:
                g = '<figure class="ft-table"><figcaption>%s</figcaption><div class="tbl-wrap">%s</div>%s</figure>' % (cap, th[0], th[1])
                header = th[2]
            else:
                alt = html.escape(plain(cap)[:200], quote=True)
                g = '<figure class="ft-table"><figcaption>%s</figcaption>%s</figure>' % (cap, snapshot(P, band, p.get("trimmed", False)) % alt)
                header = None
        else:
            alt = html.escape(plain(cap)[:200], quote=True)
            g = '<figure class="ft-fig">%s%s</figure>' % (snapshot(P, band, p.get("trimmed", False)) % alt, "<figcaption>%s</figcaption>" % cap if cap else "")
            header = None
        if p["pending_para"]:
            pending.append(g)
            last_table = {"index": len(pending) - 1, "pending": True, "header": header} if is_table and header else None
        else:
            out.append(g)
            last_table = {"index": len(out) - 1, "pending": False, "header": header} if is_table and header else None
    out.extend(pending)
    h = "".join(out)

    # 5. Keep the sections the page does not already show (from the first h2 after the abstract, until References)
    parts = re.split(r"(?=<h2>)", h)
    keep = []
    for part in parts:
        m = re.match(r"<h2>(.*?)</h2>", part)
        if not m:
            continue
        title = re.sub(r"^\d+(\.\d+)*\.?\s*", "", plain(m.group(1))).lower().rstrip(":")
        if title in SKIP or title.startswith("keyword"):
            continue
        keep.append(part)
    BACK = re.compile(r"^(acknowledge?ments?|declaration|conflicts? of interest|competing interests?|funding|authors?[’']? contributions?|data availability)", re.I)
    if not [k for k in keep if not BACK.match(re.sub(r"^\d+(\.\d+)*\.?\s*", "", plain(re.match(r"<h2>(.*?)</h2>", k).group(1))))]:
        # no section headings (short communications): the text after the abstract paragraph
        ab = next((part for part in parts if re.match(r"<h2>\s*Abstract", part, re.I)), None)
        if ab:
            body_paras = re.findall(r"<p>.*?</p>|<figure.*?</figure>|<h[34][^>]*>.*?</h[34]>", ab, re.S)[1:]
            FRONT = re.compile(r"^(Keywords?|Citation|Received|Copyright|Handling Editor|Reviewers?|ORCID|\*?\s*Corresponding|Editor)\b", re.I)
            body_paras = [x for x in body_paras if not FRONT.match(plain(x))]
            if body_paras:
                keep = ["".join(body_paras)] + keep
    if not keep:
        sys.exit("No sections found")
    body = "".join(keep)
    # front-page items that a two-column first page puts beside the Introduction
    FRONTP = re.compile(r"^(Keywords?|Citation|Received|Copyright|Handling Editor|Reviewers?|ORCID|Editor)\s*[:|]|^[A-Z][A-Za-z\-]+ [A-Z]{1,3}(, [A-Z][A-Za-z\-]+ [A-Z]{1,3})*,? (and [A-Z][A-Za-z\-]+ [A-Z]{1,3} )?\(\d{4}\) .*MycoAsia", re.S)
    body = re.sub(r"<p>(.*?)</p>", lambda m: "" if FRONTP.match(plain(m.group(1))) or in_abstract(m.group(1)) else m.group(0), body)
    # a paragraph cut by front-page items that were removed above
    body = re.sub(r"([a-z,])</p><p>(?=[a-z(])", r"\1 ", body)
    used = set()

    def hid(m):
        i = slug(plain(m.group(2)))
        while i in used:
            i += "-x"
        used.add(i)
        return '<%s id="ft-%s">%s</%s>' % (m.group(1), i, m.group(2), m.group(1))
    # supplementary PDFs: each "Figure S1 ..." / "Table S1 ..." caption with the pictures on its page
    supp_html = []
    SUPCAP = re.compile(r"^((?:Supplementary\s+)?(?:Fig(?:ure)?s?\.?|Table)\s*S?\d+[A-Za-z]?\.?)\s*(.*)$", re.S)
    for spdf in supp or []:
        sdoc = pymupdf.open(spdf)
        for page in sdoc:
            blocks = [b for b in page.get_text("dict")["blocks"] if b["type"] == 0]
            cap = None
            for b in blocks:
                t = "\n".join("".join(s["text"] for s in l["spans"]).strip() for l in b["lines"]).strip()
                t = re.sub(r"(?<=\w-)\n", "", t).replace("\n", " ")
                m = SUPCAP.match(t)
                if m and re.search(r"S\d", m.group(1)):
                    cap = (b["bbox"], m.group(1).strip(), re.sub(r"\s+", " ", m.group(2)).strip())
                    break
            boxes = [im["bbox"] for im in page.get_image_info() if im["bbox"][3] - im["bbox"][1] > 20]
            boxes += [tuple(r) for r in page.cluster_drawings() if r.height > 20 and r.width > 40]
            if not boxes:
                continue
            r = pymupdf.Rect(boxes[0])
            for b in boxes[1:]:
                r |= pymupdf.Rect(b)
            r = (r + (-4, -4, 4, 4)) & page.rect
            count[0] += 1
            pix = page.get_pixmap(dpi=DPI, clip=r)
            im = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
            if im.width > MAX_W:
                im = im.resize((MAX_W, round(im.height * MAX_W / im.width)), Image.LANCZOS)
            name = "fig-%d.webp" % count[0]
            im.save(os.path.join(img_dir, name), "WEBP", quality=86, method=6)
            label, text = (cap[1], cap[2]) if cap else ("", "")
            alt = html.escape(("%s %s" % (label, text)).strip()[:200] or "Supplementary figure", quote=True)
            img = '<img loading="lazy" alt="%s" src="/assets/fulltext/%s/%s" width="%d" height="%d" style="max-width:%dpx;margin:0 auto" />' % (
                alt, art_id, name, im.width, im.height, round(r.width * 1.5))
            figcap = "<figcaption><strong>%s</strong> %s</figcaption>" % (html.escape(label), html.escape(text)) if cap else ""
            supp_html.append('<figure class="%s">%s%s</figure>' % ("ft-table" if label.startswith("Table") else "ft-fig", img, figcap))
    if supp_html:
        body += "<h2>Supplementary material</h2>" + "".join(supp_html)
    body = re.sub(r"<(h[234])>(.*?)</\1>", hid, body)
    # remove pictures cut out but not kept (front matter / references)
    kept = set(re.findall(r'/assets/fulltext/%s/(fig-\d+\.webp)' % art_id, body))
    for f in os.listdir(img_dir):
        if f not in kept:
            os.remove(os.path.join(img_dir, f))
    out_path = os.path.join(ROOT, "data", "fulltext", art_id + ".html")
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(body + "\n")
    print("Wrote %s (%d sections, %d figures, %d tables). Now run: python build.py" % (
        os.path.relpath(out_path, ROOT), len(keep), body.count('class="ft-fig"'), body.count('class="ft-table"')))


if __name__ == "__main__":
    args = sys.argv[1:]
    supp = []
    while "--supp" in args:
        i = args.index("--supp")
        supp.append(args[i + 1])
        del args[i:i + 2]
    if len(args) != 2:
        sys.exit(__doc__)
    main(args[0], args[1], supp)
