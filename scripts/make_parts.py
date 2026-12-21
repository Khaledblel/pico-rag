"""Build the Fritzing part files used by the breadboard view (into ./parts)."""
from __future__ import annotations

import argparse
import io
import sys
import urllib.request
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from picorag.diagrams.fritzing import make_fzpz  # noqa: E402

PARTS = Path(__file__).resolve().parents[1] / "parts"
FRITZING_COMMIT = "27535f2fd02097be9bed229b75aa8e9be282a4a0"
RAW = f"https://raw.githubusercontent.com/fritzing/fritzing-parts/{FRITZING_COMMIT}/"

CORE = {
    "led_red_5mm": ("LED-generic-5mm_6852162_005.fzp", "breadboard/LED-5mm-red-leg.svg"),
    "resistor": ("resistor.fzp", "breadboard/resistor_220.svg"),
    "pushbutton": ("pushbutton_4_horizontal.fzp", "breadboard/basic_pbutton.svg"),
}

PICO = {
    "pico": ["https://pip.raspberrypi.com/documents/RP-008310-DS",
             "https://datasheets.raspberrypi.com/pico/Pico-R3-Fritzing.fzpz"],
    "pico_w": ["https://pip.raspberrypi.com/documents/RP-008316-DS",
               "https://datasheets.raspberrypi.com/picow/PicoW-Fritzing.fzpz"],
    "pico2": ["https://pip.raspberrypi.com/documents/RP-008300-DS",
              "https://pip-assets.raspberrypi.com/categories/1005-raspberry-pi-pico-2/"
              "documents/RP-008300-DS-1-Pico-2-Fritzing-20240708.zip"],
}
PICO_LOCAL_NAMES = {"pico": ["Pico-R3-Fritzing.fzpz"], "pico_w": ["PicoW-Fritzing.fzpz"],
                    "pico2": ["Pico-2-Fritzing-20240708.fzpz", "Pico-2-Fritzing.fzpz"]}


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "pico-rag-parts/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def fzpz_bytes(blob: bytes) -> bytes:
    z = zipfile.ZipFile(io.BytesIO(blob))
    names = z.namelist()
    if any(n.endswith(".fzp") for n in names):
        return blob
    inner = [n for n in names if n.endswith(".fzpz")]
    if inner:
        return z.read(inner[0])
    raise ValueError("no Fritzing part inside the download")


def check_pico(blob: bytes) -> None:
    z = zipfile.ZipFile(io.BytesIO(blob))
    fzp = ET.fromstring(z.read(next(n for n in z.namelist() if n.endswith(".fzp"))))
    names = {c.get("name") for c in fzp.find("connectors")}
    missing = [n for n in range(1, 41) if f"pin {n}" not in names]
    if missing:
        raise ValueError(f"not a 40-pin Pico part (missing pins {missing[:5]}...)")


def build_core(local: Path | None) -> None:
    for name, (fzp, svg) in CORE.items():
        if local:
            fzp_data = (local / "core" / fzp).read_bytes()
            svg_data = (local / "svg" / "core" / svg).read_bytes()
        else:
            fzp_data = fetch(RAW + "core/" + fzp)
            svg_data = fetch(RAW + "svg/core/" + svg)
        make_fzpz(PARTS / f"{name}.fzpz", fzp_data, fzp, {svg: svg_data})
        print(f"  {name}.fzpz  <- fritzing-parts core/{fzp}")


def build_pico(local: Path | None) -> None:
    for name, urls in PICO.items():
        blob, source = None, ""
        if local:
            for fname in PICO_LOCAL_NAMES[name]:
                if (local / fname).exists():
                    blob, source = (local / fname).read_bytes(), str(local / fname)
                    break
        for url in ([] if blob else urls):
            try:
                blob, source = fzpz_bytes(fetch(url)), url
                break
            except Exception as exc:
                print(f"  {name}: {url} failed ({exc.__class__.__name__})")
        if not blob:
            print(f"  {name}: not available; the breadboard view will use another board's art "
                  "or a plain drawn board. You can download it from the Raspberry Pi "
                  "documentation and rerun with --pico-dir.")
            continue
        try:
            check_pico(blob)
        except Exception as exc:
            print(f"  {name}: skipped, {exc}")
            continue
        (PARTS / f"{name}.fzpz").write_bytes(blob)
        print(f"  {name}.fzpz  <- {source}")


TRIMMER_SVG = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="0.25in" height="0.4in" viewBox="0 0 250 400">
 <g id="breadboard">
  <g fill="#9a9a9a" stroke="#7b7b7b" stroke-width="3">
   <rect x="190" y="88" width="55" height="24" rx="5"/>
   <rect x="190" y="188" width="55" height="24" rx="5"/>
   <rect x="190" y="288" width="55" height="24" rx="5"/>
  </g>
  <rect x="10" y="40" width="190" height="320" rx="14" fill="#2b63b4" stroke="#163f7c" stroke-width="6"/>
  <rect x="24" y="54" width="162" height="292" rx="9" fill="#3471c4"/>
  <circle cx="105" cy="100" r="44" fill="#d2ad4f" stroke="#8a6a1e" stroke-width="6"/>
  <circle cx="105" cy="100" r="30" fill="#e3c46c"/>
  <line x1="78" y1="116" x2="132" y2="84" stroke="#6b5216" stroke-width="12" stroke-linecap="round"/>
  <text x="0" y="0" transform="translate(122 258) rotate(-90)" font-family="Arial, Helvetica, sans-serif"
        font-size="56" font-weight="bold" fill="#dfe8f7" text-anchor="middle">103</text>
  <rect id="connector0pin" x="225" y="90" width="20" height="20" fill="none"/>
  <rect id="connector1pin" x="225" y="190" width="20" height="20" fill="none"/>
  <rect id="connector2pin" x="225" y="290" width="20" height="20" fill="none"/>
 </g>
</svg>
"""

TRIMMER_FZP = """<?xml version="1.0" encoding="UTF-8"?>
<module fritzingVersion="0.9.3" moduleId="pico_rag_trimmer_3296w">
 <version>1</version>
 <title>Trimmer potentiometer, 3296W style</title>
 <label>R</label>
 <author>pico-rag project</author>
 <description>Multi-turn trimmer with three in-line legs, 0.1 in apart. Breadboard view only.</description>
 <properties>
  <property name="family">Potentiometer</property>
  <property name="maximum resistance">10kΩ</property>
  <property name="package">THT</property>
 </properties>
 <views>
  <iconView><layers image="breadboard/trimmer_3296w.svg"><layer layerId="icon"/></layers></iconView>
  <breadboardView><layers image="breadboard/trimmer_3296w.svg"><layer layerId="breadboard"/></layers></breadboardView>
 </views>
 <connectors>
  <connector id="connector0" name="leg1" type="male"><description>end 1</description>
   <views><breadboardView><p layer="breadboard" svgId="connector0pin"/></breadboardView></views></connector>
  <connector id="connector1" name="wiper" type="male"><description>wiper</description>
   <views><breadboardView><p layer="breadboard" svgId="connector1pin"/></breadboardView></views></connector>
  <connector id="connector2" name="leg2" type="male"><description>end 2</description>
   <views><breadboardView><p layer="breadboard" svgId="connector2pin"/></breadboardView></views></connector>
 </connectors>
</module>
"""


def build_trimmer() -> None:
    make_fzpz(PARTS / "trimmer_3296w.fzpz", TRIMMER_FZP.encode(), "trimmer_3296w.fzp",
              {"breadboard/trimmer_3296w.svg": TRIMMER_SVG.encode()})
    print("  trimmer_3296w.fzpz  <- made here")


SOURCES = f"""# Part sources

| File | Source | Licence |
|---|---|---|
| led_red_5mm, resistor, pushbutton | Fritzing core parts, github.com/fritzing/fritzing-parts @ {FRITZING_COMMIT[:10]} | CC BY-SA 3.0 (images created with Fritzing) |
| pico, pico_w, pico2 | Raspberry Pi official Fritzing parts, linked from raspberrypi.com/documentation/microcontrollers | © Raspberry Pi Ltd, downloaded, not redistributed |
| trimmer_3296w | made for this project | same as the project |

`make_parts.py` creates these files (downloads them, or generates the trimmer); they are not stored in the repository.
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--fritzing-parts", type=Path, help="local clone of fritzing-parts")
    ap.add_argument("--pico-dir", type=Path, help="folder with the official Pico .fzpz files")
    args = ap.parse_args()
    PARTS.mkdir(exist_ok=True)
    print("Fritzing core parts:")
    build_core(args.fritzing_parts)
    print("Raspberry Pi parts:")
    build_pico(args.pico_dir)
    print("Made here:")
    build_trimmer()
    (PARTS / "SOURCES.md").write_text(SOURCES, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
