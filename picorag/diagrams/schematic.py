"""Schematic view."""
from __future__ import annotations

import schemdraw
import schemdraw.elements as elm

from .board import ADC_CHANNEL, BOARDS, GPIO_PIN, HEADER
from .style import FONT_FAMILY, HIGHLIGHT, MUTED, text_width
from .style import pad as pad_page


def draw_schematic(spec: dict) -> schemdraw.Drawing:
    circuits = spec["circuits"]

    rows: list[int] = []
    for c in circuits:
        need = ([c["power_pin"], GPIO_PIN[c["signal"]], c["ground_pin"]]
                if c["type"] == "potentiometer" else [GPIO_PIN[c["signal"]]])
        rows += [p for p in need if p not in rows]
    for c in circuits:
        if c["ground_pin"] not in rows:
            rows.append(c["ground_pin"])

    pins = [elm.IcPin(name=HEADER[n][0], pin=str(n), side="R", anchorname=f"p{n}",
                      color=HIGHLIGHT) for n in reversed(rows)]

    spacing, pad, width = 1.7, 0.7, 3.4
    height = (len(rows) - 1) * spacing + 2 * pad

    d = schemdraw.Drawing(canvas="svg", show=False)
    d.config(fontsize=11, unit=2.6, font=FONT_FAMILY)
    ic = elm.Ic(pins=pins, size=(width, height), pinspacing=spacing, edgepadH=pad,
                leadlen=0.8, plblsize=10).fill("#ebfbee")
    d += ic
    cx, cy = ic.center

    def at(n: int):
        return getattr(ic, f"p{n}")

    for c in circuits:
        if c["type"] == "potentiometer":
            top, wiper, bottom = (at(c["power_pin"]), at(GPIO_PIN[c["signal"]]),
                                  at(c["ground_pin"]))
            d += elm.Line().at(top).right(2.4)
            d += elm.Dot()
            pot = elm.Potentiometer().down().toy(bottom).label(
                f"{c['id']}\n{c['value']}" if c.get("value") else c["id"], loc="bottom")
            d += pot
            d += elm.Dot()
            d += elm.Line().left().tox(bottom)
            d += elm.Wire("-|").at(wiper).to(pot.tap)
            d += elm.Label().at((wiper[0] + 1.1, wiper[1] + 0.3)).label(
                f"ADC{ADC_CHANNEL[c['signal']]}", color=HIGHLIGHT, fontsize=10)
        elif c["type"] == "led":
            d += elm.Line().at(at(GPIO_PIN[c["signal"]])).right(0.6)
            d += elm.Resistor().right().label(c["resistor"])
            d += elm.LED().right().label(c["id"])
            d += elm.Line().right(0.5)
            d += elm.Ground()
        elif c["type"] == "button":
            d += elm.Line().at(at(GPIO_PIN[c["signal"]])).right(0.6)
            d += elm.Button().right().label(c["id"])
            end = d.add(elm.Line().right(0.5)).end
            d += elm.Ground()
            if c.get("pull") in ("up", "down"):
                d += elm.Label().at((end[0] + 0.5, end[1])).label(
                    f"turn on the internal pull-{c['pull']}", loc="right", fontsize=9,
                    color=MUTED)

    for n in {c["ground_pin"] for c in circuits if c["type"] != "potentiometer"}:
        d += elm.Line().at(at(n)).right(0.6)
        d += elm.Ground()

    d += elm.Label().at((cx, cy - height / 2 - 0.5)).label(
        BOARDS[spec["board"]]["label"], fontsize=11)
    if spec.get("title"):
        d += elm.Label().at((cx - width / 2, cy + height / 2 + 1.0)).label(
            spec["title"], loc="right", fontsize=12)
    pad_page(d, right=0.4 * text_width("turn on the internal pull-down", 9), top=0.2, bottom=0.2)
    return d
