"""Diagrams for the Pico family assistant: board view, schematic, breadboard.

The LLM returns a small JSON spec and picks the views; this package checks the
spec against the board model and draws the views as SVG.
"""
from .spec import ANSWER_SCHEMA, DIAGRAM_SCHEMA, VIEWS, validate
from .views import Rendered, ViewPlan, plan_views, render_views

__all__ = ["ANSWER_SCHEMA", "DIAGRAM_SCHEMA", "VIEWS", "validate",
           "Rendered", "ViewPlan", "plan_views", "render_views"]
