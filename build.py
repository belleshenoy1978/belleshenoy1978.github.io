"""Build the static www.mycoasia.org site into ./site

Every URL that existed on the Google Site (and every DOI landing page) is
generated at the SAME path, e.g. /202604, /articles, /about-mycoasia/author-guidelines.
Files are written as <path>.html, which GitHub Pages / Cloudflare Pages / Netlify
serve at the extension-less URL without any redirect.

    python build.py            # build into ./site
    python tools/serve.py      # preview at http://localhost:8000
"""
import html, json, os, re, shutil, sys, datetime, urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "site")


def last_updated():
    """Footer "Last updated": time of the latest commit (each push publishes the site), in IST."""
    import subprocess
    try:
        ts = int(subprocess.check_output(["git", "log", "-1", "--format=%ct"], cwd=ROOT, text=True).strip())
    except Exception:
        ts = int(datetime.datetime.now().timestamp())
    t = datetime.datetime.fromtimestamp(ts, datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
    return f"{t.day} {t:%B %Y}, {t.hour % 12 or 12}:{t:%M} {t:%p} IST"


LAST_UPDATED = last_updated()
DATA = os.path.join(ROOT, "data")
BASE = "https://www.mycoasia.org"
SUBMIT = "https://www.mycoasia.in"
ISSN = "2582-7278"
GA_ID = "G-4WPR8FHKD0"  # Google Analytics 4 property, same one the Google Site used
METRICOOL_HASH = "ad7eb544dbcecd5448932ddc36e70ee4"  # Metricool web tracking (brand: MycoAsia)
sys.stdout.reconfigure(encoding="utf-8")

esc = lambda s: html.escape(s or "", quote=True)
plain = lambda h: html.unescape(re.sub(r"<[^>]+>", "", h or "")).strip()
MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
MONTH = "January February March April May June July August September October November December".split()


def cite_with_doi(a):
    """The How-to-cite text, always ending with the DOI link (user rule, 3 Dec 2026)."""
    c = a["citation_as_published"].rstrip()
    if a["doi"].lower() in c.lower():
        return c
    if not c.endswith("."):
        c += "."
    return c + " https://doi.org/" + a["doi"]


def nice_date(d, long=False):
    if not d:
        return ""
    y, m, dd = d.split("-")
    return "%d %s %s" % (int(dd), (MONTH if long else MON)[int(m) - 1], y)


def load():
    arts = json.load(open(os.path.join(DATA, "articles.json"), encoding="utf-8"))
    arts.sort(key=lambda a: a["id"], reverse=True)
    # Refuse to build if any inline tag is left open (an unclosed <i> turns the rest of the page italic)
    problems = []
    for a in arts:
        for k in ("title", "citation_as_published", "abstract", "plain_summary"):
            vals = a.get(k) or []
            for v in ([vals] if isinstance(vals, str) else vals):
                for t in ("i", "b", "sup", "sub"):
                    if v.count("<%s>" % t) != v.count("</%s>" % t):
                        problems.append("%s %s: unbalanced <%s>" % (a["id"], k, t))
    if problems:
        sys.exit("Fix data/articles.json first:\n  " + "\n  ".join(problems))
    xp = os.path.join(DATA, "article_extras.json")
    extras = json.load(open(xp, encoding="utf-8")) if os.path.exists(xp) else {}
    for a in arts:  # keywords, affiliations, ORCID iDs and references taken from the published PDFs
        x = extras.get(a["id"], {})
        a["keywords_html"] = x.get("keywords", [])  # may hold <i> for names printed in italics
        a["keywords"] = [re.sub(r"<[^>]+>", "", k) for k in a["keywords_html"]]
        a["affiliations"] = x.get("affiliations", [])
        a["author_affs"] = x.get("author_affs", [[] for _ in a["authors"]])
        a["orcids"] = x.get("orcids", [None] * len(a["authors"]))
        a["references"] = x.get("references", [])
        ft = os.path.join(DATA, "fulltext", a["id"] + ".html")  # made by tools/fulltext.py from the final Word file
        a["fulltext"] = open(ft, encoding="utf-8").read() if os.path.exists(ft) else ""
    corr = json.load(open(os.path.join(DATA, "corresponding.json"), encoding="utf-8"))  # corresponding authors and emails
    for a in arts:
        a["corresponding"] = corr.get(a["id"], [])
        if not a["corresponding"]:
            print("WARNING: no corresponding author email for %s: add it to data/corresponding.json" % a["id"])
    cp = os.path.join(DATA, "cited_by.json")  # made by tools/fetch_cited_by.py (OpenAlex)
    cited = json.load(open(cp, encoding="utf-8")) if os.path.exists(cp) else {}
    for a in arts:
        a["cited_by"] = cited.get("articles", {}).get(a["id"], {}).get("works", [])
        a["cited_updated"] = cited.get("updated", "")
    pages = {}
    for f in os.listdir(os.path.join(DATA, "pages")):
        pages[f[:-5]] = open(os.path.join(DATA, "pages", f), encoding="utf-8").read()
    return arts, pages


# ---------------------------------------------------------------- layout
NAV = [
    ("Home", "/"),
    ("About", "/about-mycoasia/journal-information", [
        ("Journal Information", "/about-mycoasia/journal-information"),
        ("Editorial Processes", "/about-mycoasia/editorial-processes"),
        ("Ethical Standards", "/about-mycoasia/ethical-standards"),
        ("Author Guidelines", "/about-mycoasia/author-guidelines"),
        ("Guidelines for Reviewers", "/about-mycoasia/guidelines-for-reviewers"),
        ("Guidelines for Editors", "/about-mycoasia/guidelines-for-editors"),
    ]),
    ("Articles", "/articles"),
    ("Editorial Board", "/editorial-board"),
    ("Contact", "/contact-us"),
]

# The standard open-access symbol (open padlock, PLoS design, CC0), in its usual orange
OA_LOGO = ('<svg class="oa" viewBox="0 0 24 36" role="img" aria-label="Open access"><title>Open access</title>'
           '<path d="M7 21V10a5 5 0 0 1 10 0v3" fill="none" stroke="#F68212" stroke-width="3.6" stroke-linecap="round"/>'
           '<circle cx="12" cy="25.5" r="7.5" fill="none" stroke="#F68212" stroke-width="3.6"/>'
           '<circle cx="12" cy="25.5" r="2.6" fill="#F68212"/></svg>')

LOGO_SVG = '<img class="mark" src="/assets/logo-192.png" alt="" width="54" height="54">'


def nav_html(active):
    items = []
    for n in NAV:
        label, href = n[0], n[1]
        on = (active == href) or (len(n) > 2 and any(active == c[1] for c in n[2]))
        cls = ' class="on"' if on else ""
        if len(n) > 2:
            sub = "".join('<li><a href="%s"%s>%s</a></li>' % (h, ' aria-current="page"' if h == active else "", l)
                          for l, h in n[2])
            items.append('<li class="has-sub"><button type="button"%s aria-expanded="false">%s<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3 4.5l3 3 3-3" fill="none" stroke="currentColor" stroke-width="1.5"/></svg></button><ul class="sub">%s</ul></li>' % (cls, label, sub))
        else:
            items.append('<li><a href="%s"%s%s>%s</a></li>' % (href, cls, ' aria-current="page"' if on else "", label))
    return "".join(items)


HOME_TITLE = "MycoAsia (e-ISSN " + ISSN + ") – Journal of Modern Mycology"
HOME_DESC = ("MycoAsia (e-ISSN 2582-7278) is a peer-reviewed, diamond open-access journal of modern mycology: "
             "fungal diversity, taxonomy, phylogeny, ecology and metabolites, with a focus on Asia. Free to publish and free to read.")
SAME_AS = ["https://portal.issn.org/resource/ISSN/" + ISSN, "https://www.facebook.com/mycoasia/",
           "https://www.instagram.com/mycoasiajournal/", "https://www.linkedin.com/company/mycoasia-journal/",
           "https://x.com/mycoasia", "https://www.youtube.com/@mycoasia"]


def snippet(text, n=200):
    """Trim to about n characters at a word boundary, for meta descriptions."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= n:
        return text
    return text[:n].rsplit(" ", 1)[0].rstrip(",;:.–- ") + "…"


def meta_desc(text, n=160):
    """The meta description for search results (SEO, 16 Dec 2026): Google shows about 155-160 characters, so
    whole sentences up to n, or the first sentence cut at a word. Link previews keep the longer snippet."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= n:
        return text
    out = ""
    for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", text):
        if len(out) + len(s) + 1 > n:
            break
        out = (out + " " + s).strip()
    return out if len(out) >= 70 else snippet(text, n - 1)


INDEXNOW_KEY = "7c1f0e9a4b6d43c58e2a91d06b3f5c27"  # public by design: proves submissions come from this site

# <title>s too short to say what the page is (SEO, 16 Dec 2026); headings and link previews keep the short name
LONGER_TITLES = {"Articles": "All articles: open-access mycology research",
                 "Contact Us": "Contact the MycoAsia editorial office",
                 "Privacy": "Privacy notice"}


def crumbs_ld(items):
    """items: [(name, path), ...] -> BreadcrumbList JSON-LD script"""
    ld = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": BASE + p} for i, (n, p) in enumerate(items)]}
    return '<script type="application/ld+json">%s</script>' % json.dumps(ld, ensure_ascii=False)


def asset_ver(name):
    """Short content hash, so browsers fetch a changed stylesheet/script at once instead of a cached copy."""
    import hashlib
    return hashlib.md5(open(os.path.join(ROOT, "assets", name), "rb").read()).hexdigest()[:8]


BETA_ALERT = '''<div class="site-alert" role="note"><div class="wrap"><span class="alert-pill">Beta</span><span class="alert-text">We are testing full-text articles on this website. The published PDF remains the version of record.</span><a class="alert-link" href="/contact-us">Spotted an error? Let us know<span aria-hidden="true">&rarr;</span></a></div></div>
'''



def old_link_redirect(arts):
    """Script for the 404 page: send visitors arriving by an old WordPress link to the page that replaced it.
    GitHub Pages cannot redirect, and a folder stub would break the slashless address, so this runs in the browser.
    - old PDFs (/wp-content/uploads/.../Name-MycoAsia-2022-03.pdf) go to the article page /202203
    - old article slugs (/smut-fungi-a-.../) go to the article whose title they spell
    - any other address ending in / is retried without it (/editorial-board/ -> /editorial-board)"""
    def slug(t):
        return re.sub(r"[^a-z0-9]+", "-", re.sub(r"<[^>]+>", "", t).lower()).strip("-")
    ids = sorted(a["id"] for a in arts)
    slugs = {slug(a["title"]): a["id"] for a in arts}

    def surname(a):
        au = a["authors"][0] if isinstance(a["authors"], list) and a["authors"] else a["authors"]
        name = (au.get("family") or au.get("name") or "") if isinstance(au, dict) else str(au)
        return re.sub(r"[^a-z]", "", name.split()[-1].lower()) if name.split() else ""
    firsts = [[a["id"], surname(a)] for a in arts if surname(a)]  # old PDF names start with the first author's surname
    js = r"""<script>(function(){var p=location.pathname,m,ids=@IDS@,sl=@SLUGS@,fa=@FIRSTS@;
function go(u){if(u&&u!==p)location.replace(u+location.hash);}
if((m=p.match(/MycoAsia[-_ ]?(\d{4})[-_ ]?(\d{2})/i))){var id=m[1]+m[2],f=p.split('/').pop().toLowerCase();if(ids.indexOf(id)<0){id=null;for(var i=0;i<fa.length;i++){if(fa[i][0].indexOf(m[1])===0&&f.indexOf(fa[i][1])===0){id=fa[i][0];break;}}}return go(id?'/'+id:'/articles');}
var s=p.replace(/^\/+|\/+$/g,'').toLowerCase();
if(s.length>=12&&s.indexOf('/')<0){for(var k in sl){if(k.indexOf(s)===0||s.indexOf(k)===0)return go('/'+sl[k]);}}
if(p.length>1&&/\/$/.test(p))go(p.replace(/\/+$/,''));
})();</script>
"""
    return js.replace("@IDS@", json.dumps(ids)).replace("@SLUGS@", json.dumps(slugs)).replace("@FIRSTS@", json.dumps(firsts))



def map_centres(world):
    """Centre of each country's largest outline, in map coordinates (for the visitor dots)."""
    out = {}
    for iso, _name, d in world["countries"]:
        best = None
        for ring in re.findall(r"M([^Z]+)Z", d):
            pts = [tuple(map(float, xy.split())) for xy in ring.split("L")]
            a = cx = cy = 0.0
            for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
                cross = x1 * y2 - x2 * y1
                a += cross
                cx += (x1 + x2) * cross
                cy += (y1 + y2) * cross
            if a and (best is None or abs(a) > abs(best[0])):
                best = (a, cx / (3 * a), cy / (3 * a))
        if best:
            out[iso] = [round(best[1], 1), round(best[2], 1)]
    return out


def visitors_page():
    """/visitors: a borderless world map with a dot per country visitors came from. The counts come from
    www.mycoasia.in/api/visitor-map in the browser (assets/visitors.js); this page carries only the map."""
    world = json.load(open(os.path.join(ROOT, "data", "world_map.json"), encoding="utf-8"))
    meta = {"centres": map_centres(world), "names": {iso: name for iso, name, _d in world["countries"]}}
    # Places too small for the 1:110m map get a dot at their longitude/latitude (same equirectangular projection)
    small = {"SG": ("Singapore", 103.8, 1.35), "HK": ("Hong Kong", 114.17, 22.3), "MO": ("Macao", 113.54, 22.2),
             "TW": ("Taiwan", 120.96, 23.7), "BH": ("Bahrain", 50.56, 26.07), "MV": ("Maldives", 73.22, 3.2),
             "QA": ("Qatar", 51.2, 25.3), "MT": ("Malta", 14.4, 35.9), "MU": ("Mauritius", 57.55, -20.3),
             "BN": ("Brunei", 114.7, 4.5), "XK": ("Kosovo", 20.9, 42.6), "PR": ("Puerto Rico", -66.5, 18.2),
             "LU": ("Luxembourg", 6.13, 49.8)}
    for iso, (name, lon, lat) in small.items():
        meta["names"].setdefault(iso, name)
        meta["centres"].setdefault(iso, [round((lon + 180) * 1000 / 360, 1), round(233.2 - lat * 1000 / 360, 1)])
    land = "".join('<path d="%s"/>' % d for _iso, _name, d in world["countries"])
    body = f"""
<div class="page-head"><div class="wrap">
  <nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a><span>/</span><span>Visitors</span></nav>
  <h1>Visitors around the world</h1>
  <p class="lede">Where readers of MycoAsia come from. Each visitor is counted once a day.</p>
</div></div>
<div class="wrap visit-wrap">
  <p class="visit-periods" role="group" aria-label="Period">
    <button type="button" data-period="all" aria-pressed="true">All time</button>
    <button type="button" data-period="365" aria-pressed="false">Last 12 months</button>
    <button type="button" data-period="30" aria-pressed="false">Last 30 days</button>
  </p>
  <p class="visit-summary" aria-live="polite">Loading visitor numbers…</p>
  <figure class="world-map">
    <svg viewBox="0 0 {int(world['width'])} {int(world['height'])}" role="img" aria-labelledby="map-title">
      <title id="map-title">World map with a dot for each country visitors came from</title>
      <g class="land">{land}</g><g class="dots"></g>
    </svg>
    <figcaption class="map-legend">Each dot is a country visitors came from; bigger dots, more visitors.</figcaption>
  </figure>
  <div class="table-scroll"><table class="visit-table" hidden>
    <thead><tr><th>Country</th><th>Visitors</th><th>Share</th></tr></thead><tbody></tbody>
  </table></div>
  <p class="visit-note">Visitors are counted by our submission system at www.mycoasia.in. Countries are looked up there from each visitor's network address, which is never stored; only daily counts per country are kept (see <a href="/privacy">Privacy</a>). Visitors on VPNs or mobile networks may appear in another country. Search-engine robots are not counted. &ldquo;All time&rdquo; includes the visitors Google Analytics recorded on this website up to 5 December 2026, by country; the 12-month and 30-day views start on 6 December 2026, when our own counter began. <a href="https://db-ip.com" rel="noopener">IP Geolocation by DB-IP</a> (CC BY 4.0). Map: Natural Earth (public domain).</p>
</div>
<script type="application/json" id="map-meta">{json.dumps(meta, separators=(",", ":"))}</script>
<script src="/assets/visitors.js?v={asset_ver('visitors.js')}" defer></script>
"""
    return page("/visitors", "Visitors around the world", body,
                desc="Where MycoAsia's readers come from: a world map of daily visitor counts by country.")


def pdf_href(a, absolute=False):
    """The article's PDF on this site (/pdf/mycoasia-YYYY-NN.pdf), so Google Scholar finds the full text on the
    journal's own domain; falls back to the stored external link if the file is missing."""
    name = "/pdf/mycoasia-%s-%s.pdf" % (a["id"][:4], a["id"][4:])
    if os.path.exists(os.path.join(ROOT, name.lstrip("/"))):
        return (BASE + name) if absolute else name
    return a["pdf_url"]

def page(path, title, body, active=None, desc="", head_extra="", canonical=None, body_class="", noindex=False):
    canonical = canonical or (BASE + (path if path != "/" else "/"))
    full_title = HOME_TITLE if title == "MycoAsia" else LONGER_TITLES.get(title, title) + " | MycoAsia"  # short suffix: more of the title shows in search results
    desc = snippet(desc or HOME_DESC, 300)
    short_desc = meta_desc(desc)
    og_type = "" if "og:type" in head_extra else '<meta property="og:type" content="website">\n'
    robots = '<meta name="robots" content="noindex">\n' if noindex else '<meta name="robots" content="index, follow, max-image-preview:large">\n'
    year = datetime.date.today().year
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(short_desc)}">
{robots}<link rel="canonical" href="{canonical}">
{og_type}<meta property="og:site_name" content="MycoAsia">
<meta property="og:locale" content="en_GB">
<meta property="og:title" content="{esc(full_title if title == "MycoAsia" else title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{BASE}/assets/og.png">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta property="og:image:alt" content="MycoAsia – Journal of Modern Mycology">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:site" content="@mycoasia">
<meta name="theme-color" content="#0f2c52">
<link rel="icon" href="/assets/favicon-64.png" type="image/png">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<link rel="alternate" type="application/rss+xml" title="MycoAsia: latest articles" href="/feed.xml">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,500;9..144,600&family=Inter:wght@400;500;600&family=Source+Serif+4:ital,opsz,wght@0,8..60,400;0,8..60,600;1,8..60,400&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/assets/style.css?v={asset_ver("style.css")}">
<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','{GA_ID}');</script>
<script>function loadScript(a){{var b=document.getElementsByTagName("head")[0],c=document.createElement("script");c.type="text/javascript",c.src="https://tracker.metricool.com/resources/be.js",c.onreadystatechange=a,c.onload=a,b.appendChild(c)}}loadScript(function(){{beTracker.t({{hash:"{METRICOOL_HASH}"}})}});</script>
{head_extra}
</head>
<body class="{body_class}">
<a class="skip" href="#main">Skip to content</a>
{BETA_ALERT if body_class == "article" and path[1:5] < "2026" else ""}<header class="site-head"><div class="wrap">
  <a class="brand" href="/" aria-label="MycoAsia home">{LOGO_SVG}<span class="brand-text"><span class="brand-name">MycoAsia</span><span class="brand-sub">Journal of Modern Mycology</span></span></a>
  <button class="menu-btn" type="button" aria-expanded="false" aria-controls="nav"><span></span><span></span><span></span><span class="sr">Menu</span></button>
  <nav id="nav" aria-label="Main"><ul>{nav_html(active)}</ul>
    <form class="nav-search" action="/articles" role="search"><input name="q" type="search" placeholder="Search articles" aria-label="Search articles"></form>
    <a class="top-submit nav-submit" href="{SUBMIT}">Submit</a>
  </nav>
</div></header>
<main id="main">
{body}
</main>
<footer class="site-foot">
  <div class="wrap foot-grid">
    <div>
      <a class="brand brand-foot" href="/">{LOGO_SVG}<span class="brand-text"><span class="brand-name">MycoAsia</span><span class="brand-sub">Journal of Modern Mycology</span></span></a>
    </div>
    <div><h2>Journal</h2><ul>
      <li><a href="/about-mycoasia/journal-information">Journal information</a></li>
      <li><a href="/editorial-board">Editorial board</a></li>
      <li><a href="/about-mycoasia/editorial-processes">Editorial processes</a></li>
      <li><a href="/about-mycoasia/ethical-standards">Ethical standards</a></li></ul></div>
    <div><h2>For authors</h2><ul>
      <li><a href="/about-mycoasia/author-guidelines">Author guidelines</a></li>
      <li><a href="{SUBMIT}">Submit a manuscript</a></li>
      <li><a href="/about-mycoasia/guidelines-for-reviewers">For reviewers</a></li>
      <li><a href="/about-mycoasia/guidelines-for-editors">For editors</a></li></ul></div>
    <div><h2>Connect</h2><ul>
      <li><a href="/contact-us">Contact the editorial office</a></li>
      <li><a href="https://forms.gle/duzk6MTCKrsEjC8B8">Stay up to date: join the mailing list</a></li>
      <li><a href="https://www.fungusguru.com">FungusGuru, a MycoAsia initiative</a></li></ul>
      <div class="social">
        <a href="https://www.facebook.com/mycoasia/" aria-label="Facebook"><svg viewBox="0 0 24 24"><path d="M14 8h3V4h-3c-2.8 0-4 1.7-4 4v2H7v4h3v8h4v-8h3l1-4h-4V8.5c0-.3.2-.5.5-.5z"/></svg></a>
        <a href="https://www.instagram.com/mycoasiajournal/" aria-label="Instagram"><svg viewBox="0 0 24 24"><path d="M12 7.5A4.5 4.5 0 1 0 12 16.5 4.5 4.5 0 0 0 12 7.5zm0 7.4a2.9 2.9 0 1 1 0-5.8 2.9 2.9 0 0 1 0 5.8zM17 6a1 1 0 1 0 0 2 1 1 0 0 0 0-2zM16 3H8a5 5 0 0 0-5 5v8a5 5 0 0 0 5 5h8a5 5 0 0 0 5-5V8a5 5 0 0 0-5-5zm3.4 13A3.4 3.4 0 0 1 16 19.4H8A3.4 3.4 0 0 1 4.6 16V8A3.4 3.4 0 0 1 8 4.6h8A3.4 3.4 0 0 1 19.4 8z"/></svg></a>
        <a href="https://www.linkedin.com/company/mycoasia-journal/" aria-label="LinkedIn"><svg viewBox="0 0 24 24"><path d="M4 9h3.5v11H4zM5.8 3.5a2 2 0 1 1 0 4 2 2 0 0 1 0-4zM10 9h3.3v1.5c.5-.9 1.7-1.8 3.4-1.8 3.6 0 4.3 2.3 4.3 5.4V20h-3.5v-5.2c0-1.3 0-2.9-1.8-2.9s-2.1 1.4-2.1 2.8V20H10z"/></svg></a>
        <a href="https://x.com/mycoasia" aria-label="X"><svg viewBox="0 0 24 24"><path d="M17.8 3h3.1l-6.8 7.7L22 21h-6.2l-4.9-6.3L5.3 21H2.2l7.2-8.3L2 3h6.4l4.4 5.8zm-1.1 16.2h1.7L7.4 4.7H5.6z"/></svg></a>
        <a href="https://www.youtube.com/@mycoasia/featured" aria-label="YouTube"><svg viewBox="0 0 24 24"><path d="M22 8.2a3 3 0 0 0-2.1-2.1C18 5.6 12 5.6 12 5.6s-6 0-7.9.5A3 3 0 0 0 2 8.2 31 31 0 0 0 1.6 12 31 31 0 0 0 2 15.8a3 3 0 0 0 2.1 2.1c1.9.5 7.9.5 7.9.5s6 0 7.9-.5a3 3 0 0 0 2.1-2.1 31 31 0 0 0 .4-3.8 31 31 0 0 0-.4-3.8zM10 15V9l5.2 3z"/></svg></a>
      </div>
    </div>
  </div>
  <div class="wrap foot-base">
    <span>© {year} MycoAsia. Editor-in-Chief: <a href="https://www.belleshenoy.in" target="_blank" rel="noopener">Belle Damodara Shenoy</a>. Articles are published under <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. <span aria-hidden="true">·</span> <a href="/privacy">Privacy</a> <span aria-hidden="true">·</span> Last updated: {LAST_UPDATED}<span class="visitors" hidden> <span aria-hidden="true">·</span> Visitors: <b></b> <span aria-hidden="true">·</span> <a href="/visitors">see them on the world map</a></span></span>
    <span>Indexed in DOAJ · ROAD · Google Scholar · OpenAlex · SUDOC · DOIs via Crossref</span>
    <a class="to-top" href="#main">Back to top <span aria-hidden="true">↑</span></a>
  </div>
</footer>
<script src="/assets/site.js?v={asset_ver("site.js")}" defer></script>
<script src="/assets/help.js?v={asset_ver("help.js")}" defer></script>
</body>
</html>
"""


# ---------------------------------------------------------------- components
def authors_short(a, n=4):
    au = a["authors"]
    return ", ".join(au) if len(au) <= n else ", ".join(au[:n]) + " <span class=\"etal\">+%d more</span>" % (len(au) - n)


def art_card(a, show_year=True, cls="card"):
    return f"""<article class="{cls}">
  <div class="card-meta"><span class="card-tags">{OA_LOGO}<span class="tag">MycoAsia {a['year']}/{a['number']:02d}</span></span><time datetime="{a.get('published','')}">{nice_date(a.get('published'))}</time></div>
  <h3><a href="/{a['id']}">{a['title']}</a></h3>
  <p class="card-authors">{esc(', '.join(a['authors'])) if len(a['authors'])<=4 else esc(', '.join(a['authors'][:4]))+' <span class="etal">+%d more</span>'%(len(a['authors'])-4)}</p>
  <div class="card-links"><a href="https://doi.org/{a['doi']}" class="doi">doi.org/{a['doi']}</a><a href="{esc(pdf_href(a))}" class="pdf-link" rel="noopener">PDF</a></div>
</article>"""


def summary_snippet(a, n=230):
    ps = a.get("plain_summary") or a.get("abstract") or []
    raw = " ".join((ps[0] if isinstance(ps, list) and ps else str(ps or "")).split())
    # keep <i>…</i> (species names), drop other tags; cut at n visible characters
    out, used, open_i = [], 0, False
    for tok in re.split(r"(</?i>|<[^>]+>)", raw):
        if not tok:
            continue
        if tok in ("<i>", "</i>"):
            open_i = tok == "<i>"
            out.append(tok)
            continue
        if tok.startswith("<"):
            continue
        if used + len(tok) > n:
            cut = tok[: n - used].rsplit(" ", 1)[0].rstrip(",;:.")
            out.append(esc(cut) + ("</i>" if open_i else "") + "…")
            return "".join(out)
        out.append(esc(tok))
        used += len(tok)
    return "".join(out)


def feature_card(a):
    return f"""<article class="feature-card" data-pub="{a.get('published','')}">
  <div class="feature-meta"><span class="new-pill">New</span><span class="feature-issue">MycoAsia {a['year']}/{a['number']:02d}</span><time datetime="{a.get('published','')}">{nice_date(a.get('published'))}</time></div>
  <h3><a href="/{a['id']}">{a['title']}</a></h3>
  <p class="feature-authors">{authors_short(a, 5)}</p>
  <p class="feature-summary"><span>In brief</span>{summary_snippet(a)}</p>
  <div class="feature-links"><span class="feature-read">Read the article <span aria-hidden="true">→</span></span><a href="{esc(pdf_href(a))}" class="feature-pdf" rel="noopener">PDF</a><a href="https://doi.org/{a['doi']}" class="feature-doi">doi.org/{a['doi']}</a></div>
</article>"""


def mini_card(a):
    return f"""<article class="mini-card" data-pub="{a.get('published','')}">
  <div class="card-meta"><span class="card-tags">{OA_LOGO}<span class="tag">MycoAsia {a['year']}/{a['number']:02d}</span></span><time datetime="{a.get('published','')}">{nice_date(a.get('published'))}</time></div>
  <h3><a href="/{a['id']}">{a['title']}</a></h3>
  <p class="card-authors">{authors_short(a)}</p>
  <div class="card-links"><a href="https://doi.org/{a['doi']}" class="doi">doi.org/{a['doi']}</a><a href="{esc(pdf_href(a))}" class="pdf-link" rel="noopener">PDF</a></div>
</article>"""


def hero_art():
    """Decorative 'underside of a mushroom cap': gills (lamellae and shorter lamellulae) radiating from the stipe."""
    import math
    cx = cy = 220
    lines = []
    for i in range(120):
        a = 2 * math.pi * i / 120
        r0 = 34 if i % 4 == 0 else (92 if i % 2 == 0 else 140)  # full gills, then two lengths of short gills
        r1 = 196
        lines.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"%s/>' % (
            cx + r0 * math.cos(a), cy + r0 * math.sin(a), cx + r1 * math.cos(a), cy + r1 * math.sin(a),
            ' stroke-opacity=".55"' if i % 4 else ""))
    spores = "".join('<circle cx="%d" cy="%d" r="%.1f"/>' % s for s in (
        (28, 70, 3), (60, 22, 2), (412, 52, 2.5), (432, 120, 2), (18, 300, 2.5), (410, 398, 3), (360, 436, 2),
        (70, 420, 2), (440, 250, 1.8), (6, 190, 1.8)))
    return f"""<div class="hero-art" aria-hidden="true"><svg viewBox="0 0 440 440">
  <circle cx="220" cy="220" r="214" fill="none" class="ring" stroke="currentColor" stroke-width="1.2" stroke-dasharray="2 7" stroke-linecap="round"/>
  <g class="spin"><circle cx="220" cy="220" r="200" fill="var(--card)" stroke="var(--line)"/>
  <g class="gills" stroke="currentColor" stroke-width=".9" stroke-linecap="round">{''.join(lines)}</g></g>
  <circle cx="220" cy="220" r="30" fill="var(--paper-2)" stroke="var(--line)"/><circle cx="220" cy="220" r="12" fill="none" class="ring" stroke="currentColor" stroke-width="1.5"/>
  <g class="spores" fill="currentColor" opacity=".6">{spores}</g></svg></div>"""


WHY_ICONS = {  # 24x24 line icons
    "diamond": '<path d="M6 4h12l3 5-9 11L3 9z M3 9h18 M9 4l3 16 3-16"/>',
    "rights": '<circle cx="12" cy="12" r="9"/><path d="M15 9.5a3.5 3.5 0 1 0 0 5"/>',
    "review": '<path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    "continuous": '<path d="M13 3L5 14h6l-1 7 8-11h-6z"/>',
    "summary": '<path d="M4 5h16v11H9l-5 4z"/><path d="M8 9h8M8 12h5"/>',
    "discover": '<circle cx="11" cy="11" r="7"/><path d="M16 16l5 5M8 11h6M11 8v6"/>',
}


def why_ico(k):
    return ('<span class="why-ico"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg></span>' % WHY_ICONS[k])


def review_times(arts):
    """Medians measured from data/articles.json, so the stated times follow the real record."""
    import statistics
    from datetime import date
    d = lambda s: date.fromisoformat(s)
    sa = [(d(a["accepted"]) - d(a["submitted"])).days for a in arts if a.get("submitted") and a.get("accepted")]
    ap = [(d(a["published"]) - d(a["accepted"])).days for a in arts if a.get("accepted") and a.get("published")]
    yrs = sorted(a["year"] for a in arts)
    wk = round(statistics.median(sa) / 7)
    pd = round(statistics.median(ap))
    return ("For the %d articles published from %d to %d, the median time from submission to acceptance was "
            "%d weeks, including the time authors spent on revisions, and the median time from acceptance to "
            "online publication was %d day%s." % (len(sa), yrs[0], yrs[-1], wk, pd, "" if pd == 1 else "s"))


# ---------------------------------------------------------------- pages
def build_home(arts, pages):
    latest = arts[:3]
    n_auth = len({x for a in arts for x in a["authors"]})
    body = f"""
<section class="hero">
  <div class="hero-bg" aria-hidden="true"><svg viewBox="0 0 1200 500" preserveAspectRatio="xMidYMid slice"><g fill="none" stroke="currentColor" stroke-width="1.1" stroke-linecap="round">
  <path d="M-20 420C120 380 180 300 300 310s200 90 320 40 160-170 300-160 210 90 300 60"/><path d="M300 310c-20-60 10-120 70-150M620 350c30 50 100 70 170 60M920 190c10-60 60-100 120-110"/>
  <path d="M-20 300c90 10 150-30 200-90s130-80 210-50M780 410c60-30 120-20 170 20s120 50 270 10"/><path d="M370 160c40-20 60-60 50-110M180 210c-10-50 10-100 50-130M1040 80c40 10 90 0 130-30"/>
  <path d="M500 380c-20 40-10 90 30 120M620 350c-60-10-110 20-150 70M140 400c40 20 60 60 50 100"/></g>
  <g fill="currentColor"><circle cx="300" cy="310" r="3"/><circle cx="620" cy="350" r="3"/><circle cx="920" cy="190" r="3"/><circle cx="370" cy="160" r="2.5"/><circle cx="180" cy="210" r="2.5"/><circle cx="780" cy="410" r="2.5"/><circle cx="1040" cy="80" r="2.5"/></g></svg></div>
  <div class="wrap hero-grid">
    <div class="hero-copy">
      <h1>MycoAsia – Journal of Modern Mycology</h1>
      <p class="hero-issn"><a href="https://portal.issn.org/resource/ISSN/{ISSN}">e-ISSN: {ISSN}</a></p>
      <p class="lede">MycoAsia publishes rigorous, peer-reviewed research on fungal diversity, taxonomy, phylogeny, ecology and metabolites. No fees to publish. No barriers to read. Every paper comes with a plain-language summary.</p>
      <div class="cta-row"><a class="btn btn-primary" href="{SUBMIT}">Submit a manuscript</a><a class="btn btn-ghost" href="/articles">Browse all articles</a></div>
    </div>
    <div class="hero-fungus" aria-hidden="true"><img src="/assets/fungus-hero.svg?v={asset_ver("fungus-hero.svg")}" width="440" height="440" alt=""></div>
  </div>
</section>

<section class="stats"><div class="wrap stats-grid">
  <div><strong>{len(arts)}</strong><span>articles published</span></div>
  <div><strong>{n_auth}+</strong><span>authors worldwide</span></div>
  <div><strong>₹0 / $0</strong><span>to publish or to read</span></div>
  <div><strong>CC BY 4.0</strong><span>authors keep copyright</span></div>
</div></section>

<section class="section"><div class="wrap">
  <div class="section-head"><h2>Latest articles</h2><a class="arrow-link" href="/articles">All {len(arts)} articles <span aria-hidden="true">→</span></a></div>
  <div class="card-grid">{''.join(mini_card(a) for a in latest)}</div>
</div></section>

<section class="section section-tint"><div class="wrap">
  <div class="section-head why-head"><div><p class="eyebrow">For authors</p><h2>Why publish with MycoAsia</h2></div><p class="why-intro">A journal run by mycologists, for mycologists: no fees, no paywalls, and careful editing from submission to DOI.</p></div>
  <div class="why-grid">
    <div class="why"><span class="why-num" aria-hidden="true">01</span>{why_ico('diamond')}<h3>Diamond open access</h3><p>No article processing charges and no subscriptions. Every article is free to publish and free to read.</p></div>
    <div class="why"><span class="why-num" aria-hidden="true">02</span>{why_ico('rights')}<h3>You keep your rights</h3><p>Authors keep full copyright. Articles are published under CC BY 4.0 and can be shared and reused freely.</p></div>
    <div class="why"><span class="why-num" aria-hidden="true">03</span>{why_ico('review')}<h3>Rigorous peer review</h3><p>Single-blind review by at least two independent experts, overseen by an international editorial board.</p></div>
    <div class="why"><span class="why-num" aria-hidden="true">04</span>{why_ico('continuous')}<h3>Continuous publication</h3><p>Papers go online the moment they are ready, with a Crossref DOI, so your work is citable straight away.</p></div>
    <div class="why"><span class="why-num" aria-hidden="true">05</span>{why_ico('summary')}<h3>Plain-language summaries</h3><p>Every paper carries a short summary written for students, journalists, educators and policymakers.</p></div>
    <div class="why"><span class="why-num" aria-hidden="true">06</span>{why_ico('discover')}<h3>Discoverable everywhere</h3><p>Indexed in DOAJ, ROAD, Google Scholar, OpenAlex and SUDOC, and linked into the scholarly record through Crossref.</p></div>
  </div>
</div></section>

<section class="section"><div class="wrap scope-grid">
  <div>
    <p class="eyebrow">Aims &amp; scope</p>
    <h2 class="h-big">Modern mycology, with Asia's fungal diversity at its heart.</h2>
    <p>We publish research articles, short communications, checklists and monographs, and letters and opinions. Review articles are by invitation. Preference is given to work from the under-explored terrestrial, aquatic and atmospheric habitats of Asia.</p>
    <a class="arrow-link" href="/about-mycoasia/journal-information">Journal information <span aria-hidden="true">→</span></a>
  </div>
  <ul class="scope-list">
    <li>Fungal diversity, taxonomy &amp; phylogeny</li><li>Discovery, cultivation &amp; characterisation</li>
    <li>Fungal ecology &amp; metabolites</li><li>Nomenclature</li><li>Lichens &amp; lichenicolous fungi</li>
    <li>Marine, mangrove &amp; aquatic fungi</li><li>Myxomycetes</li><li>Applied &amp; medical mycology</li>
  </ul>
</div></section>

<section class="section section-tint section-lead"><div class="wrap lead-grid">
  <div>
    <p class="eyebrow">Editorial leadership</p>
    <h2>Led by working mycologists</h2>
    <p>The journal is run by Editor-in-Chief <a href="https://www.belleshenoy.in">Dr. Belle Damodara Shenoy</a> (CSIR-National Institute of Oceanography, India) with an international board of associate editors from more than a dozen countries.</p>
    <a class="btn btn-primary" href="/editorial-board">Meet the editorial board</a>
  </div>
  <div class="index-box">
    <p class="eyebrow">Indexed &amp; registered in</p>
    <div class="index-logos"><a class="ix-logo" href="https://doaj.org/toc/2582-7278" rel="noopener" title="DOAJ: Directory of Open Access Journals"><img src="/assets/logos/doaj.svg" width="185" height="40" alt="DOAJ: Directory of Open Access Journals" loading="lazy"></a><a class="ix-logo" href="https://portal.issn.org/resource/ISSN/2582-7278" rel="noopener" title="ROAD: Directory of Open Access Scholarly Resources"><img src="/assets/logos/road.png" width="199" height="93" alt="ROAD: Directory of Open Access Scholarly Resources" loading="lazy"></a><a class="ix-logo" href="https://scholar.google.com/scholar?q=%22MycoAsia%22" rel="noopener" title="Google Scholar"><img src="/assets/logos/google-scholar.png" width="189" height="30" alt="Google Scholar" loading="lazy"></a><a class="ix-logo" href="https://openalex.org" rel="noopener" title="OpenAlex"><img src="/assets/logos/openalex.png" width="600" height="109" alt="OpenAlex" loading="lazy"></a><a class="ix-logo" href="https://www.sudoc.fr/268861528" rel="noopener" title="Sudoc"><img src="/assets/logos/sudoc.svg" width="355" height="300" alt="Sudoc" loading="lazy"></a><a class="ix-logo ix-badge" href="https://www.crossref.org" rel="noopener" title="Crossref"><img src="https://assets.crossref.org/logo/member-badges/member-badge-member.svg" width="200" height="200" alt="Crossref Member Badge"></a></div>
  </div>
</div></section>

"""
    org = {"@type": "Organization", "@id": BASE + "/#org", "name": "MycoAsia", "url": BASE + "/",
           "logo": {"@type": "ImageObject", "url": BASE + "/assets/logo-512.png", "width": 512, "height": 512},
           "contactPoint": {"@type": "ContactPoint", "contactType": "editorial office", "url": BASE + "/contact-us"},
           "sameAs": SAME_AS}
    site = {"@type": "WebSite", "@id": BASE + "/#website", "name": "MycoAsia", "alternateName": "MycoAsia – Journal of Modern Mycology",
            "url": BASE + "/", "publisher": {"@id": BASE + "/#org"}, "inLanguage": "en",
            "potentialAction": {"@type": "SearchAction", "target": BASE + "/articles?q={search_term_string}",
                                "query-input": "required name=search_term_string"}}
    journal = {"@type": "Periodical", "@id": BASE + "/#journal", "name": "MycoAsia",
               "alternateName": "MycoAsia – Journal of Modern Mycology", "issn": ISSN, "url": BASE + "/",
               "description": HOME_DESC, "startDate": "2019", "publisher": {"@id": BASE + "/#org"},
               "isAccessibleForFree": True, "license": "https://creativecommons.org/licenses/by/4.0/", "inLanguage": "en",
               "about": ["Mycology", "Fungal taxonomy", "Fungal phylogeny", "Fungal ecology", "Fungi of Asia"],
               "sameAs": ["https://portal.issn.org/resource/ISSN/" + ISSN]}
    head = '<script type="application/ld+json">%s</script>' % json.dumps(
        {"@context": "https://schema.org", "@graph": [org, site, journal]}, ensure_ascii=False)
    return body, head


ORCID_SVG = ('<svg class="orcid" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="12" fill="#A6CE39"/>'
             '<path fill="#fff" d="M8.3 17.3H6.9V7.4h1.4v9.9zM7.6 6.3a.9.9 0 1 1 0-1.8.9.9 0 0 1 0 1.8zM10.3 7.4h3.8c3.6 0 5.2 2.6 5.2 4.9 0 2.6-2 4.9-5.2 4.9h-3.8V7.4zm1.4 8.6h2.3c3.2 0 3.9-2.4 3.9-3.7 0-2.1-1.3-3.7-4-3.7h-2.2V16z"/></svg>')


def ref_html(r):
    """Escape a reference and turn its DOI or web address into a link."""
    t = re.sub(r"&lt;(/?)i&gt;", r"<\1i>", esc(r))  # references keep the PDF's italics
    def link(m):
        u = m.group(0).rstrip(".,;)")
        tail = m.group(0)[len(u):]
        href = u if u.startswith("http") else "https://doi.org/" + re.sub(r"^(doi:\s*|DOI:\s*)", "", u)
        return '<a href="%s" rel="noopener">%s</a>%s' % (href, u, tail)
    return re.sub(r"https?://[^\s<]+|(?:doi:\s*|DOI:\s*)?\b10\.\d{4,9}/[^\s<]+", link, t)


def cited_html(a):
    """The "Cited by" section: works that cite this article, newest first, each with its DOI."""
    items = []
    for w in a["cited_by"]:
        names = [n for n in w["authors"] if n]
        who = ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")
        title = w.get("title_html") or esc(re.sub(r"<[^>]+>", "", w["title"]))  # italics come from tools/fetch_cited_by.py (GBIF)
        bits = [esc(who) + (" (%s)" % w["year"] if w["year"] else ""), title + "."]
        if w["venue"]:
            bits.append("<i>%s</i>." % esc(w["venue"]))
        if w["doi"]:
            bits.append('<a href="https://doi.org/%s" rel="noopener">https://doi.org/%s</a>' % (esc(w["doi"]), esc(w["doi"])))
        elif w.get("url"):
            bits.append('<a href="%s" rel="noopener">View article</a> <span class="small">(no DOI)</span>' % esc(w["url"]))
        items.append("<li>%s</li>" % " ".join(bits))
    n = len(items)
    src = 'Source: <a href="https://openalex.org" rel="noopener">OpenAlex</a>%s. Counts can differ from Google Scholar and other indexes.' % (
        ", updated " + nice_date(a["cited_updated"], True) if a["cited_updated"] else "")
    lst = ('<ol class="refs cited">%s</ol>' % "".join(items)) if n else "<p>No citing works have been found yet.</p>"
    return '<section id="cited-by"><h2>Cited by <span class="count">%d</span></h2>%s<p class="small cited-src">%s</p></section>' % (n, lst, src)


def corresponding_html(a):
    """The "Correspondence" line under the authors: each corresponding author with the email printed in the PDF."""
    who = []
    for c in a["corresponding"]:
        mails = ", ".join('<a href="mailto:%s">%s</a>' % (esc(m), esc(m)) for m in c["emails"])
        who.append((esc(c["author"]) + ": " if c["author"] else "") + mails)
    return '<p class="art-corr"><span>Correspondence</span> %s</p>' % "; ".join(who) if who else ""


def build_article(a, prev, nxt, related):
    url = "%s/%s" % (BASE, a["id"])
    abstract = "".join("<p>%s</p>" % p for p in a["abstract"])
    pls = "".join("<p>%s</p>" % p for p in a.get("plain_summary", []))
    pub = a.get("published", "")
    # Google Scholar / Highwire tags
    meta = ['<meta name="citation_title" content="%s">' % esc(plain(a["title"]))]
    for n, nums, orc in zip(a["authors"], a["author_affs"], a["orcids"]):
        meta.append('<meta name="citation_author" content="%s">' % esc(n))
        meta += ['<meta name="citation_author_institution" content="%s">' % esc(a["affiliations"][k - 1]) for k in nums]
        if orc:
            meta.append('<meta name="citation_author_orcid" content="https://orcid.org/%s">' % orc)
    if a["keywords"]:
        meta.append('<meta name="citation_keywords" content="%s">' % esc("; ".join(a["keywords"])))
    meta += ['<meta name="citation_reference" content="%s">' % esc(re.sub(r"</?i>", "", r)) for r in a["references"]]
    meta += ['<meta name="citation_publication_date" content="%s">' % pub.replace("-", "/"),
             '<meta name="citation_online_date" content="%s">' % pub.replace("-", "/"),
             '<meta name="citation_journal_title" content="MycoAsia">',
             '<meta name="citation_journal_abbrev" content="MycoAsia">',
             '<meta name="citation_issn" content="%s">' % ISSN,
             '<meta name="citation_publisher" content="MycoAsia">',
             '<meta name="citation_doi" content="%s">' % a["doi"],
             '<meta name="citation_firstpage" content="%s/%02d">' % (a["year"], a["number"]),
             '<meta name="citation_abstract_html_url" content="%s">' % url,
             '<meta name="citation_pdf_url" content="%s">' % esc(pdf_href(a, absolute=True)),
             '<meta name="citation_language" content="en">',
             '<meta name="dc.identifier" content="doi:%s">' % a["doi"],
             '<meta property="og:type" content="article">',
             '<meta property="article:published_time" content="%s">' % pub]
    ld = {"@context": "https://schema.org", "@type": "ScholarlyArticle", "headline": plain(a["title"])[:250],
          "name": plain(a["title"]), "author": [dict({"@type": "Person", "name": n},
              **({"affiliation": [{"@type": "Organization", "name": a["affiliations"][k - 1]} for k in nums]} if nums else {}),
              **({"sameAs": "https://orcid.org/" + orc} if orc else {}))
              for n, nums, orc in zip(a["authors"], a["author_affs"], a["orcids"])],
          "keywords": ", ".join(a["keywords"]),
          "datePublished": pub, "identifier": "https://doi.org/" + a["doi"], "sameAs": "https://doi.org/" + a["doi"],
          "url": url, "isAccessibleForFree": True, "license": "https://creativecommons.org/licenses/by/4.0/",
          "abstract": plain(" ".join(a["abstract"])),
          "inLanguage": "en", "image": BASE + "/assets/og.png", "mainEntityOfPage": url,
          "isPartOf": {"@type": "Periodical", "name": "MycoAsia", "issn": ISSN, "url": BASE + "/"},
          "publisher": {"@type": "Organization", "name": "MycoAsia", "url": BASE + "/",
                        "logo": {"@type": "ImageObject", "url": BASE + "/assets/logo-512.png"}}}
    head = "\n".join(meta) + '\n<script type="application/ld+json">%s</script>' % json.dumps(ld, ensure_ascii=False)
    head += "\n" + crumbs_ld([("Home", "/"), ("Articles", "/articles"), (plain(a["title"])[:110], "/" + a["id"])])

    cite_data = {"title": plain(a["title"]), "authors": a["authors"], "year": a["year"],
                 "number": "%d/%02d" % (a["year"], a["number"]), "doi": a["doi"], "url": url, "date": pub, "id": a["id"]}
    timeline = "".join('<li><span>%s</span><time datetime="%s">%s</time></li>' % (lbl, a[k], nice_date(a[k], True))
                       for lbl, k in (("Submitted", "submitted"), ("Accepted", "accepted"), ("Published", "published")) if a.get(k))
    peer = ""
    if a.get("handling_editor"):
        he = esc(a["handling_editor"])
        if "Belle Damodara Shenoy" in a["handling_editor"]:
            he = '<a href="https://www.belleshenoy.in">%s</a>' % he
        peer += '<dt>Handling editor</dt><dd>%s</dd>' % he
    if a.get("reviewers"):
        peer += '<dt>Reviewers</dt><dd>%s</dd>' % "<br>".join(esc(r) for r in a["reviewers"])
    supp = ('<a class="btn btn-ghost btn-block" href="%s" rel="noopener">Supplementary material</a>' % esc(a["supplement_url"])) if a.get("supplement_url") else ""
    rel = "".join('<li><a href="/%s">%s</a><span>%s · %s</span></li>' % (r["id"], r["title"], esc(r["authors"][0] + (" et al." if len(r["authors"]) > 1 else "")), r["year"]) for r in related)
    pn = ""
    if prev or nxt:
        pn = '<nav class="prevnext" aria-label="More articles">'
        pn += ('<a class="pn-prev" href="/%s"><span>← Newer</span>%s</a>' % (prev["id"], prev["title"])) if prev else "<span></span>"
        pn += ('<a class="pn-next" href="/%s"><span>Older →</span>%s</a>' % (nxt["id"], nxt["title"])) if nxt else "<span></span>"
        pn += "</nav>"
    multi = len(a["affiliations"]) > 1
    authors_html = "".join('<li>%s%s%s</li>' % (
        esc(n), ('<sup>%s</sup>' % ",".join(str(k) for k in nums)) if multi and nums else "",
        ('<a class="orcid-link" href="https://orcid.org/%s" rel="noopener" title="ORCID iD %s" aria-label="ORCID iD of %s">%s</a>' % (orc, orc, esc(n), ORCID_SVG)) if orc else "")
        for n, nums, orc in zip(a["authors"], a["author_affs"], a["orcids"]))
    affs_html = ""
    if a["affiliations"]:
        items = "".join('<li>%s%s</li>' % (('<sup>%d</sup>' % (k + 1)) if multi else "", esc(t)) for k, t in enumerate(a["affiliations"]))
        affs_html = '<details class="art-affs"><summary>Affiliation%s</summary><ol>%s</ol></details>' % ("s" if multi else "", items)
    kw_html = ('<p class="kw"><span>Keywords</span>%s</p>' % "".join('<a href="/articles?q=%s">%s</a>' % (urllib.parse.quote(k), re.sub(r"&lt;(/?)i&gt;", r"<\1i>", esc(kh))) for k, kh in zip(a["keywords"], a["keywords_html"]))) if a["keywords"] else ""
    ft_toc = "".join('<li><a href="#%s">%s</a></li>' % (i, t) for i, t in re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', a["fulltext"]))
    ft_html = ('<section id="fulltext" class="fulltext"><h2>Full text</h2>%s</section>' % a["fulltext"]) if a["fulltext"] else ""
    refs_html = ('<section id="references"><h2>References <span class="count">%d</span></h2><ol class="refs">%s</ol></section>' % (
        len(a["references"]), "".join("<li>%s</li>" % ref_html(r) for r in a["references"]))) if a["references"] else ""
    cited_sec = cited_html(a)
    n_cited = len(a["cited_by"])
    body = f"""
<div class="article-top"><div class="wrap">
  <nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a><span>/</span><a href="/articles">Articles</a><span>/</span><a href="/articles#y{a['year']}">{a['year']}</a></nav>
  <div class="art-kicker"><span class="tag tag-oa">{OA_LOGO}Open access</span><span>MycoAsia – Journal of Modern Mycology</span><span class="dot">·</span><span>{a['year']}/{a['number']:02d}</span><span class="dot">·</span><span>Published {nice_date(pub, True)}</span>{('<span class="dot">·</span><a class="cited-link" href="#cited-by">Cited by %d</a>' % n_cited) if n_cited else ''}</div>
  <h1 class="art-title">{a['title']}</h1>
  <ul class="art-authors">{authors_html}</ul>
  {affs_html}
  {corresponding_html(a)}
  <p class="art-doi"><a href="https://doi.org/{a['doi']}">https://doi.org/{a['doi']}</a><button class="copy" type="button" data-copy="https://doi.org/{a['doi']}">Copy DOI</button></p>
  <div class="art-actions">
    <a class="btn btn-primary" href="{esc(pdf_href(a))}" rel="noopener"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3v10m0 0l-4-4m4 4l4-4M4 16h12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>Download PDF</a>
    {'<a class="btn btn-ghost" href="#fulltext">Read full text</a>' if a["fulltext"] else ''}
    <a class="btn btn-ghost" href="#cite">Cite</a>
    <button class="btn btn-ghost share" type="button" data-title="{esc(plain(a['title']))}" data-url="{url}">Share</button>
  </div>
</div></div>
<div class="wrap article-grid">
  <article class="art-body">
    <section id="abstract"><h2>Abstract</h2>{abstract}{kw_html}</section>
    {'<section id="summary" class="pls"><h2><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 4h12v9H8l-4 3z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>Plain language summary</h2>' + pls + '</section>' if pls else ''}
    <section id="cite"><h2>How to cite</h2>
      <div class="cite-box"><p id="cite-text">{cite_with_doi(a)}</p>
      <div class="cite-tools"><button class="copy" type="button" data-copy-el="cite-text">Copy citation</button><button type="button" class="dl" data-fmt="bib">BibTeX</button><button type="button" class="dl" data-fmt="ris">RIS (EndNote, Zotero, Mendeley)</button></div></div>
    </section>
    {ft_html}
    {refs_html}
    {cited_sec}
    <section id="licence"><h2>Licence</h2>
      <p class="licence"><a href="https://creativecommons.org/licenses/by/4.0/" class="cc" aria-label="CC BY 4.0"><svg viewBox="0 0 88 31" aria-hidden="true"><rect width="88" height="31" rx="3" fill="currentColor"/><text x="44" y="21" font-size="13" font-family="Inter,Arial" font-weight="600" text-anchor="middle" fill="var(--paper)">CC BY 4.0</text></svg></a><span>© The Author(s) {a['year']}. This is an open-access article distributed under the terms of the <a href="https://creativecommons.org/licenses/by/4.0/">Creative Commons Attribution 4.0 International Licence (CC BY 4.0)</a>, which permits unrestricted use, distribution and reproduction in any medium, provided the original work is properly cited.</span></p>
    </section>
    {pn}
  </article>
  <aside class="art-side">
    <div class="side-card side-actions">
      <a class="btn btn-primary btn-block" href="{esc(pdf_href(a))}" rel="noopener">Download PDF</a>{supp}
    </div>
    <div class="side-card"><h3>Article history</h3><ol class="timeline">{timeline}</ol></div>
    {'<div class="side-card"><h3>Peer review</h3><dl class="peer">' + peer + '</dl><p class="small">MycoAsia names handling editors and reviewers to recognise their work. <a href="/about-mycoasia/editorial-processes">How review works</a></p></div>' if peer else ''}
    <div class="side-card"><h3>On this page</h3><ul class="toc"><li><a href="#abstract">Abstract</a></li>{'<li><a href="#summary">Plain language summary</a></li>' if pls else ''}{('<li><a href="#fulltext">Full text</a><ul>' + ft_toc + '</ul></li>') if ft_toc else ''}<li><a href="#cite">How to cite</a></li>{'<li><a href="#references">References</a></li>' if refs_html else ''}<li><a href="#cited-by">Cited by ({n_cited})</a></li><li><a href="#licence">Licence</a></li></ul></div>
    {'<div class="side-card"><h3>More from MycoAsia</h3><ul class="related">' + rel + '</ul></div>' if rel else ''}
  </aside>
</div>
<script type="application/json" id="cite-data">{json.dumps(cite_data, ensure_ascii=False)}</script>
"""
    desc = snippet(plain(" ".join(a["abstract"])), 220)
    return body, head, desc


def cite_badge(a):
    """Citation count for the Articles list: a link to the article's Cited by section, or a muted 0."""
    n = len(a["cited_by"])
    label = "%d citation%s" % (n, "" if n == 1 else "s")
    if n:
        return '<a class="cite-badge" href="/%s#cited-by" title="Cited by %d (OpenAlex)">%s</a>' % (a["id"], n, label)
    return '<span class="cite-badge zero" title="No citations found yet (OpenAlex)">%s</span>' % label


def build_archive(arts):
    years = sorted({a["year"] for a in arts}, reverse=True)
    chips = '<button type="button" class="chip on" data-year="">All years</button>' + "".join(
        '<button type="button" class="chip" data-year="%d">%d <span>%d</span></button>' % (y, y, sum(1 for a in arts if a["year"] == y)) for y in years)
    groups = []
    for y in years:
        items = []
        for a in [x for x in arts if x["year"] == y]:
            hay = (plain(a["title"]) + " " + " ".join(a["authors"]) + " " + a["doi"] + " " + plain(" ".join(a["abstract"])) + " " + " ".join(a.get("keywords", []))).lower()
            items.append(f"""<li class="arch-item" data-year="{y}" data-pub="{a.get('published','')}" data-hay="{esc(hay)}">
  <div class="arch-no">{OA_LOGO}<span>{a['year']}/{a['number']:02d}</span>{cite_badge(a)}</div>
  <div class="arch-main"><h3><a href="/{a['id']}">{a['title']}</a></h3>
  <p class="card-authors">{esc(', '.join(a['authors']))}</p>
  <p class="arch-links"><time datetime="{a.get('published','')}">Published {nice_date(a.get('published'))}</time><a href="https://doi.org/{a['doi']}">doi.org/{a['doi']}</a><a href="{esc(pdf_href(a))}" rel="noopener">PDF</a></p></div></li>""")
        groups.append('<section class="arch-year" id="y%d" data-year="%d"><h2>%d <span class="yr-count">%d article%s</span></h2><ol class="arch-list">%s</ol></section>' % (y, y, y, len(items), "" if len(items) == 1 else "s", "".join(items)))
    total_cites = sum(len(a["cited_by"]) for a in arts)
    n_cited = sum(1 for a in arts if a["cited_by"])
    upd = next((a["cited_updated"] for a in arts if a.get("cited_updated")), "")
    cites_html = ('<p class="arch-cites"><b class="tot"><strong>%d</strong> citations in total</b><span>%d of %d articles cited</span>'
                  '<span class="src">Source: <a href="https://openalex.org" rel="noopener">OpenAlex</a>%s</span></p>' % (
                      total_cites, n_cited, len(arts), ", updated " + nice_date(upd, True) if upd else "")) if total_cites else ""
    body = f"""
<div class="page-head"><div class="wrap">
  <nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a><span>/</span><span>Articles</span></nav>
  <h1>Articles</h1>
  <p class="lede">All {len(arts)} articles published in MycoAsia since {years[-1]}. Every article is free to read and has a Crossref DOI.</p>
  {cites_html}
  <div class="arch-tools">
    <label class="search-big"><svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="9" cy="9" r="6" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M13.5 13.5L18 18" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg><input id="arch-q" type="search" placeholder="Search by title, author, species, keyword or DOI" aria-label="Search articles"></label>
    <div class="chips" role="group" aria-label="Filter by year">{chips}</div>
    <p class="arch-count" aria-live="polite"></p>
  </div>
</div></div>
<div class="wrap archive">{''.join(groups)}<p class="arch-empty" hidden>No articles match your search.</p></div>
"""
    return body


BOARD_EMAILS = {"Dr. Belle Damodara Shenoy": "contact@mycoasia.org"}


def build_board(frag):
    """Turn the Google Sites board (h2 headings, name/affiliation paragraphs) into cards."""
    parts = re.split(r"(<h[23]>.*?</h[23]>)", frag)
    sections = []  # (group, subgroup, [ (namehtml, aff) ])
    group = sub = None
    for p in parts:
        m = re.match(r"<h[23]>(.*?)</h[23]>", p)
        if m:
            bits = [plain(x) for x in m.group(1).split("<br>") if plain(x)]
            if len(bits) == 2:
                group, sub = bits
            elif bits:
                if bits[0] in ("Editor-in-Chief", "Managing Editor (Academic)", "Associate Editors") or bits[0].startswith("Managing") or "Editor" in bits[0] or "Board" in bits[0]:
                    group, sub = bits[0], None
                else:
                    sub = bits[0]
            sections.append([group, sub, []])
            continue
        paras = re.findall(r"<p>(.*?)</p>", p, re.S)
        i = 0
        while i < len(paras):
            name = paras[i]
            aff = plain(paras[i + 1]) if i + 1 < len(paras) and "<a " not in paras[i + 1] else ""
            if not sections:
                sections.append([None, None, []])
            if "<a " in name or aff:
                sections[-1][2].append((name, aff))
                i += 2 if aff else 1
            else:
                sections[-1][2].append((name, ""))
                i += 1
    out = []
    last_group = None
    stats = {"people": 0, "countries": set(), "areas": []}
    for g, s, people in sections:
        if not people:
            continue
        if g != last_group:
            if last_group is not None:
                out.append("</div>")
            is_lead = bool(g) and (g.startswith("Editor-in-Chief") or g.startswith("Managing"))
            out.append('<div class="board-group%s"><h2>%s</h2>' % (" lead-group" if is_lead else "", esc(g or "")))
            last_group = g
        if s:
            sid = "area-" + re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
            stats["areas"].append((sid, s, len(people)))
            out.append('<h3 class="board-sub" id="%s">%s</h3>' % (sid, esc(s)))
        cards = []
        for name, aff in people:
            m = re.search(r'href="([^"]+)"', name)
            nm = plain(name)
            country = aff.rsplit(",", 1)[-1].strip() if "," in aff else ""
            stats["people"] += 1
            if country:
                stats["countries"].add(country)
            src = ""
            if m:
                host = m.group(1).lower()
                label = next((v for k, v in (("scholar.google", "Google Scholar"), ("researchgate", "ResearchGate"), ("orcid.org", "ORCID"),
                                             ("wikipedia", "Wikipedia"), ("linkedin", "LinkedIn")) if k in host), "Profile")
                src = '<a class="p-src" href="%s" rel="noopener" aria-label="%s: %s">%s<span aria-hidden="true"> ↗</span></a>' % (m.group(1), esc(label), esc(nm), esc(label))
            ws = [w for w in re.sub(r"^(Dr|Prof|Mr|Ms|Mrs)\.?\s+", "", nm).replace("(", "").split() if w[:1].isalpha()]
            initials = (ws[0][0] + (ws[-1][0] if len(ws) > 1 else "")).upper() if ws else ""
            link = ('<a href="%s" rel="noopener">%s</a>' % (m.group(1), esc(nm))) if m else esc(nm)
            hay = " ".join([nm, aff, s or g or ""]).lower()
            meta = ('<span class="p-country">%s</span>' % esc(country) if country else "") + src
            if nm in BOARD_EMAILS:  # email shown on the card (user, 13 Dec 2026)
                meta += '<a class="p-src p-mail" href="mailto:%s">%s</a>' % (BOARD_EMAILS[nm], BOARD_EMAILS[nm])
            cards.append('<li class="person" data-hay="%s"><span class="avatar av%d" aria-hidden="true">%s</span><div><p class="p-name">%s</p><p class="p-aff">%s</p>%s</div></li>' % (
                esc(hay), sum(map(ord, nm)) % 5, initials, link, esc(aff), ('<p class="p-meta">%s</p>' % meta) if meta else ""))
        lead = ' lead' if g and (g.startswith("Editor-in-Chief") or g.startswith("Managing")) else ""
        out.append('<ul class="people%s">%s</ul>' % (lead, "".join(cards)))
    out.append("</div>")
    return "".join(out), stats


def prose_page(path, title, frag, active, lede=""):
    frag = re.sub(r"^\s*<h2>%s</h2>" % re.escape(title), "", frag)
    # headings get ids for a contents list
    toc = []

    def hid(m):
        t = plain(m.group(2))
        i = re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:60]
        if m.group(1) == "2":
            toc.append((i, t))
        return '<h%s id="%s">%s</h%s>' % (m.group(1), i, m.group(2), m.group(1))
    frag = re.sub(r"<h([23])>(.*?)</h\1>", hid, frag)
    # Bold-label paragraphs like "<b>X</b>: text" become definition-style items
    frag = re.sub(r"<p><b>([^<]{2,60})</b>\s*:?\s*", r'<p class="lbl"><b>\1</b> ', frag)
    tocs = ""
    if len(toc) > 2:
        tocs = '<aside class="prose-toc"><div class="side-card"><h3>On this page</h3><ul class="toc">%s</ul></div></aside>' % "".join('<li><a href="#%s">%s</a></li>' % (i, esc(t)) for i, t in toc)
    about_nav = ""
    if path.startswith("/about-mycoasia"):
        about_nav = '<nav class="subnav" aria-label="About the journal">' + "".join(
            '<a href="%s"%s>%s</a>' % (h, ' aria-current="page"' if h == path else "", l) for l, h in NAV[1][2]) + "</nav>"
    return f"""
<div class="page-head"><div class="wrap">
  <nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a><span>/</span>{'<a href="/about-mycoasia/journal-information">About</a><span>/</span>' if path.startswith('/about-mycoasia') else ''}<span>{esc(title)}</span></nav>
  <h1>{esc(title)}</h1>{('<p class="lede">%s</p>' % lede) if lede else ''}
  {about_nav}
</div></div>
<div class="wrap prose-grid{' has-toc' if tocs else ''}"><div class="prose">{frag}</div>{tocs}</div>
"""


def write(path, content):
    """path like '/202604' -> site/202604.html ; '/' -> site/index.html"""
    if path == "/":
        fn = os.path.join(OUT, "index.html")
    else:
        fn = os.path.join(OUT, *path.strip("/").split("/")) + ".html"
    os.makedirs(os.path.dirname(fn), exist_ok=True)
    open(fn, "w", encoding="utf-8", newline="\n").write(content)
    return path


def main():
    arts, pages = load()
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    if os.path.isdir(os.path.join(ROOT, "pdf")):  # article PDFs (version of record)
        shutil.copytree(os.path.join(ROOT, "pdf"), os.path.join(OUT, "pdf"), dirs_exist_ok=True)
    shutil.copytree(os.path.join(ROOT, "assets"), os.path.join(OUT, "assets"),
                    ignore=shutil.ignore_patterns("*-src.*"))
    urls = []

    body, head = build_home(arts, pages)
    urls.append(write("/", page("/", "MycoAsia", body, "/", head_extra=head, body_class="home")))
    # Google Sites also served the home page at /home: keep it, canonical to /
    write("/home", page("/home", "MycoAsia", body, "/", head_extra=head, canonical=BASE + "/", body_class="home"))

    for i, a in enumerate(arts):
        prev = arts[i - 1] if i > 0 else None
        nxt = arts[i + 1] if i + 1 < len(arts) else None
        related = [x for x in arts if x["id"] != a["id"]]
        # crude relatedness: shared words in titles
        words = set(re.findall(r"[a-z]{5,}", plain(a["title"]).lower()))
        related.sort(key=lambda x: -len(words & set(re.findall(r"[a-z]{5,}", plain(x["title"]).lower()))))
        body, head, desc = build_article(a, prev, nxt, related[:3])
        urls.append(write("/" + a["id"], page("/" + a["id"], plain(a["title"]), body, "/articles", desc=desc, head_extra=head, body_class="article")))

    urls.append(write("/articles", page("/articles", "Articles", build_archive(arts), "/articles",
                                        desc="Browse and search all %d peer-reviewed, open-access articles published in MycoAsia since 2019: fungal taxonomy, new species, phylogeny, ecology and applied mycology." % len(arts),
                                        head_extra=crumbs_ld([("Home", "/"), ("Articles", "/articles")]))))

    lede = {
        "about-mycoasia/journal-information": "Vision, scope, article types and policies of MycoAsia.",
        "about-mycoasia/editorial-processes": "How manuscripts move from submission to publication.",
        "about-mycoasia/ethical-standards": "The publication ethics standards we hold authors, reviewers and editors to.",
        "about-mycoasia/author-guidelines": "Everything you need to prepare and submit a manuscript.",
        "about-mycoasia/guidelines-for-reviewers": "What we ask of the experts who review for MycoAsia.",
        "about-mycoasia/guidelines-for-editors": "Responsibilities of MycoAsia's handling editors.",
        "contact-us": "We welcome enquiries from authors, reviewers, readers and the wider mycology community.",
        "privacy": "What information MycoAsia collects on this website and how it is used.",
    }
    titles = {
        "about-mycoasia/journal-information": "Journal Information",
        "about-mycoasia/editorial-processes": "Editorial Processes",
        "about-mycoasia/ethical-standards": "Ethical Standards",
        "about-mycoasia/author-guidelines": "Author Guidelines",
        "about-mycoasia/guidelines-for-reviewers": "Guidelines for Reviewers",
        "about-mycoasia/guidelines-for-editors": "Guidelines for Editors",
        "contact-us": "Contact Us",
        "privacy": "Privacy",
    }
    seo_desc = {
        "about-mycoasia/journal-information": "About MycoAsia, the diamond open-access journal of modern mycology: aims and scope, article types, peer review, open-access licence, indexing and publication policies.",
        "about-mycoasia/editorial-processes": "How MycoAsia handles manuscripts: submission, editorial screening, single-blind peer review, decisions, publication with a Crossref DOI, corrections and appeals.",
        "about-mycoasia/ethical-standards": "MycoAsia publication ethics: COPE-aligned standards for authors, reviewers and editors, data and specimen availability, conflicts of interest, corrections and retractions.",
        "about-mycoasia/author-guidelines": "How to prepare and submit a manuscript to MycoAsia: article types, manuscript template, taxonomy and nomenclature, data deposition, references and submission. No publication fees.",
        "about-mycoasia/guidelines-for-reviewers": "Guidance for peer reviewers at MycoAsia: what to assess in a mycology manuscript, taxonomy and data checks, confidentiality and conflicts of interest.",
        "about-mycoasia/guidelines-for-editors": "Responsibilities of MycoAsia handling editors: assessing manuscripts, selecting reviewers, reaching decisions and upholding publication ethics.",
        "contact-us": "Contact the MycoAsia editorial office: email, WhatsApp and postal address for authors, reviewers and readers of the Journal of Modern Mycology.",
    }
    for slug, title in titles.items():
        frag = pages[slug.replace("/", "--")]
        if "{{REVIEW_TIMES}}" in frag:
            frag = frag.replace("{{REVIEW_TIMES}}", review_times(arts))
        if slug == "contact-us":
            frag = re.sub(r"^\s*<h2>Contact Us</h2>\s*<p>.*?</p>", "", frag, flags=re.S)
        if slug == "privacy":
            frag = re.sub(r"^\s*<h2>Privacy</h2>\s*<p>.*?</p>", "", frag, flags=re.S)
        trail = [("Home", "/")] + ([("About", "/about-mycoasia/journal-information")] if slug.startswith("about-mycoasia") and slug != "about-mycoasia/journal-information" else []) + [(title, "/" + slug)]
        urls.append(write("/" + slug, page("/" + slug, title, prose_page("/" + slug, title, frag, "/" + slug, lede.get(slug, "")), "/" + slug,
                                           desc=seo_desc.get(slug, lede.get(slug, "")), head_extra=crumbs_ld(trail))))

    board, bstats = build_board(pages["editorial-board"])
    area_chips = "".join('<a class="chip" href="#%s">%s <span>%d</span></a>' % (i, esc(t), n) for i, t, n in bstats["areas"])
    bbody = f"""
<div class="page-head"><div class="wrap">
  <nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a><span>/</span><span>Editorial Board</span></nav>
  <h1>Editorial Board</h1><p class="lede">An international team of mycologists who handle manuscripts and guide the journal.</p>
  <ul class="board-stats">
    <li><b>{bstats["people"]}</b> editors</li><li><b>{len(bstats["countries"])}</b> countries</li><li><b>{len(bstats["areas"])}</b> subject areas</li>
  </ul>
  <div class="board-tools">
    <label class="search-big"><svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="9" cy="9" r="6" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M13.5 13.5L18 18" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg><input id="board-q" type="search" placeholder="Find an editor by name, institution, country or area" aria-label="Find an editor" autocomplete="off"></label>
    <nav class="chips board-areas" aria-label="Subject areas">{area_chips}</nav>
  </div>
  <p class="board-count" aria-live="polite"></p>
</div></div>
<div class="wrap board">{board}
<p class="board-empty" hidden>No editor matches that search.</p>
<section class="board-join" aria-labelledby="join-h">
  <div><h2 id="join-h">Join MycoAsia's reviewers and editors</h2>
  <p>We welcome mycologists from every country and career stage. Sign in to the submission system, then apply. The Editorial Office reviews every application.</p></div>
  <div class="cta-row"><a class="btn btn-primary" href="{SUBMIT}/apply/reviewer">Apply to review</a><a class="btn btn-ghost" href="{SUBMIT}/apply/editor">Apply to join the board</a></div>
</section></div>"""
    urls.append(write("/editorial-board", page("/editorial-board", "Editorial Board", bbody, "/editorial-board",
                                               desc="Meet the Editor-in-Chief, Managing Editor and international associate editors of MycoAsia, the diamond open-access journal of modern mycology.",
                                               head_extra=crumbs_ld([("Home", "/"), ("Editorial Board", "/editorial-board")]))))

    # About landing (Google Sites had no page here; give the folder a sensible target)
    write("/about-mycoasia/index", page("/about-mycoasia", "About MycoAsia", prose_page("/about-mycoasia/journal-information", "Journal Information", pages["about-mycoasia--journal-information"], "", lede["about-mycoasia/journal-information"]), "/about-mycoasia/journal-information", canonical=BASE + "/about-mycoasia/journal-information", desc=HOME_DESC))

    write("/visitors", visitors_page())

    nf = """<div class="page-head"><div class="wrap"><h1>Page not found</h1><p class="lede">This page does not exist, or it has moved.</p>
<div class="cta-row"><a class="btn btn-primary" href="/articles">Browse all articles</a><a class="btn btn-ghost" href="/">Home</a></div></div></div>"""
    open(os.path.join(OUT, "404.html"), "w", encoding="utf-8").write(
        page("/404", "Page not found", nf, noindex=True, head_extra=old_link_redirect(arts)))

    today = datetime.date.today().isoformat()
    lastmod = {"/" + a["id"]: a.get("published", today) for a in arts}
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for a in arts:  # the article PDFs too (SEO, 16 Dec 2026): versions of record, with title metadata
        for name in ("mycoasia-%s-%s.pdf" % (a["id"][:4], a["id"][4:]), "mycoasia-%s-%s-supplementary.pdf" % (a["id"][:4], a["id"][4:])):
            if os.path.exists(os.path.join(ROOT, "pdf", name)):
                urls.append("/pdf/" + name)
                lastmod["/pdf/" + name] = a.get("published", today)
    for u in urls:
        sm.append("<url><loc>%s%s</loc><lastmod>%s</lastmod></url>" % (BASE, u, lastmod.get(u, today)))
    sm.append("</urlset>")
    open(os.path.join(OUT, "sitemap.xml"), "w", encoding="utf-8").write("\n".join(sm))
    shutil.copy(os.path.join(ROOT, "assets", "favicon.ico"), os.path.join(OUT, "favicon.ico"))  # browsers ask for /favicon.ico
    open(os.path.join(OUT, "robots.txt"), "w", encoding="utf-8").write("User-agent: *\nAllow: /\nSitemap: %s/sitemap.xml\n" % BASE)
    # IndexNow (Bing, Yandex): the public key, served at the site root (tools/indexnow_submit.py; SEO, 16 Dec 2026)
    open(os.path.join(OUT, INDEXNOW_KEY + ".txt"), "w", encoding="utf-8").write(INDEXNOW_KEY)

    items = []
    for a in arts[:20]:
        d = datetime.date.fromisoformat(a["published"])
        items.append("<item><title>%s</title><link>%s/%s</link><guid>https://doi.org/%s</guid><pubDate>%s</pubDate><description>%s</description></item>" % (
            esc(plain(a["title"])), BASE, a["id"], a["doi"], d.strftime("%a, %d %b %Y 00:00:00 +0000"), esc(", ".join(a["authors"]) + ". " + plain(" ".join(a["abstract"]))[:600])))
    open(os.path.join(OUT, "feed.xml"), "w", encoding="utf-8").write(
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>MycoAsia: latest articles</title><link>%s/</link><description>New articles in MycoAsia, Journal of Modern Mycology</description>%s</channel></rss>' % (BASE, "".join(items)))

    # DOI 10.59265/mycoasia.2022 points at https://mycoasia.org/papers/ (already broken on Google Sites): send it to the archive
    os.makedirs(os.path.join(OUT, "papers"), exist_ok=True)
    open(os.path.join(OUT, "papers", "index.html"), "w", encoding="utf-8").write(
        '<!doctype html><meta charset="utf-8"><title>MycoAsia articles</title><link rel="canonical" href="%s/articles">'
        '<meta http-equiv="refresh" content="0; url=/articles#y2022"><a href="/articles#y2022">MycoAsia articles</a>' % BASE)
    # Custom domain is set only at switch-over: create a file CUSTOM_DOMAIN containing www.mycoasia.org
    cdf = os.path.join(ROOT, "CUSTOM_DOMAIN")
    if os.path.isfile(cdf):
        open(os.path.join(OUT, "CNAME"), "w").write(open(cdf).read().strip() + "\n")
    open(os.path.join(OUT, ".nojekyll"), "w").write("")
    print("built %d pages into %s" % (len(urls) + 3, OUT))


if __name__ == "__main__":
    main()
