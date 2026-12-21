"""Which views go with an answer, and drawing them."""
from __future__ import annotations

import functools
from dataclasses import dataclass, field

from .board_view import draw_board
from .breadboard import LayoutError, draw_breadboard
from .fritzing import svg_to_png
from .schematic import draw_schematic
from .spec import VIEWS, used_pins, validate


@dataclass
class ViewPlan:
    asked: list[str]
    views: list[str]
    spec: dict | None
    why: str = ""
    notes: list[str] = field(default_factory=list)


@dataclass
class Rendered:
    view: str
    svg: bytes
    notes: list[str] = field(default_factory=list)

    @functools.cached_property
    def png(self) -> bytes:
        return svg_to_png(self.svg, zoom=2)


def plan_views(result: dict) -> ViewPlan:
    diagram = result.get("diagram") or {}
    raw = [str(v).strip().lower() for v in diagram.get("views") or []]
    plan = ViewPlan([v for v in VIEWS if v in raw], [], diagram.get("spec"),
                    diagram.get("why") or "")
    unknown = sorted(set(raw) - set(VIEWS))
    if unknown:
        plan.notes.append(f"Ignored unknown view name(s): {', '.join(unknown)}.")
    if not plan.asked:
        return plan
    if result.get("status") != "answered":
        plan.notes.append("No diagram: the documents don't answer this question.")
        return plan
    spec = plan.spec
    if not spec:
        plan.notes.append("No diagram: views were chosen but no spec was sent.")
        return plan
    errors = validate(spec)
    if errors:
        plan.notes.append(f"No diagram: {errors[0]}")
        return plan
    has_circuit, has_pins = bool(spec.get("circuits")), bool(used_pins(spec))
    for v in plan.asked:
        if v in ("schematic", "breadboard") and not has_circuit:
            plan.notes.append(f"No {v}: the answer has no circuit to draw.")
        elif v == "board" and not has_pins:
            plan.notes.append("No board view: the answer points at no pin.")
        else:
            plan.views.append(v)
    return plan


def render_views(plan: ViewPlan) -> list[Rendered]:
    want = list(plan.views)
    drawn: dict[str, Rendered] = {}
    if "breadboard" in want:
        try:
            drawing, notes = draw_breadboard(plan.spec)
            drawn["breadboard"] = Rendered("breadboard", drawing.get_imagedata("svg"), notes)
        except Exception as exc:
            reason = str(exc) if isinstance(exc, LayoutError) else (
                f"it could not be drawn ({exc.__class__.__name__}).")
            want.remove("breadboard")
            plan.notes.append(f"No breadboard view: {reason} Showing the schematic instead.")
            if "schematic" not in want:
                want.append("schematic")
    for view, draw in (("board", draw_board), ("schematic", draw_schematic)):
        if view in want:
            try:
                drawn[view] = Rendered(view, draw(plan.spec).get_imagedata("svg"))
            except Exception as exc:
                plan.notes.append(f"Could not draw the {view} view ({exc.__class__.__name__}).")
    plan.views = [v for v in VIEWS if v in drawn]
    return [drawn[v] for v in plan.views]
