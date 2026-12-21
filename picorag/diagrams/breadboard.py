"""Breadboard wiring view, drawn with Fritzing parts."""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from pathlib import Path

import schemdraw
import schemdraw.elements as elm
from schemdraw.pictorial.pictorial import resistor_colors
from schemdraw.backends.svg import text_size
from schemdraw.segments import Segment, SegmentCircle, SegmentPoly, SegmentText

from .board import BOARDS, GPIO_PIN, HEADER
from .fritzing import FzPart
from .spec import parse_ohms
from .style import FONT_FAMILY

PARTS = Path(os.environ.get("PICORAG_PARTS", Path(__file__).resolve().parents[2] / "parts"))

SIDE_COLS = {"L": "ABCDE", "R": "JIHGF"}
GND_RAIL = {"L": "L2", "R": "R2"}
V33_RAIL = {"L": "L1", "R": "R1"}
OUTER_RAIL = {"L": "L1", "R": "R2"}
HALF, FULL = 30, 63

WIRE_3V3, WIRE_GND = "#d6241b", "#2b2b2b"
SIGNAL_COLORS = ["#ef7d1a", "#2f9e5a", "#7b4fd6", "#1f78d1", "#c2185b", "#a08000"]
MUTED, INK, BB_TEXT = "#868e96", "#343a40", "#6c757d"
FONT = 6.8
PT_PER_UNIT = 36

BOARD_ART = {
    "pico": [("pico.fzpz", None)],
    "pico_w": [("pico_w.fzpz", None)],
    "pico2": [("pico2.fzpz", None), ("pico.fzpz", "Raspberry Pi Pico 2")],
    "pico2_w": [("pico_w.fzpz", "Raspberry Pi Pico 2 W")],
}
ART_NAMES = {"pico.fzpz": "Pico", "pico_w.fzpz": "Pico W", "pico2.fzpz": "Pico 2"}
SILKSCREEN = {
    "pico.fzpz": (0.150, 0.236, 0.435, 0.922, "#006837"),
    "pico_w.fzpz": (0.140, 0.236, 0.500, 0.918, "#066938"),
}
BAND_HEX = {"black": "#1b1b1b", "brown": "#8a3d06", "red": "#c40808", "orange": "#f07818",
            "yellow": "#ffd21f", "green": "#2f9e44", "blue": "#1f5bd6", "violet": "#8a3fc7",
            "gray": "#8c8c8c", "white": "#f4f4f4", "gold": "#ad9f4e", "silver": "#c0c0c0"}


class LayoutError(Exception):
    """The request doesn't fit on a breadboard next to the Pico; show the schematic instead."""


class PartsMissing(LayoutError):
    """The Fritzing part files haven't been built yet (scripts/make_parts.py)."""


NEEDS = {"led": ["resistor.fzpz", "led_red_5mm.fzpz"], "button": ["pushbutton.fzpz"],
         "potentiometer": ["trimmer_3296w.fzpz"]}


INCH = 3.5
PITCH = 0.1 * INCH


class Breadboard(elm.Element):
    def __init__(self, rows: int = 30, hide_numbers=(), **kw):
        super().__init__(**kw)
        strip_w = 0.37 * INCH
        edgepad = (strip_w - PITCH) / 2
        width, height = 2.10 * INCH, (rows * 0.1 + 0.3) * INCH
        top, left = 1.5 * edgepad, -edgepad
        right = left + width
        shadow, ink = "#E5E5E5", BB_TEXT

        def hole(x, y):
            self.segments.append(SegmentPoly(((x - .1, y + .1), (x + .1, y + .1), (x + .1, y - .1)),
                                             fill=shadow, color=shadow, lw=2))
            self.segments.append(SegmentPoly(((x - .02, y - .02), (x - .02, y + .02),
                                              (x + .02, y + .02), (x + .02, y - .02)),
                                             fill="#333", color="#333", lw=2))

        self.segments.append(SegmentPoly(((left, top), (right, top), (right, top - height),
                                          (left, top - height)), fill="#F8F8F5", color="#DDD", lw=2))
        for k in range(rows):
            if k % 6 == 0:
                continue
            y = -k * PITCH
            for name, x in (("L1", 0.0), ("L2", PITCH), ("R2", right - edgepad),
                            ("R1", right - edgepad - PITCH)):
                hole(x, y)
                self.anchors[f"{name}_{k}"] = (x, y)
        x0 = strip_w
        for i, col in enumerate("ABCDEFGHIJ"):
            x = x0 + (i + (2 if i >= 5 else 0)) * PITCH
            for yy in (PITCH, -rows * PITCH):
                self.segments.append(SegmentText((x, yy), col, fontsize=8, align=("center", "center"),
                                                 color=ink, font=FONT_FAMILY, zorder=1))
            for r in range(rows):
                hole(x, -r * PITCH)
                self.anchors[f"{col}{r + 1}"] = (x, -r * PITCH)
        for r in range(rows):
            for side, x in (("L", x0 - PITCH), ("R", x0 + PITCH * 12)):
                if (side, r + 1) not in hide_numbers:
                    self.segments.append(SegmentText((x, -r * PITCH), str(r + 1), fontsize=8,
                                                     align=("center", "center"), color=ink,
                                                     font=FONT_FAMILY, zorder=1))
        for x, colour in ((left + edgepad * .4, "red"), (left + strip_w - edgepad * .4, "blue"),
                          (right - edgepad * .4, "blue"), (right - strip_w + edgepad * .4, "red")):
            self.segments.append(Segment(((x, top - PITCH * 2), (x, top - height + PITCH)),
                                         color=colour, lw=.5))
        self.number_x = {"L": x0 - PITCH, "R": x0 + PITCH * 12}


def pin_side_row(n: int) -> tuple[str, int]:
    return ("L", n) if n <= 20 else ("R", 41 - n)


def pin_net(n: int) -> str:
    name, kind = HEADER[n]
    return "GND" if kind == "gnd" else ("3V3" if name == "3V3(OUT)" else name)


PICO_NETS = {pin_side_row(n): pin_net(n) for n in HEADER}
PICO_HOLES = {(c, r): "Pico" for r in range(1, 21) for c in "CDEFGH"}
GND_PINS = {s: [n for n in HEADER if HEADER[n][1] == "gnd" and pin_side_row(n)[0] == s]
            for s in "LR"}


def rail_rows(row: int, rows: int) -> list[int]:
    return [r for r in (row, row - 1, row + 1) if 2 <= r <= rows and r % 6 != 1]


@dataclass
class Lane:
    side: str
    col: str
    r0: int
    r1: int
    net: str
    color: str


@dataclass
class Jumper:
    side: str
    row: int
    rail: str
    net: str
    rail_row: int = 0


@dataclass
class Option:
    cid: str
    kind: str
    side: str
    rows: tuple[int, int]
    holes: dict = field(default_factory=dict)
    channel: tuple[float, float] | None = None
    nets: dict = field(default_factory=dict)
    lanes: list = field(default_factory=list)
    jumpers: list = field(default_factory=list)
    draw: dict = field(default_factory=dict)
    gnd_pins: dict = field(default_factory=dict)
    needs_3v3: str | None = None


def gnd_pin_for(c: dict, side: str, notes: list[str]) -> int:
    g = c["ground_pin"]
    if pin_side_row(g)[0] == side:
        return g
    alt = max(GND_PINS[side], key=lambda n: pin_side_row(n)[1])
    notes.append(f"{c['id']} grounded through pin {alt} instead of pin {g} "
                 f"(same net, shorter wire).")
    return alt


def led_options(c: dict, color: str, notes: list[str], rows: int):
    sig = c["signal"]
    s, pin_row = pin_side_row(GPIO_PIN[sig])
    o1, o2, m, i2, i1 = SIDE_COLS[s]
    across = "F" if s == "L" else "E"
    gpin = gnd_pin_for(c, s, notes)
    for r in range(21, rows + 1):
        a = r + 4
        k = a - 1
        if a > rows:
            continue
        holes = {(m, r): "leg", (m, a): "leg", (i2, a): "leg", (i2, k): "leg"}
        holes.update({(m, x): "body" for x in range(r + 1, a)})
        holes.update({(i1, a): "body", (i1, k): "body", (across, a): "body", (across, k): "body"})
        lo, hi = k - 0.65, a + 0.55
        for lane_col in (o1, o2):
            yield Option(
                c["id"], "led", s, (r, max(a, k)), holes, (lo, hi),
                {(s, r): sig, (s, a): f"{c['id']}+", (s, k): "GND"},
                [Lane(s, lane_col, pin_row, r, sig, color)],
                [Jumper(s, k, GND_RAIL[s], "GND")],
                {"resistor": (m, r, a), "anode": (i2, a), "ohms": parse_ohms(c["resistor"])},
                {s: gpin})


def button_options(c: dict, color: str, notes: list[str], rows: int):
    sig = c["signal"]
    s, pin_row = pin_side_row(GPIO_PIN[sig])
    g = pin_side_row(c["ground_pin"])[0]
    for r in range(21, rows + 1):
        if r + 2 > rows:
            continue
        for flip in (False, True):
            rs, rg = (r + 2, r) if flip else (r, r + 2)
            holes = {("E", r): "leg", ("F", r): "leg", ("E", r + 2): "leg", ("F", r + 2): "leg"}
            nets = {("L", rs): sig, ("R", rs): sig, ("L", rg): "GND", ("R", rg): "GND"}
            for lane_col in SIDE_COLS[s][:2]:
                yield Option(c["id"], "button", s, (r, r + 2), holes, (r - 0.25, r + 2.25), nets,
                             [Lane(s, lane_col, pin_row, rs, sig, color)],
                             [Jumper(g, rg, GND_RAIL[g], "GND")],
                             {"top": r}, {g: c["ground_pin"]})


def pot_options(c: dict, color: str, notes: list[str], rows: int):
    sig = c["signal"]
    s, pin_row = pin_side_row(GPIO_PIN[sig])
    o1, o2, m, i2, i1 = SIDE_COLS[s]
    if pin_side_row(c["power_pin"])[0] != s:
        return
    gpin = gnd_pin_for(c, s, notes)
    for p in range(21, rows + 1):
        if p + 2 > rows:
            continue
        for flip in (False, True):
            r33, rg = (p + 2, p) if flip else (p, p + 2)
            for lane_col in (o1, o2):
                yield Option(
                    c["id"], "potentiometer", s, (p, p + 2),
                    {(i1, p): "leg", (i1, p + 1): "leg", (i1, p + 2): "leg"}, (p - 0.65, p + 2.65),
                    {(s, r33): "3V3", (s, p + 1): sig, (s, rg): "GND"},
                    [Lane(s, lane_col, pin_row, p + 1, sig, color)],
                    [Jumper(s, r33, V33_RAIL[s], "3V3"), Jumper(s, rg, GND_RAIL[s], "GND")],
                    {"top": p}, {s: gpin}, needs_3v3=s)


FOOTPRINTS = {"led": led_options, "button": button_options, "potentiometer": pot_options}


@dataclass
class Layout:
    options: list
    lanes: list
    jumpers: list
    cost: float
    rows: int = HALF


PICO_GAP = (0.0, 20.65)


def evaluate(chosen: list[Option], final: bool, power_pin: int = 36,
             rows: int = HALF) -> Layout | None:
    holes = dict(PICO_HOLES)
    nets = dict(PICO_NETS)
    gaps: list[tuple[float, float]] = [PICO_GAP]
    lanes: list[Lane] = []
    jumpers: list[Jumper] = []
    for o in chosen:
        for h in o.holes:
            if h in holes:
                return None
            holes[h] = o.cid
        if o.channel:
            if any(o.channel[0] < b + 0.1 - 1e-6 and a < o.channel[1] + 0.1 - 1e-6
                   for a, b in gaps):
                return None
            gaps.append(o.channel)
        for strip, net in o.nets.items():
            if nets.setdefault(strip, net) != net:
                return None
        lanes += o.lanes
        jumpers += [Jumper(j.side, j.row, j.rail, j.net) for j in o.jumpers]

    if final:
        fed = set()
        for o in chosen:
            for s, pin in o.gnd_pins.items():
                if any(j.side == s and j.net == "GND" for j in o.jumpers) and (s, pin) not in fed:
                    fed.add((s, pin))
                    jumpers.append(Jumper(s, pin_side_row(pin)[1], GND_RAIL[s], "GND"))
            if o.needs_3v3 and ("3V3", o.needs_3v3) not in fed:
                side, row = pin_side_row(power_pin)
                if side != o.needs_3v3:
                    return None
                fed.add(("3V3", side))
                jumpers.append(Jumper(side, row, V33_RAIL[side], "3V3"))

    ends: set = set()
    for j in jumpers:
        start = (SIDE_COLS[j.side][0], j.row)
        if start in holes or start in ends:
            return None
        ends.add(start)
        if nets.setdefault((j.side, j.row), j.net) != j.net:
            return None
    for ln in lanes:
        for e in ((ln.col, ln.r0), (ln.col, ln.r1)):
            if e in holes or e in ends:
                return None
            ends.add(e)
        if nets.setdefault((ln.side, ln.r1), ln.net) != ln.net:
            return None

    cost, crossings = 0.0, 0
    by_col: dict[str, list] = {}
    for ln in lanes:
        for a, b in by_col.get(ln.col, []):
            if ln.r0 <= b and a <= ln.r1:
                return None
        by_col.setdefault(ln.col, []).append((ln.r0, ln.r1))
        for r in range(ln.r0 + 1, ln.r1):
            h = (ln.col, r)
            if h in holes or h in ends:
                return None
            if nets.get((ln.side, r), ln.net) != ln.net:
                crossings += 1
        cost += ln.r1 - ln.r0

    used: set = set()
    for j in jumpers:
        for rr in rail_rows(j.row, rows):
            if (j.rail, rr) in used:
                continue
            j.rail_row = rr
            used.add((j.rail, rr))
            cost += 0 if rr == j.row else 0.6
            break
        else:
            return None
    for j in jumpers:
        if j.rail == OUTER_RAIL[j.side]:
            inner = {"L1": "L2", "R2": "R1"}[j.rail]
            if (inner, j.row) in used or (inner, j.rail_row) in used:
                return None

    last = max([o.rows[1] for o in chosen] or [20])
    cost += 0.5 * crossings + 0.4 * (last - 20)
    return Layout(chosen, lanes, jumpers, cost, rows)


def plan(spec: dict, notes: list[str], rows: int = HALF) -> Layout:
    circuits = sorted(spec["circuits"], key=lambda c: pin_side_row(GPIO_PIN[c["signal"]]))
    for side in "LR":
        if sum(pin_side_row(GPIO_PIN[c["signal"]])[0] == side for c in circuits) > 2:
            raise LayoutError("More than two parts on one side of the Pico: only two free "
                              "columns run past it.")
    colors = {c["id"]: SIGNAL_COLORS[i % len(SIGNAL_COLORS)] for i, c in enumerate(spec["circuits"])}
    choices = []
    for c in circuits:
        if c["type"] not in FOOTPRINTS:
            raise LayoutError(f"No breadboard footprint for a {c['type']}.")
        opts = list(FOOTPRINTS[c["type"]](c, colors[c["id"]], notes, rows))
        if not opts:
            raise LayoutError(f"{c['id']} can't be wired on this side of the board.")
        choices.append(opts)
    power = next((c["power_pin"] for c in circuits if c.get("power_pin")), 36)

    best: Layout | None = None
    budget = [300_000]

    def walk(i: int, chosen: list[Option]) -> None:
        nonlocal best
        if budget[0] <= 0:
            return
        budget[0] -= 1
        if i == len(choices):
            lay = evaluate(chosen, True, power, rows)
            if lay and (best is None or lay.cost < best.cost):
                best = lay
            return
        for o in choices[i]:
            part = evaluate(chosen + [o], False, power, rows)
            if part and (best is None or part.cost < best.cost):
                walk(i + 1, chosen + [o])

    walk(0, [])
    if best is None:
        raise LayoutError(f"These parts don't fit on a {rows}-row breadboard next to the Pico.")
    return best


class Raw(elm.Element):
    def __init__(self, *segments, **kw):
        super().__init__(**kw)
        self.segments.extend(segments)


def add(d: schemdraw.Drawing, *segments) -> None:
    d += Raw(*segments).at((0, 0)).theta(0)


def text(d, xy, s, size=FONT, color=INK, ha="left", va="center", rot=0, z=60, bg=None):
    add(d, SegmentText(xy, s, align=(ha, va), rotation=rot, color=color, bgcolor=bg,
                       fontsize=size, font=FONT_FAMILY, zorder=z))


def rect(d, x0, y0, x1, y1, fill, edge=None, z=50, radius=0.0, lw=0.8):
    if radius <= 0:
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    else:
        pts = []
        for cx, cy, a0 in ((x1 - radius, y1 - radius, 0), (x0 + radius, y1 - radius, 90),
                           (x0 + radius, y0 + radius, 180), (x1 - radius, y0 + radius, 270)):
            pts += [(cx + radius * math.cos(math.radians(a0 + 15 * i)),
                     cy + radius * math.sin(math.radians(a0 + 15 * i))) for i in range(7)]
    add(d, SegmentPoly(pts, closed=True, fill=fill, color=edge or fill, lw=lw, zorder=z))


def text_w(s: str, size: float = FONT) -> float:
    return text_size(s, size=size)[0] / PT_PER_UNIT


def darker(hexcolor: str, f: float = 0.62) -> str:
    r, g, b = (int(hexcolor[i:i + 2], 16) for i in (1, 3, 5))
    return "#{:02x}{:02x}{:02x}".format(int(r * f), int(g * f), int(b * f))


def wire(d, p1, p2, color: str) -> None:
    edge = darker(color)
    add(d, Segment([p1, p2], color=edge, lw=5.2, capstyle="round", zorder=70))
    add(d, Segment([p1, p2], color=color, lw=3.6, capstyle="round", zorder=71))
    for p in (p1, p2):
        add(d, SegmentCircle(p, 0.07, color=edge, fill=edge, lw=0.5, zorder=72))


def place(fname: str, anchor: str, target, rotate: int = 0, **kw) -> FzPart:
    return FzPart(PARTS / fname, rotate=rotate, **kw).anchor(anchor).at(target)


def draw_breadboard(spec: dict) -> tuple[schemdraw.Drawing, list[str]]:
    missing = sorted({f for c in spec["circuits"] for f in NEEDS.get(c["type"], [])
                      if not (PARTS / f).exists()})
    if missing:
        raise PartsMissing(f"Part files missing ({', '.join(missing)}): "
                           "run python scripts/make_parts.py.")
    notes: list[str] = []
    try:
        layout = plan(spec, notes, HALF)
    except LayoutError:
        notes.clear()
        layout = plan(spec, notes, FULL)
        notes.append("Full-size breadboard: the parts don't fit on a half-size one.")
    circuits = {c["id"]: c for c in spec["circuits"]}
    board = BOARDS[spec["board"]]

    d = schemdraw.Drawing(canvas="svg", show=False)
    d.config(fontsize=8, font=FONT_FAMILY)
    bb = Breadboard(layout.rows, hide_numbers={(j.side, j.row) for j in layout.jumpers})
    d += bb
    A = bb.absanchors

    def hole(col: str, row: int):
        return A[f"{col}{row}"]

    def rail_hole(name: str, row: int):
        return A[f"{name}_{row - 1}"]

    art = next(((f, name) for f, name in BOARD_ART[spec["board"]] if (PARTS / f).exists()), None)
    pins_at = {}
    if art:
        pico = place(art[0], "pin 1", hole("C", 1), zorder=30)
        d += pico
        P = pico.absanchors
        pins_at = {n: P[f"pin {n}"] for n in HEADER}
        if art[1]:
            x0, x1, y0, y1, green = SILKSCREEN[art[0]]
            ox = P["pin 1"][0] - pico.anchors["pin 1"][0]
            oy = P["pin 1"][1] - pico.anchors["pin 1"][1]
            W, H = pico.width_units, pico.height_units
            bx0, bx1 = ox + x0 * W, ox + x1 * W
            by0, by1 = oy + (1 - y1) * H, oy + (1 - y0) * H
            rect(d, bx0, by0, bx1, by1, green, z=31, lw=0)
            text(d, ((bx0 + bx1) / 2, (by0 + by1) / 2), art[1], size=8.3, color="white",
                 ha="center", rot=90, z=32)
            notes.append(f"Board art: Raspberry Pi's Fritzing part for "
                         f"{ART_NAMES[art[0]]}, relabelled {art[1]} (same pinout).")
        else:
            notes.append(f"Board art: Raspberry Pi's Fritzing part for {ART_NAMES[art[0]]}.")
    else:
        xl, xr = hole("C", 1)[0], hole("H", 1)[0]
        yt, yb = hole("C", 1)[1], hole("C", 20)[1]
        rect(d, xl - 0.22, yb - 0.3, xr + 0.22, yt + 0.3, "#0b6b3a", "#064d29", z=30)
        rect(d, (xl + xr) / 2 - 0.3, yt + 0.12, (xl + xr) / 2 + 0.3, yt + 0.42, "#d0d3d4", z=31)
        rect(d, (xl + xr) / 2 - 0.4, (yt + yb) / 2 - 0.4, (xl + xr) / 2 + 0.4,
             (yt + yb) / 2 + 0.4, "#2f3336", z=31)
        text(d, ((xl + xr) / 2, (yt + yb) / 2), board["chip"], size=6, color="white",
             ha="center", z=32)
        for n in HEADER:
            s, r = pin_side_row(n)
            pins_at[n] = hole("C" if s == "L" else "H", r)
            add(d, SegmentCircle(pins_at[n], 0.09, color="#b89a4c", fill="#c8a95a", zorder=31))
        notes.append("Board drawn plainly: run python scripts/make_parts.py to get Raspberry Pi's "
                     "Fritzing part.")

    for o in layout.options:
        c = circuits[o.cid]
        if o.kind == "led":
            col, r, a = o.draw["resistor"]
            bands = resistor_colors(o.draw["ohms"])
            fills = {"band_1_st": bands[0], "band_2_nd": bands[1], "band_rd_multiplier": bands[2]}
            d += place("resistor.fzpz", "Pin 1", hole(col, r), rotate=90, zorder=34,
                       fills={k: BAND_HEX[v] for k, v in fills.items()})
            d += place("led_red_5mm.fzpz", "anode", hole(*o.draw["anode"]),
                       rotate=270 if o.side == "L" else 90, mirror=o.side == "R", zorder=35)
        elif o.kind == "button":
            d += place("pushbutton.fzpz", "Pin 1", hole("E", o.draw["top"]), rotate=90, zorder=34)
        elif o.kind == "potentiometer":
            col = SIDE_COLS[o.side][4]
            d += place("trimmer_3296w.fzpz", "leg1" if o.side == "R" else "leg2",
                       hole(col, o.draw["top"]), rotate=0 if o.side == "R" else 180, zorder=34)

    net_color = {"3V3": WIRE_3V3, "GND": WIRE_GND}
    for ln in layout.lanes:
        net_color[ln.net] = ln.color
        wire(d, hole(ln.col, ln.r0), hole(ln.col, ln.r1), ln.color)
    for j in layout.jumpers:
        wire(d, hole(SIDE_COLS[j.side][0], j.row), rail_hole(j.rail, j.rail_row),
             net_color[j.net])
    for j in layout.jumpers:
        x, y = bb.number_x[j.side], hole("A", j.row)[1]
        w = text_w(str(j.row), 7) / 2 + 0.07
        rect(d, x - w, y - 0.12, x + w, y + 0.12, "#f8f9fa", "#ced4da", z=75, radius=0.06, lw=0.5)
        text(d, (x, y), str(j.row), size=7, color=BB_TEXT, ha="center", z=76)

    bbox = bb.get_bbox(transform=True)
    used = {}
    for ln in layout.lanes:
        used[GPIO_PIN[ln.net]] = ln.color
    for j in layout.jumpers:
        s, r = j.side, j.row
        n = next((n for n in HEADER if pin_side_row(n) == (s, r)), None)
        if n:
            used[n] = net_color[j.net]
    chip_w = max(text_w(HEADER[n][0]) for n in HEADER) + 0.22
    xl, xr = bbox.xmin - 0.12, bbox.xmax + 0.12
    for n, (name, kind) in HEADER.items():
        s, r = pin_side_row(n)
        y = hole("A", r)[1]
        inner = xl if s == "L" else xr
        sign = -1 if s == "L" else 1
        ha = "right" if s == "L" else "left"
        tx = inner + sign * 0.11
        if n in used:
            c0, c1 = sorted((inner, inner + sign * chip_w))
            rect(d, c0, y - 0.135, c1, y + 0.135, used[n], darker(used[n]), z=60, radius=0.05)
            text(d, (tx, y), name, color="white", ha=ha, z=61)
            text(d, (inner + sign * (chip_w + 0.1), y), f"pin {n}", size=FONT - 0.8,
                 color=MUTED, ha=ha, z=61)
            ring = pins_at[n]
            add(d, SegmentCircle(ring, 0.13, color=used[n], lw=2.2, zorder=33))
        else:
            text(d, (tx, y), name, color=INK if kind == "gnd" else MUTED, ha=ha)

    taken = {"L": [], "R": []}
    for o in sorted(layout.options, key=lambda o: o.rows[0]):
        c = circuits[o.cid]
        what = {"led": f"LED + {c.get('resistor', '')}", "button": "push button",
                "potentiometer": f"{c['value']} pot" if c.get("value") else "pot"}[o.kind]
        y_row = (o.rows[0] + o.rows[1]) / 2
        while any(abs(y_row - t) < 1 for t in taken[o.side]):
            y_row += 1
        taken[o.side].append(y_row)
        y = hole("A", 1)[1] - 0.35 * (y_row - 1)
        inner = xl if o.side == "L" else xr
        sign = -1 if o.side == "L" else 1
        text(d, (inner + sign * 0.24, y), f"{o.cid} · {what}", ha="right" if o.side == "L" else "left",
             color=INK, size=FONT)
        sw = inner + sign * 0.09
        add(d, SegmentCircle((sw, y), 0.05, color=next(ln.color for ln in o.lanes),
                             fill=next(ln.color for ln in o.lanes), zorder=61))

    for name in sorted({j.rail for j in layout.jumpers}):
        label, colr = ("3V3", WIRE_3V3) if name in V33_RAIL.values() else ("GND", "#1971c2")
        lift = 0.36 if name in ("L1", "R2") else 0.08
        text(d, (A[f"{name}_1"][0], bbox.ymax + lift), label, size=6.5, color=colr,
             ha="center", va="bottom")
    mid = (bbox.xmin + bbox.xmax) / 2
    text(d, (mid, bbox.ymax + 0.95), f"Breadboard wiring · {board['label']}", size=10,
         ha="center", va="bottom")
    text(d, (mid, bbox.ymin - 0.2), "red = 3V3   black = GND   other colours = signals",
         size=7, color=MUTED, ha="center", va="top")
    pad_l = xl - chip_w - 1.1 - max([text_w(f"{o.cid} · LED + 4.7 kΩ") for o in layout.options] + [0])
    pad_r = xr + chip_w + 1.1 + max([text_w(f"{o.cid} · LED + 4.7 kΩ") for o in layout.options] + [0])
    for x in (min(pad_l, xl - chip_w - 1.0), max(pad_r, xr + chip_w + 1.0)):
        add(d, SegmentPoly([(x, 0), (x, 0.01), (x + 0.01, 0)], fill="none", color="none", lw=0))
    credits = ["Parts: Fritzing core parts (CC BY-SA 3.0); trimmer made for this project."]
    for i, line in enumerate(notes + credits):
        text(d, (mid, bbox.ymin - 0.55 - 0.3 * i), line, size=5.8, color=MUTED,
             ha="center", va="top")
    return d, notes
