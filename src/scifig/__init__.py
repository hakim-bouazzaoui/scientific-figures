"""Core utilities for scientific-figures."""

from .export import finalize_figure
from .layout import add_panel_label, panel_bbox_points
from .plots import make_forest_plot, make_grouped_bar, make_heatmap, make_scatter, make_trend
from .style import FigureStyle, PALETTE, apply_publication_style, is_dark

__all__ = [
    "FigureStyle",
    "PALETTE",
    "add_panel_label",
    "apply_publication_style",
    "finalize_figure",
    "is_dark",
    "make_forest_plot",
    "make_grouped_bar",
    "make_heatmap",
    "make_scatter",
    "make_trend",
    "panel_bbox_points",
]
