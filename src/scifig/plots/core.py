"""Small, composable plotting helpers and Fignimble-safe multi-axes utilities.

This module intentionally does not import ``matplotlib.pyplot`` so every
primitive remains safe to compose inside caller-owned ``Figure`` / ``SubFigure``
/ ``Axes`` objects (including Fignimble ``def draw(fig):`` panels).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import FigureBase
from matplotlib.gridspec import GridSpecBase, SubplotSpec

from ..style import DEFAULT_COLORS, PALETTE, is_dark

AxesTarget = Axes | FigureBase | GridSpecBase | SubplotSpec | Sequence[Axes] | np.ndarray


def _array_1d(values: Sequence[float], name: str) -> np.ndarray:
    array = np.asarray(values, dtype=float)
    if array.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional")
    return array


def _materialize_sequence(values: Any, name: str) -> list[Any]:
    if isinstance(values, (str, bytes)):
        raise TypeError(f"{name} must be a sequence, not a single {type(values).__name__}")
    return list(values)


def _resolve_colors(colors: Sequence[str] | None) -> list[str]:
    if colors is None:
        return list(DEFAULT_COLORS)
    if isinstance(colors, (str, bytes)):
        raise TypeError(
            f"colors must be a sequence of colors, not a single {type(colors).__name__}"
        )
    resolved = list(colors)
    return resolved or list(DEFAULT_COLORS)


def _validate_positive_ratios(
    ratios: Sequence[float] | None,
    expected_len: int,
    name: str,
) -> list[float] | None:
    if ratios is None:
        return None
    if isinstance(ratios, (str, bytes)):
        raise TypeError(f"{name} must be a sequence of finite positive numbers")
    converted: list[float] = []
    for value in ratios:
        if isinstance(value, bool):
            raise TypeError(f"{name} entries must be finite positive numbers, not bool")
        converted.append(float(value))
    if len(converted) != expected_len:
        raise ValueError(f"{name} must have length {expected_len}, got {len(converted)}")
    if any((not math.isfinite(value)) or value <= 0 for value in converted):
        raise ValueError(f"{name} entries must be finite positive numbers")
    max_val = max(converted)
    normalized = [value / max_val for value in converted]
    total = sum(normalized)
    if (
        not math.isfinite(total)
        or any(
            (not math.isfinite(value)) or value <= 0 or (total + value) <= total
            for value in normalized
        )
    ):
        raise ValueError(
            f"{name} entries underflow or produce degenerate ratios after normalization"
        )
    return normalized


def _validate_spacing(value: float | None, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError(f"{name} must be a finite non-negative number, not bool")
    converted = float(value)
    if (not math.isfinite(converted)) or converted < 0:
        raise ValueError(f"{name} must be a finite non-negative number")
    return converted


def _validate_grid_positions(parent_fig: FigureBase, grid: GridSpecBase) -> None:
    try:
        bottoms, tops, lefts, rights = grid.get_grid_positions(parent_fig)
    except (ZeroDivisionError, FloatingPointError, ValueError) as exc:
        raise ValueError(
            "subdivide_axes produced degenerate zero-area GridSpec cells"
        ) from exc
    if (
        not np.all(np.isfinite(bottoms))
        or not np.all(np.isfinite(tops))
        or not np.all(np.isfinite(lefts))
        or not np.all(np.isfinite(rights))
        or not np.all(tops > bottoms)
        or not np.all(rights > lefts)
    ):
        raise ValueError("subdivide_axes produced degenerate zero-area GridSpec cells")
    heights = tops - bottoms
    widths = rights - lefts
    span_h = float(np.max(tops) - np.min(bottoms))
    span_w = float(np.max(rights) - np.min(lefts))
    if (
        not math.isfinite(span_h)
        or not math.isfinite(span_w)
        or span_h <= 0
        or span_w <= 0
        or np.any((span_h + heights) <= span_h)
        or np.any((span_w + widths) <= span_w)
    ):
        raise ValueError("subdivide_axes produced degenerate zero-area GridSpec cells")


def _populate_grid_axes(
    parent_fig: FigureBase,
    grid: GridSpecBase,
    nrows: int,
    ncols: int,
    *,
    sharex: bool,
    sharey: bool,
) -> tuple[Axes, ...]:
    axes: list[Axes] = []
    for row in range(nrows):
        for col in range(ncols):
            share_kwargs: dict[str, Any] = {}
            if axes:
                if sharex:
                    share_kwargs["sharex"] = axes[0]
                if sharey:
                    share_kwargs["sharey"] = axes[0]
            axes.append(parent_fig.add_subplot(grid[row, col], **share_kwargs))
    return tuple(axes)


def subdivide_axes(
    target: AxesTarget,
    nrows: int = 2,
    ncols: int = 1,
    *,
    height_ratios: Sequence[float] | None = None,
    width_ratios: Sequence[float] | None = None,
    hspace: float | None = None,
    wspace: float | None = None,
    sharex: bool = False,
    sharey: bool = False,
) -> tuple[Axes, ...]:
    """Subdivide an existing target into ``nrows * ncols`` Matplotlib ``Axes``.

    Safe for Fignimble composition: never calls ``matplotlib.pyplot.figure`` or
    ``matplotlib.pyplot.subplots``. Accepts:

    - an explicit sequence or ``numpy.ndarray`` of ``nrows * ncols`` ``Axes``
      (returned unmodified as a row-major tuple);
    - an existing ``Axes`` (uses ``get_subplotspec().subgridspec(...)`` when
      grid-backed, or partitions ``get_position()`` inside the parent figure
      when created via ``add_axes(...)``, removing the placeholder ``Axes``);
    - a ``Figure`` or ``SubFigure`` (``FigureBase``);
    - a ``SubplotSpec`` or ``GridSpecBase`` attached to a figure.
    """

    if (
        isinstance(nrows, bool)
        or isinstance(ncols, bool)
        or not isinstance(nrows, int)
        or not isinstance(ncols, int)
        or nrows < 1
        or ncols < 1
    ):
        raise ValueError("nrows and ncols must be positive integers")

    h_ratios = _validate_positive_ratios(height_ratios, nrows, "height_ratios")
    w_ratios = _validate_positive_ratios(width_ratios, ncols, "width_ratios")
    h_space = _validate_spacing(hspace, "hspace")
    w_space = _validate_spacing(wspace, "wspace")

    expected = nrows * ncols
    gs_kwargs: dict[str, Any] = {}
    if h_ratios is not None:
        gs_kwargs["height_ratios"] = h_ratios
    if w_ratios is not None:
        gs_kwargs["width_ratios"] = w_ratios
    if h_space is not None:
        gs_kwargs["hspace"] = h_space
    if w_space is not None:
        gs_kwargs["wspace"] = w_space

    if isinstance(target, np.ndarray) or (
        isinstance(target, Sequence) and not isinstance(target, (str, bytes))
    ):
        items = list(target.flat) if isinstance(target, np.ndarray) else list(target)
        if len(items) != expected:
            raise ValueError(
                f"expected {expected} Axes for ({nrows}, {ncols}) layout, got {len(items)}"
            )
        if not all(isinstance(item, Axes) for item in items):
            raise TypeError("axes sequence must contain only Matplotlib Axes instances")
        return tuple(items)

    if isinstance(target, Axes):
        parent_fig = target.figure
        subplotspec = target.get_subplotspec()
        if subplotspec is not None:
            subgs = subplotspec.subgridspec(nrows, ncols, **gs_kwargs)
            _validate_grid_positions(parent_fig, subgs)
            target.remove()
            return _populate_grid_axes(
                parent_fig, subgs, nrows, ncols, sharex=sharex, sharey=sharey
            )
        bbox = target.get_position()
        if (
            not math.isfinite(bbox.x0)
            or not math.isfinite(bbox.y0)
            or not math.isfinite(bbox.width)
            or not math.isfinite(bbox.height)
            or bbox.width <= 0
            or bbox.height <= 0
        ):
            raise ValueError("target Axes must have a finite positive bounding box")

        row_ratios = h_ratios if h_ratios is not None else [1.0] * nrows
        col_ratios = w_ratios if w_ratios is not None else [1.0] * ncols
        row_gap_rel = (0.08 if h_space is None else h_space) if nrows > 1 else 0.0
        col_gap_rel = (0.08 if w_space is None else w_space) if ncols > 1 else 0.0

        sum_h = sum(row_ratios)
        gap_h_unit = row_gap_rel * (sum_h / nrows)
        denom_h = sum_h + (nrows - 1) * gap_h_unit
        if not (math.isfinite(denom_h) and denom_h > 0):
            raise ValueError("height_ratios and hspace produce non-finite layout geometry")

        sum_w = sum(col_ratios)
        gap_w_unit = col_gap_rel * (sum_w / ncols)
        denom_w = sum_w + (ncols - 1) * gap_w_unit
        if not (math.isfinite(denom_w) and denom_w > 0):
            raise ValueError("width_ratios and wspace produce non-finite layout geometry")

        rects: list[list[float]] = []
        cum_h = 0.0
        for row_idx, row_ratio in enumerate(row_ratios):
            top_u = cum_h + row_idx * gap_h_unit
            cum_h += row_ratio
            bot_u = denom_h if row_idx == nrows - 1 else (cum_h + row_idx * gap_h_unit)
            cell_top = (
                bbox.y1 if row_idx == 0 else bbox.y0 + bbox.height * (1.0 - top_u / denom_h)
            )
            cell_y = (
                bbox.y0
                if row_idx == nrows - 1
                else bbox.y0 + bbox.height * (1.0 - bot_u / denom_h)
            )
            cell_h = cell_top - cell_y
            cum_w = 0.0
            for col_idx, col_ratio in enumerate(col_ratios):
                left_u = cum_w + col_idx * gap_w_unit
                cum_w += col_ratio
                right_u = denom_w if col_idx == ncols - 1 else (cum_w + col_idx * gap_w_unit)
                cell_x = (
                    bbox.x0 if col_idx == 0 else bbox.x0 + bbox.width * (left_u / denom_w)
                )
                cell_right = (
                    bbox.x1
                    if col_idx == ncols - 1
                    else bbox.x0 + bbox.width * (right_u / denom_w)
                )
                cell_w = cell_right - cell_x
                if not (
                    math.isfinite(cell_x)
                    and math.isfinite(cell_y)
                    and math.isfinite(cell_w)
                    and math.isfinite(cell_h)
                    and cell_w > 0
                    and cell_h > 0
                    and (cell_x + cell_w) > cell_x
                    and (cell_y + cell_h) > cell_y
                    and (bbox.width + cell_w) > bbox.width
                    and (bbox.height + cell_h) > bbox.height
                    and cell_x >= bbox.x0
                    and cell_y >= bbox.y0
                    and cell_right <= bbox.x1
                    and cell_top <= bbox.y1
                ):
                    raise ValueError(
                        "subdivide_axes layout produces degenerate or non-finite cell dimensions"
                    )
                rects.append([cell_x, cell_y, cell_w, cell_h])

        target.remove()
        axes: list[Axes] = []
        for rect in rects:
            share_kwargs: dict[str, Any] = {}
            if axes:
                if sharex:
                    share_kwargs["sharex"] = axes[0]
                if sharey:
                    share_kwargs["sharey"] = axes[0]
            axes.append(parent_fig.add_axes(rect, **share_kwargs))
        return tuple(axes)

    if isinstance(target, FigureBase):
        gs = target.add_gridspec(nrows, ncols, **gs_kwargs)
        _validate_grid_positions(target, gs)
        return _populate_grid_axes(target, gs, nrows, ncols, sharex=sharex, sharey=sharey)

    if isinstance(target, SubplotSpec):
        parent_fig = target.get_gridspec().figure
        if parent_fig is None:
            raise ValueError("SubplotSpec must be attached to a Figure or SubFigure")
        subgs = target.subgridspec(nrows, ncols, **gs_kwargs)
        _validate_grid_positions(parent_fig, subgs)
        return _populate_grid_axes(
            parent_fig, subgs, nrows, ncols, sharex=sharex, sharey=sharey
        )

    if isinstance(target, GridSpecBase):
        parent_fig = target.figure
        if parent_fig is None:
            raise ValueError("GridSpec must be attached to a Figure or SubFigure")
        if target.nrows == nrows and target.ncols == ncols and not gs_kwargs:
            _validate_grid_positions(parent_fig, target)
            return _populate_grid_axes(
                parent_fig, target, nrows, ncols, sharex=sharex, sharey=sharey
            )
        subgs = target[:, :].subgridspec(nrows, ncols, **gs_kwargs)
        _validate_grid_positions(parent_fig, subgs)
        return _populate_grid_axes(
            parent_fig, subgs, nrows, ncols, sharex=sharex, sharey=sharey
        )

    raise TypeError(
        "target must be an Axes, sequence/ndarray of Axes, Figure, SubFigure, "
        "GridSpec, or SubplotSpec"
    )


def make_grouped_bar(
    ax: Axes,
    categories: Sequence[str],
    series: Sequence[Sequence[float]],
    labels: Sequence[str],
    *,
    ylabel: str | None = None,
    colors: Sequence[str] | None = None,
    annotate: bool = False,
    edgecolor: str = "black",
    linewidth: float = 1.5,
):
    """Render grouped bars without silently deciding a misleading y-axis range."""

    cat_list = _materialize_sequence(categories, "categories")
    series_list = _materialize_sequence(series, "series")
    label_list = _materialize_sequence(labels, "labels")
    if len(series_list) != len(label_list):
        raise ValueError("series and labels must have the same length")
    n_categories = len(cat_list)
    if n_categories == 0:
        raise ValueError("categories must not be empty")
    if len(series_list) == 0:
        raise ValueError("series must not be empty")
    arrays = [
        _array_1d(values, f"series[{index}]")
        for index, values in enumerate(series_list)
    ]
    if any(len(values) != n_categories for values in arrays):
        raise ValueError("each series must match the number of categories")
    color_list = _resolve_colors(colors)
    width = 0.8 / len(arrays)
    x = np.arange(n_categories, dtype=float)
    containers = []
    for index, (values, label) in enumerate(zip(arrays, label_list)):
        offset = (index - (len(arrays) - 1) / 2) * width
        bars = ax.bar(
            x + offset,
            values,
            width,
            label=label,
            color=color_list[index % len(color_list)],
            edgecolor=edgecolor,
            linewidth=linewidth,
        )
        containers.append(bars)
        if annotate:
            ax.bar_label(bars, fmt="%.2f", padding=3)
    ax.set_xticks(x, cat_list)
    if ylabel:
        ax.set_ylabel(ylabel)
    return containers


def make_trend(
    ax: Axes,
    x: Sequence[float],
    y_series: Sequence[Sequence[float]],
    labels: Sequence[str],
    *,
    colors: Sequence[str] | None = None,
    bands: Sequence[tuple[Sequence[float], Sequence[float]] | None] | None = None,
    xlabel: str | None = None,
    ylabel: str | None = None,
):
    """Render a restrained multi-series trend plot with optional uncertainty bands."""

    x_values = _array_1d(x, "x")
    series_list = _materialize_sequence(y_series, "y_series")
    label_list = _materialize_sequence(labels, "labels")
    if len(series_list) != len(label_list):
        raise ValueError("y_series and labels must have the same length")
    color_list = _resolve_colors(colors)
    if bands is None:
        band_list: list[Any] = [None] * len(series_list)
    else:
        band_list = _materialize_sequence(bands, "bands")
    if len(band_list) != len(series_list):
        raise ValueError("bands must be absent or have one entry per series")
    lines = []
    for index, (values, label, band) in enumerate(zip(series_list, label_list, band_list)):
        y_values = _array_1d(values, f"y_series[{index}]")
        if len(y_values) != len(x_values):
            raise ValueError("every y series must match x length")
        color = color_list[index % len(color_list)]
        (line,) = ax.plot(x_values, y_values, label=label, color=color)
        lines.append(line)
        if band is not None:
            lower = _array_1d(band[0], f"bands[{index}].lower")
            upper = _array_1d(band[1], f"bands[{index}].upper")
            if len(lower) != len(x_values) or len(upper) != len(x_values):
                raise ValueError("uncertainty bands must match x length")
            ax.fill_between(x_values, lower, upper, color=color, alpha=0.16, linewidth=0)
    if xlabel:
        ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)
    return lines


def make_heatmap(
    ax: Axes,
    matrix: Sequence[Sequence[float]],
    *,
    x_labels: Sequence[str] | None = None,
    y_labels: Sequence[str] | None = None,
    cmap: str = "magma",
    annotate: bool = False,
    fmt: str = ".2f",
    **imshow_kwargs,
):
    """Render a heatmap with luminance-aware annotation text."""

    values = np.asarray(matrix, dtype=float)
    if values.ndim != 2:
        raise ValueError("matrix must be two-dimensional")
    x_label_list = (
        _materialize_sequence(x_labels, "x_labels") if x_labels is not None else None
    )
    if x_label_list is not None and len(x_label_list) != values.shape[1]:
        raise ValueError("x_labels length must match matrix columns")
    y_label_list = (
        _materialize_sequence(y_labels, "y_labels") if y_labels is not None else None
    )
    if y_label_list is not None and len(y_label_list) != values.shape[0]:
        raise ValueError("y_labels length must match matrix rows")
    image = ax.imshow(values, cmap=cmap, aspect="auto", **imshow_kwargs)
    if x_label_list is not None:
        ax.set_xticks(np.arange(values.shape[1]), x_label_list)
    if y_label_list is not None:
        ax.set_yticks(np.arange(values.shape[0]), y_label_list)
    if annotate:
        norm = image.norm
        cmap_obj = image.get_cmap()
        for row in range(values.shape[0]):
            for col in range(values.shape[1]):
                rgba = cmap_obj(norm(values[row, col]))
                r, g, b = (int(channel * 255) for channel in rgba[:3])
                hex_color = f"#{r:02X}{g:02X}{b:02X}"
                ax.text(
                    col,
                    row,
                    format(values[row, col], fmt),
                    ha="center",
                    va="center",
                    color="white" if is_dark(hex_color) else "black",
                )
    return image


def make_scatter(
    ax: Axes,
    x: Sequence[float],
    y: Sequence[float],
    *,
    label: str | None = None,
    color: str = PALETTE["blue_main"],
    size: float = 45,
    alpha: float = 0.72,
    **kwargs,
):
    """Render one scatter series with validated equal-length vectors."""

    x_values = _array_1d(x, "x")
    y_values = _array_1d(y, "y")
    if len(x_values) != len(y_values):
        raise ValueError("x and y must have the same length")
    return ax.scatter(x_values, y_values, label=label, color=color, s=size, alpha=alpha, **kwargs)


def make_forest_plot(
    ax: Axes,
    labels: Sequence[str],
    estimates: Sequence[float],
    lower: Sequence[float],
    upper: Sequence[float],
    *,
    null_value: float = 1.0,
    color: str = PALETTE["blue_main"],
    xlabel: str | None = None,
    log_scale: bool = False,
):
    """Render a simple forest panel suitable for composition with Matplotlib figures.

    Use the external R `forestplot` adapter for complex table-integrated forest
    plots, multiple confidence intervals per row, or grid-heavy layouts.
    """

    label_list = _materialize_sequence(labels, "labels")
    estimate_values = _array_1d(estimates, "estimates")
    lower_values = _array_1d(lower, "lower")
    upper_values = _array_1d(upper, "upper")
    n = len(label_list)
    if any(len(values) != n for values in (estimate_values, lower_values, upper_values)):
        raise ValueError("labels, estimates, lower, and upper must have equal length")
    if np.any(lower_values > estimate_values) or np.any(upper_values < estimate_values):
        raise ValueError("confidence interval bounds must bracket each estimate")
    y = np.arange(n)[::-1]
    errors = np.vstack((estimate_values - lower_values, upper_values - estimate_values))
    ax.errorbar(estimate_values, y, xerr=errors, fmt="o", color=color, ecolor=color, capsize=3)
    ax.axvline(null_value, color=PALETTE["gray_mid"], linewidth=1.2, linestyle="--")
    ax.set_yticks(y, label_list)
    if xlabel:
        ax.set_xlabel(xlabel)
    if log_scale:
        ax.set_xscale("log")
    return ax
