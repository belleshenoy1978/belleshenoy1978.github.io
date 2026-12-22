"""Top of an article page: title, authors, correspondence, and the bar with PDF, DOI and citations. Used by build.py."""
import html
import re
from datetime import date

esc = html.escape

MAIL = ('<svg viewBox="0 0 20 16" aria-hidden="true"><rect x="1" y="1" width="18" height="14" rx="2" fill="none" stroke="currentColor" stroke-width="1.7"/>'
        '<path d="M2 3l8 6 8-6" fill="none" stroke="currentColor" stroke-width="1.7"/></svg>')
DOWN = ('<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3v10m0 0l-4-4m4 4l4-4M4 16h12" fill="none" stroke="currentColor" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def mail_mark(a, name):
    """Envelope after a corresponding author's name, linked to the first address."""
    for c in a["corresponding"]:
        if c["author"] and name.endswith(c["author"]):
            return '<a class="mail-mark" href="mailto:%s" title="Corresponding author" aria-label="Email %s, corresponding author">%s</a>' % (
                esc(c["emails"][0]), esc(c["author"]), MAIL)
    return ""


def correspondence(a):
    """One line with every corresponding author and the email address printed in the PDF."""
    who = []
    for c in a["corresponding"]:
        mails = ", ".join('<a href="mailto:%s">%s</a>' % (esc(m), esc(m)) for m in c["emails"])
        who.append("<span>%s%s</span>" % (esc(c["author"]) + ", " if c["author"] else "", mails))
    return '<p class="art-to"><b>Correspondence</b> %s</p>' % " ".join(who) if who else ""


def article_head(a, url, plain_title, authors_html, affs_html, pdf, oa_logo):
    """authors_html: the <li> items, each already with its mail_mark()."""
    d = date.fromisoformat(a["published"])
    doi = "https://doi.org/" + a["doi"]
    title = re.sub(r"(\d+[–-]\d+\)?)", r'<span class="nb">\1</span>', a["title"])  # 1947–2021 stays on one line
    n = len(a["cited_by"])
    links = '<a href="#fulltext">Full text</a>' if a["fulltext"] else ""
    if a.get("supplement_url"):
        links += '<a href="%s" rel="noopener">Supplementary material</a>' % esc(a["supplement_url"])
    cited = '<a href="#cited-by">Cited by %d</a>' % n if n else ""
    return f"""
<header class="article-top art-top"><div class="wrap">
  <nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a><span>/</span><a href="/articles">Articles</a><span>/</span><a href="/articles#y{a['year']}">{a['year']}</a></nav>
  <div class="art-kicker"><span class="tag tag-oa">{oa_logo}Open access</span><span>MycoAsia – Journal of Modern Mycology</span><span class="dot">·</span><span>{a['year']}/{a['number']:02d}</span><span class="dot">·</span><span>Published {d.day} {d.strftime('%B %Y')}</span></div>
  <h1 class="art-title">{title}</h1>
  <ul class="art-authors">{authors_html}</ul>
  {correspondence(a)}
  {affs_html}
</div></header>
<div class="art-bar"><div class="wrap">
  <div class="bar-do"><a class="bar-pdf" href="{esc(pdf)}" rel="noopener">{DOWN}Download PDF</a>{links}<a href="#cite">Cite</a><button class="share" type="button" data-title="{esc(plain_title)}" data-url="{url}">Share</button></div>
  <div class="bar-id"><span class="bar-doi"><a href="{doi}">{doi}</a><button class="copy" type="button" data-copy="{doi}">Copy</button></span>{cited}<a href="#licence">CC BY 4.0</a></div>
</div></div>"""
