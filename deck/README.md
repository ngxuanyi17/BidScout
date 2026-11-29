# Pitch deck

| File | What it is |
|---|---|
| `BidScout_deck.pdf` | The 10-slide deck, one 16:9 page per slide (for submission or printing) |
| `BidScout_deck.html` | The same deck as one web page; open it in any browser |
| `speaker_notes.md` | Notes for each slide (also a starting script for the 2-minute video) |
| `source/` | Copy of the deck's files: `deck.json` (slide order), `deck.css` (shared styles), `slides/*.html` |
| `build_deck.py` | Rebuilds the HTML and the notes from `source/` |

The editable original is the Slides artifact: https://claude.ai/artifact/8PQrtZKdht1WRhMJnqbF69. It is private until shared from its Share menu, and it can export to PowerPoint or PDF itself.

To rebuild after editing `source/`, run:
```bash
python deck/build_deck.py
# macOS (Chrome); on Windows use msedge.exe with the same flags
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless --no-pdf-header-footer \
  --print-to-pdf=deck/BidScout_deck.pdf deck/BidScout_deck.html
```
Fonts (Space Grotesk, Inter) load from Google Fonts, so build the PDF while you're online.
