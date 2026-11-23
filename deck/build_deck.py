"""Rebuild the standalone deck from deck/source/:

    python deck/build_deck.py

Writes deck/BidScout_deck.html (one 1920x1080 page per slide, opens in any browser)
and deck/speaker_notes.md. Print the HTML to PDF with Edge or Chrome (see deck/README.md).
The editable original is the Slides artifact; source/ is a copy of its files.
"""
import html
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
SRC = HERE / "source"

deck = json.loads((SRC / "deck.json").read_text(encoding="utf-8"))
css = (SRC / "deck.css").read_text(encoding="utf-8")
fonts = "".join(f'<link rel="stylesheet" href="{f["href"]}">' for f in deck["faces"].values())

base = """
* { margin: 0 }
@page { size: 1920px 1080px; margin: 0 }
html, body { background: #888 }
body > section { width: 1920px !important; height: 1080px !important; overflow: hidden !important;
  box-sizing: border-box !important; position: relative; margin: 0 auto 24px; page-break-after: always; break-after: page }
@media print { html, body { background: none } body > section { margin: 0 } }
aside { display: none !important }
table { width: 100%; border-collapse: separate; border-spacing: 0; border: solid #0003; border-width: 2px 0 0 2px }
th, td { padding: .35em .6em; text-align: left; border: solid #0003; border-width: 0 2px 2px 0 }
x-connector { display: block; position: relative; border-top: 3px solid #4A5568 }
x-connector::after { content: ""; position: absolute; right: -2px; top: -9px; border-left: 12px solid #4A5568;
  border-top: 7.5px solid transparent; border-bottom: 7.5px solid transparent }
"""

slides, notes = [], []
for n, sid in enumerate(deck["order"], 1):
    s = (SRC / "slides" / f"{sid}.html").read_text(encoding="utf-8")
    slides.append(s)
    m = re.search(r"<aside>(.*?)</aside>", s, re.S)
    title = re.search(r"<h[12][^>]*>(.*?)</h[12]>", s, re.S)
    notes.append(f"## {n}. {html.unescape(re.sub('<[^>]+>', '', title.group(1))) if title else sid}\n\n"
                 f"{html.unescape(m.group(1).strip()) if m else '(no notes)'}\n")

page = (f"<!doctype html><html><head><meta charset='utf-8'><title>{deck['title']}</title>{fonts}"
        f"<style>{base}</style><style>{css}</style></head><body>{''.join(slides)}</body></html>")
(HERE / "BidScout_deck.html").write_text(page, encoding="utf-8")
(HERE / "speaker_notes.md").write_text(f"# {deck['title']}: speaker notes\n\n" + "\n".join(notes), encoding="utf-8")
print("wrote BidScout_deck.html and speaker_notes.md")
