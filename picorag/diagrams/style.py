"""Colours and fonts shared by the three views."""
import schemdraw

schemdraw.svgconfig.text = "text"
HIGHLIGHT = "#d9480f"
MUTED = "#868e96"
INK = "#343a40"
FONT_FAMILY = "Helvetica, Arial, DejaVu Sans, sans-serif"


def pad(d, left: float = 0.0, right: float = 0.0, top: float = 0.0, bottom: float = 0.0) -> None:
    import schemdraw.elements as elm
    from schemdraw.segments import Segment

    box = d.get_bbox()

    class _Corner(elm.Element):
        def __init__(self, xy, **kw):
            super().__init__(**kw)
            self.segments.append(Segment([xy, xy], color="none", lw=0))

    d += _Corner((box.xmin - left, box.ymin - bottom)).at((0, 0)).theta(0)
    d += _Corner((box.xmax + right, box.ymax + top)).at((0, 0)).theta(0)


def text_width(text: str, fontsize: float) -> float:
    from schemdraw.backends.svg import text_size
    return text_size(text, size=fontsize)[0] / 36
