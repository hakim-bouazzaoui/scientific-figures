"""Small, composable plotting helpers for the default Matplotlib renderer."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
from matplotlib.axes import Axes

from .style import DEFAULT_COLORS, PALETTE, is_dark


def _array_1d(values: Sequence[float], name: str) -> np.ndarray:
    array = np.asarray(values, dtype=float)
    if array.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional")
    return array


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

    if len(series) != len(labels):
        raise ValueError("series and labels must have the same length")
    n_categories = len(categories)
    arrays = [_array_1d(values, f"series[{index}]") for index, values in enumerate(series)]
    if any(len(values) != n_categories for values in arrays):
        raise ValueError("each series must match the number of categories")
    colors = list(colors or DEFAULT_COLORS)
    width = 0.8 / max(1, len(arrays))
    x = np.arange(n_categories, dtype=float)
    containers = []
    for index, (values, label) in enumerate(zip(arrays, labels)):
        offset = (index - (len(arrays) - 1) / 2) * width
        bars = ax.bar(
            x + offset,
            values,
            width,
            label=label,
            color=colors[index % len(colors)],
            edgecolor=edgecolor,
            linewidth=linewidth,
        )
        containers.append(bars)
        if annotate:
            ax.bar_label(bars, fmt="%.2f", padding=3)
    ax.set_xticks(x, labels)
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
    if len(y_series) != len(labels):
        raise ValueError("y_series and labels must have the same length")
    colors = list(colors or DEFAULT_COLORS)
    if bands is None:
        bands = [None] * len(y_series)
    if len(bands) != len(y_series):
        raise ValueError("bands must be absent or have one entry per series")
    lines = []
    for index, (values, label, band) in enumerate(zip(y_series, labels, bands)):
        y_values = _array_1d(values, f"y_series[{index}]")
        if len(y_values) != len(x_values):
            raise ValueError("every y series must match x length")
        color = colors[index % len(colors)]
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
    image = ax.imshow(values, cmap=cmap, aspect="auto", **imshow_kwargs)
    if x_labels is not None:
        if len(x_labels) != values.shape[1]:
            raise ValueError("x_labels length must match matrix columns")
        ax.set_xticks(np.arange(values.shape[1]), x_labels)
    if y_labels is not None:
        if len(y_labels) != values.shape[0]:
            raise ValueError("y_labels length must match matrix rows")
        ax.set_yticks(np.arange(values.shape[0]), y_labels)
    if annotate:
        norm = image.norm
        cmap_obj = image.get_cmap()
        for row in range(values.shape[0]):
            for col in range(values.shape[1]):
                rgba = cmap_obj(norm(values[row, col]))
                hex_color = "#%02X%02X%02X" % tuple(int(channel * 255) for channel in rgba[:3])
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

    estimate_values = _array_1d(estimates, "estimates")
    lower_values = _array_1d(lower, "lower")
    upper_values = _array_1d(upper, "upper")
    n = len(labels)
    if any(len(values) != n for values in (estimate_values, lower_values, upper_values)):
        raise ValueError("labels, estimates, lower, and upper must have equal length")
    if np.any(lower_values > estimate_values) or np.any(upper_values < estimate_values):
        raise ValueError("confidence interval bounds must bracket each estimate")
    y = np.arange(n)[::-1]
    errors = np.vstack((estimate_values - lower_values, upper_values - estimate_values))
    ax.errorbar(estimate_values, y, xerr=errors, fmt="o", color=color, ecolor=color, capsize=3)
    ax.axvline(null_value, color=PALETTE["gray_mid"], linewidth=1.2, linestyle="--")
    ax.set_yticks(y, labels)
    if xlabel:
        ax.set_xlabel(xlabel)
    if log_scale:
        ax.set_xscale("log")
    return ax
