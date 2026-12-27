"""Put the day's contribution grid into the page's Activity strips.

Usage: python3 scripts/place_snake.py dist/snake.svg dist
Reads scripts/activity.svg and activity-m.svg, writes them to dist with the grid in place.
"""
import re
import sys
from pathlib import Path

grid = Path(sys.argv[1]).read_text(encoding="utf-8")
grid = grid[re.search(r"<svg\b[^>]*>", grid).end():grid.rindex("</svg>")]
templates = sorted(Path(__file__).resolve().parent.glob("activity*.svg"))
assert len(templates) == 2, templates  # publishing without them would wipe the strips online
for template in templates:
    strip = template.read_text(encoding="utf-8")
    made = re.sub(r'(<svg id="grid"[^>]*>)', lambda m: m.group(1) + grid, strip, count=1)
    assert made != strip, template
    Path(sys.argv[2], template.name).write_text(made, encoding="utf-8")
