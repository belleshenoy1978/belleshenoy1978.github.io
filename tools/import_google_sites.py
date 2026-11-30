"""One-time import: turn the Google Sites snapshot (source/google-sites-blocks.json)
into editable data files (data/articles.json, data/pages/*.html).

After the switch-over, data/ is the source of truth and this script is not needed.
"""
import json, re, os, sys, html

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")


def strip(h):
    return re.sub(r"<[^>]+>", "", h).strip()


def unbold(h):
    """Remove <b> wrappers (titles are bold on Google Sites); keep italics etc."""
    h = re.sub(r"</?b>", "", h)
    h = re.sub(r"<(i|sup|sub)>\s*</\1>", "", h)
    return re.sub(r"\s+", " ", h).strip()


def unlink(h):
    return re.sub(r"</?a[^>]*>", "", h)


MONTHS = {m: i for i, m in enumerate(
    "January February March April May June July August September October November December".split(), 1)}


def iso(d):
    m = re.match(r"(\d{1,2}) (\w+) (\d{4})", d.strip())
    if not m:
        return None
    return "%s-%02d-%02d" % (m.group(3), MONTHS[m.group(2)], int(m.group(1)))


def parse_article(key, blocks):
    segs = []
    for b in blocks:
        segs += re.split(r"<br>", b["h"])
        segs.append("")  # block boundary
    segs = [s.strip() for s in segs]
    a = {"id": key, "year": int(key[:4]), "number": int(key[4:]),
         "doi": "10.59265/mycoasia.%s-%s" % (key[:4], key[4:])}
    i = 0
    nonempty = [s for s in segs if strip(s)]
    # title = everything before the authors line; authors = line before "MycoAsia YYYY/NN."
    cit_idx = next(j for j, s in enumerate(nonempty) if re.match(r"MycoAsia \d{4}/\d{2}\.?$", strip(s)))
    a["title"] = unbold(" ".join(nonempty[:cit_idx - 1]))
    a["authors"] = [x.strip() for x in strip(unbold(nonempty[cit_idx - 1])).split(",") if x.strip()]
    rest = nonempty[cit_idx + 1:]
    label = None
    sections = {"Abstract": [], "Plain Language Summary": [], "How to Cite": [], "Licence": []}
    for s in rest:
        t = strip(s)
        if t.startswith("https://doi.org/") and label is None:
            continue
        if t.startswith("Submitted:"):
            for part in t.split("|"):
                k, _, v = part.partition(":")
                a[k.strip().lower()] = iso(v)
            continue
        if t.startswith("Handling Editor"):
            for part in t.split("|"):
                k, _, v = part.partition(":")
                k = k.strip()
                if k.startswith("Handling Editor"):
                    a["handling_editor"] = v.strip()
                elif k.startswith("Reviewer"):
                    a["reviewers"] = [x.strip() for x in v.split(",") if x.strip()]
            continue
        if t in sections:
            label = t
            continue
        if t.startswith("Download PDF"):
            href = re.search(r'href="([^"]+)"', s).group(1)
            if "Supplement" in t:
                a["supplement_url"] = href
            else:
                a["pdf_url"] = href
            label = None
            continue
        if label:
            sections[label].append(unbold(s))
    a["abstract"] = [p for p in sections["Abstract"] if p]
    a["plain_summary"] = [p for p in sections["Plain Language Summary"] if p]
    a["citation_as_published"] = unlink(" ".join(sections["How to Cite"]))
    return a


def main():
    blocks = json.load(open(os.path.join(ROOT, "source", "google-sites-blocks.json"), encoding="utf-8"))
    arts = []
    for k, bl in blocks.items():
        if re.fullmatch(r"\d{6}", k):
            arts.append(parse_article(k, bl))
    arts.sort(key=lambda a: a["id"], reverse=True)
    os.makedirs(os.path.join(ROOT, "data", "pages"), exist_ok=True)
    json.dump(arts, open(os.path.join(ROOT, "data", "articles.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    # Static pages: keep their content as simple HTML fragments for hand-editing.
    for k in ["about-mycoasia__journal-information", "about-mycoasia__editorial-processes",
              "about-mycoasia__ethical-standards", "about-mycoasia__author-guidelines",
              "about-mycoasia__guidelines-for-reviewers", "about-mycoasia__guidelines-for-editors",
              "editorial-board", "contact-us", "home"]:
        out = []
        for b in blocks[k]:
            if b["t"] == "img":
                continue
            h = b["h"]
            if b["t"] in ("h2", "h3"):
                out.append("<%s>%s</%s>" % (b["t"], unbold(h), b["t"]))
            else:
                out.append("<p>%s</p>" % h)
        open(os.path.join(ROOT, "data", "pages", k.replace("__", "--") + ".html"), "w",
             encoding="utf-8").write("\n".join(out) + "\n")
    for a in arts:
        missing = [f for f in ("title", "authors", "published", "pdf_url", "abstract") if not a.get(f)]
        print(a["id"], a.get("published"), len(a["authors"]), "MISSING:" + ",".join(missing) if missing else "ok")


if __name__ == "__main__":
    main()
