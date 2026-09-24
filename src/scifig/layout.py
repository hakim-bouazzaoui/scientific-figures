"""Layout helpers using physical units where possible."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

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
    """Place a panel label with an offset expressed in physical points."""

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


def _bbox_points(
    fig: Figure,
    ax: Axes,
    *,
    tight: bool,
) -> tuple[float, float, float, float]:
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    bbox = (
        ax.get_tightbbox(renderer=renderer)
        if tight
        else ax.get_window_extent(renderer=renderer)
    )
    scale = 72.0 / fig.dpi
    return tuple(
        float(value * scale)
        for value in (bbox.x0, bbox.y0, bbox.x1, bbox.y1)
    )


def panel_bbox_points(
    fig: Figure,
    axes: Iterable[Axes],
    *,
    tight: bool = False,
) -> dict[str, tuple[float, float, float, float]]:
    """Return panel rectangles in physical points after final layout draw.

    ``tight=False`` measures the plot area. ``tight=True`` includes decorations
    such as tick labels and axis labels when the backend exposes them.
    """

    return {
        str(index): _bbox_points(fig, ax, tight=tight)
        for index, ax in enumerate(axes)
    }


def named_panel_bbox_points(
    fig: Figure,
    axes: Mapping[str, Axes],
    *,
    tight: bool = False,
) -> dict[str, tuple[float, float, float, float]]:
    return {
        str(panel_id): _bbox_points(fig, ax, tight=tight)
        for panel_id, ax in axes.items()
    }


def max_edge_misalignment_pt(
    boxes: Mapping[str, tuple[float, float, float, float] | list[float]],
    panel_ids: Iterable[str],
    *,
    edge: str,
) -> float:
    edge_index = {"left": 0, "bottom": 1, "right": 2, "top": 3}[edge]
    values = [float(boxes[panel_id][edge_index]) for panel_id in panel_ids]
    return 0.0 if len(values) < 2 else max(values) - min(values)


def audit_alignment_manifest(
    payload: dict[str, Any],
    *,
    tolerance_pt: float = 1.5,
    strict: bool = False,
) -> list[dict[str, Any]]:
    """Audit declared comparable-panel edges in physical points.

    The 1.5 pt threshold is an internal visual-QC target, not a journal rule.
    Exceeding it is advisory by default and becomes an error only in strict mode.
    Missing declared geometry remains an error because the audit cannot run.
    """

    boxes = payload.get("plot_boxes_pt") or payload.get("boxes_pt")
    if not isinstance(boxes, dict):
        raise ValueError(
            "geometry manifest requires plot_boxes_pt or boxes_pt mapping"
        )
    groups = payload.get("alignment_groups", [])
    exemptions = payload.get("exemptions", [])
    exempt = {
        (item.get("group"), item.get("edge"))
        for item in exemptions
        if isinstance(item, dict) and item.get("reason")
    }
    findings: list[dict[str, Any]] = []
    for index, group in enumerate(groups):
        if not isinstance(group, dict):
            continue
        group_id = str(group.get("id", index))
        panel_ids = [str(item) for item in group.get("panels", [])]
        for edge in group.get("edges", ["left", "top"]):
            if (group_id, edge) in exempt:
                continue
            missing = [panel_id for panel_id in panel_ids if panel_id not in boxes]
            if missing:
                findings.append(
                    {
                        "severity": "error",
                        "group": group_id,
                        "edge": edge,
                        "message": f"missing panel boxes: {', '.join(missing)}",
                    }
                )
                continue
            drift = max_edge_misalignment_pt(boxes, panel_ids, edge=edge)
            if drift > tolerance_pt:
                findings.append(
                    {
                        "severity": "error" if strict else "warning",
                        "group": group_id,
                        "edge": edge,
                        "drift_pt": round(drift, 4),
                        "tolerance_pt": tolerance_pt,
                        "message": (
                            f"edge drift {drift:.2f} pt exceeds internal target "
                            f"{tolerance_pt:.2f} pt"
                        ),
                    }
                )
    return findings


def write_geometry_manifest(
    fig: Figure,
    axes: Mapping[str, Axes],
    path: str | Path,
    *,
    alignment_groups: list[dict[str, Any]] | None = None,
    exemptions: list[dict[str, Any]] | None = None,
) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "units": "pt",
        "plot_boxes_pt": named_panel_bbox_points(fig, axes, tight=False),
        "tight_boxes_pt": named_panel_bbox_points(fig, axes, tight=True),
        "alignment_groups": alignment_groups or [],
        "exemptions": exemptions or [],
    }
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return target
