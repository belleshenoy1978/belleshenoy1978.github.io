"""Write each article PDF's metadata (title, authors, subject with the DOI, keywords) from data/articles.json and
data/article_extras.json, so search engines and reference managers show the article, not an empty title or the
name of the computer that made the PDF (SEO, 16 Dec 2026: 38 of 44 PDFs had no title; authors read "ASUS", "HP").
Only the document information is changed, never the pages. Run after adding a PDF; needs pypdf.

    python tools/pdf_metadata.py
"""
import json
import os
import re
import sys

from pypdf import PdfReader, PdfWriter

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def plain(t):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t or "")).strip()


def main():
    arts = json.load(open(os.path.join(ROOT, "data", "articles.json"), encoding="utf-8"))
    extras_path = os.path.join(ROOT, "data", "article_extras.json")
    extras = json.load(open(extras_path, encoding="utf-8")) if os.path.exists(extras_path) else {}
    done = 0
    for a in arts:
        y, n = a["id"][:4], a["id"][4:]
        kw = [plain(k) for k in (extras.get(a["id"]) or {}).get("keywords", [])]
        for name, extra in ((f"mycoasia-{y}-{n}.pdf", ""), (f"mycoasia-{y}-{n}-supplementary.pdf", "Supplementary material: ")):
            path = os.path.join(ROOT, "pdf", name)
            if not os.path.exists(path):
                continue
            meta = {"/Title": extra + plain(a["title"]),
                    "/Author": "; ".join(a["authors"]),
                    "/Subject": f"MycoAsia {y}/{n}. https://doi.org/{a['doi']}",
                    "/Keywords": "; ".join(kw) if kw else "MycoAsia; mycology; fungi"}
            reader = PdfReader(path)
            old = {k: str(v) for k, v in (reader.metadata or {}).items()}
            if all(old.get(k) == v for k, v in meta.items()):
                continue
            w = PdfWriter(clone_from=reader)
            w.add_metadata({**{k: v for k, v in old.items() if k not in ("/Author",)}, **meta})
            tmp = path + ".tmp"
            with open(tmp, "wb") as fh:
                w.write(fh)
            os.replace(tmp, path)
            done += 1
            print("updated", name)
    print(done, "PDFs updated")


if __name__ == "__main__":
    sys.exit(main())
