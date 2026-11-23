"""BidScout: bid/no-bid agent for small federal contractors."""
import sys

# Windows consoles default to cp1252, which cannot print non-ASCII paths or notice titles.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
