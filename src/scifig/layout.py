"""Layout helpers using physical units where possible."""

from __future__ import annotations

from collections.abc import Iterable

from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.transforms import ScaledTranslation


def add_panel_label(
    ax: Axes,
    label: str,
    *,
    x: float = 0.0,
    y: float = 1.0,
    dx_pt: float = -10.0,
    dy_pt: float = 6.0,
    fontsize: float = 9.0,
    weight: str = "bold",
    **kwargs,
):
    """Place a panel label with an offset expressed in physical points.

    Using a point offset rather than a fixed axes fraction keeps labels visually
    aligned when neighboring panels have different aspect ratios.
    """

    fig = ax.figure
    offset = ScaledTranslation(dx_pt / 72.0, dy_pt / 72.0, fig.dpi_scale_trans)
    defaults = {
        "ha": "right",
        "va": "bottom",
        "fontsize": fontsize,
        "fontweight": weight,
        "clip_on": False,
    }
    defaults.update(kwargs)
    return ax.text(x, y, label, transform=ax.transAxes + offset, **defaults)


def panel_bbox_points(fig: Figure, axes: Iterable[Axes]) -> dict[str, tuple[float, float, float, float]]:
    """Return final plot-area rectangles in physical points after layout draw."""

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    result: dict[str, tuple[float, float, float, float]] = {}
    for index, ax in enumerate(axes):
        bbox = ax.get_window_extent(renderer=renderer)
        # display pixels -> inches -> points
        scale = 72.0 / fig.dpi
        result[str(index)] = tuple(float(value * scale) for value in (bbox.x0, bbox.y0, bbox.x1, bbox.y1))
    return result


def max_edge_misalignment_pt(
    boxes: dict[str, tuple[float, float, float, float]],
    panel_ids: Iterable[str],
    *,
    edge: str,
) -> float:
    """Measure edge drift across a group of comparable panels."""

    edge_index = {"left": 0, "bottom": 1, "right": 2, "top": 3}[edge]
    values = [boxes[panel_id][edge_index] for panel_id in panel_ids]
    return 0.0 if len(values) < 2 else max(values) - min(values)
