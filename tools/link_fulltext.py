"""Add hyperlinks to the full text of articles (data/fulltext/<id>.html).

    python tools/link_fulltext.py 202609          one article, with a full report
    python tools/link_fulltext.py all             every article, one line each
    python tools/link_fulltext.py all --dry-run   the same, without writing

Author-year citations link to their entry in the reference list (#ref-1, #ref-2 ...), "Fig. 2" and "Table 1"
link to that figure or table, and web addresses open in a new tab. Run it after tools/fulltext.py; it can be
run again safely. The words of the article never change.

A citation is linked only when its author(s) and year fit exactly one reference. If the reference list has no
such entry, or two that fit equally well, it stays plain text and is listed in the report.
"""
import html
import json
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INLINE = {"em", "i", "strong", "b", "sup", "sub", "span", "u", "small"}
YEAR = r"(?:1[789]|20)\d\d"
MONTH = r"(?:Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?,? \d{4}$"
WALL = "\x00"  # stands for a link, a heading or the edge of a paragraph or cell: no citation runs across it


def fold(s):
    """Same length as s, without accents and curly quotes, so 'Kõljalg' in the text finds 'Koljalg' in the list."""
    special = {"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "ı": "i", "’": "'", "‘": "'", "‐": "-", "‑": "-", "\xa0": " "}
    return "".join(special.get(c) or unicodedata.normalize("NFD", c)[0] for c in s)


# ---------------------------------------------------------------- reference list
def surnames(who):
    """Surnames in the author part of a reference, for 'Romano GY, Mckibben MA' and 'Romano, G. Y., & Mckibben, M.'"""
    who = re.sub(r"\(?\b[Ee]ds?\b\.?\)?", "", who).strip(" ,;")
    parts = [p.strip(" &") for p in re.split(r"[,;]|…|\.\.\.|\s&\s|\band\b|\bet al\b\.?", who) if p.strip(" .&")]
    dotted = r"(?:-?[A-Z][a-z]?\.[ -]*)*(?:-?[A-Z]\.?)?(?: ?(?:Jr|Sr)\.?)?"  # 'T. W.', 'K.-H.' or 'K', never 'Li'
    apa = len(parts) > 1 and bool(re.fullmatch(dotted + r"(?: ?[a-z' ]+)?", parts[1]))
    out = []
    for p in parts:
        if apa:
            if re.fullmatch(dotted, p):
                continue
            m = re.match(r"(.+?) (?:-?[A-Z]\.[ -]*)+$", p)  # 'Stephenson S. L.' among names with commas
            names = [m[1] if m else p.strip(" .")]
        else:
            m = re.match(r"(.+?) ([A-Z]{1,5}(?:-[A-Z]{1,3})?)(?: (?:Jr|Sr)| ((?:[Vv][ao]n|de|del|der|den|la|dos|da)\b[a-z ]*))?$", p.strip(" ."))
            if not m and re.fullmatch(r"[A-Z]{1,3}", p.strip(" .")):
                continue
            names = [m[1] if m else p.strip(" .")]
            if m and m[3]:  # 'Aa HA van der' is cited as 'van der Aa'
                names.append(m[3].strip() + " " + m[1])
        bare = re.sub(r" (?:Jr|Sr)\.?$", "", names[0])
        out.append(list(dict.fromkeys(names + [bare])))
    return out


def reference(n, r):
    r = fold(re.sub(r"</?i>", "", r))
    m = re.match(r"(.{2,}?)[ ,]*\(?\b(%s)([a-z]?)\b\)?" % YEAR, r)
    if not m:
        return None
    who = m[1].strip(" ,;(")
    people = surnames(who)
    many = len(people) > 2 or bool(re.search(r"et al|…|\.\.\.", who))
    full = [who.strip(" .")]
    if not re.search(r"\b[A-Z]\.|\b[A-Z]{1,4}\b", who):  # an organisation: also without 'The', and its initials
        full.append(re.sub(r"^The ", "", full[0]))
        initials = "".join(re.findall(r"\b[A-Z]", full[1]))
        if len(initials) > 2:
            full.append(initials)
    return {"n": n, "year": m[2], "letter": m[3], "who": who, "full": full, "people": people, "many": many}


# ---------------------------------------------------------------- the article's text
def characters(t):
    """The visible characters with their positions in the HTML; links, headings and block edges become walls."""
    chars, where, depth = [], [], 0
    for m in re.finditer(r"<[^>]+>|&#?\w+;|.", t, flags=re.S):
        s = m[0]
        if s[0] == "<" and len(s) > 1:
            tag = re.match(r"</?(\w+)", s)
            name = tag[1].lower() if tag else ""
            if name == "a" or re.fullmatch(r"h[1-6]", name):
                depth += -1 if s[1] == "/" else 1
            if name not in INLINE:
                chars.append(WALL)
                where.append((m.start(), m.end()))
        elif depth:
            continue
        else:
            c = html.unescape(s) if s[0] == "&" and len(s) > 1 else s
            chars.append(c if len(c) == 1 else "?")
            where.append((m.start(), m.end()))
    return "".join(chars), where


def wrap(t, spans):
    """Put <a href> around the given (start, end, attributes) pieces of the HTML."""
    for a, b, attr in sorted(spans, reverse=True):
        t = t[:a] + "<a %s>" % attr + t[a:b] + "</a>" + t[b:]
    return t


def balanced(piece):
    open_tags = []
    for close, name in re.findall(r"<(/?)(\w+)", piece):
        if not close:
            open_tags.append(name)
        elif not open_tags or open_tags.pop() != name:
            return False
    return not open_tags


def link_citations(t, refs):
    refs = [x for x in (reference(n, r) for n, r in enumerate(refs, 1)) if x]
    first = {}
    for x in refs:
        names = set(x["full"]) | set(x["people"][0] if x["people"] else [])
        for name in names:
            for form in {name, name[:1].upper() + name[1:]} | ({name[:1].lower() + name[1:]} if re.match("(Du|De|Van|Von|Da|La|Le) ", name) else set()):
                first.setdefault(form, []).append(x)
    if not first:
        return t, 0
    plain, where = characters(t)
    text = fold(plain)
    sur = "|".join(re.escape(k) for k in sorted(first, key=len, reverse=True))
    other = r"(?:(?:van|von|de|del|dela|der|den|la|le|da|dos|di|Van|Von|De|Del|La|Le|Dela) ){0,2}[A-Z][\w'-]+(?:(?: de| van)? [A-Z][\w'-]+)?"
    one = YEAR + r"[a-z]?(?:\s?(?:,|&|and)\s?[a-z]\b(?!\.))*"
    pattern = re.compile(
        r"(?<![\w-])(?P<sur>" + sur + r")(?:'s)?"
        r"(?P<mid>,?\s+et\.?\s?al\b\.?(?:'s)?|(?:,\s" + other + r")*,?\s(?:&|and)\s(?P<second>" + other + r")(?:'s)?|)"
        r"[\s,.]*[(\[]?\s*(?P<years>" + one + r"(?:\s*(?:,|;|&|and)\s*" + one + r")*)(?!\d)")
    spans, last = [], 0
    for m in pattern.finditer(text):
        before = text[max(0, m.start() - 40):m.start()]
        if not m["mid"] and re.search(r"[A-Z][\w'.-]+,?\s(?:&|and)\s$", before):  # the second author of a pair not in the list
            continue
        found = []
        for y in re.finditer(r"(%s)([a-z]?)((?:\s?(?:,|&|and)\s?[a-z]\b(?!\.))*)" % YEAR, m["years"]):
            start = m.start("years") + y.start()
            found.append((y[1], y[2], start, start + len(y[1] + y[2])))
            for k in re.finditer(r"\b[a-z]\b", y[3]):
                at = m.start("years") + y.start(3) + k.start()
                found.append((y[1], k[0], at, at + 1))
        for i, (year, letter, a, b) in enumerate(found):
            n = pick(first[m["sur"]], m, year, letter)
            if not n:
                continue
            whole = i == 0
            s, e = (m.start() if whole else a), b
            if whole and re.search(r"[(\[]", text[m.end("mid"):a]) and text[e:e + 1] in (")", "]"):
                e += 1
            A, B = where[s][0], where[e - 1][1]
            if not balanced(t[A:B]):
                A, B = where[a][0], where[b - 1][1]
            if A < last or not balanced(t[A:B]):
                continue
            last = B
            spans.append((A, B, 'href="#ref-%d"' % n))
    return wrap(t, spans), len(spans)


def pick(cands, m, year, letter):
    """The one reference meant by this citation, or None."""
    c = [x for x in cands if x["year"] == year and x["letter"] == letter]
    c = list({x["n"]: x for x in c}.values())
    if m["second"]:
        listed = len(re.findall(r",", m["mid"].rstrip())) > 1
        second = m["second"]
        if listed:
            c = [x for x in c if x["many"]]
        else:
            c = [x for x in c if len(x["people"]) > 1 and any(
                second == p or second.lower() == p.lower() or second.startswith(p + " ") for p in x["people"][1])]
            c = [x for x in c if not x["many"]] or c
    elif m["mid"]:
        c = [x for x in c if x["many"]] or [x for x in c if len(x["people"]) > 1] or c
    else:
        c = [x for x in c if (not x["many"] and len(x["people"]) < 2) or m["sur"] in x["full"]]
    return c[0]["n"] if len(c) == 1 else None


# ---------------------------------------------------------------- figures, tables, web addresses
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


LABEL = r"<figcaption>(?:\s|<(?:strong|em|b|i)>)*(Fig(?:ure)?s?\.?|Table)\s*(\d+)(?![\d.]*\d)"


def add_ids(t):
    """Give each figure and table an id (fig-1, table-1), taken from its caption."""
    seen = set(re.findall(r'id="([^"]+)"', t))

    def one(m):
        cap = re.search(LABEL, m.group(0))
        if not cap or ' id="' in m.group(1):
            return m.group(0)
        new = "%s-%s" % ("table" if cap[1] == "Table" else "fig", cap[2])
        if new in seen:  # 'Table 1 (continued)'
            return m.group(0)
        seen.add(new)
        return m.group(0).replace("<figure", '<figure id="%s"' % new, 1)
    return re.sub(r"(<figure[^>]*>).*?</figure>", one, t, flags=re.S)


def link_floats(t):
    ids, caps = set(re.findall(r'id="([^"]+)"', t)), []

    def link(kind, number, shown):
        target = "%s-%s" % (kind, number)
        return '<a href="#%s">%s</a>' % (target, shown) if target in ids else shown

    def several(kind):
        return lambda m: m[1] + re.sub(r"(\d+)[A-Za-z]?\b", lambda k: link(kind, k[1], k[0]), m[2])

    more = r"(\d+[A-Za-z]?\b(?:(?:,\s?|\s?&amp;\s?|,?\sand\s|\s?[–-]\s?)\d+[A-Za-z]?\b)+)"
    own = r"(?<![\w-])(?<!Supplementary )(?<!supplementary )(?<!Suppl\. )"

    def in_text(s):
        s = re.sub(own + r"(Tables?\s)" + more, several("table"), s)
        s = re.sub(own + r"((?:Figs?\.?|Figures?|figs?\.|figures?)\s?)" + more, several("fig"), s)
        parts = re.split(r"(<a .*?</a>)", s)
        for i in range(0, len(parts), 2):
            parts[i] = re.sub(own + r"[Tt]able\s?(\d+)\b", lambda m: link("table", m[1], m[0]), parts[i])
            parts[i] = re.sub(own + r"(?:Figs?\.?|Figures?|figs?\.|figures?)\s?(\d+)(?:\s?[A-Za-z])?\b(?![.]\d)",
                              lambda m: link("fig", m[1], m[0]), parts[i])
        return "".join(parts)

    def hide(m):  # a caption's own label is not a link
        caps.append(m[0])
        return "\x00%d\x00" % (len(caps) - 1)
    t = re.sub(LABEL, hide, t)
    return re.sub("\x00(\\d+)\x00", lambda m: caps[int(m[1])], outside_links(t, in_text))


def link_web(t):
    web = re.compile(r"(?<![\w/@.])(https?://[^\s<]*[\w/]|www\.[\w-]+(?:\.[\w-]+)+(?:/[^\s<;,()]*[\w/])?|usegalaxy\.eu)")

    def one(m):
        url = re.sub("[\u200b\u200c\u200d\ufeff]", "", m[1])  # invisible characters copied from Word
        host = re.sub("^https?://", "", url).split("/")[0]
        if not re.search(r"\.[a-z]{2,}$", host) or host.count(".") == 1 and host.startswith("www."):
            return m[0]  # an address broken by a space
        return '<a href="%s" target="_blank" rel="noopener">%s</a>' % (url if url.startswith("http") else "https://" + url, m[1])
    return outside_links(t, lambda s: web.sub(one, s))


def words(t):
    return re.sub(r"<[^>]+>", "", t)


def main(aid, dry, brief):
    path = os.path.join(ROOT, "data", "fulltext", aid + ".html")
    with open(path, encoding="utf-8", newline="") as fh:
        old = fh.read()
    with open(os.path.join(ROOT, "data", "article_extras.json"), encoding="utf-8") as fh:
        refs = json.load(fh).get(aid, {}).get("references", [])
    t = add_ids(old)
    t = link_web(t)
    t, _ = link_citations(t, refs)
    t = link_floats(t)
    assert words(t) == words(old), aid + ": the text changed"
    assert not re.search(r"<a [^>]*>(?:(?!</a>).)*<a ", t, flags=re.S), aid + ": a link inside a link"
    if not dry and t != old:
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(t)
    plain = characters(t)[0]
    left = [x.strip() for x in re.findall(r"[^\x00;()]{0,45}\(?" + YEAR + r"[a-z]?(?=[;,)])", plain)]
    left = [x for x in left if not re.search(MONTH, x) and re.search(r"(?:et al|&|\band\b|[A-Z][\w'-]+),?\.?,? ?\(?" + YEAR, x)]
    cited = [int(x) for x in re.findall(r'href="#ref-(\d+)', t)]
    floats = len(re.findall(r'href="#(?:fig|table)-', t))
    sites = re.findall(r'<a [^>]*?href="(http[^"]+)', t)
    print("%s: %d citations to %d of %d references, %d figure/table links, %d web addresses, %d not linked" % (
        aid, len(cited), len(set(cited)), len(refs), floats, len(sites), len(left)))
    if not brief:
        print("web addresses:", sites)
        print("not linked:", left)
        print("references without a link:", [refs[n - 1][:60] for n in sorted(set(range(1, len(refs) + 1)) - set(cited))])


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    every = args == ["all"]
    if every:
        args = sorted(f[:-5] for f in os.listdir(os.path.join(ROOT, "data", "fulltext")) if re.fullmatch(r"\d{6}\.html", f))
    for a in args:
        main(a, "--dry-run" in sys.argv, every and "--full" not in sys.argv)
