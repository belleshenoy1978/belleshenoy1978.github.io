"""Make the "Full text" section of an article page from its published PDF.

Use this for older articles whose final Word file is lost (with the Word file, use tools/fulltext.py).

    python tools/pdf_fulltext.py 202503 "C:/path/Mycoasia202503.pdf"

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
TOP, BOTTOM = 75, 778          # below the running header, above the page number
BODY_MIN = 11.5                # body text is 12 pt; smaller text belongs to figures and tables
DPI = 200
MAX_W = 1600
SKIP = {"abstract", "references", "reference", "literature cited"}
NAMED_H2 = re.compile(r"^(abstract|introduction|materials? and methods|methods|results|discussion|results and discussion|"
                      r"conclusions?|outlook|acknowledge?ments?|references|funding( sources)?|conflicts? of interest|"
                      r"competing interests?|declaration of .*|data availability.*|authors?[’']? contributions?|"
                      r"supplementary (material|data|information))$", re.I)
FIGCAP = re.compile(r"^(Fig\.?|Figure)\s*\d+[A-Za-z]?\s*[-–—.:]")
TABCAP = re.compile(r"^Table\s*\d+[A-Za-z]?\s*[-–—.:]?\s+[A-Z(]")


def slug(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:60] or "section"


def plain(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def span_html(spans):
    """Spans of one line (or cell) -> HTML with <em>, <strong>, <sup>."""
    out = []
    big = max((s.get("size", 0) for s in spans if s["text"].strip()), default=0)
    for s in spans:
        t = s["text"]
        if not t:
            continue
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


class Page:
    def __init__(self, page):
        self.page = page
        self.lines = []      # (bbox, spans, size)
        for b in page.get_text("dict")["blocks"]:
            if b["type"] != 0:
                continue
            for l in b["lines"]:
                bb = l["bbox"]
                if bb[1] < TOP - 2 or bb[3] > BOTTOM + 4:
                    continue
                size = max((s["size"] for s in l["spans"] if s["text"].strip()), default=0)
                self.lines.append((bb, l["spans"], size))
        self.lines.sort(key=lambda x: (round(x[0][1]), x[0][0]))
        merged = []
        for ln in sorted(self.lines, key=lambda x: (x[0][3], x[0][0])):
            if merged:
                pb, ps, pz = merged[-1]
                if abs(pb[3] - ln[0][3]) < 2 and (abs(pz - ln[2]) < 0.6 or not pz or not ln[2]) and ln[0][0] >= pb[2] - 1:
                    gap = {"text": " ", "font": ps[-1]["font"] if ps else "", "flags": 0, "size": pz, "bbox": pb}
                    merged[-1] = ((pb[0], min(pb[1], ln[0][1]), ln[0][2], max(pb[3], ln[0][3])), ps + [gap] + ln[1], max(pz, ln[2]))
                    continue
            merged.append(ln)
        self.lines = sorted(merged, key=lambda x: (round(x[0][1]), x[0][0]))
        # graphic boxes: pictures (not the header logo, not tiny marks) and clusters of vector drawings
        boxes = []
        for im in page.get_image_info():
            r = im["bbox"]
            if r[3] < TOP or r[1] > BOTTOM:
                continue
            boxes.append(r)
        for r in page.cluster_drawings():
            if r.y1 < TOP or r.y0 > BOTTOM or (r.height < 3 and r.width < 3):
                continue
            boxes.append(tuple(r))
        self.tables = [t for t in page.find_tables().tables if t.bbox[1] >= TOP - 4]
        boxes += [t.bbox for t in self.tables]
        self.boxes = boxes

    def graphic_line(self, ln):
        """Text that belongs to a figure or table, not to the running text."""
        bb, spans, size = ln
        text = "".join(s["text"] for s in spans).strip()
        if not text:
            return False
        if size < BODY_MIN:
            return True
        if any(inside(bb, t.bbox, 3) for t in self.tables):
            return True
        if FIGCAP.match(text) or TABCAP.match(text):
            return False
        # a short 12 pt label set inside a picture or chart (not starting at the left margin)
        return bb[0] > 90 and bb[2] - bb[0] < 260 and any(inside(bb, b) for b in self.boxes)

    def bands(self):
        """Areas taken by figures and tables, found from the ink on the rendered page once the
        running text is blanked out (picture sizes in the PDF include clipped-off parts)."""
        from PIL import ImageDraw
        pix = self.page.get_pixmap(dpi=72, colorspace=pymupdf.csGRAY)
        im = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        dr = ImageDraw.Draw(im)
        dr.rectangle((0, 0, im.width, TOP - 1), fill=255)
        dr.rectangle((0, BOTTOM + 1, im.width, im.height), fill=255)
        body = []
        for ln in self.lines:
            if "".join(s["text"] for s in ln[1]).strip() and not self.graphic_line(ln):
                x0, y0, x1, y1 = ln[0]
                dr.rectangle((x0 - 1, y0, x1 + 1, y1), fill=255)
                body.append(ln[0])
        ink = im.point(lambda v: 255 if v < 190 else 0)
        rows = []
        for y in range(TOP, min(BOTTOM, im.height)):
            if ink.crop((0, y, im.width, y + 1)).getbbox():
                rows.append(y)
        runs = []
        for y in rows:
            if runs and y - runs[-1][1] <= 12 and not any(t[1] >= runs[-1][1] - 1 and t[3] <= y + 1 for t in body):
                runs[-1][1] = y
            elif runs and y - runs[-1][1] <= 1:
                runs[-1][1] = y
            else:
                runs.append([y, y])
        bands = []
        for y0, y1 in runs:
            if y1 - y0 < 6:
                continue
            bx = ink.crop((0, y0, im.width, y1 + 1)).getbbox()
            if not bx or bx[2] - bx[0] < 30:
                continue
            bands.append([bx[0], y0, bx[2], y1 + 1])
        # a table found by PyMuPDF is always one band
        for t in self.tables:
            tb = t.bbox
            hit = [b for b in bands if b[1] < tb[3] and b[3] > tb[1]]
            for b in hit:
                bands.remove(b)
            x0 = min([tb[0]] + [b[0] for b in hit]); x1 = max([tb[2]] + [b[2] for b in hit])
            y0 = min([tb[1]] + [b[1] for b in hit]); y1 = max([tb[3]] + [b[3] for b in hit])
            bands.append([x0, y0, x1, y1])
        bands.sort(key=lambda b: b[1])
        # table notes set a little below the table are part of it
        out = []
        for b in bands:
            first = next((ln for ln in self.lines if inside(ln[0], b, 3) and "".join(s["text"] for s in ln[1]).strip()), None)
            if out and first and b[1] - out[-1][3] < 28 and re.match(r"^\s*(Notes?\b|Source|\*|†|[a-z]\))", "".join(s["text"] for s in first[1])):
                o = out[-1]
                out[-1] = [min(o[0], b[0]), o[1], max(o[2], b[2]), b[3]]
                continue
            out.append(b)
        return out


def main(art_id, pdf):
    if not re.fullmatch(r"\d{6}", art_id):
        sys.exit("The article id looks like 202503")
    img_dir = os.path.join(ROOT, "assets", "fulltext", art_id)
    os.makedirs(img_dir, exist_ok=True)
    for f in os.listdir(img_dir):
        os.remove(os.path.join(img_dir, f))
    doc = pymupdf.open(pdf)
    count = [0]

    def snapshot(P, rect, top_exact=False):
        page = P.page
        count[0] += 1
        clip = pymupdf.Rect(rect) + (-4, 0 if top_exact else -4, 4, 4)
        for ln in P.lines:
            if not "".join(s["text"] for s in ln[1]).strip() or P.graphic_line(ln):
                continue
            bb = ln[0]
            if bb[3] <= rect[1] + 2:
                clip.y0 = max(clip.y0, bb[3] + 0.5)
            elif bb[1] >= rect[3] - 2:
                clip.y1 = min(clip.y1, bb[1] - 0.5)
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
    for pno, pg in enumerate(doc):
        P = Page(pg)
        bands = P.bands()
        used_tables = set()
        events = []
        for band in bands:
            events.append((band[1], "graphic", (P, band)))
        for ln in P.lines:
            if any(inside(ln[0], (0, b[1], 9999, b[3]), 3) for b in bands):
                continue  # text set inside a figure or table (labels, cells, small captions)
            events.append((ln[0][1], "line", ln))
        events.sort(key=lambda e: (e[0], 0 if e[1] == "graphic" else 1))
        for y, kind, obj in events:
            if kind == "graphic":
                stream.append(("graphic", pno, obj))
            else:
                bb, spans, size = obj
                if "".join(s["text"] for s in spans).strip():
                    stream.append(("line", pno, obj))
                else:
                    stream.append(("blank", pno, obj))
        stream.append(("pagebreak", pno, None))

    # 2. Lines -> paragraphs (blank line = new paragraph; a bold line on its own = heading)
    paras = []   # dicts: kind=p/head/graphic
    cur = []

    def flush():
        if cur:
            paras.append({"kind": "p", "lines": list(cur)})
            cur.clear()
    last = [None, None]  # page and bottom of the last running-text line
    for kind, pno, obj in stream:
        if kind == "blank":
            flush()
        elif kind == "pagebreak":
            pass
        elif kind == "graphic":
            if cur and last[0] == pno:
                flush()  # the paragraph ended above the figure on the same page
            paras.append({"kind": "graphic", "obj": obj, "pending_para": bool(cur)})
        else:
            bb, spans, size = obj
            text = "".join(s["text"] for s in spans).strip()
            if is_bold_line(spans) and len(text) < 160 and not FIGCAP.match(text) and not TABCAP.match(text) \
                    and (re.match(r"^\d+(\.\d+)*\.?\s+\S", text) or NAMED_H2.match(text.rstrip(":")) or not cur):
                flush()
                prev = paras[-1] if paras else None
                if prev and prev["kind"] == "head" and prev["bbox"][2] > 470 and 0 <= bb[1] - prev["bbox"][3] < 6                         and not re.match(r"^\d+\.\d|^\d+\.\s", text):
                    prev["text"] += " " + text
                    prev["spans"] = prev["spans"] + [{"text": " ", "font": "", "flags": 0}] + spans
                    prev["bbox"] = bb
                    continue
                paras.append({"kind": "head", "text": text, "spans": spans, "bbox": bb})
                continue
            cur.append(obj)
            last[0], last[1] = pno, bb[3]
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
    for p in paras:
        k = p["kind"]
        if k == "used":
            continue
        if k == "head":
            last_table = None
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
            continue
        P, band = p["obj"]
        cap = p.get("caption", "")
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
            if th:
                g = '<figure class="ft-table"><figcaption>%s</figcaption><div class="tbl-wrap">%s</div>%s</figure>' % (cap, th[0], th[1])
                header = th[2]
            elif not cap and last_table is not None:
                g = '<figure class="ft-fig">%s</figure>' % (snapshot(P, band, p.get("trimmed", False)) % "")
                header = None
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
    if not keep:
        sys.exit("No sections found")
    body = "".join(keep)
    used = set()

    def hid(m):
        i = slug(plain(m.group(2)))
        while i in used:
            i += "-x"
        used.add(i)
        return '<%s id="ft-%s">%s</%s>' % (m.group(1), i, m.group(2), m.group(1))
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
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
