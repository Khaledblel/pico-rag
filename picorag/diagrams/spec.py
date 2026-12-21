"""What the LLM returns, and the checks run on it before anything is drawn."""
from __future__ import annotations

import re

from .board import (ADC_CHANNEL, BOARDS, GND_PINS, GPIO_PIN, HEADER, INTERNAL_ONLY, PIN_3V3,
                    pin_label, resolve_pins)

VIEWS = ["board", "schematic", "breadboard"]
PART_TYPES = ["led", "button", "potentiometer"]

CIRCUIT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["id", "type", "signal", "ground_pin", "resistor", "value", "power_pin", "pull"],
    "properties": {
        "id": {"type": "string", "description": "Reference shown on the drawing: D1, S1, R2 ..."},
        "type": {"type": "string", "enum": PART_TYPES},
        "signal": {"type": "string", "description": "GPIO on the header, e.g. GP15"},
        "ground_pin": {"type": "integer", "description": "Physical number of the GND pin used"},
        "resistor": {"type": ["string", "null"], "description": "LED series resistor, e.g. 330 Ω"},
        "value": {"type": ["string", "null"], "description": "Potentiometer value, e.g. 10 kΩ"},
        "power_pin": {"type": ["integer", "null"],
                      "description": "Potentiometer supply pin: 36 = 3V3(OUT)"},
        "pull": {"type": ["string", "null"], "enum": ["up", "down", None],
                 "description": "Button: internal pull-up or pull-down"},
    },
}

HIGHLIGHT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["pin", "note"],
    "properties": {
        "pin": {"type": "string", "description": "Pin name (GP4, GND, 3V3(OUT)) or number (1-40)"},
        "note": {"type": ["string", "null"], "description": "Short role shown next to the pin"},
    },
}

SPEC_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["board", "title", "highlight", "circuits"],
    "properties": {
        "board": {"type": "string", "enum": list(BOARDS)},
        "title": {"type": "string"},
        "highlight": {"type": "array", "items": HIGHLIGHT_SCHEMA,
                      "description": "Pins to point at on the board view (no circuit needed)"},
        "circuits": {"type": "array", "items": CIRCUIT_SCHEMA},
    },
}

DIAGRAM_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["views", "why", "spec"],
    "properties": {
        "views": {"type": "array", "items": {"type": "string", "enum": VIEWS},
                  "description": "Views to show; empty for a text-only answer"},
        "why": {"type": "string", "description": "One short sentence: why these views"},
        "spec": {"anyOf": [SPEC_SCHEMA, {"type": "null"}]},
    },
}

ANSWER_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["status", "answer", "citations", "diagram"],
    "properties": {
        "status": {"type": "string", "enum": ["answered", "insufficient", "out_of_scope"]},
        "answer": {"type": "string", "description": "Markdown with inline citations like [S2]"},
        "citations": {"type": "array", "items": {"type": "string"}},
        "diagram": {"anyOf": [DIAGRAM_SCHEMA, {"type": "null"}]},
    },
}


_SCALE = {"": 1, "R": 1, "k": 1e3, "K": 1e3, "M": 1e6}


def parse_ohms(text) -> float | None:
    s = re.sub(r"(?i)\s*(?:\u03a9|\u2126|ohms?)$", "", str(text or "").strip())
    m = re.fullmatch(r"(\d+(?:\.\d+|,\d{1,2})?)\s*([kKM]?)|(\d+)([kKMR])(\d+)|(\d+)R", s)
    if not m:
        return None
    if m[1]:
        value = float(m[1].replace(",", ".")) * _SCALE[m[2]]
    elif m[3]:
        value = float(f"{m[3]}.{m[5]}") * _SCALE[m[4]]
    else:
        value = float(m[6])
    return value if value > 0 else None


def validate(spec: dict) -> list[str]:
    errors: list[str] = []
    if spec.get("board") not in BOARDS:
        errors.append(f"Unknown board '{spec.get('board')}'. Expected one of {sorted(BOARDS)}.")

    for h in spec.get("highlight") or []:
        ref = h.get("pin")
        if str(ref).strip().upper() in INTERNAL_ONLY:
            errors.append(f"Highlight: {ref} is used inside the board and is not on the header.")
        elif not resolve_pins(ref):
            errors.append(f"Highlight: '{ref}' is not a pin on the 40-pin header.")

    used: dict[str, str] = {}
    for c in spec.get("circuits") or []:
        cid, kind, sig = c.get("id", "?"), c.get("type"), c.get("signal")
        if kind not in PART_TYPES:
            errors.append(f"{cid}: '{kind}' is not in the component library {PART_TYPES}.")
            continue
        if sig in INTERNAL_ONLY:
            errors.append(f"{cid}: {sig} is used inside the board and is not on the header.")
        elif sig not in GPIO_PIN:
            errors.append(f"{cid}: '{sig}' is not a GPIO on the header.")
        elif sig in used:
            errors.append(f"{cid}: {sig} is already used by {used[sig]}.")
        else:
            used[sig] = cid

        gnd = c.get("ground_pin")
        if gnd not in GND_PINS:
            got = pin_label(gnd) if gnd in HEADER else repr(gnd)
            errors.append(f"{cid}: ground must go to a GND pin {GND_PINS}, not {got}.")

        if kind == "led" and not c.get("resistor"):
            errors.append(f"{cid}: an LED needs a series resistor between the pin and the LED.")
        elif kind == "led" and parse_ohms(c["resistor"]) is None:
            errors.append(f"{cid}: resistor '{c['resistor']}' is not a single value such as '330 Ω'.")
        if kind == "button" and c.get("pull") not in ("up", "down", None):
            errors.append(f"{cid}: pull must be 'up', 'down' or null.")
        if kind == "potentiometer":
            if sig in GPIO_PIN and sig not in ADC_CHANNEL:
                errors.append(f"{cid}: {sig} cannot read analog values. Use an ADC pin: "
                              f"{', '.join(f'{g} (pin {GPIO_PIN[g]})' for g in ADC_CHANNEL)}.")
            if c.get("power_pin") != PIN_3V3:
                got = pin_label(c["power_pin"]) if c.get("power_pin") in HEADER else "nothing"
                errors.append(f"{cid}: power the potentiometer from {pin_label(PIN_3V3)}, "
                              f"not {got}, so the ADC never sees more than 3.3 V.")
    return errors


def used_pins(spec: dict) -> dict[int, str | None]:
    pins: dict[int, str | None] = {}
    for c in spec.get("circuits") or []:
        if c.get("signal") in GPIO_PIN:
            pins[GPIO_PIN[c["signal"]]] = c.get("id")
        if c.get("ground_pin") in HEADER:
            pins.setdefault(c["ground_pin"], None)
        if c.get("type") == "potentiometer" and c.get("power_pin") in HEADER:
            pins.setdefault(c["power_pin"], None)
    for h in spec.get("highlight") or []:
        for n in resolve_pins(h.get("pin")):
            pins[n] = h.get("note") or pins.get(n)
    return pins
