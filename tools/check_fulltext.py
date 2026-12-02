"""python tools/check_fulltext.py <id> <published.pdf>   (needs pymupdf)
Run this before publishing a full text: it lists every difference between the published PDF and data/fulltext/<id>.html,
token by token, INCLUDING symbols (± ° µ × = < > ≥ ( ) % etc.).
Running headers, page numbers and the reference list are removed from the PDF side.
Hyphens/dashes and quote styles are normalised (typographic only). Ligatures and superscript digits via NFKC.
Output: one block per difference with PDF context  [PDF tokens → HTML tokens].
Env: CTX=8 (context tokens), MAXN=0 (hide diffs longer than MAXN tokens; 0 = show all, long ones truncated)."""
import re, os, sys, html, difflib, unicodedata
import pymupdf
sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CTX = int(os.environ.get("CTX", "8"))
RUNNING = re.compile(r"(?i)journal of modern mycology|www\.mycoasia\.org|e?-?issn:? ?\d{4}|^\s*\d{4}/\d{2}\s*$|^\s*https?://doi\.org/10\.59265/\S*\s*$")
REFHEAD = re.compile(r"(?i)^\s*(\d+\.?\s*)?(references|literature cited|bibliography)\s*:?\s*$")

def norm(t):
    t = unicodedata.normalize("NFKC", t)
    t = t.replace("\u00ad", "")
    for a in "‐‑‒–—−": t = t.replace(a, "-")
    for a in "‘’ʼ′`": t = t.replace(a, "'")
    for a in "“”″": t = t.replace(a, '"')
    t = t.replace("μ", "µ").replace("\u00a0", " ").replace("\u2009", " ").replace("\u202f", " ")
    return t

def toks(t):
    t = re.sub(r"(?<=[A-Za-z])-(?=[A-Za-z])", "", t)  # ignore hyphenation differences
    return re.findall(r"\w+|[^\w\s]", t)

def pdf_text(pdf):
    d = pymupdf.open(pdf)
    out = []
    for p in d:
        lines = p.get_text().split("\n")
        nonempty = [i for i, l in enumerate(lines) if l.strip()]
        edge = set(nonempty[:2] + nonempty[-2:])
        for i, line in enumerate(lines):
            if i in edge and re.fullmatch(r"\s*\d{1,3}\s*", line):
                continue  # page number
            if REFHEAD.match(line):
                out.append("\x00REFS")  # cut at the LAST such heading: tables can have a "References" column
                continue
            if RUNNING.search(line):
                continue
            out.append(line)
    t = "\n".join(out)
    if "\x00REFS" not in t:
        return t
    body, rest = t[:t.rfind("\x00REFS")], t[t.rfind("\x00REFS"):]
    m = re.search(r"(?m)^\s*(Table|Fig\.?|Figure)\s*S?\d+", rest)  # tables/figures placed after the reference list
    return body + ("\n" + rest[m.start():] if m else "")

def html_text(aid):
    s = open(os.path.join(ROOT, "data", "fulltext", aid + ".html"), encoding="utf-8").read()
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", s, flags=re.S)
    s = re.sub(r"<math\b.*?</math>", lambda m: " " + re.sub(r"<[^>]+>", " ", m.group(0)) + " ", s, flags=re.S)
    s = re.sub(r"<(br|/p|/li|/td|/th|/h\d|/figcaption|/tr)\b[^>]*>", " \n", s)
    return html.unescape(re.sub(r"<[^>]+>", "", s))

if len(sys.argv) != 3:
    sys.exit(__doc__)
for aid, pdf in [(sys.argv[1], sys.argv[2])]:
    pt = norm(pdf_text(pdf))
    pt = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", pt)
    pw = toks(pt)
    hw = toks(norm(html_text(aid)))
    sm = difflib.SequenceMatcher(None, pw, hw, autojunk=False)
    ops = [o for o in sm.get_opcodes()]
    eq = [o for o in ops if o[0] == "equal"]
    first, last = (eq[0][1], eq[-1][2]) if eq else (0, 0)
    matched = sum(o[2] - o[1] for o in eq)
    diffs = [o for o in ops if o[0] != "equal" and not (o[2] <= first and o[0] != "insert") and not (o[1] >= last and o[0] != "insert")]
    print("=" * 10, aid, "PDF tokens %d, HTML tokens %d, matched %d (%.1f%%), differences %d" % (len(pw), len(hw), matched, 100 * matched / max(1, last - first), len(diffs)))
    maxn = int(os.environ.get("MAXN", "0"))
    for op, a0, a1, b0, b1 in diffs:
        n = max(a1 - a0, b1 - b0)
        if maxn and n > maxn:
            continue
        P = " ".join(pw[a0:a1]); H = " ".join(hw[b0:b1])
        if len(P) > 300: P = P[:300] + " …(%d tokens)" % (a1 - a0)
        if len(H) > 300: H = H[:300] + " …(%d tokens)" % (b1 - b0)
        print("@%d %s | %s [%s → %s] %s" % (a0, op, " ".join(pw[max(0, a0 - CTX):a0]), P, H, " ".join(pw[a1:a1 + CTX])))
