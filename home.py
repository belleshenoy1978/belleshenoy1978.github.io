"""Body of the home page. build.py calls home_body(); everything here follows data/ except PHOTOS."""
import html
import re
import statistics
from datetime import date

esc = html.escape

# Photographs cropped from figures in MycoAsia articles (CC BY 4.0), in assets/home/. The first one is the top of the page.
PHOTOS = [
    ("trogia", 620, 776, "<i>Trogia infundibuliformis</i>", "First report of the genus from Nepal", "202509"),
    ("astraeus", 470, 470, "<i>Astraeus hygrometricus</i>", "An earthstar recorded in Afghanistan", "202302"),
    ("macrocybe", 655, 655, "<i>Macrocybe gigantea</i>", "First successful cultivation in Sri Lanka", "202207"),
    ("aspergillus", 420, 420, "<i>Aspergillus terreus</i>", "Germinating conidia, stained with calcofluor", "201901"),
    ("helicosporium", 260, 260, "<i>Helicosporium griseum</i>", "A coiled conidium from damp woody litter", "202007"),
]

REASONS = [
    ("Diamond open access", "No article processing charges and no subscriptions. Free to publish and free to read."),
    ("You keep your rights", "Authors keep full copyright. Articles are published under CC BY 4.0 and can be shared and reused."),
    ("Rigorous peer review", "Single-blind review by at least two independent experts, overseen by an international editorial board."),
    ("Continuous publication", "Papers go online as soon as they are ready, with a Crossref DOI, so your work is citable straight away."),
    ("Plain-language summaries", "Every paper carries a short summary for students, journalists, educators and policymakers."),
    ("Discoverable everywhere", "Indexed in DOAJ, ROAD, Google Scholar, OpenAlex and SUDOC, and linked through Crossref."),
]

SCOPE = ["Fungal diversity, taxonomy and phylogeny", "Discovery, cultivation and characterisation",
         "Fungal ecology and metabolites", "Nomenclature", "Lichens and lichenicolous fungi",
         "Marine, mangrove and aquatic fungi", "Myxomycetes", "Applied and medical mycology"]

LOGOS = [
    ("https://doaj.org/toc/2582-7278", "DOAJ: Directory of Open Access Journals", "/assets/logos/doaj.svg", 185, 40),
    ("https://portal.issn.org/resource/ISSN/2582-7278", "ROAD: Directory of Open Access Scholarly Resources", "/assets/logos/road.png", 199, 93),
    ("https://scholar.google.com/scholar?q=%22MycoAsia%22", "Google Scholar", "/assets/logos/google-scholar.png", 189, 30),
    ("https://openalex.org", "OpenAlex", "/assets/logos/openalex.png", 600, 109),
    ("https://www.sudoc.fr/268861528", "Sudoc", "/assets/logos/sudoc.svg", 355, 300),
    ("https://www.crossref.org", "Crossref member", "https://assets.crossref.org/logo/member-badges/member-badge-member.svg", 200, 200),
]
OUT = ' target="_blank" rel="noopener"'  # links to other sites open in a new tab


def day(s):
    d = date.fromisoformat(s)
    return "%d %s" % (d.day, d.strftime("%B %Y"))


def names(a, n=3):
    au = a["authors"]
    return esc(", ".join(au[:n])) + (" and %d more" % (len(au) - n) if len(au) > n else "")


def brief(a, n=330):
    """Whole sentences from the plain-language summary (or abstract), up to about n characters; keeps <i>."""
    ps = a.get("plain_summary") or a.get("abstract") or ""
    t = " ".join((ps if isinstance(ps, str) else (ps[0] if ps else "")).split())
    t = re.sub(r"<(?!/?i>)[^>]+>", "", t)
    out = ""
    for s in re.split(r"(?<=[a-z\)][.?!]) (?=(?:<i>)?[A-Z])", t):
        if out and len(re.sub(r"<[^>]+>", "", out + s)) > n:
            break
        out += (" " if out else "") + s
    return out + "</i>" * (out.count("<i>") - out.count("</i>"))


def issue(a):
    return "%s/%02d" % (a["year"], a["number"])


def photo(p, ver, first=False):
    f, w, h, name, what, aid = p
    return ('<a class="hm-photo" href="/%s"><img src="/assets/home/%s.webp?v=%s" width="%d" height="%d" alt="%s"%s>'
            '<span class="hm-cap"><b>%s</b><span>%s</span><small>MycoAsia %s/%s</small></span></a>') % (
        aid, f, ver("home/%s.webp" % f), w, h, esc(re.sub(r"<[^>]+>", "", name)),
        ' fetchpriority="high"' if first else ' loading="lazy"', name, what, aid[:4], aid[4:])


def home_body(arts, submit, issn, ver):
    """arts: newest first, each with "cited_by". ver(name) gives the cache-busting version of a file in assets/."""
    lead, recent = arts[0], arts[1:5]
    cited = sorted((a for a in arts if a.get("cited_by")), key=lambda a: (-len(a["cited_by"]), -int(a["id"])))[:5]
    n_auth = len({x for a in arts for x in a["authors"]})
    d = date.fromisoformat
    weeks = round(statistics.median((d(a["accepted"]) - d(a["submitted"])).days
                                    for a in arts if a.get("submitted") and a.get("accepted")) / 7)
    rows = "".join('<li data-pub="%s"><p class="hm-when">%s, %s</p><h3><a href="/%s">%s</a></h3><p class="hm-by">%s</p></li>' % (
        a["published"], issue(a), day(a["published"]), a["id"], a["title"], names(a)) for a in recent)
    top = "".join('<li><span class="hm-n"><b>%d</b> citations</span><div><h3><a href="/%s">%s</a></h3><p class="hm-by">%s, %s</p></div></li>' % (
        len(a["cited_by"]), a["id"], a["title"], names(a, 2), a["year"]) for a in cited)
    return f"""
<section class="hm-hero">
  <div class="hm-copy">
    <a class="hm-flash" href="/{lead['id']}"><b>New</b><span>{lead['title']}</span></a>
    <h1>MycoAsia – Journal of Modern Mycology</h1>
    <p class="hm-lede">Peer-reviewed research on fungal diversity, taxonomy, phylogeny, ecology and metabolites. Free to publish, free to read, and every paper comes with a plain-language summary.</p>
    <div class="cta-row"><a class="btn btn-primary" href="{submit}">Submit a manuscript</a><a class="btn btn-ghost" href="/articles">Browse all articles</a></div>
    <p class="hm-issn"><a href="https://portal.issn.org/resource/ISSN/{issn}"{OUT}>e-ISSN: {issn}</a></p>
  </div>
  {photo(PHOTOS[0], ver, True)}
</section>

<section class="hm-sec hm-fresh" id="whats-new"><div class="wrap">
  <div class="hm-head"><h2>What’s new</h2><a class="arrow-link" href="/articles">All {len(arts)} articles <span aria-hidden="true">→</span></a></div>
  <div class="hm-latest">
    <article class="hm-lead" data-pub="{lead['published']}">
      <p class="hm-when"><b class="hm-new">New</b>{issue(lead)}, {day(lead['published'])}</p>
      <h3><a href="/{lead['id']}">{lead['title']}</a></h3>
      <p class="hm-by">{names(lead, 6)}</p>
      <p class="hm-brief">{brief(lead)}</p>
      <div class="cta-row"><a class="btn btn-primary" href="/{lead['id']}">Read the article</a><a class="btn btn-ghost" href="/pdf/mycoasia-{lead['id'][:4]}-{lead['id'][4:]}.pdf">Download PDF</a></div>
    </article>
    <ol class="hm-list">{rows}</ol>
  </div>
</div></section>

<section class="hm-facts"><div class="wrap"><dl>
  <div><dt>articles published</dt><dd>{len(arts)}</dd></div>
  <div><dt>authors</dt><dd>{n_auth}</dd></div>
  <div><dt>to publish or to read</dt><dd>₹0 / $0</dd></div>
  <div><dt>median time from submission to acceptance</dt><dd>{weeks} weeks</dd></div>
</dl></div></section>

<section class="hm-sec"><div class="wrap">
  <div class="hm-head"><h2>Fungi from our articles</h2><p>Photographs from published figures, CC BY 4.0. Select one to read the paper.</p></div>
  <div class="hm-gallery">{''.join(photo(p, ver) for p in PHOTOS[1:])}</div>
</div></section>

<section class="hm-sec hm-tint"><div class="wrap hm-two">
  <div>
    <h2>Modern mycology, with Asia’s fungal diversity at its heart</h2>
    <p>We publish research articles, short communications, checklists and monographs, and letters and opinions. Review articles are by invitation. Preference is given to work from the under-explored terrestrial, aquatic and atmospheric habitats of Asia.</p>
    <ul class="hm-scope">{''.join('<li>%s</li>' % s for s in SCOPE)}</ul>
    <a class="arrow-link" href="/about-mycoasia/journal-information">Journal information <span aria-hidden="true">→</span></a>
  </div>
  <div>
    <h2>Most cited</h2>
    <ol class="hm-cited">{top}</ol>
    <p class="hm-src">Citation counts from <a href="https://openalex.org"{OUT}>OpenAlex</a>.</p>
  </div>
</div></section>

<section class="hm-sec"><div class="wrap">
  <div class="hm-head"><h2>Why publish with MycoAsia</h2><p>A journal run by mycologists, for mycologists, with careful editing from submission to DOI.</p></div>
  <dl class="hm-why">{''.join('<div><dt>%s</dt><dd>%s</dd></div>' % r for r in REASONS)}</dl>
</div></section>

<section class="hm-sec hm-tint"><div class="wrap">
  <div class="hm-board">
    <div><h2>Led by working mycologists</h2>
    <p>The journal is run by Editor-in-Chief <a href="https://www.belleshenoy.in"{OUT}>Dr. Belle Damodara Shenoy</a> (CSIR-National Institute of Oceanography, India) with an international board of associate editors from more than a dozen countries.</p></div>
    <a class="btn btn-ghost" href="/editorial-board">Meet the editorial board</a>
  </div>
  <h2 class="hm-small">Indexed and registered in</h2>
  <div class="hm-logos">{''.join('<a href="%s" title="%s"%s><img src="%s" width="%d" height="%d" alt="%s" loading="lazy"></a>' % (u, t, OUT, s, w, h, t) for u, t, s, w, h in LOGOS)}</div>
</div></section>
"""
