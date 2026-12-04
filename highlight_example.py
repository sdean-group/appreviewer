#!/usr/bin/env python3
"""
highlight_example.py - minimal example of a key-passage file for the viewer.

Marks every occurrence of a few phrases (PHRASES below) in the research
statement and the recommendation letters, and writes <name>_highlights.json
next to the outline. It's deliberately simple: the point is to show the file
format, so you can swap in your own way of choosing passages.

    python highlight_example.py app.pdf            # needs app_outline.json
    python highlight_example.py *.pdf

Output format (what application_viewer.html reads):

    {
      "file": "app.pdf",
      "highlights": [
        {
          "section_title": "Research statement",   # heading in the sidebar list
          "page": 5,                               # 1-based
          "text": "...",                           # shown in the sidebar list
          "rects": [[x0, y0, x1, y1], ...],        # one box per line, PDF points,
          "page_size": [612, 792]                  #   origin at the top-left corner
        }
      ]
    }
"""
import json
import sys
from pathlib import Path

import pymupdf

# Case-insensitive phrases to mark. Edit freely.
PHRASES = ["first-author", "top 1%", "top 2%", "top 5%", "strongest", "independently", "on her own", "on his own",
           "on their own", "published", "accepted at"]


def sections_to_scan(outline):
    for s in outline.get("sections", []):
        if s["label"] == "research_statement":
            yield "Research statement", s["start"], s["end"]
    for i, letter in enumerate(outline.get("letters", []), 1):
        if letter.get("letter_pages"):
            a, b = letter["letter_pages"]
            yield letter.get("writer") or f"Letter {i}", a, b


def line_text(page, rect):
    """Text of the line(s) the match sits on, for the sidebar."""
    r = pymupdf.Rect(page.rect.x0, rect.y0 - 1, page.rect.x1, rect.y1 + 1)
    return " ".join(page.get_text("text", clip=r).split())


def main(paths):
    for p in map(Path, paths):
        outline_file = p.with_name(p.stem + "_outline.json")
        if not outline_file.exists():
            print(f"{p}: no {outline_file.name}, run outline_application.py first")
            continue
        outline = json.loads(outline_file.read_text())
        doc = pymupdf.open(p)
        highlights = []
        for title, first, last in sections_to_scan(outline):
            for pno in range(first, last + 1):
                page = doc[pno - 1]
                by_line = {}                                       # one entry per line of text
                for phrase in PHRASES:
                    for rect in page.search_for(phrase):          # case-insensitive
                        key = round(rect.y0)
                        h = by_line.setdefault(key, {
                            "section_title": title,
                            "page": pno,
                            "text": line_text(page, rect),
                            "rects": [],
                            "page_size": [round(page.rect.width, 1), round(page.rect.height, 1)],
                        })
                        h["rects"].append([round(v, 1) for v in rect])
                highlights += [by_line[k] for k in sorted(by_line)]
        out = p.with_name(p.stem + "_highlights.json")
        out.write_text(json.dumps({"file": p.name, "highlights": highlights}, indent=2))
        print(f"{p}: {len(highlights)} highlight(s) -> {out.name}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
