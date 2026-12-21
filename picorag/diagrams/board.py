"""Board model: the 40-pin header of the Raspberry Pi Pico family, as data."""
from __future__ import annotations

HEADER: dict[int, tuple[str, str]] = {
    1: ("GP0", "gpio"), 2: ("GP1", "gpio"), 3: ("GND", "gnd"), 4: ("GP2", "gpio"),
    5: ("GP3", "gpio"), 6: ("GP4", "gpio"), 7: ("GP5", "gpio"), 8: ("GND", "gnd"),
    9: ("GP6", "gpio"), 10: ("GP7", "gpio"), 11: ("GP8", "gpio"), 12: ("GP9", "gpio"),
    13: ("GND", "gnd"), 14: ("GP10", "gpio"), 15: ("GP11", "gpio"), 16: ("GP12", "gpio"),
    17: ("GP13", "gpio"), 18: ("GND", "gnd"), 19: ("GP14", "gpio"), 20: ("GP15", "gpio"),
    21: ("GP16", "gpio"), 22: ("GP17", "gpio"), 23: ("GND", "gnd"), 24: ("GP18", "gpio"),
    25: ("GP19", "gpio"), 26: ("GP20", "gpio"), 27: ("GP21", "gpio"), 28: ("GND", "gnd"),
    29: ("GP22", "gpio"), 30: ("RUN", "control"), 31: ("GP26", "gpio"), 32: ("GP27", "gpio"),
    33: ("AGND", "gnd"), 34: ("GP28", "gpio"), 35: ("ADC_VREF", "power"),
    36: ("3V3(OUT)", "power"), 37: ("3V3_EN", "control"), 38: ("GND", "gnd"),
    39: ("VSYS", "power"), 40: ("VBUS", "power"),
}
ADC_CHANNEL = {"GP26": 0, "GP27": 1, "GP28": 2}
INTERNAL_ONLY = {"GP23", "GP24", "GP25", "GP29"}

BOARDS = {
    "pico":    {"label": "Raspberry Pi Pico",     "chip": "RP2040"},
    "pico_w":  {"label": "Raspberry Pi Pico W",   "chip": "RP2040"},
    "pico2":   {"label": "Raspberry Pi Pico 2",   "chip": "RP2350"},
    "pico2_w": {"label": "Raspberry Pi Pico 2 W", "chip": "RP2350"},
}

PINOUT_SOURCE: dict[str, tuple[str, int]] = {
    "pico": ("pico_datasheet", 5),
    "pico_w": ("pico_w_datasheet", 5),
    "pico2": ("pico2_datasheet", 5),
    "pico2_w": ("pico2_w_datasheet", 5),
}

GPIO_PIN = {name: n for n, (name, kind) in HEADER.items() if kind == "gpio"}
GND_PINS = [n for n, (_, kind) in HEADER.items() if kind == "gnd"]
PIN_3V3 = 36
ALIASES = {"3V3": "3V3(OUT)", "3.3V": "3V3(OUT)", "VREF": "ADC_VREF"}


def pin_label(n: int) -> str:
    return f"{HEADER[n][0]} (pin {n})"


def resolve_pins(ref: str | int) -> list[int]:
    if isinstance(ref, int) or (isinstance(ref, str) and ref.strip().isdigit()):
        n = int(ref)
        return [n] if n in HEADER else []
    name = ALIASES.get(str(ref).strip().upper(), str(ref).strip().upper())
    if name == "GND":
        return [n for n in GND_PINS if HEADER[n][0] == "GND"]
    return [n for n, (pin_name, _) in HEADER.items() if pin_name.upper() == name]
