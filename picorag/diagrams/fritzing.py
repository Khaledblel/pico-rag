"""Load Fritzing parts (.fzpz) as schemdraw elements, and rasterise SVG pages."""
from __future__ import annotations

import re
import zipfile
from io import BytesIO
from itertools import count
from pathlib import Path
from xml.etree import ElementTree as ET

from schemdraw.backends import matrix
from schemdraw.elements import ElementImage
from schemdraw.pictorial.pictorial import parse_size_to_units
from schemdraw.util import Point

_prefixes = count(1)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


_UNIT_PX = {"in": 96.0, "cm": 96 / 2.54, "mm": 96 / 25.4, "pt": 96 / 72, "pc": 16.0, "px": 1.0}


def _px(value: str) -> str:
    m = re.fullmatch(r"\s*([\d.]+)\s*([a-z]*)\s*", value or "")
    if not m:
        return value
    return f"{float(m[1]) * _UNIT_PX.get(m[2] or 'px', 1.0):.4f}px"


def clean_svg(data: bytes, prefix: str, drop_ids: tuple[str, ...] = ()) -> bytes:
    text = data.decode("utf-8", errors="replace")
    text = re.sub(r"<metadata\b.*?</metadata\s*>", "", text, flags=re.S)
    for i in drop_ids:
        text = re.sub(rf"<(\w+)\b[^>]*\sid\s*=\s*[\"']{re.escape(i)}[\"'][^>]*?(/>|>.*?</\1\s*>)",
                      "", text, flags=re.S)
    text = re.sub(r"<svg\b[^>]*>",
                  lambda m: re.sub(r"(\s(?:width|height)\s*=\s*)([\"'])([^\"']*)\2",
                                   lambda a: f"{a[1]}{a[2]}{_px(a[3])}{a[2]}", m[0]),
                  text, count=1)
    text = re.sub(r"<\?xml[^>]*\?>", "", text)
    text = re.sub(r"<!DOCTYPE[^>\[]*(\[[^\]]*\])?\s*>", "", text, flags=re.S)
    text = re.sub(r"<script\b.*?</script\s*>", "", text, flags=re.S | re.I)
    text = re.sub(r"<foreignObject\b.*?</foreignObject\s*>", "", text, flags=re.S | re.I)
    text = re.sub(r"\son[a-zA-Z]+\s*=\s*(\"[^\"]*\"|'[^']*')", "", text)
    text = re.sub(r"((?:xlink:)?href\s*=\s*)([\"'])(?!#)[^\"']*\2", r"\1\2#\2", text)

    ids = set(re.findall(r"\sid\s*=\s*[\"']([^\"']+)[\"']", text))
    text = re.sub(r"(\sid\s*=\s*[\"'])([^\"']+)([\"'])",
                  lambda m: f"{m[1]}{prefix}{m[2]}{m[3]}", text)
    text = re.sub(r"url\(\s*['\"]?#([^)'\"\s]+)['\"]?\s*\)",
                  lambda m: f"url(#{prefix}{m[1]})" if m[1] in ids else m[0], text)
    text = re.sub(r"(href\s*=\s*[\"'])#([^\"']+)([\"'])",
                  lambda m: f"{m[1]}#{prefix}{m[2]}{m[3]}" if m[2] in ids else m[0], text)

    classes: set[str] = set()
    for attr in re.findall(r"\sclass\s*=\s*[\"']([^\"']*)[\"']", text):
        classes.update(attr.split())
    text = re.sub(r"(\sclass\s*=\s*[\"'])([^\"']*)([\"'])",
                  lambda m: m[1] + " ".join(prefix + c for c in m[2].split()) + m[3], text)

    def fix_css(m: re.Match) -> str:
        css = m[2]
        for c in sorted(classes, key=len, reverse=True):
            css = re.sub(rf"\.{re.escape(c)}(?![\w-])", f".{prefix}{c}", css)
        css = re.sub(r"#([\w-]+)", lambda k: f"#{prefix}{k[1]}" if k[1] in ids else k[0], css)
        return m[1] + css + m[3]

    text = re.sub(r"(<style[^>]*>)(.*?)(</style\s*>)", fix_css, text, flags=re.S)
    return text.strip().encode("utf-8")


def _set_fill(svg: bytes, sid: str, colour: str) -> bytes:
    text = svg.decode("utf-8", errors="replace")

    def fix(m: re.Match) -> str:
        tag = m[0]
        if re.search(r"\sfill\s*=", tag):
            return re.sub(r"(\sfill\s*=\s*)([\"'])[^\"']*\2", rf"\1\2{colour}\2", tag)
        return tag[:-2] + f' fill="{colour}"/>' if tag.endswith("/>") else tag[:-1] + f' fill="{colour}">'

    text = re.sub(rf"<\w+\b[^>]*\sid\s*=\s*[\"']{re.escape(sid)}[\"'][^>]*>", fix, text, count=1)
    return text.encode("utf-8")


def _turn_svg(svg: bytes, rotate: int, viewbox: tuple) -> bytes:
    vx, vy, vw, vh = viewbox
    text = svg.decode("utf-8")
    m = re.match(r"\s*<svg\b[^>]*>", text)
    head = m[0]
    wpx = float(re.search(r"\swidth\s*=\s*[\"']([\d.]+)", head)[1])
    hpx = float(re.search(r"\sheight\s*=\s*[\"']([\d.]+)", head)[1])
    head = re.sub(r"\s(width|height|x|y|viewBox)\s*=\s*([\"'])[^\"']*\2", "", head)
    head = head[:-1] + f' x="0" y="0" width="{vw}" height="{vh}" viewBox="{vx} {vy} {vw} {vh}">'
    inner = head + text[m.end():]
    mat = {90: f"0 -1 1 0 0 {vw}", 180: f"-1 0 0 -1 {vw} {vh}", 270: f"0 1 -1 0 {vh} 0"}[rotate]
    ow, oh, bw, bh = (hpx, wpx, vh, vw) if rotate in (90, 270) else (wpx, hpx, vw, vh)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{ow:.4f}px" height="{oh:.4f}px" '
            f'viewBox="0 0 {bw} {bh}"><g transform="matrix({mat})">{inner}</g></svg>').encode()


def _flip_svg(svg: bytes) -> bytes:
    text = svg.decode("utf-8")
    head = re.match(r"\s*<svg\b[^>]*>", text)[0]
    w = float(re.search(r"\swidth\s*=\s*[\"']([\d.]+)", head)[1])
    h = float(re.search(r"\sheight\s*=\s*[\"']([\d.]+)", head)[1])
    inner = re.sub(r"\s(x|y)\s*=\s*([\"'])[^\"']*\2", "", head)[:-1] + ' x="0" y="0">' + \
        text[len(head):]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.4f}px" height="{h:.4f}px" '
            f'viewBox="0 0 {w:.4f} {h:.4f}"><g transform="matrix(1 0 0 -1 0 {h:.4f})">'
            f'{inner}</g></svg>').encode()


class FzPart(ElementImage):
    def __init__(self, fname: str | Path, zorder: int = 20,
                 fills: dict[str, str] | None = None, rotate: int = 0,
                 mirror: bool = False, **kwargs):
        self.fname = str(fname)
        with zipfile.ZipFile(self.fname) as z:
            fzp_name = next(n for n in z.namelist() if n.endswith(".fzp"))
            self.module = ET.fromstring(z.read(fzp_name))
            layers = self.module.find("views/breadboardView/layers")
            if layers is None:
                raise ValueError(f"{fname}: part has no breadboard view")
            image = layers.get("image", "")
            svg = z.read("svg." + image.replace("/", "."))

        for sid, colour in (fills or {}).items():
            svg = _set_fill(svg, sid, colour)
        self.title = (self.module.findtext("title") or "").strip()
        self.svg = ET.fromstring(svg)
        self.width_units = parse_size_to_units(self.svg.get("width", "0"))
        self.height_units = parse_size_to_units(self.svg.get("height", "0"))
        vb = self.svg.get("viewBox")
        if vb:
            vx, vy, vw, vh = (float(v) for v in re.split(r"[\s,]+", vb.strip()))
        else:
            vx, vy = 0.0, 0.0
            vw = float(re.sub(r"[a-z%]+$", "", self.svg.get("width", "1")))
            vh = float(re.sub(r"[a-z%]+$", "", self.svg.get("height", "1")))
        self._origin = (vx, vy)
        self._sx = self.width_units / vw
        self._sy = self.height_units / vh
        self._parents = {c: p for p in self.svg.iter() for c in p}
        self._by_id = {e.get("id"): e for e in self.svg.iter() if e.get("id")}

        leg_ids = tuple(p.get("legId") for p in self.module.iter("p") if p.get("legId"))
        prefix = f"fz{next(_prefixes)}_"
        image = clean_svg(svg, prefix, leg_ids)
        self.anchors = {}
        self.connectors: dict[str, str] = {}
        self.legs: set[str] = set()
        self._find_anchors()

        self.rotation = rotate % 360
        width, height = self.width_units, self.height_units
        if self.rotation:
            image = _turn_svg(image, self.rotation, (vx, vy, vw, vh))
            W, H = width, height
            turn = {90: lambda x, y: (H - y, x), 180: lambda x, y: (W - x, H - y),
                    270: lambda x, y: (y, W - x)}[self.rotation]
            self.anchors = {k: Point(turn(*p)) for k, p in self.anchors.items()}
            if self.rotation in (90, 270):
                width, height = height, width
        if mirror:
            image = _flip_svg(image)
            self.anchors = {k: Point((p[0], height - p[1])) for k, p in self.anchors.items()}
        found = dict(self.anchors)
        super().__init__(image=BytesIO(image), imgfmt="svg", width=width, height=height,
                         zorder=zorder, **kwargs)
        self.anchors.update(found)

    def _to_units(self, x: float, y: float, elem: ET.Element) -> Point:
        mats = []
        node = elem
        while node is not None:
            xf = node.get("transform")
            if xf:
                for mode, args in reversed(re.findall(r"(\w+)\s*\(([^)]*)\)", xf)):
                    v = [float(a) for a in re.split(r"[\s,]+", args.strip()) if a]
                    mats.append({
                        "translate": lambda v: matrix.matrix_translate(*v),
                        "rotate": lambda v: matrix.matrix_rotate(*v),
                        "scale": lambda v: matrix.matrix_scale(*v),
                        "skewX": lambda v: matrix.matrix_skewx(v[0]),
                        "skewY": lambda v: matrix.matrix_skewy(v[0]),
                        "matrix": lambda v: matrix.matrix(*v),
                    }[mode](v))
            node = self._parents.get(node)
        px, py = matrix.transform_all(Point((x, y)), mats) if mats else (x, y)
        return Point(((px - self._origin[0]) * self._sx,
                      self.height_units - (py - self._origin[1]) * self._sy))

    def _shape_point(self, elem: ET.Element) -> Point | None:
        tag = _local(elem.tag)
        f = lambda k: float(elem.get(k, "0") or 0)
        if tag in ("circle", "ellipse"):
            return self._to_units(f("cx"), f("cy"), elem)
        if tag == "rect":
            return self._to_units(f("x") + f("width") / 2, f("y") + f("height") / 2, elem)
        if tag == "line":
            return self._to_units(f("x1"), f("y1"), elem)
        if tag in ("polygon", "polyline", "path"):
            nums = [float(n) for n in re.findall(r"-?\d*\.?\d+(?:e-?\d+)?",
                                                 elem.get("points") or elem.get("d") or "")]
            if len(nums) >= 2:
                xs, ys = nums[0::2], nums[1::2]
                return self._to_units((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, elem)
        if tag == "g":
            for child in elem:
                p = self._shape_point(child)
                if p is not None:
                    return p
        return None

    def _find_anchors(self) -> None:
        for conn in self.module.find("connectors"):
            cid, name = conn.get("id"), conn.get("name") or conn.get("id")
            p = conn.find("views/breadboardView/p")
            if p is None:
                continue
            svg_id, leg_id = p.get("svgId", ""), p.get("legId")
            term_id = p.get("terminalId") or svg_id.replace("pin", "terminal")
            if leg_id and leg_id in self._by_id:
                elem = self._by_id[leg_id]
                self.legs.add(name)
            elif term_id in self._by_id:
                elem = self._by_id[term_id]
            elif svg_id in self._by_id:
                elem = self._by_id[svg_id]
            else:
                elem = self._by_id.get(svg_id + "pin")
            point = self._shape_point(elem) if elem is not None else None
            if point is None:
                continue
            self.anchors[name] = point
            self.anchors[cid] = point
            self.connectors[name] = cid


def make_fzpz(out: Path, fzp: bytes, fzp_name: str, svgs: dict[str, bytes]) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"part.{fzp_name}", fzp)
        for path, data in svgs.items():
            z.writestr("svg." + path.replace("/", "."), data)
    return out


def svg_to_png(svg: bytes | str, zoom: float = 2.0, background: str = "white") -> bytes:
    import resvg_py

    text = svg.decode() if isinstance(svg, bytes) else svg

    def to_px(m: re.Match) -> str:
        return f'{m[1]}="{float(m[2]) * 96 / 72:.2f}px"'

    head, sep, rest = text.partition(">")
    head = re.sub(r'\b(width|height)="([\d.]+)pt"', to_px, head)
    return bytes(resvg_py.svg_to_bytes(svg_string=head + sep + rest, zoom=zoom,
                                       background=background))
