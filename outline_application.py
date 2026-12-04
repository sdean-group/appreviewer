#!/usr/bin/env python3
"""
outline_application.py - page outline for a Cornell / CollegeNET graduate
application PDF, for a Gradescope-style viewer.

Output JSON:
  {
    "file": ..., "n_pages": ...,
    "bio": {"name": "First Last", "first_name": ..., "last_name": ..., "middle_name": ...,
            "areas": [...], "faculty": [...],
            "schools": [{"n": 1, "name": ..., "from": "2019", "to": "2023"}, ...]},
    "sections": [ {"label": "bio", "start": 1, "end": 3}, ... ],   # 1-based, inclusive
    "letters":  [ {"writer": "First Last", "form_pages": [a, b],
                   "letter_pages": [c, d] or null,
                   "ratings": {"Academic performance": "Top 2%", ...} or null}, ... ]
  }

How pages are found
  * Fixed pages: bio pages 1-3; continuation pages whose first line has ">>"
    and "(Cont.)"; "Self-reported Test Scores" pages; and the "Graduate
    Recommendation Form" pages in front of every letter.
  * Uploaded documents (unlabelled): pages between the bio and the test
    scores are split into research statement / CV / paper / transcript /
    previous admission letter, in that order, each optional. Two signals:
      - what a page's text looks like (or that it is a scanned image), and
      - where one uploaded file ends and the next begins: page size, fonts
        and scanned-vs-text changing between neighbouring pages.

Usage
  pip install pymupdf
  python outline_application.py app.pdf                # prints outline, writes app_outline.json
  python outline_application.py *.pdf --outdir outlines
  python outline_application.py app.pdf --debug        # adds a table of per-page scores and
                                                       # boundary signals (the table is numbers
                                                       # only; the normal printout shows the bio)
  python outline_application.py app.pdf --debug-bio    # which lines the bio fields came from
                                                       # (prints applicant details)
  python outline_application.py app.pdf --dump 1-3    # text of pages in content and reading
                                                       # order, for tuning (redact before sharing)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:
    try:
        import fitz
    except ImportError:
        sys.exit("PyMuPDF is required:  pip install pymupdf")

# ==========================================================================
# Configuration
# ==========================================================================
BIO_PAGES = 3
CONTINUATION = re.compile(r">>.*\(\s*cont\.?\s*\)", re.I | re.S)
CONTINUATION_WINDOW = 300          # chars at the top of the page to search

TEST_SCORES_ANCHOR = [r"application for graduate admission", r"self[- ]reported test scores"]
REC_FORM_ANCHOR = [r"cornell university", r"graduate recommendation form", r"applicant information"]
ANCHOR_WINDOW = 400

DOC_TYPES = ["research_statement", "cv", "paper", "transcript", "admission_letter"]
SWITCH_COST = 4.0                  # cost of starting a new section without a boundary signal

RATING_ROWS = ["Academic performance", "Intellectual potential",
               "Creativity and originality", "Motivation for graduate study"]
MARKS = {"X", "x", "✓", "✔", "☒", "■", "●"}


# ==========================================================================
# Page reading
# ==========================================================================
class Page:
    def __init__(self, page: fitz.Page):
        self.no = page.number + 1
        self._page = page
        self.text = page.get_text("text", sort=True)
        self.raw = page.get_text("text")                  # content order
        self.lines = [l.strip() for l in self.text.splitlines() if l.strip()]
        self.low = re.sub(r"\s+", " ", self.text.lower()).strip()
        self.words = page.get_text("words")
        self.size = (round(page.rect.width), round(page.rect.height))
        self.fonts = {re.sub(r"^[A-Z]{6}\+", "", f[3]) for f in page.get_fonts()}
        img_area = sum(fitz.Rect(i["bbox"]).get_area() for i in page.get_image_info())
        self.image_cover = min(img_area / max(page.rect.get_area(), 1), 1.0)
        # scanned page: little text, mostly covered by an image (OCR'd scans have
        # text too, but still sit on a full-page image)
        self.scanned = self.image_cover > 0.6 and (len(self.words) < 80 or not self.fonts or
                                                   self.image_cover > 0.85)

    def starts_with(self, patterns):
        head = self.low[:ANCHOR_WINDOW]
        return all(re.search(p, head) for p in patterns)


# ==========================================================================
# Fixed pages
# ==========================================================================
def anchored_blocks(pages, patterns, min_len=2):
    blocks, i = [], 0
    while i < len(pages):
        if pages[i].starts_with(patterns):
            j = i
            while j + 1 < len(pages) and pages[j + 1].starts_with(patterns) and j + 1 - i < min_len:
                j += 1
            j = max(j, min(i + min_len - 1, len(pages) - 1))
            blocks.append((i, j))
            i = j + 1
        else:
            i += 1
    return blocks


# ==========================================================================
# Upload classifier
# ==========================================================================
def count(pat, s, flags=0):
    return len(re.findall(pat, s, flags))


COURSE_LINE = re.compile(
    r"\b[A-Z]{2,5}\s?-?\d{2,4}[A-Z]?\b.*(\b\d(\.\d{1,2})?\b|(?<![\w.])[A-F][+-]?(?![\w.])|\b(P|S|U|W|CR|NC)\b)")


def page_scores(p: Page):
    s = dict.fromkeys(DOC_TYPES, 0.0)
    t, head, n = p.low, p.low[:300], max(len(p.words), 1)

    if p.scanned:
        s["transcript"] += 4
        s["admission_letter"] += 1.5
        if re.search(r"transcript|registrar|academic record|grade", t):
            s["transcript"] += 3
        return s

    avg_line = sum(len(l) for l in p.lines) / max(len(p.lines), 1)
    citations = count(r"\bet al\.?|\barxiv\b|\bfig(ure|\.)\s*\d|\btable\s*\d|\[\d+(\s*[,\-–]\s*\d+)*\]|"
                      r"\bproceedings\b|\bdoi\b|\bequation\b|\beq\.\s*\(?\d", t)
    first_sing = count(r"\b(i|my|me|i'm|i've)\b", t) / n
    first_plur = count(r"\b(we|our|us)\b", t) / n

    # research statement: first-person singular prose about the applicant
    if re.search(r"research statement|statement of purpose|personal statement|research interests|academic statement", head):
        s["research_statement"] += 6
    s["research_statement"] += min(first_sing * 80, 4)
    s["research_statement"] += min(count(r"\bph\.?d\b|graduate (study|school)|cornell", t), 3) * 0.5

    # CV: section headings, many years, short lines
    if re.search(r"curriculum vitae|\bcv\b|r[ée]sum[ée]", head):
        s["cv"] += 6
    heads = count(r"(?m)^\s*(education|publications?|experience|research experience|skills|awards|honors|"
                  r"presentations|teaching|activities|service|projects|employment)\b.{0,20}$", p.text.lower())
    s["cv"] += min(heads, 5) * 1.2
    s["cv"] += min(count(r"\b(19|20)\d{2}\b", t) / n * 30, 2)

    # paper: citations, figures, "we", section headings, long prose
    s["paper"] += 3 * bool(re.search(r"\babstract\b", head))
    s["paper"] += min(citations, 10) * 0.5
    s["paper"] += 2 * bool(re.search(r"(?m)^\s*(\d(\.\d)*\.?\s+)?(introduction|related work|background|method(s|ology)?|"
                                     r"experiments?|results|discussion|conclusions?|references|acknowledg\w+)\s*$",
                                     p.text.lower()))
    s["paper"] += min(first_plur * 80, 3)
    if len(p.words) > 300 and first_sing < 0.005:
        s["paper"] += 1.5                                # dense prose that isn't about "me"

    # transcript (text layer): course lines with grades/credits
    course_lines = sum(1 for l in p.lines if COURSE_LINE.search(l))
    s["transcript"] += 3 * bool(re.search(r"transcript|registrar|academic record", t))
    s["transcript"] += min(course_lines, 15) * 0.4
    if course_lines >= 5:
        s["transcript"] += 2
    s["transcript"] += min(count(r"\b(credits?|units|semester|cumulative|term gpa|grade points?)\b", t), 6) * 0.3
    if citations >= 3 or len(p.words) > 300 and avg_line > 60:
        s["transcript"] -= 3                             # paper-like prose is not a transcript

    # previous admission letter
    s["admission_letter"] += min(count(r"\bdear\b|congratulat|pleased to (inform|offer)|offer of admission|"
                                      r"admitted|admission to|sincerely|\bdean\b|enrol+ment", t), 6) * 1.2
    return s


def boundary_signal(prev: Page, cur: Page):
    """Positive: looks like a new uploaded file starts here. Negative: same file."""
    b = 0.0
    if prev.size != cur.size:
        b += 2
    if prev.scanned != cur.scanned:
        b += 2.5
    if prev.fonts and cur.fonts:
        jac = len(prev.fonts & cur.fonts) / len(prev.fonts | cur.fonts)
        if jac < 0.25:
            b += 2
        elif jac > 0.6 and prev.size == cur.size:
            b -= 1.5
    return b


def segment_uploads(pages, debug=False):
    if not pages:
        return []
    K = len(DOC_TYPES)
    scores = [page_scores(p) for p in pages]
    bound = [0.0] + [boundary_signal(pages[i - 1], pages[i]) for i in range(1, len(pages))]
    if debug:
        print("   page  " + "  ".join(f"{k[:8]:>8}" for k in DOC_TYPES) + "  boundary  scanned  words  fonts")
        for p, sc, b in zip(pages, scores, bound):
            print(f"  p{p.no:>4}  " + "  ".join(f"{sc[k]:8.1f}" for k in DOC_TYPES) +
                  f"  {b:8.1f}  {str(p.scanned):>7}  {len(p.words):5d}  {len(p.fonts):5d}")

    NEG = -1e9
    dp = [[NEG] * K for _ in pages]
    back = [[0] * K for _ in pages]
    for k in range(K):
        dp[0][k] = scores[0][DOC_TYPES[k]] - 0.3 * k
    for i in range(1, len(pages)):
        for k in range(K):
            best, arg = dp[i - 1][k], k
            for j in range(k):
                cand = dp[i - 1][j] - SWITCH_COST + bound[i]
                if cand > best:
                    best, arg = cand, j
            dp[i][k], back[i][k] = best + scores[i][DOC_TYPES[k]], arg
    k = max(range(K), key=lambda x: dp[-1][x])
    path = [k]
    for i in range(len(pages) - 1, 0, -1):
        k = back[i][k]
        path.append(k)
    path.reverse()

    out = []
    for p, k in zip(pages, path):
        if out and out[-1]["label"] == DOC_TYPES[k]:
            out[-1]["end"] = p.no
        else:
            out.append({"label": DOC_TYPES[k], "start": p.no, "end": p.no})
    return out


# ==========================================================================
# Recommendation forms
# ==========================================================================
def parse_ratings(page: Page):
    if not re.search(r"please compare the applicant", page.low):
        return None
    toks = [(w[4], fitz.Rect(w[:4])) for w in page.words]
    cols = {}
    for i, (w, r) in enumerate(toks):
        if w in ("Top", "Bottom") and i + 1 < len(toks) and re.match(r"^\d+%$", toks[i + 1][0]):
            cols[f"{w} {toks[i + 1][0]}"] = r | toks[i + 1][1]
    rows = {}
    for lab in RATING_ROWS:
        n = len(lab.split())
        for i, (w, r) in enumerate(toks):
            if " ".join(t for t, _ in toks[i:i + n]) == lab:
                rows[lab] = r
                break
    if not cols or not rows:
        return None

    def nearest(cx, cy):
        col = min(cols, key=lambda c: abs((cols[c].x0 + cols[c].x1) / 2 - cx))
        row = min(rows, key=lambda k: abs((rows[k].y0 + rows[k].y1) / 2 - cy))
        return row, col

    out = {}
    for w, r in toks:
        if w in MARKS:
            row, col = nearest((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
            out[row] = col
    if not out:   # checkboxes as form fields
        for wdg in page._page.widgets() or []:
            if wdg.field_type == fitz.PDF_WIDGET_TYPE_CHECKBOX and wdg.field_value not in (False, "Off", ""):
                r = wdg.rect
                row, col = nearest((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
                out[row] = col
    return out or None


def recommender_name(form_pages):
    """Reading-order line under 'Recommender Information':
       'Recommender name ______<Last>        <First>        [<Middle>]'
       followed by a '(Last) (First) (Middle)' caption line."""
    for p in form_pages:
        lines = p.text.splitlines()                      # reading order, spacing kept
        for i, l in enumerate(lines):
            m = re.match(r"\s*recommender name\s*_*\s*(.*)$", l, re.I)
            if not m:
                continue
            vals = [v.strip() for v in re.split(r"\s{2,}", m.group(1)) if v.strip() and "_" not in v]
            if not vals and i + 1 < len(lines):           # value on the line below
                nxt = lines[i + 1]
                if not re.search(r"\((last|first|middle)\)", nxt, re.I):
                    vals = [v.strip() for v in re.split(r"\s{2,}", nxt) if v.strip()]
            if len(vals) >= 2:
                return " ".join([vals[1]] + vals[2:3] + [vals[0]])   # First [Middle] Last
            if vals:
                return vals[0]
    return None


# ==========================================================================
# Bio: name, area(s) of specialization, faculty preferences, schools
# ==========================================================================
NAME_PARTS = ("Last", "First", "Middle")
BIO_LABEL = re.compile(r"_{3,}|^\s*(Preferred|Legal)?\s*(Last|First|Middle) Name|Area\(s\) of Specialization|"
                       r"Faculty preferences|School Name\s*\d", re.I)
MULTILINE_FIELDS = {"area": r"Area\(s\) of Specialization", "faculty": r"Faculty preferences"}


def page_rows(page):
    """Group words into visual rows. Big horizontal gaps become runs of spaces,
    so '…[LASTNAME]        Preferred First Name…' keeps its separation."""
    words = sorted(page.get_text("words"), key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    rows = []
    for x0, y0, x1, y1, t, *_ in words:
        yc, h = (y0 + y1) / 2, y1 - y0
        if rows and abs(rows[-1]["yc"] - yc) < 0.45 * max(h, rows[-1]["h"]):
            r = rows[-1]
        else:
            r = {"yc": yc, "h": h, "words": []}
            rows.append(r)
        r["words"].append((x0, x1, t, h))
    for r in rows:
        r["words"].sort()
        text, prev = "", None
        for x0, x1, t, h in r["words"]:
            if prev is not None:
                gap, cw = x0 - prev, max(h * 0.45, 1)
                text += " " if gap < 2 * cw else " " * max(3, min(int(gap / cw), 40))
            text += t
            prev = x1
        r["text"] = text
        r["x0"] = r["words"][0][0]
    return rows


def after_label(text, label):
    """Value after '<label>____' up to a wide gap; '' if blank."""
    m = re.search(label + r"\s*:?\s*_*\s*(.*)$", text, re.I)
    if not m:
        return ""
    val = m.group(1).lstrip("_ ")             # keep trailing underscores: they mark the next label
    # stop where the next field starts: a wide gap, or "Some Label____" even after a single space
    val = re.split(r"\s{3,}|\s+(?=[A-Za-z][^_]{0,60}?_{3,})", val)[0]
    return val.strip("_ ").strip()


def split_list(s):
    return [x.strip(" .;") for x in re.split(r"[;,\n]|\s{3,}", s) if x.strip(" .;_")]


def extract_bio(pages, debug=False):
    rows = [dict(r, page=p.no) for p in pages for r in page_rows(p._page)]
    bio = {"name": None, "first_name": None, "last_name": None, "middle_name": None,
           "areas": [], "faculty": [], "schools": []}

    # name: prefer "Preferred …", fall back to "Legal …" / plain
    for part in NAME_PARTS:
        for prefix in ("Preferred ", "Legal ", ""):
            lab = rf"{prefix}{part} Name(?:\(s\))?"
            for r in rows:
                if re.search(lab, r["text"], re.I):
                    v = after_label(r["text"], lab)
                    if v:
                        bio[f"{part.lower()}_name"] = bio[f"{part.lower()}_name"] or v
            if bio[f"{part.lower()}_name"]:
                break
    if bio["first_name"] or bio["last_name"]:
        bio["name"] = " ".join(x for x in (bio["first_name"], bio["middle_name"], bio["last_name"]) if x)

    # multi-line fields: the value on the label's row plus nearby indented rows
    # with no label of their own (a wrapped list can sit above or below the label)
    labelled = {i for i, r in enumerate(rows) if BIO_LABEL.search(r["text"])}
    anchors = {}
    for key, lab in MULTILINE_FIELDS.items():
        for i, r in enumerate(rows):
            if re.search(lab, r["text"], re.I):
                anchors[key] = i
                break
    owned = {k: [] for k in anchors}
    for i, r in enumerate(rows):
        if i in labelled:
            continue
        best, dist = None, None
        for key, ai in anchors.items():
            a = rows[ai]
            if a["page"] != r["page"] or r["x0"] < a["x0"] + 60:      # must be indented into the field
                continue
            d = abs(r["yc"] - a["yc"])
            if d <= 2.6 * a["h"] and (dist is None or d < dist):
                best, dist = key, d
        if best:
            owned[best].append(i)
    for key, ai in anchors.items():
        parts = [(rows[i]["yc"], rows[i]["text"].strip()) for i in owned[key]]
        v = after_label(rows[ai]["text"], MULTILINE_FIELDS[key])
        if v:
            parts.append((rows[ai]["yc"], v))
        text = ", ".join(t for _, t in sorted(parts))
        bio["areas" if key == "area" else "faculty"] = split_list(text)
        if debug:
            print(f"  bio {key}: label row p{rows[ai]['page']}, plus rows {[rows[i]['text'].strip()[:40] for i in owned[key]]}")

    # schools: "School Name N____<name>   <code>   Attended from ____<from>   to ____<to>"
    for r in rows:
        m = re.search(r"School Name\s*(\d+)\s*_*(.*)$", r["text"], re.I)
        if not m:
            continue
        rest = m.group(2)
        when = re.search(r"Attended from\s*_*\s*([^\s_]*)\s*_*\s*to\s*_*\s*([^\s_]*)", rest, re.I)
        before = re.split(r"Attended from", rest, flags=re.I)[0]
        name_parts = [x.strip("_ ") for x in re.split(r"\s{3,}", before) if x.strip("_ ")]
        name_parts = [x for x in name_parts if not re.fullmatch(r"\d{3,}", x)]          # drop school codes
        if not name_parts:
            continue
        bio["schools"].append({"n": int(m.group(1)), "name": name_parts[0],
                               "from": (when.group(1) or None) if when else None,
                               "to": (when.group(2) or None) if when else None})
    if debug:
        print(f"  bio: {bio}")
    return bio


# ==========================================================================
# Main
# ==========================================================================
def outline(path, debug=False, debug_bio=False):
    doc = fitz.open(path)
    pages = [Page(p) for p in doc]
    n = len(pages)
    sections, letters = [], []

    bio_end = min(BIO_PAGES, n)
    sections.append({"label": "bio", "start": 1, "end": bio_end})
    i = bio_end
    while i < n and CONTINUATION.search(pages[i].raw[:CONTINUATION_WINDOW]):
        i += 1
    if i > bio_end:
        sections.append({"label": "bio_continued", "start": bio_end + 1, "end": i})
    up_start = i

    tests = anchored_blocks(pages, TEST_SCORES_ANCHOR)
    forms = [b for b in anchored_blocks(pages, REC_FORM_ANCHOR) if b[0] >= up_start]
    up_end = min([b[0] for b in tests] + [b[0] for b in forms] + [n]) - 1
    if debug:
        print(f"{path}: uploads on pages {up_start + 1}-{up_end + 1}")
    sections += segment_uploads(pages[up_start:up_end + 1], debug)

    # test scores: the self-reported pages plus anything after them up to the
    # next recommendation form or test block (official score reports such as
    # an IELTS "Test Report Form", TOEFL or GRE reports)
    for ti, (a, b) in enumerate(tests):
        stops = [f[0] for f in forms if f[0] > b] + [t[0] for t in tests[ti + 1:]] + [n]
        b = min(stops) - 1
        tests[ti] = (a, b)
        sections.append({"label": "test_scores", "start": a + 1, "end": b + 1})

    for idx, (a, b) in enumerate(forms):
        nxt = forms[idx + 1][0] if idx + 1 < len(forms) else n
        nxt = min([nxt] + [t[0] for t in tests if t[0] > b])
        fp = pages[a:b + 1]
        ratings = None
        for p in fp:
            ratings = parse_ratings(p) or ratings
        has_letter = nxt > b + 1
        letters.append({
            "writer": recommender_name(fp),
            "form_pages": [a + 1, b + 1],
            "letter_pages": [b + 2, nxt] if has_letter else None,
            "ratings": ratings,
        })
        sections.append({"label": f"letter_{idx + 1}_form", "start": a + 1, "end": b + 1})
        if has_letter:
            sections.append({"label": f"letter_{idx + 1}", "start": b + 2, "end": nxt})

    sections.sort(key=lambda s: s["start"])
    bio_pages = [pages[s["start"] - 1 + k] for s in sections if s["label"] in ("bio", "bio_continued")
                 for k in range(s["end"] - s["start"] + 1)]
    bio = extract_bio(bio_pages, debug_bio)
    return {"file": str(path), "n_pages": n, "bio": bio, "sections": sections, "letters": letters}


def print_outline(o):
    print(f"\n{o['file']}  ({o['n_pages']} pages)")
    b = o.get("bio") or {}
    print(f"  name:    {b.get('name') or '?'}")
    print(f"  areas:   {', '.join(b.get('areas') or []) or '-'}")
    print(f"  faculty: {', '.join(b.get('faculty') or []) or '-'}")
    for sc in b.get("schools") or []:
        yrs = f" ({sc['from'] or '?'}-{sc['to'] or '?'})" if sc.get("from") or sc.get("to") else ""
        print(f"  school {sc['n']}: {sc['name']}{yrs}")
    for s in o["sections"]:
        rng = f"p{s['start']}" + (f"-{s['end']}" if s["end"] != s["start"] else "")
        print(f"  {rng:<10} {s['label']}")
    for i, l in enumerate(o["letters"], 1):
        r = ", ".join(f"{k}: {v}" for k, v in (l["ratings"] or {}).items()) or "no ratings found"
        print(f"  letter {i}: {l['writer'] or '?'}  pages {l['letter_pages']}  [{r}]")


def dump_pages(path, spec):
    """Print pages in two orders, one numbered line each, with | marking where the
    line starts and ends. Tabs show as -> and non-breaking spaces as ~ ."""
    a, _, b = spec.partition("-")
    doc = fitz.open(path)
    last = min(int(b or a), doc.page_count)

    def show(text):
        lines = text.splitlines()
        while lines and not lines[-1].strip():
            lines.pop()
        for n, line in enumerate(lines, 1):
            line = line.replace("\t", "->").replace("\u00a0", "~")
            print(f"  {n:4d} |{line}|")

    for i in range(int(a), last + 1):
        page = doc[i - 1]
        print(f"\n===== {Path(path).name} page {i} =====")
        print("\n--- content order (the order text is stored in the PDF) ---")
        show(page.get_text("text"))
        print("\n--- reading order (top to bottom, left to right, spacing kept) ---")
        show(page.get_text("text", sort=True))
        widgets = list(page.widgets() or [])
        if widgets:
            print("\n--- form fields on this page ---")
            for w in widgets:
                print(f"  name={w.field_name!r}  value={w.field_value!r}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdfs", nargs="+")
    ap.add_argument("--outdir", type=Path)
    ap.add_argument("--debug", action="store_true", help="per-page section scores (no applicant text)")
    ap.add_argument("--debug-bio", action="store_true", help="show how bio fields were found (prints applicant details)")
    ap.add_argument("--dump", help="print the text of pages in content and reading order, e.g. 1-3 or 30")
    args = ap.parse_args()

    for path in args.pdfs:
        if args.dump:
            dump_pages(path, args.dump)
            continue
        o = outline(path, args.debug, args.debug_bio)
        print_outline(o)
        outdir = args.outdir or Path(path).resolve().parent
        outdir.mkdir(parents=True, exist_ok=True)
        out = outdir / f"{Path(path).stem}_outline.json"
        out.write_text(json.dumps(o, indent=2, ensure_ascii=False))
        print(f"  -> {out}")


if __name__ == "__main__":
    main()
