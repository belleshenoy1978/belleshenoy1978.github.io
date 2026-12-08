"""Find (and with --apply, italicise) scientific names that are not yet in <i> in the article data:
titles, abstracts, plain-language summaries and keywords in data/articles.json and data/article_extras.json,
and the full-text pages in data/fulltext/. Genus names are confirmed with GBIF (cached in data/genus_cache.json).

Usage: python tools/italicize_names.py            # list what would change
       python tools/italicize_names.py --apply    # write the changes
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_cited_by as F  # noqa: E402  (is_genus, epithet_ok, EN, PLACES, SUFFIX, cache helpers)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG = re.compile(r"(<[^>]+>)")
# a capitalised word (not the second half of a surname such as Pérez-Ortega or D'Souza, not a journal title
# followed by its volume such as "Persoonia 32"), optionally followed by an epithet (sajor-caju stays whole)
NAME = re.compile(r"(?<![-'’\w])([A-Z][a-z]{3,})\b(?!-)(?!\s+\d)(\s+[a-z]{3,}(?:-[a-z]{3,})?\b)?")
ABBR = re.compile(r"(?<![\w>])([A-Z])\. ([a-z]{4,})(?:-[a-z]{3,})?\b")
# words GBIF lists as genera but that are ordinary words or places in these texts
SKIP = {"India", "Indian", "Asia", "Kochi", "Kollam", "Trivandrum", "Rameswaram", "Minicoy", "Kalpeni", "Kavaratti",
        "Lakshadweep", "Notably", "Among", "Morphologically", "Results", "Here", "This", "These", "Using", "Based",
        # places
        "Anda", "Manga", "Rotang", "Raja", "Victoria", "Guatemala", "Odisha", "Laguna", "Colombo", "Columbia",
        "California", "Costa", "Karnataka", "Argentina", "Bolivia", "Bulgaria", "Paris", "Plata", "Pavia", "Orientalis",
        # people
        "Chona", "Cota", "Maia", "Panda", "Ortega", "Maria", "Saba", "Melo", "Dela", "Pascua", "Almeida", "Souza",
        "Johnson", "Corda",
        # journals
        "Lotos", "Lilloa", "Linnaea", "Lloydia", "Persoonia", "Sydowia", "Herzogia", "Saccardoa", "Romana", "Scopus",
        # ordinary words that are also genus names
        "Volva", "Clypeus", "Lysis", "Lichen", "Lichenicolous", "Iron", "Panel", "Basal", "Assay", "Medium", "Sigma",
        "Pileus", "Conidia", "Peridium", "Paraphysis", "Citronella"}


def fix_html(s, cache, found):
    """Italicise names in text that is outside <i>…</i>; leave tags and existing italics alone."""
    parts = TAG.split(s)
    depth = 0
    genera = set(re.findall(r"<i>([A-Z])[a-z]+", s))
    out = []
    for p in parts:
        if TAG.fullmatch(p or ""):
            t = p.lower()
            if t.startswith("<i") and not t.startswith("<img"):
                depth += 1
            elif t.startswith("</i"):
                depth = max(0, depth - 1)
            out.append(p)
            continue
        if depth or not p:
            out.append(p)
            continue
        def rep(m):
            g, rest = m.group(1), m.group(2) or ""
            if g in SKIP or g.lower() in F.PLACES or g.lower() in F.EN or g.endswith(F.SUFFIX) or not F.is_genus(g, cache):
                return m.group(0)
            genera.add(g[0])
            ep = re.match(r"\s+([a-z]{3,})(?:-[a-z]{3,})?\b", rest)
            if ep and F.epithet_ok(ep.group(1)):
                found.append(g + ep.group(0))
                return "<i>%s%s</i>%s" % (g, ep.group(0), rest[ep.end():])
            found.append(g)
            return "<i>%s</i>%s" % (g, rest)
        p = NAME.sub(rep, p)
        def rep2(m):
            if m.group(1) in genera and F.epithet_ok(m.group(2)):
                found.append(m.group(0))
                return "<i>%s</i>" % m.group(0)
            return m.group(0)
        p = ABBR.sub(rep2, p)
        out.append(p)
    return "".join(out)


def prefetch(texts, cache):
    """Look up every unknown candidate word with GBIF first, in parallel, saving the cache as it goes."""
    from concurrent.futures import ThreadPoolExecutor
    words = set()
    for s in texts:
        for p in TAG.split(re.sub(r"<i>.*?</i>", " ", s, flags=re.S)):
            if p.startswith("<"):
                continue
            for m in NAME.finditer(p):
                g = m.group(1)
                if g not in cache and g not in SKIP and g.lower() not in F.PLACES and g.lower() not in F.EN                         and not g.endswith(F.SUFFIX):
                    words.add(g)
    words = sorted(words)
    print(f"looking up {len(words)} new words with GBIF", flush=True)
    def one(w):
        tmp = {}
        F.is_genus(w, tmp)
        return w, tmp[w]
    with ThreadPoolExecutor(8) as ex:
        for i, (w, ok) in enumerate(ex.map(one, words), 1):
            cache[w] = ok
            if i % 200 == 0:
                json.dump(cache, open(F.GENUS_CACHE, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
                print(f"  {i}/{len(words)}", flush=True)
    json.dump(cache, open(F.GENUS_CACHE, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)


def main():
    apply = "--apply" in sys.argv
    cache = F.load_cache()
    texts = []
    for a in json.load(open(os.path.join(ROOT, "data", "articles.json"), encoding="utf-8")):
        for field in ("title", "abstract", "plain_summary"):
            v = a.get(field)
            texts += [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str)]
    texts += [open(fp, encoding="utf-8").read() for fp in glob.glob(os.path.join(ROOT, "data", "fulltext", "*.html"))]
    prefetch(texts, cache)
    report = {}
    path = os.path.join(ROOT, "data", "articles.json")
    arts = json.load(open(path, encoding="utf-8"))
    for a in arts:
        for field in ("title", "abstract", "plain_summary"):
            v = a.get(field)
            vals = v if isinstance(v, list) else [v]
            new = []
            for x in vals:
                if isinstance(x, str) and x:
                    found = []
                    y = fix_html(x, cache, found)
                    if found:
                        report.setdefault(f"{a['id']} {field}", []).extend(found)
                    new.append(y)
                else:
                    new.append(x)
            a[field] = new if isinstance(v, list) else new[0]
    full = {}
    for fp in sorted(glob.glob(os.path.join(ROOT, "data", "fulltext", "*.html"))):
        s = open(fp, encoding="utf-8").read()
        found = []
        y = fix_html(s, cache, found)
        if found:
            report["fulltext " + os.path.basename(fp)] = found
            full[fp] = y
    json.dump(cache, open(F.GENUS_CACHE, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    for k, v in report.items():
        print(f"{k}: {len(v)}: " + ", ".join(sorted(set(v))))
    if apply:
        json.dump(arts, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        for fp, y in full.items():
            open(fp, "w", encoding="utf-8").write(y)
        print("written")


if __name__ == "__main__":
    main()
