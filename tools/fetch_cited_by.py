"""Fetch "Cited by" lists for every MycoAsia article from OpenAlex.

Writes data/cited_by.json only when every article was fetched, so a network
failure keeps the last good file. Run: python tools/fetch_cited_by.py
"""
import html, json, os, re, sys, time, urllib.parse, urllib.request, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "cited_by.json")
API = "https://api.openalex.org"
UA = {"User-Agent": "mycoasia-website-build"}


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
        except Exception as e:  # network hiccup: retry
            err = e
        time.sleep(2 * (i + 1))
    raise err

GENUS_CACHE = os.path.join(ROOT, "data", "genus_cache.json")
KINGDOMS = ("Fungi", "Plantae", "Protozoa", "Chromista", "Bacteria")
SUFFIX = ("aceae", "ales", "mycetes", "mycota", "mycotina", "ineae", "oideae", "idae")
# Capitalised words that are also genus names but must stay upright (places, common title words)
PLACES = {"india", "china", "asia", "africa", "europe", "america", "japan", "korea", "brazil", "mexico", "turkey",
          "iran", "nepal", "thailand", "pakistan", "philippines", "malaysia", "indonesia", "vietnam", "yunnan",
          "kerala", "sikkim", "assam", "java", "borneo", "sumatra", "ceylon", "burma", "tibet", "mongolia",
          "arabia", "australia", "zealand", "canada", "chile", "peru", "cuba", "taiwan", "bhutan", "laos"}
# English words that can follow a genus name but are not species epithets
EN = {"from", "with", "and", "the", "for", "into", "using", "based", "under", "during", "isolated", "isolate",
      "isolates", "associated", "causing", "against", "species", "strain", "strains", "nov", "sp", "spp", "comb",
      "gen", "complex", "group", "clade", "genus", "genera", "sensu", "var", "subsp", "extract", "extracts",
      "disease", "diseases", "leaves", "roots", "fruits", "mushroom", "mushrooms", "fungi", "fungus", "sequences",
      "populations", "culture", "cultures", "infection", "infections", "pathogen", "pathogens", "spores", "growth",
      "mycelium", "mycelia", "cultivation", "production", "area", "areas", "data", "via", "among", "onto", "new",
      "novel", "plus", "sexual", "asexual", "like", "infecting", "substrates", "substrate", "trees", "plants",
      "seeds", "wood", "litter", "soil", "soils", "rot", "blight", "canker", "cankers", "rust", "smut", "wilt"}
LATIN_END = re.compile(r"[a-z]+(us|a|um|is|ii|ae|i|es|ensis|ense|oides|ata|ana|ica|ina|ella|ula|ens|ans|or|ix|ex)$")


def load_cache():
    try:
        return json.load(open(GENUS_CACHE, encoding="utf-8"))
    except Exception:
        return {}


def gbif(name, rank, kingdom=None):
    q = {"name": name, "rank": rank, "strict": "true"}
    if kingdom:
        q["kingdom"] = kingdom
    time.sleep(0.1)
    return get("https://api.gbif.org/v1/species/match?" + urllib.parse.urlencode(q)) or {}


def is_genus(word, cache):
    """True when GBIF knows `word` as an exact genus of fungi, plants, protists, chromists or bacteria.

    Names shared with an animal genus (Pinus, Astraeus) come back as "multiple equal matches",
    so those are retried within each kingdom."""
    if word not in cache:
        d = gbif(word, "GENUS")
        ok = d.get("matchType") == "EXACT" and d.get("rank") == "GENUS" and d.get("kingdom") in KINGDOMS and d.get("canonicalName") == word
        if not ok and "Multiple" in (d.get("note") or ""):
            for k in KINGDOMS:
                d = gbif(word, "GENUS", k)
                if d.get("matchType") == "EXACT" and d.get("rank") == "GENUS" and d.get("kingdom") == k and d.get("canonicalName") == word:
                    ok = True
                    break
        cache[word] = ok
    return cache[word]


def epithet_ok(word):
    """A lowercase word after a confirmed genus that looks like a Latin epithet, not English."""
    return word not in EN and bool(LATIN_END.match(word))


def title_html(title, cache):
    """Escape a title and italicise scientific names (genus, species, abbreviated binomials)."""
    t = html.escape(re.sub(r"<[^>]+>", "", title), quote=False)
    if t.upper() == t:  # ALL-CAPS titles: leave as they are
        return t
    genera = set()
    def rep(m):
        g, rest = m.group(1), m.group(2) or ""
        if g.lower() in PLACES or g.lower() in EN or g.endswith(SUFFIX) or not is_genus(g, cache):
            return m.group(0)
        genera.add(g[0])
        ep = re.match(r"\s+([a-z]{3,})\b", rest)
        if ep and epithet_ok(ep.group(1)):
            return "<i>%s%s</i>%s" % (g, ep.group(0), rest[ep.end():])
        return "<i>%s</i>%s" % (g, rest)
    t = re.sub(r"\b([A-Z][a-z]{3,})\b(?!-shaped)(\s+[a-z]+)?", rep, t)
    # names described as new in the title itself ("X y sp. nov.", "X gen. nov."), which GBIF may not list yet
    t = re.sub(r"(?<![\w>])([A-Z][a-z]{3,}(?: [a-z]{4,})?)(?= (?:gen\. (?:et\.? )?)?(?:sp|gen|comb)\. nov\.)",
               lambda m: m.group(0) if m.group(0).split()[-1] in EN else "<i>%s</i>" % m.group(1), t)
    # infraspecific epithets: "<i>Ustilago segetum</i> var. tritici"
    t = re.sub(r"(</i> (?:var|subsp|f)\. )([a-z]{3,})\b", r"\1<i>\2</i>", t)
    # abbreviated binomials such as "T. infundibuliformis" after the genus was named in full
    return re.sub(r"(?<![\w>])([A-Z])\. ([a-z]{4,})\b",
                  lambda m: "<i>%s. %s</i>" % (m.group(1), m.group(2)) if m.group(1) in genera and epithet_ok(m.group(2)) else m.group(0), t)


def citing_works(wid):
    works, cursor = [], "*"
    sel = "id,doi,title,publication_year,authorships,primary_location,type"
    while cursor:
        q = urllib.parse.urlencode({"filter": "cites:" + wid, "per-page": 200, "cursor": cursor, "select": sel})
        d = get(API + "/works?" + q)
        for w in d["results"]:
            src = ((w.get("primary_location") or {}).get("source") or {})
            works.append({
                "title": w.get("title") or "",
                "authors": [(x.get("author") or {}).get("display_name", "") for x in w.get("authorships", [])],
                "year": w.get("publication_year"),
                "venue": src.get("display_name") or "",
                "doi": (w.get("doi") or "").replace("https://doi.org/", ""),
                "url": (w.get("primary_location") or {}).get("landing_page_url") or w.get("id") or "",
            })
        cursor = d["meta"].get("next_cursor") if d["results"] else None
    works.sort(key=lambda w: (-(w["year"] or 0), w["title"].lower()))
    for w in works:
        w["title_html"] = title_html(w["title"], CACHE)
    return works


def main():
    global CACHE
    CACHE = load_cache()
    arts = json.load(open(os.path.join(ROOT, "data", "articles.json"), encoding="utf-8"))
    out = {}
    for a in arts:
        w = get(API + "/works/doi:" + a["doi"] + "?select=id,cited_by_count")
        if not w:
            out[a["id"]] = {"works": []}
            continue
        wid = w["id"].rsplit("/", 1)[-1]
        out[a["id"]] = {"openalex": wid, "works": citing_works(wid) if w.get("cited_by_count") else []}
        time.sleep(0.2)
    with open(GENUS_CACHE, "w", encoding="utf-8", newline="\n") as f:
        json.dump(dict(sorted(CACHE.items())), f, ensure_ascii=False, indent=0)
    data = {"source": "OpenAlex", "updated": datetime.date.today().isoformat(), "articles": out}
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    n = sum(len(v["works"]) for v in out.values())
    print("cited_by.json: %d articles, %d citing works" % (len(out), n))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("fetch_cited_by: kept previous data (%s)" % e, file=sys.stderr)
        sys.exit(0)
