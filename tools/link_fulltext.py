"""Add hyperlinks to an article's full text (data/fulltext/<id>.html).

    python tools/link_fulltext.py 202609

Author-year citations link to their entry in the reference list (#ref-1, #ref-2 ...), "Fig. 2" and "Table 1"
link to that figure or table, and web addresses open in a new tab. Run it after tools/fulltext.py; it can be
run again safely. It lists every citation-like year that it could not link.
"""
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def labels(refs):
    """{'Katoh & Standley, 2013': 12, 'Edgar, 2016a': 25, ...}"""
    out = {}
    for n, r in enumerate(refs, 1):
        m = re.match(r"(.+?) \((\d{4}[a-z]?)\)", re.sub(r"</?i>", "", r))
        if not m:
            continue
        who, year = m.groups()
        names = re.findall(r"(?:^|, & |, … |, )([^,&…]+), (?:[A-Z][a-z]?\.[ -]?)+", who)
        if not names:
            name = who.rstrip(".")
        elif len(names) == 1 and "&" not in who:
            name = names[0]
        elif len(names) == 2 and "…" not in who:
            name = " & ".join(names)
        else:
            name = names[0] + " et al."
        out.setdefault("%s, %s" % (name, year), n)
    return out


def outside_links(t, fn):
    """Apply fn to the text between tags, but not inside links or headings."""
    parts, depth = re.split(r"(<[^>]+>)", t), 0
    for i, p in enumerate(parts):
        if p.startswith("<"):
            if re.match(r"<(a|h[1-6])\b", p):
                depth += 1
            elif re.match(r"</(a|h[1-6])>", p):
                depth -= 1
        elif p and not depth:
            parts[i] = fn(p)
    return "".join(parts)


def add_ids(t):
    """Give each figure and table an id (fig-1, table-1), taken from its caption."""
    def one(m):
        cap = re.search(r"<figcaption>\s*(?:<strong>)?\s*(Fig(?:ure)?\.?|Table)\s*(\d+)", m.group(0))
        if not cap or ' id="' in m.group(1):
            return m.group(0)
        kind = "table" if cap[1] == "Table" else "fig"
        return m.group(0).replace("<figure", '<figure id="%s-%s"' % (kind, cap[2]), 1)
    return re.sub(r"(<figure[^>]*>).*?</figure>", one, t, flags=re.S)


def link_floats(t):
    ids, caps = set(re.findall(r'id="([^"]+)"', t)), []

    def link(kind, number, shown):
        target = "%s-%s" % (kind, number)
        return '<a href="#%s">%s</a>' % (target, shown) if target in ids else shown

    def several(m):
        return m[1] + re.sub(r"(\d+)[A-Z]?", lambda k: link("fig", k[1], k[0]), m[2])

    def in_text(s):
        s = re.sub(r"\bTable (\d+)", lambda m: link("table", m[1], m[0]), s)
        s = re.sub(r"\b(Figs\. |Figures )(\d+[A-Z]?(?:(?:, | and |–)\d+[A-Z]?)*)", several, s)
        return re.sub(r"\b(?:Fig\. |Figure )(\d+)[A-Z]?", lambda m: link("fig", m[1], m[0]), s)

    def hide(m):  # a caption's own label is not a link
        caps.append(m[0])
        return "\x00%d\x00" % (len(caps) - 1)
    t = re.sub(r"<figcaption>\s*(?:<strong>)?\s*(?:Fig(?:ure)?\.?|Table)\s*\d+", hide, t)
    return re.sub("\x00(\\d+)\x00", lambda m: caps[int(m[1])], outside_links(t, in_text))


def main(aid):
    path = os.path.join(ROOT, "data", "fulltext", aid + ".html")
    with open(path, encoding="utf-8", newline="") as fh:
        t = fh.read()
    with open(os.path.join(ROOT, "data", "article_extras.json"), encoding="utf-8") as fh:
        refs = json.load(fh)[aid]["references"]
    before = re.sub(r"<[^>]+>", "", t)
    t = add_ids(t)
    lab = {html.escape(k, quote=False): n for k, n in labels(refs).items()}
    cite = re.compile(r"(?<!\w)(" + "|".join(re.escape(k) for k in sorted(lab, key=len, reverse=True)) + r")(?!\w)")
    t = outside_links(t, lambda s: cite.sub(lambda m: '<a href="#ref-%d">%s</a>' % (lab[m[1]], m[1]), s))
    t = link_floats(t)
    web = re.compile(r"(?<![\w/@.])(https?://[^\s<]*[\w/]|www\.[\w-]+(?:\.[\w-]+)+(?:/[\w./-]*\w)?|usegalaxy\.eu)")
    t = outside_links(t, lambda s: web.sub(lambda m: '<a href="%s" target="_blank" rel="noopener">%s</a>' % (
        m[1] if m[1].startswith("http") else "https://" + m[1], m[1]), s))
    assert re.sub(r"<[^>]+>", "", t) == before, "the text changed"
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(t)
    left = re.sub(r"<a .*?</a>", "", t, flags=re.S)
    cited = [int(x) for x in re.findall(r'href="#ref-(\d+)', t)]
    print("citations linked:", len(cited), "to", len(set(cited)), "of", len(refs), "references")
    print("figure and table links:", len(re.findall(r'href="#(?:fig|table)-', t)))
    print("web addresses:", re.findall(r'<a href="(http[^"]+)', t))
    print("not linked:", re.findall(r"[^<>]{0,40}, (?:19|20)\d\d[a-z]?(?=[;)])", left))
    print("references without a link:", [refs[n - 1][:40] for n in sorted(set(range(1, len(refs) + 1)) - set(cited))])


if __name__ == "__main__":
    main(sys.argv[1])
