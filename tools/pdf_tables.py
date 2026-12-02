"""Rebuild ruled tables in a published PDF as HTML tables.

    python tools/pdf_tables.py <pdf> <first_page> <last_page> [--top Y] [--bottom Y]

Pages are 1-based (as printed by a PDF viewer). The table must have ruled cell
borders (lines or thin boxes): the rules give the rows and columns. A row whose
inner column rules are missing becomes one cell spanning the whole row (e.g. a
genus heading inside a checklist). A header row repeated at the top of later
pages is dropped. Italic and bold text is kept. Prints the <table> to stdout;
paste it into data/fulltext/<id>.html in place of the table pictures.

Tables without rules: give --cols with the x position (points) where each column
starts; rows are separated by blank lines. --cont REGEX: on a new page, a first row
whose first cell does not match REGEX continues the row before it.
--keep-hyphens keeps a hyphen at a line end (compound names) instead of joining the word.

--top/--bottom limit the area on the first/last page (PDF points from the top),
to leave out a caption or text above or below the table.
"""
import html
import re
import sys

import pymupdf


def rules(page, clip):
    """Horizontal and vertical rules inside clip, from lines and thin boxes."""
    hs, vs = [], []
    for d in page.get_drawings():
        for it in d["items"]:
            if it[0] == "l":
                a, b = it[1], it[2]
                r = pymupdf.Rect(min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y))
            elif it[0] == "re":
                r = it[1]
            else:
                continue
            if not r.intersects(clip) and not clip.contains(r):
                continue
            if r.height <= 2 and r.width > 4:
                hs.append((r.y0 + r.y1) / 2 if r.height else r.y0)
                hs_x.append((r.x0, r.x1, (r.y0 + r.y1) / 2))
            elif r.width <= 2 and r.height > 4:
                vs.append(((r.x0 + r.x1) / 2, r.y0, r.y1))
            elif r.width > 4 and r.height > 4 and d.get("fill") is None or (r.width > 4 and r.height > 4 and d.get("color") is not None):
                # a stroked box: its four sides are rules
                hs_x.append((r.x0, r.x1, r.y0)); hs_x.append((r.x0, r.x1, r.y1))
                hs += [r.y0, r.y1]
                vs += [(r.x0, r.y0, r.y1), (r.x1, r.y0, r.y1)]
    return hs, vs


def cluster(vals, tol=2.0):
    out = []
    for v in sorted(vals):
        if out and v - out[-1][-1] <= tol:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(c) / len(c) for c in out]


def cell_html(page, rect, br=False):
    """Text of one cell: lines joined; a word broken across lines without a hyphen
    (a long word filling the cell) is joined back."""
    lines = []
    for b in page.get_text("dict", clip=rect)["blocks"]:
        for l in b.get("lines", []):
            spans = [s for s in l["spans"] if s["text"].strip() or s["text"] == " "]
            if not spans:
                continue
            cx = (l["bbox"][0] + l["bbox"][2]) / 2
            cy = (l["bbox"][1] + l["bbox"][3]) / 2
            if not (rect.x0 - 1 <= cx <= rect.x1 + 1 and rect.y0 - 1 <= cy <= rect.y1 + 1):
                continue
            lines.append((l["bbox"], spans))
    return join_lines(lines, rect, br)


KEEP_HYPHENS = False
ROWSTART = None   # --rowstart REGEX: an italic line in the first column matching it starts a new row
RUNNING = re.compile(r"(?i)journal of modern mycology|www\.mycoasia\.org|issn:? ?\d{4}|^\s*\d{4}/\d{2}\s*$|doi\.org/10\.59265")


def join_lines(lines, rect, br=False):
    # merge pieces on the same baseline
    lines.sort(key=lambda x: (round(x[0][3]), x[0][0]))
    merged = []
    for bb, sp in lines:
        if merged and abs(merged[-1][0][3] - bb[3]) < 2:
            pb, ps = merged[-1]
            merged[-1] = ((pb[0], min(pb[1], bb[1]), bb[2], max(pb[3], bb[3])), ps + [{"text": " ", "flags": 0, "font": ""}] + sp)
        else:
            merged.append((bb, sp))
    out = ""
    for i, (bb, sp) in enumerate(merged):
        h = ""
        for s in sp:
            t = html.escape(s["text"])
            if not t.strip():
                h += t
                continue
            it = s["flags"] & 2 or "Italic" in s["font"] or "Oblique" in s["font"]
            bd = s["flags"] & 16 or "Bold" in s["font"]
            if bd:
                t = "<strong>%s</strong>" % t
            if it:
                t = "<em>%s</em>" % t
            h += t
        h = re.sub(r"\s+", " ", h).strip()
        if not out:
            out = h
            continue
        prev_bb = merged[i - 1][0]
        prev_text = re.sub(r"<[^>]+>", "", out)
        one_word = " " not in re.sub(r"<[^>]+>", "", re.sub(r"\s+", " ", "".join(s["text"] for s in merged[i - 1][1]).strip()))
        fills = prev_bb[2] > rect.x1 - 0.12 * rect.width
        nxt = re.sub(r"<[^>]+>", "", h)
        if br:
            out += "<br>" + h
        elif prev_text.endswith("-") and nxt[:1].islower():
            out = (out if KEEP_HYPHENS else re.sub(r"-((?:</\w+>)*)$", r"\1", out)) + h
        elif one_word and fills and nxt[:1].islower():
            out += h
        else:
            out += " " + h
    out = out.replace("</em><em>", "").replace("</em> <em>", " ").replace("</strong><strong>", "").replace("</strong> <strong>", " ")
    return re.sub(r"\s+", " ", out).strip()


def table_rows(page, clip):
    global hs_x
    hs_x = []
    hs, vs = rules(page, clip)
    ys = [y for y in cluster(hs) if clip.y0 - 2 <= y <= clip.y1 + 2]
    # table x extent from the horizontal rules
    x0 = min(a for a, b, y in hs_x) if hs_x else clip.x0
    x1 = max(b for a, b, y in hs_x) if hs_x else clip.x1
    xs_all = cluster([v[0] for v in vs])
    rows = []
    for ya, yb in zip(ys, ys[1:]):
        if yb - ya < 3:
            continue
        mid = (ya + yb) / 2
        # vertical rules crossing this row
        xs = sorted(x for x in xs_all if any(abs(v[0] - x) <= 2 and v[1] <= mid <= v[2] for v in vs))
        xs = [x for x in xs if x0 + 3 < x < x1 - 3]
        bounds = [x0] + xs + [x1]
        cells = []
        for a, b in zip(bounds, bounds[1:]):
            if b - a < 3:
                continue
            cells.append((a, b, cell_html(page, pymupdf.Rect(a, ya, b, yb))))
        if not any(c[2] for c in cells):
            continue
        if not any(c[2] for c in cells[1:]):
            # a heading row (only the first cell has text): one cell across the table
            cells = [(x0, x1, cell_html(page, pymupdf.Rect(x0, ya, x1, yb), br=True))]
        rows.append(cells)
    return rows


def text_rows(page, clip, cols, gap=6):
    """Rows of a table without rules: columns start at the x positions in cols,
    a new row starts after a blank line. A line in the first column that runs
    into the next column is a heading across the table."""
    W = page.rect.width
    lines = []
    for b in page.get_text("dict", clip=clip)["blocks"]:
        for l in b.get("lines", []):
            if not any(s["text"].strip() for s in l["spans"]):
                continue
            if RUNNING.search("".join(s["text"] for s in l["spans"])):
                continue
            bb = l["bbox"]
            if not (clip.y0 - 1 <= (bb[1] + bb[3]) / 2 <= clip.y1 + 1):
                continue
            lines.append((bb, l["spans"]))
    lines.sort(key=lambda x: (x[0][1], x[0][0]))
    groups = []
    for bb, sp in lines:
        bold = all(s["flags"] & 16 or "Bold" in s["font"] for s in sp if s["text"].strip())
        if bold and not groups:
            groups.append({"lines": [(bb, sp)], "y1": bb[3], "head": True})
            continue
        first = next((s for s in sp if s["text"].strip()), None)
        starts = (ROWSTART and bb[0] < cols[0] + 6 and first is not None and (first["flags"] & 2 or "Italic" in first["font"])
                  and ROWSTART.match("".join(s["text"] for s in sp).strip()))
        if groups and bb[1] - groups[-1]["y1"] <= gap and not (groups[-1].get("head") and not bold) and not (starts and groups[-1]["lines"]):
            g = groups[-1]
        else:
            g = {"lines": [], "y1": 0}
            if starts and groups:
                # lines of the other columns set level with this one belong to the new row
                prev = groups[-1]
                moved = [l for l in prev["lines"] if l[0][1] >= bb[1] - 3]
                prev["lines"] = [l for l in prev["lines"] if l[0][1] < bb[1] - 3]
                prev["y1"] = max([l[0][3] for l in prev["lines"]] or [0])
                g["lines"] = moved
                g["y1"] = max([l[0][3] for l in moved] or [0])
            groups.append(g)
        g["lines"].append((bb, sp))
        g["y1"] = max(g["y1"], bb[3])
    edges = list(cols) + [W]
    rows = []
    for g in groups:
        if not g["lines"]:
            continue
        full = [l for l in g["lines"] if l[0][0] < edges[1] - 3 and l[0][2] > edges[1] + 8]
        if full and len(full) == len(g["lines"]):
            rows.append([(edges[0], edges[-1], join_lines(list(g["lines"]), pymupdf.Rect(edges[0], 0, edges[-1], 1), br=True))])
            continue
        cells = []
        for i in range(len(cols)):
            a, b = edges[i], edges[i + 1]
            ls = [l for l in g["lines"] if a - 4 <= l[0][0] < b - 4]
            cells.append((a, b, join_lines(ls, pymupdf.Rect(a, 0, b, 1)) if ls else ""))
        rows.append(cells)
    return rows


def main(pdf, first, last, top=None, bottom=None, cols=None, cont=None):
    doc = pymupdf.open(pdf)
    all_rows = []
    for pno in range(first - 1, last):
        page = doc[pno]
        H = page.rect.height
        clip = pymupdf.Rect(0, top if (pno == first - 1 and top) else 0.06 * H, page.rect.width,
                            bottom if (pno == last - 1 and bottom) else 0.93 * H)
        if cols:
            rows = text_rows(page, clip, cols)
            # a row broken by the page: the first row of the page continues the last one
            if cont and all_rows and all_rows[-1] and rows and len(rows[0]) == len(cols) and not re.match(cont, rows[0][0][2]):
                prev = all_rows[-1][-1]
                all_rows[-1][-1] = [(a, b, (t + " " + u).strip()) for (a, b, t), (_, _, u) in zip(prev, rows[0])]
                rows = rows[1:]
            all_rows.append(rows)
        else:
            all_rows.append(table_rows(page, clip))
    # column grid: the cell edges of the rows with the most cells, per page
    ncol = max(len(r) for rows in all_rows for r in rows)
    grid_all = cluster([e for rows in all_rows for r in rows if len(r) == ncol for c in r for e in c[:2]], 3)

    def span(a, b, grid):
        return max(1, sum(1 for g in grid if a + 3 < g < b - 3) + 1)

    header = None
    out = ["<table>"]
    for pi, rows in enumerate(all_rows):
        grid = cluster([e for r in rows if len(r) == ncol for c in r for e in c[:2]], 3) or grid_all
        for ri, cells in enumerate(rows):
            texts = [c[2] for c in cells]
            if pi == 0 and ri == 0:
                header = texts
                out.append("<thead><tr>" + "".join("<th>%s</th>" % re.sub(r"</?strong>", "", t) for t in texts) + "</tr></thead><tbody>")
                continue
            if ri == 0 and [re.sub(r"<[^>]+>|\s", "", t) for t in texts] == [re.sub(r"<[^>]+>|\s", "", t) for t in header]:
                continue
            if len(cells) == 1 and ncol > 1:
                out.append('<tr><td colspan="%d">%s</td></tr>' % (ncol, texts[0]))
                continue
            ns = [1] * len(cells)
            if len(cells) < ncol:
                for g in (grid, grid_all):
                    ns = [span(a, b, g) for a, b, t in cells]
                    if sum(ns) == ncol:
                        break
                else:
                    ns = [1] * len(cells)
                    w = max(range(len(cells)), key=lambda i: cells[i][1] - cells[i][0])
                    ns[w] = ncol - len(cells) + 1
            tds = ['<td colspan="%d">%s</td>' % (n, c[2]) if n > 1 else "<td>%s</td>" % c[2] for n, c in zip(ns, cells)]
            out.append("<tr>" + "".join(tds) + "</tr>")
    out.append("</tbody></table>")
    return "".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    top = bottom = None
    if "--top" in a:
        i = a.index("--top"); top = float(a[i + 1]); del a[i:i + 2]
    if "--bottom" in a:
        i = a.index("--bottom"); bottom = float(a[i + 1]); del a[i:i + 2]
    cols = cont = None
    if "--cols" in a:
        i = a.index("--cols"); cols = [float(v) for v in a[i + 1].split(",")]; del a[i:i + 2]
    if "--cont" in a:
        i = a.index("--cont"); cont = a[i + 1]; del a[i:i + 2]
    if "--rowstart" in a:
        i = a.index("--rowstart"); ROWSTART = re.compile(a[i + 1]); del a[i:i + 2]
    if "--keep-hyphens" in a:
        a.remove("--keep-hyphens"); KEEP_HYPHENS = True
    print(main(a[0], int(a[1]), int(a[2]), top, bottom, cols, cont))
