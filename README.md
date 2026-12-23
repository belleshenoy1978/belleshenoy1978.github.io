# www.mycoasia.org, the new journal website

This replaces the Google Site with a fast static site. **Every old URL is kept exactly**:

| Old Google Sites URL | New file | Served at |
|---|---|---|
| `/` and `/home` | `site/index.html`, `site/home.html` | same |
| `/202604` (DOI 10.59265/mycoasia.2026-04 lands here) | `site/202604.html` | `/202604` (no redirect) |
| `/articles`, `/editorial-board`, `/contact-us` | `site/<name>.html` | same |
| `/about-mycoasia/<page>` | `site/about-mycoasia/<page>.html` | same |
| `/papers/` (DOI 10.59265/mycoasia.2022, already 404 on Google Sites) | `site/papers/index.html` | now goes to the 2022 archive |

So **nothing needs to change at Crossref**: every DOI keeps resolving to the same address.

## Layout

- `data/articles.json`: one entry per article (title with `<i>` for species names, authors, dates, editor, reviewers, abstract, plain-language summary, PDF link). **This is the file to edit.**
- `data/pages/*.html`: text of the About, Board and Contact pages (plain HTML paragraphs and headings).
- `assets/`: CSS, JS, favicon.
- `build.py`: generates `site/`. `tools/serve.py`: local preview that behaves like the real host.
- `source/`: frozen snapshot of the Google Site (for reference; never edited).

## Everyday use

```
python build.py
python tools/serve.py        # open http://localhost:8000
```

### Adding a new article

Copy the first entry in `data/articles.json`, change `id` (e.g. `202605`), `number`, `doi`
(`10.59265/mycoasia.2026-05`), title, authors, dates, abstract, summary, `citation_as_published` and `pdf_url`,
then build. The page appears at `/202605`, on the home page, in the archive, sitemap and RSS feed.
Register the DOI at Crossref (manually, as now) with resource URL `https://www.mycoasia.org/202605`.

Add the same id to `data/corresponding.json` with each corresponding author and email as printed in the PDF; the
article page shows them under the authors, and the build prints a warning for an article without one.

Optionally add the same id to `data/article_extras.json` with `keywords`, `affiliations` (list),
`author_affs` (one list of affiliation numbers per author, e.g. `[[1], [1, 2]]`), `orcids` (one iD or
`null` per author) and `references` (one string per reference; `<i>…</i>` marks text printed in italics,
and keywords may hold `<i>` too). The existing 42 entries were taken from the published PDFs on 2026-12-02
and checked against them character by character, italics included. Articles without an entry simply show none of these.

Everything on an article page follows the PDF exactly, typos included: title, author names as printed,
affiliations, dates, editor, reviewers, abstract, keywords, references, and `citation_as_published`
(the PDF's own citation line, in whatever style that issue used). One exception: "How to cite" always ends
with the DOI link. `build.py` adds `https://doi.org/<doi>` when the PDF's citation line has none.

Cited by: `python tools/fetch_cited_by.py` asks OpenAlex which works cite each article and writes
`data/cited_by.json`. Each citing title is italicised for scientific names checked against GBIF, cached in
`data/genus_cache.json`. If a fetch fails, the saved file is kept. The site build runs it every time, and also every Monday (scheduled), so the
"Cited by" sections refresh themselves; run it locally only to preview.

Full text (new articles): run `python tools/fulltext.py 202605 "path/to/MycoAsia_2026-05_online.docx"`
on the final Word file in the MycoAsia template (needs `python -m pip install mammoth pillow`). It writes
`data/fulltext/202605.html` and the figures (resized, WebP) to `assets/fulltext/202605/`; the article page
then shows a "Full text" section and a "Read full text" button. Check the page before pushing.

Links in the full text: then run `python tools/link_fulltext.py 202605` (or `all`). It links every citation to its reference, "Fig. 1" and "Table 1" to the figure or table, and web addresses to their site, without changing a word. Citations that fit no reference, or more than one, stay plain and are listed. Safe to run again.

Without the Word file (older articles): `python tools/pdf_fulltext.py 202503 "path/to/Mycoasia202503.pdf"` reads the published PDF (needs pymupdf + pillow). Figures and most tables become pictures cut from the page; check the result before publishing. 2025-01 has one hand fix after running it: the table header "Sl. No." / "Species". Articles 2019-01 to 2024-05 and 2025-01/03/04 come from the PDFs; it handles two-column pages (2024). The 2025 PDF ones were made with an older version of the tool; re-running it changes them slightly.

Checking a full text: `python tools/check_fulltext.py 202605 "path/to/published.pdf"` compares every word, number and symbol of `data/fulltext/202605.html` with the published PDF (running headers, page numbers and the reference list are left out; it cuts at the last "References" heading, so a table column called "References" doesn't stop it, and tables or figure captions placed after the reference list are still compared) and lists each difference. Run it before publishing, and fix everything that isn't a harmless artefact (table cells read in a different order, chart labels inside images). It doesn't see formatting, so also look at italics, sub/superscripts and equations by eye. The full texts must match the PDF exactly; author typos stay as published. All 42 full texts were checked this way in December 2026.

Tables: every table in the full texts is now a real HTML table, not a picture (December 2026). `python tools/pdf_tables.py <pdf> <first_page> <last_page> [--top Y] [--bottom Y]` turns a ruled PDF table into `<table>` markup to paste inside `<figure class="ft-table">…<div class="tbl-wrap">…</div></figure>`; for tables without ruling lines add `--cols x1,x2,…` (column left edges in PDF points), `--rowstart REGEX` and `--cont REGEX`. Always compare the result with the PDF before publishing. Re-running `pdf_fulltext.py` on an older article would bring the table pictures back, so don't.

## What each article page gives readers and indexers

- Google Scholar `citation_*` meta tags and schema.org `ScholarlyArticle` JSON-LD (better indexing).
- Copy DOI, copy citation, BibTeX and RIS export, share button, article history, named peer review.
- Sitemap (`/sitemap.xml`), RSS feed (`/feed.xml`), print-friendly layout, dark mode, mobile layout.
