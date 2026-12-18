"""Turn an article's final Word file (MycoAsia template) into the full text shown on its page.

    python tools/fulltext.py 202605 "C:/path/MycoAsia_2026-05_online.docx"
    python tools/fulltext.py 202502 "paper.docx" --supp "Supplementary Figures.docx"   (one --supp per extra file)

Older files without the template styles also work: all-bold paragraphs are read as headings
("2. Methods", "2.1 Site", "Acknowledgements") and paragraphs starting "Fig. 1" / "Table 1" as captions.

Writes data/fulltext/<id>.html and the figures to assets/fulltext/<id>/. Then run build.py.
The title, authors, abstract and references already appear on the page from articles.json and
article_extras.json, so only the sections from the Introduction onwards are kept (References left out).
Needs two packages:  python -m pip install mammoth pillow
"""
import html
import os
import re
import sys

import io

import mammoth
from PIL import Image

MAX_W = 1600  # figures are shrunk to this width and saved as WebP (Word files often hold 5-10 MB images)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

STYLE_MAP = """
p[style-name='MA Heading1'] => h2:fresh
p[style-name='MA Heading2'] => h3:fresh
p[style-name='MA Heading3'] => h4:fresh
p[style-name='MA Body'] => p:fresh
p[style-name='MA FigCaption'] => p.figcap:fresh
p[style-name='MA TableCaption'] => p.tabcap:fresh
p[style-name='MA TableNote'] => p.tabnote:fresh
p[style-name='MA Equation'] => p.eq:fresh
p[style-name='MA Image'] => p.img:fresh
p[style-name='MA References'] => p.ref:fresh
p[style-name='MA Taxon'] => p.taxon:fresh
p[style-name='MA Detail'] => p.detail:fresh
p[style-name='MA TableText'] => p:fresh
p[style-name='MA TableHead'] => p:fresh
p[style-name='MA Title'] => p.front:fresh
p[style-name='MA Authors'] => p.front:fresh
p[style-name='MA Affiliation'] => p.front:fresh
p[style-name='MA Metadata'] => p.front:fresh
p[style-name='MA Category'] => p.front:fresh
p[style-name='MA Copyright'] => p.front:fresh
"""

SKIP_HEADINGS = ("abstract", "references", "reference", "literature cited")


def plain(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", plain(s).lower()).strip("-")[:60] or "section"


NAMED_H2 = re.compile(r"^(abstract|introduction|materials? and methods|methods|results|discussion|results and discussion|"
                      r"conclusions?|outlook|acknowledge?ments?|references|funding( sources)?|conflicts? of interest|"
                      r"competing interests?|declaration of competing interests?|declaration of .*|data availability.*|"
                      r"authors?[’']? contributions?|ethic.*|supplementary (material|data|information)|appendix)$", re.I)
NAMED_H3 = re.compile(r"^(taxonomy|taxonomic treatment)$", re.I)
CAPTION = re.compile(r"^(?:<strong>)?\s*(fig(?:ure)?s?\.?|table|supplementary (?:fig(?:ure)?|table)\.?)\s*S?\d+", re.I)


def legacy_headings(h):
    """Older files (before the MycoAsia template): a paragraph that is all bold is a heading.
    '2. Methods' -> h2, '2.1 Site' -> h3, '2.1.1 ...' -> h4, plus the usual unnumbered section names."""
    def head(m):
        inner = m.group(1)
        t = plain(inner).rstrip(":")
        if re.match(r"^\d+\.\d+\.\d+\.?\s+\S", t):
            tag = "h4"
        elif re.match(r"^\d+\.\d+\.?\s+\S", t):
            tag = "h3"
        elif re.match(r"^\d+\.?\s+[A-Z]", t) or NAMED_H2.match(t):
            tag = "h2"
        elif NAMED_H3.match(t):
            tag = "h3"
        else:
            return m.group(0)  # a bold line that is not a heading (taxon name, label) stays as it is
        return "<%s>%s</%s>" % (tag, inner, tag)
    # images wrapped in bold, or sharing a paragraph with their caption
    h = re.sub(r"<p>(?:<br />|\s)+", "<p>", h)  # leading line breaks / spaces inside a paragraph
    h = re.sub(r"<p><strong>(?:<br />|\s)+", "<p><strong>", h)
    h = re.sub(r"<p><strong>((?:\s*<img [^>]+>)+)\s*", r"<p>\1<strong>", h)  # take images out of bold
    h = h.replace("<strong></strong>", "")
    h = re.sub(r"<p>((?:\s*<img [^>]+>)+)\s*((?:<strong>)?\s*(?:Fig|Table)(?:(?!</?p>).)*?)</p>", r"<p>\1</p><p>\2</p>", h)
    h = re.sub(r"<p>\s*</p>", "", h)

    def cap(m):
        kind = "tabcap" if "table" in plain(m.group(1)).lower()[:25] else "figcap"
        return '<p class="%s">%s</p>' % (kind, m.group(1))

    def outside_tables(text):
        text = re.sub(r"<p><strong>((?:(?!</?p>).)*?)</strong>\s*</p>", head, text)
        return re.sub(r"<p>((?:(?!</?p>).)*?)</p>", lambda m: cap(m) if CAPTION.match(m.group(1)) else m.group(0), text)
    # headings and captions are only looked for outside tables (bold table cells are not headings)
    parts = re.split(r"(<table>.*?</table>)", h, flags=re.S)
    return "".join(p if p.startswith("<table>") else outside_tables(p) for p in parts)


def main(art_id, docx, supps=()):
    if not re.fullmatch(r"\d{6}", art_id):
        sys.exit("The article id looks like 202605")
    img_dir = os.path.join(ROOT, "assets", "fulltext", art_id)
    os.makedirs(img_dir, exist_ok=True)
    for f in os.listdir(img_dir):  # a re-run replaces the old figures
        os.remove(os.path.join(img_dir, f))
    count = [0]

    def save_image(image):
        count[0] += 1
        with image.open() as src:
            data = src.read()
        try:
            im = Image.open(io.BytesIO(data))
            im.load()
        except Exception:
            sys.exit("Figure %d is %s, which cannot be read; save it in Word as PNG or JPEG and run again." % (count[0], image.content_type))
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
        if im.width > MAX_W:
            im = im.resize((MAX_W, round(im.height * MAX_W / im.width)), Image.LANCZOS)
        name = "fig-%d.webp" % count[0]
        im.save(os.path.join(img_dir, name), "WEBP", quality=84, method=6)
        return {"src": "/assets/fulltext/%s/%s" % (art_id, name), "width": str(im.width), "height": str(im.height)}

    with open(docx, "rb") as f:
        result = mammoth.convert_to_html(f, style_map=STYLE_MAP, convert_image=mammoth.images.img_element(save_image))
    unknown = sorted({m.message for m in result.messages if "Unrecognised" in m.message})
    if unknown:
        print("Note, styles not in the MycoAsia template (shown as plain paragraphs):\n  " + "\n  ".join(unknown))
    h = result.value
    if "<h2>" not in h:
        print("No MycoAsia template headings: reading bold paragraphs as headings (older articles).")
        h = legacy_headings(h)

    # Split into sections at each h2 and keep the ones the page does not already show
    parts = re.split(r"(?=<h2>)", h)
    keep = []
    for p in parts:
        m = re.match(r"<h2>(.*?)</h2>", p)
        if not m:
            continue  # front matter before the first heading (title, authors, metadata)
        title = re.sub(r"^\d+(\.\d+)*\.?\s*", "", plain(m.group(1))).lower()
        if title in SKIP_HEADINGS:
            continue
        keep.append(p)
    if not keep:
        sys.exit("No sections found: is this file in the MycoAsia template (MA Heading1 headings)?")
    body = "".join(keep)

    # Supplementary files (separate Word files): their figures and tables are added at the end
    supp_html = ""
    for sf in supps:
        with open(sf, "rb") as f:
            s = mammoth.convert_to_html(f, style_map=STYLE_MAP, convert_image=mammoth.images.img_element(save_image)).value
        s = legacy_headings(s)
        first = re.search(r'<p[^>]*>\s*<img |<table>|<p class="(?:fig|tab)cap">', s)  # skip the title/author lines
        if not first:
            sys.exit("No figure or table found in %s" % sf)
        supp_html += s[first.start():]
    if supp_html:
        if re.search(r"<h2>(?:\d+\.?\s*)?Supplementary material</h2>", body, re.I):
            body += supp_html  # the article already ends with a Supplementary material section
        else:
            body += "<h2>Supplementary material</h2>" + supp_html

    # An image in a bold/italic run (Word's paragraph formatting) is still a figure: drop the wrapper
    body = re.sub(r'<(strong|em)>\s*((?:<img [^>]+>\s*)+)</\1>', r'\2', body)

    # Figures: an image paragraph followed by its caption becomes <figure>
    IMGP = r'<p(?: class="img")?>\s*(?:<img [^>]+>\s*)+</p>\s*'

    def fig(m):
        imgs, cap = re.findall(r"<img [^>]+>", m.group(1)), m.group(2)
        alt = html.escape(plain(cap)[:200], quote=True)
        imgs = [im.replace("<img ", '<img loading="lazy" alt="%s" ' % (alt if k == 0 else ""), 1) for k, im in enumerate(imgs)]
        cls = "ft-fig multi" if len(imgs) > 1 else "ft-fig"
        return '<figure class="%s">%s<figcaption>%s</figcaption></figure>' % (cls, "".join(imgs), cap)
    body = re.sub(r'((?:%s)+)<p class="figcap">(.*?)</p>' % IMGP, fig, body, flags=re.S)
    body = re.sub(r'<p(?: class="img")?>\s*((?:<img [^>]+>\s*)+)</p>', lambda m: '<figure class="ft-fig">%s</figure>' % m.group(1).replace("<img ", '<img loading="lazy" alt="" '), body)

    # Tables: caption, table, then any notes become one <figure>
    def tbl(m):
        notes = "".join(re.findall(r'<p class="tabnote">.*?</p>', m.group(3) or "", re.S))
        return '<figure class="ft-table"><figcaption>%s</figcaption><div class="tbl-wrap">%s</div>%s</figure>' % (m.group(1), m.group(2), notes)
    body = re.sub(r'<p class="tabcap">(.*?)</p>\s*(<table>.*?</table>)((?:\s*<p class="tabnote">.*?</p>)*)', tbl, body, flags=re.S)

    # Heading ids for the contents list
    used = set()

    def hid(m):
        i = slug(m.group(2))
        while i in used:
            i += "-x"
        used.add(i)
        return '<%s id="ft-%s">%s</%s>' % (m.group(1), i, m.group(2), m.group(1))
    body = re.sub(r"<(h[234])>(.*?)</\1>", hid, body)
    body = re.sub(r"<a href=", '<a rel="noopener" href=', body)

    os.makedirs(os.path.join(ROOT, "data", "fulltext"), exist_ok=True)
    out = os.path.join(ROOT, "data", "fulltext", art_id + ".html")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(body + "\n")
    print("Wrote %s (%d sections, %d figures). Now run: python build.py" % (os.path.relpath(out, ROOT), len(keep), count[0]))


if __name__ == "__main__":
    args = sys.argv[1:]
    supps = []
    while "--supp" in args:
        k = args.index("--supp")
        supps.append(args[k + 1])
        del args[k:k + 2]
    if len(args) != 2:
        sys.exit(__doc__)
    main(args[0], args[1], supps)
