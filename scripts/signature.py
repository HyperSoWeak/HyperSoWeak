#!/usr/bin/env python3
"""Build the static signature title (assets/signature-{light,dark}.svg).

Run once by hand when the name or font changes; the daily action doesn't touch it.
Needs fontTools: `uv run --with fonttools python3 scripts/signature.py MsMadi-Regular.ttf`
Font: Ms Madi (SIL OFL 1.1), https://github.com/google/fonts/tree/main/ofl/msmadi
"""
import sys
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

TEXT, SIZE, PAD = "Hyper Hu", 96, 12
# Same inks as the receipt paper so the page reads as one set.
INK = {"light": "#26241f", "dark": "#e4e0d3"}
LINE = {"light": "#8a867a", "dark": "#6f6b60"}


def outline(font_path):
    # Glyphs become plain paths so nothing has to load a web font inside the README image.
    f = TTFont(font_path)
    gs, cmap, hmtx = f.getGlyphSet(), f.getBestCmap(), f["hmtx"]
    scale = SIZE / f["head"].unitsPerEm
    pen, bounds = SVGPathPen(gs), BoundsPen(gs)
    x = 0
    for ch in TEXT:
        g = cmap[ord(ch)]
        t = (scale, 0, 0, -scale, x * scale, 0)
        gs[g].draw(TransformPen(pen, t))
        gs[g].draw(TransformPen(bounds, t))
        x += hmtx[g][0]
    return pen.getCommands(), bounds.bounds


def svg(theme, d, bounds):
    x0, y0, x1, y1 = bounds
    w, h = round(x1 - x0 + 2 * PAD), round(y1 - y0 + 2 * PAD)
    base = round(PAD - y0 + 4)  # on the baseline, so descenders cross it like a real signature
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
<style>
.pen{{animation:write 1.4s cubic-bezier(.45,.1,.35,1) .2s both}}
@keyframes write{{from{{transform:translateX(-{w}px)}}to{{transform:none}}}}
@media (prefers-reduced-motion:reduce){{.pen{{animation:none}}}}
</style>
<mask id="m"><rect class="pen" width="{w}" height="{h}" fill="#fff"/></mask>
<line x1="{PAD}" x2="{w - PAD}" y1="{base}" y2="{base}" stroke="{LINE[theme]}" stroke-dasharray="4 4"/>
<g mask="url(#m)"><path transform="translate({PAD - x0:.1f},{PAD - y0:.1f})" d="{d}" fill="{INK[theme]}"/></g>
</svg>
'''


def main():
    d, bounds = outline(sys.argv[1])
    out = Path(__file__).resolve().parent.parent / "assets"
    for theme in INK:
        (out / f"signature-{theme}.svg").write_text(svg(theme, d, bounds))


if __name__ == "__main__":
    main()
