"""Board view: all 40 header pins in their real positions."""
from __future__ import annotations

import schemdraw
import schemdraw.elements as elm

from .board import BOARDS, HEADER
from .spec import used_pins
from .style import FONT_FAMILY, HIGHLIGHT, MUTED, text_width
from .style import pad as pad_page


def draw_board(spec: dict) -> schemdraw.Drawing:
    used = used_pins(spec)

    def pin(n: int, side: str):
        return elm.IcPin(name=HEADER[n][0], pin=str(n), side=side, anchorname=f"p{n}",
                         color=HIGHLIGHT if n in used else MUTED)

    left = [pin(n, "L") for n in range(20, 0, -1)]
    right = [pin(n, "R") for n in range(21, 41)]

    spacing, pad, width = 0.62, 0.55, 4.6
    height = 19 * spacing + 2 * pad

    d = schemdraw.Drawing(canvas="svg", show=False)
    d.config(fontsize=10, font=FONT_FAMILY)
    ic = elm.Ic(pins=left + right, size=(width, height), pinspacing=spacing,
                edgepadH=pad, leadlen=0.55, plblsize=9).fill("#ebfbee")
    d += ic
    for n, note in used.items():
        p = getattr(ic, f"p{n}")
        d += elm.Dot(radius=0.12).at(p).color(HIGHLIGHT)
        if note:
            left_side = n <= 20
            d += elm.Label().at((p[0] + (-0.22 if left_side else 0.22), p[1])).label(
                note, loc="left" if left_side else "right", fontsize=9, color=HIGHLIGHT)

    cx, cy = ic.center
    top, bottom = cy + height / 2, cy - height / 2
    d += elm.Rect(corner1=(-0.75, -0.3), corner2=(0.75, 0.45), fill="white").at((cx, top))
    d += elm.Label().at((cx, top + 0.07)).label("USB", fontsize=9)
    d += elm.Label().at((cx, bottom - 0.6)).label(
        f"{BOARDS[spec['board']]['label']} · top view", fontsize=11)
    d += elm.Label().at((cx, bottom - 1.15)).label(
        "orange = pins used in this answer", fontsize=9, color=HIGHLIGHT)
    if spec.get("title"):
        d += elm.Label().at((cx, top + 1.0)).label(spec["title"], fontsize=11)
    widest = {side: max([text_width(note, 9) for n, note in used.items()
                         if note and (n <= 20) == (side == "L")] + [0.0]) for side in "LR"}
    pad_page(d, left=0.4 * widest["L"] + 0.2, right=0.4 * widest["R"] + 0.2, top=0.2, bottom=0.2)
    return d
