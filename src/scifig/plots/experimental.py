"""Composable experimental biology plotting primitives (Features #23-#31).

Clean-room implementation built strictly on Matplotlib ``Axes`` and
``subdivide_axes`` without importing ``matplotlib.pyplot`` so every primitive
composes safely inside Fignimble ``def draw(fig):`` panels and standalone
figures alike.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import FigureBase
from matplotlib.patches import Polygon
from matplotlib.ticker import NullFormatter

from ..style import PALETTE
from .annotations import add_stat_brackets
from .core import AxesTarget, _resolve_colors, subdivide_axes

VALID_SUMMARY_METRICS: frozenset[str] = frozenset(
    {"mean_sd", "mean_sem", "mean_ci95", "median_iqr", "median_range"}
)
VALID_ERROR_TYPES: frozenset[str] = frozenset({"sd", "sem", "iqr", "ci95", "ci", "range"})
VALID_POINT_LAYOUTS: frozenset[str] = frozenset({"beeswarm", "strip", "jitter"})

_SUMMARY_LABELS: dict[str, str] = {
    "mean_sd": "Mean ± SD",
    "mean_sem": "Mean ± SEM",
    "mean_ci95": "Mean ± 95% CI",
    "median_iqr": "Median (IQR)",
    "median_range": "Median (min–max)",
}

_REPLICATE_MARKERS: tuple[str, ...] = ("o", "s", "^", "D", "v", "P", "X", "*")


def _is_tidy_rows(obj: Any) -> bool:
    return (
        isinstance(obj, Sequence)
        and not isinstance(obj, (str, bytes, bytearray))
        and len(obj) > 0
        and isinstance(obj[0], Mapping)
    )


def _pick_row_key(
    sample_row: Mapping[str, Any],
    candidates: Sequence[str],
    *,
    label: str,
    exclude: Sequence[str] = (),
) -> str:
    excluded = set(exclude)
    keys = [str(k) for k in sample_row.keys() if str(k) not in excluded]
    for cand in candidates:
        if cand in sample_row and cand not in excluded:
            return cand
    lower_map = {k.casefold(): k for k in keys}
    for cand in candidates:
        found = lower_map.get(cand.casefold())
        if found is not None:
            return found
    raise ValueError(
        f"Tidy row records missing required {label} column (tried {list(candidates)!r}; "
        f"available columns: {sorted(sample_row.keys())!r})"
    )


def _find_optional_row_key(
    sample_row: Mapping[str, Any],
    candidates: Sequence[str],
    *,
    exclude: Sequence[str] = (),
) -> str | None:
    excluded = set(exclude)
    keys = [str(k) for k in sample_row.keys() if str(k) not in excluded]
    for cand in candidates:
        if cand in sample_row and cand not in excluded:
            return cand
    lower_map = {k.casefold(): k for k in keys}
    for cand in candidates:
        found = lower_map.get(cand.casefold())
        if found is not None:
            return found
    return None


def _resolve_error_alias(
    primary: str | None,
    *,
    error: str | None = None,
    error_type: str | None = None,
    error_bar: str | None = None,
    uncertainty: str | None = None,
    summary: str | None = None,
) -> str | None:
    for candidate in (error, error_type, error_bar, uncertainty, summary):
        if candidate is not None:
            return candidate
    return primary


def _clean_1d_finite(values: Sequence[Any], name: str = "values") -> tuple[np.ndarray, int]:
    """Return finite float64 array and count of missing/NaN entries; reject bool/inf."""

    arr_raw = list(values)
    kept: list[float] = []
    missing = 0
    for item in arr_raw:
        if item is None:
            missing += 1
            continue
        if isinstance(item, bool):
            raise TypeError(f"{name} must contain numeric values, not bool")
        if isinstance(item, str):
            tok = item.strip()
            if tok == "" or tok.casefold() in {"na", "nan", "null", "none"}:
                missing += 1
                continue
            val = float(tok)
        else:
            val = float(item)
        if math.isnan(val):
            missing += 1
            continue
        if not math.isfinite(val):
            raise ValueError(f"{name} contains non-finite value {item!r}")
        kept.append(val)
    return np.asarray(kept, dtype=np.float64), missing


def _normalize_grouped_input(
    groups: Mapping[str, Sequence[Any]] | Sequence[Any],
    values: Sequence[Any] | None = None,
    *,
    group_order: Sequence[str] | None = None,
) -> tuple[list[str], list[np.ndarray], dict[str, int]]:
    """Accept a dict ``{group: values}``, tidy ``rows`` dicts, or paired long-form ``(groups, values)``."""

    if isinstance(groups, Mapping):
        if values is not None:
            raise ValueError("Do not pass 'values' when 'groups' is already a mapping")
        ordered_names = [str(k) for k in (group_order or groups.keys())]
        arrays: list[np.ndarray] = []
        missing_map: dict[str, int] = {}
        for name in ordered_names:
            if name not in groups:
                raise ValueError(f"Requested group {name!r} not found in data")
            arr, miss = _clean_1d_finite(groups[name], name=f"groups[{name!r}]")
            arrays.append(arr)
            missing_map[name] = miss
        if not ordered_names:
            raise ValueError("At least one group is required")
        return ordered_names, arrays, missing_map

    if values is None and _is_tidy_rows(groups):
        rows = list(groups)
        g_key = _pick_row_key(
            rows[0], ("group", "condition", "treatment", "arm", "category", "label", "x"), label="group"
        )
        v_key = _pick_row_key(
            rows[0], ("value", "y", "response", "measurement", "score", "level"), label="value", exclude=(g_key,)
        )
        g_list = [str(row[g_key]) for row in rows]
        v_list = [row[v_key] for row in rows]
        return _normalize_grouped_input(g_list, v_list, group_order=group_order)

    if values is None:
        raise ValueError("'values' is required when 'groups' is a sequence of group labels")
    if isinstance(groups, (str, bytes)):
        raise TypeError("groups must be a sequence or mapping, not a single string")
    g_list = [str(g) for g in groups]
    v_list = list(values)
    if len(g_list) != len(v_list):
        raise ValueError(f"groups ({len(g_list)}) and values ({len(v_list)}) must have equal length")
    if not g_list:
        raise ValueError("groups and values must not be empty")

    buckets: dict[str, list[Any]] = defaultdict(list)
    for g, v in zip(g_list, v_list):
        buckets[g].append(v)

    ordered_names = [str(g) for g in (group_order or list(dict.fromkeys(g_list)))]
    arrays = []
    missing_map = {}
    for name in ordered_names:
        if name not in buckets:
            raise ValueError(f"Requested group {name!r} not found in data")
        arr, miss = _clean_1d_finite(buckets[name], name=f"values[{name!r}]")
        arrays.append(arr)
        missing_map[name] = miss
    return ordered_names, arrays, missing_map


def _t_critical_95(df: int, ci_level: float = 0.95) -> float:
    """Return Student-t critical multiplier (uses scipy if available, exact fallback otherwise)."""

    if df < 1:
        return float("nan")
    try:
        from scipy import stats as sp_stats  # lazy optional

        return float(sp_stats.t.ppf(1.0 - (1.0 - ci_level) / 2.0, df))
    except ImportError:
        # Clean-room Cornish-Fisher / Abramowitz-Stegun approximation for 95% CI when scipy absent
        z = 1.959963984540054 if math.isclose(ci_level, 0.95, abs_tol=1e-6) else 1.96
        if df == 1:
            return 12.706204736432095 if math.isclose(ci_level, 0.95, abs_tol=1e-6) else z
        if df == 2:
            return 4.302652729911275 if math.isclose(ci_level, 0.95, abs_tol=1e-6) else z
        return z + (z**3 + z) / (4.0 * df) + (5.0 * z**5 + 16.0 * z**3 + 3.0 * z) / (96.0 * df**2)


def _compute_summary(
    arr: np.ndarray,
    *,
    summary: str = "mean_sd",
    ci_level: float = 0.95,
) -> tuple[float, float, float, str]:
    """Return ``(center, lower_bound, upper_bound, explicit_label)`` for 1D finite array."""

    key = str(summary).strip().casefold()
    if key == "sd":
        key = "mean_sd"
    elif key == "sem":
        key = "mean_sem"
    elif key in {"ci95", "ci"}:
        key = "mean_ci95"
    elif key == "iqr":
        key = "median_iqr"
    elif key == "range":
        key = "median_range"

    if key not in VALID_SUMMARY_METRICS:
        raise ValueError(
            f"Unsupported summary/error_type {summary!r}; expected one of {sorted(VALID_SUMMARY_METRICS)}"
        )
    if arr.size == 0:
        raise ValueError("Cannot compute summary on an empty group")

    label = _SUMMARY_LABELS[key]
    if key == "mean_ci95" and not math.isclose(ci_level, 0.95, abs_tol=1e-6):
        label = f"Mean ± {int(round(ci_level * 100))}% CI"

    if key == "mean_sd":
        center = float(np.mean(arr))
        spread = float(np.std(arr, ddof=1)) if arr.size >= 2 else 0.0
        return center, center - spread, center + spread, label
    if key == "mean_sem":
        center = float(np.mean(arr))
        spread = float(np.std(arr, ddof=1) / math.sqrt(arr.size)) if arr.size >= 2 else 0.0
        return center, center - spread, center + spread, label
    if key == "mean_ci95":
        center = float(np.mean(arr))
        if arr.size >= 2:
            sem = float(np.std(arr, ddof=1) / math.sqrt(arr.size))
            half = _t_critical_95(int(arr.size - 1), ci_level=ci_level) * sem
        else:
            half = 0.0
        return center, center - half, center + half, label
    if key == "median_iqr":
        q1, med, q3 = np.percentile(arr, [25.0, 50.0, 75.0])
        return float(med), float(q1), float(q3), label
    # median_range
    med = float(np.median(arr))
    return med, float(np.min(arr)), float(np.max(arr)), label


def _deterministic_point_offsets(
    values: np.ndarray,
    *,
    layout: str = "beeswarm",
    width: float = 0.5,
    seed: int = 0,
) -> np.ndarray:
    """Compute deterministic horizontal offsets in ``[-width/2, +width/2]``."""

    mode = str(layout).strip().casefold()
    if mode not in VALID_POINT_LAYOUTS:
        raise ValueError(f"Unsupported point layout {layout!r}; expected {sorted(VALID_POINT_LAYOUTS)}")
    n = int(values.size)
    if n == 0:
        return np.empty(0, dtype=np.float64)
    if n == 1:
        return np.zeros(1, dtype=np.float64)

    half_w = float(width) * 0.5
    if mode == "strip":
        return np.linspace(-half_w * 0.65, half_w * 0.65, n, dtype=np.float64)
    if mode == "jitter":
        rng = np.random.default_rng(int(seed))
        return rng.uniform(-half_w, half_w, size=n)

    # Clean-room deterministic beeswarm: bin sorted y-values and fan symmetrically from 0
    order = np.argsort(values, kind="mergesort")
    y_sorted = values[order]
    y_span = float(np.ptp(y_sorted))
    offsets_sorted = np.zeros(n, dtype=np.float64)
    if y_span <= 0.0:
        # All identical y: fan evenly across width
        offsets_sorted = np.linspace(-half_w, half_w, n, dtype=np.float64)
    else:
        n_bins = max(8, min(30, int(round(math.sqrt(n) * 3.0))))
        bin_height = y_span / float(n_bins)
        bin_idx = np.floor((y_sorted - y_sorted[0]) / max(bin_height, 1e-12)).astype(int)
        # First pass to find max occupancy for consistent step scaling
        unique_bins, counts = np.unique(bin_idx, return_counts=True)
        max_count = int(np.max(counts))
        step = (2.0 * half_w) / max(max_count, 2)
        for b in unique_bins:
            mask = np.where(bin_idx == b)[0]
            k = int(mask.size)
            if k == 1:
                offsets_sorted[mask[0]] = 0.0
            else:
                # Center-out alternating pattern: 0, -s, +s, -2s, +2s, ...
                local: list[float] = []
                if k % 2 == 1:
                    local.append(0.0)
                    for rank in range(1, k // 2 + 1):
                        local.extend([-rank * step, rank * step])
                else:
                    for rank in range(k // 2):
                        d = (rank + 0.5) * step
                        local.extend([-d, d])
                offsets_sorted[mask] = np.clip(local[:k], -half_w, half_w)

    offsets = np.empty(n, dtype=np.float64)
    offsets[order] = offsets_sorted
    return offsets


def _draw_errorbar_lines(
    ax: Axes,
    x: float,
    lo: float,
    hi: float,
    *,
    color: str,
    linewidth: float = 1.6,
    cap_half_width: float = 0.08,
    zorder: int = 5,
    label: str | None = None,
) -> list[Any]:
    """Draw a vertical error bar and optional horizontal caps using Line2D (keeps ax.collections pure)."""

    lines: list[Any] = []
    if math.isfinite(lo) and math.isfinite(hi) and hi > lo:
        (vln,) = ax.plot(
            [x, x],
            [lo, hi],
            color=color,
            linewidth=linewidth,
            solid_capstyle="butt",
            label=label,
            zorder=zorder,
        )
        lines.append(vln)
        if cap_half_width > 0.0:
            (c_lo,) = ax.plot(
                [x - cap_half_width, x + cap_half_width],
                [lo, lo],
                color=color,
                linewidth=linewidth,
                solid_capstyle="butt",
                zorder=zorder,
            )
            (c_hi,) = ax.plot(
                [x - cap_half_width, x + cap_half_width],
                [hi, hi],
                color=color,
                linewidth=linewidth,
                solid_capstyle="butt",
                zorder=zorder,
            )
            lines.extend([c_lo, c_hi])
    elif label is not None and math.isfinite(lo):
        hw = max(cap_half_width, 0.06)
        (ln,) = ax.plot(
            [x - hw, x + hw],
            [lo, lo],
            color=color,
            linewidth=linewidth,
            solid_capstyle="butt",
            label=label,
            zorder=zorder,
        )
        lines.append(ln)
    return lines


def _draw_summary_overlay(
    ax: Axes,
    positions: Sequence[float],
    arrays: Sequence[np.ndarray],
    *,
    summary: str,
    ci_level: float = 0.95,
    color: str = "#272727",
    capsize: float = 5.0,
    bar_half_width: float = 0.22,
    linewidth: float = 1.6,
    zorder: int = 5,
) -> tuple[str, list[dict[str, float]]]:
    summary_label = ""
    records: list[dict[str, float]] = []
    cap_hw = min(bar_half_width * 0.5, 0.11) if capsize > 0 else 0.0
    for idx, (pos, arr) in enumerate(zip(positions, arrays)):
        if arr.size == 0:
            continue
        center, lo, hi, lbl = _compute_summary(arr, summary=summary, ci_level=ci_level)
        summary_label = lbl
        records.append({"x": float(pos), "center": center, "lower": lo, "upper": hi, "n": int(arr.size)})
        ax.plot(
            [pos - bar_half_width, pos + bar_half_width],
            [center, center],
            color=color,
            linewidth=linewidth * 1.15,
            solid_capstyle="butt",
            zorder=zorder,
            label=lbl if idx == 0 else None,
        )
        _draw_errorbar_lines(
            ax,
            float(pos),
            lo,
            hi,
            color=color,
            linewidth=linewidth,
            cap_half_width=cap_hw,
            zorder=zorder,
        )
    return summary_label, records


# ---------------------------------------------------------------------------
# Feature #23: Column scatter / strip / beeswarm
# ---------------------------------------------------------------------------


def make_column_scatter(
    ax: Axes,
    groups: Mapping[str, Sequence[Any]] | Sequence[Any],
    values: Sequence[Any] | None = None,
    *,
    group_order: Sequence[str] | None = None,
    layout: str = "beeswarm",
    summary: str | None = "mean_sd",
    error: str | None = None,
    error_type: str | None = None,
    error_bar: str | None = None,
    uncertainty: str | None = None,
    ci_level: float = 0.95,
    show_points: bool = True,
    colors: Sequence[str] | None = None,
    point_size: float = 28.0,
    point_alpha: float = 0.78,
    width: float = 0.55,
    seed: int = 0,
    xlabel: str | None = None,
    ylabel: str | None = None,
    stats: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path | None = None,
    bracket_kwargs: Mapping[str, Any] | None = None,
    show_summary_label: bool = True,
) -> dict[str, Any]:
    """Render a column scatter / strip / deterministic beeswarm plot with explicit summary."""

    resolved_summary = _resolve_error_alias(
        summary, error=error, error_type=error_type, error_bar=error_bar, uncertainty=uncertainty
    )
    names, arrays, missing_map = _normalize_grouped_input(groups, values, group_order=group_order)
    color_list = _resolve_colors(colors)
    xs = np.arange(len(names), dtype=float)

    collections = []
    if show_points:
        for i, (x0, arr) in enumerate(zip(xs, arrays)):
            if arr.size == 0:
                continue
            offsets = _deterministic_point_offsets(arr, layout=layout, width=width, seed=seed + i)
            sc = ax.scatter(
                x0 + offsets,
                arr,
                s=point_size,
                alpha=point_alpha,
                color=color_list[i % len(color_list)],
                edgecolors="white",
                linewidths=0.4,
                zorder=3,
            )
            collections.append(sc)

    summary_label = None
    summary_records: list[dict[str, float]] = []
    if resolved_summary is not None:
        summary_label, summary_records = _draw_summary_overlay(
            ax, xs, arrays, summary=resolved_summary, ci_level=ci_level
        )

    ax.set_xticks(xs, names)
    ax.set_xlim(-0.6, len(names) - 0.4)
    if xlabel:
        ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)
    if show_summary_label and summary_label:
        ax.legend(frameon=False, loc="best")

    brackets: list[dict[str, Any]] = []
    if stats is not None:
        pos_map = {name: float(x0) for name, x0 in zip(names, xs)}
        brackets = add_stat_brackets(ax, stats, group_positions=pos_map, **dict(bracket_kwargs or {}))

    return {
        "groups": names,
        "positions": {name: float(x0) for name, x0 in zip(names, xs)},
        "summary_label": summary_label,
        "summaries": summary_records,
        "missing_n": missing_map,
        "collections": collections,
        "brackets": brackets,
    }


# ---------------------------------------------------------------------------
# Feature #24: Mean / median with explicit SD, SEM, IQR, or CI
# ---------------------------------------------------------------------------


_UNSET: Any = object()


def make_summary_errorbar(
    ax: Axes,
    groups: Mapping[str, Sequence[Any]] | Sequence[Any],
    values: Sequence[Any] | None = None,
    *,
    group_order: Sequence[str] | None = None,
    error_type: str | None = "sd",
    error: Any = _UNSET,
    error_bar: Any = _UNSET,
    uncertainty: Any = _UNSET,
    summary: Any = _UNSET,
    ci_level: float = 0.95,
    show_points: bool = False,
    layout: str = "beeswarm",
    colors: Sequence[str] | None = None,
    marker: str = "o",
    markersize: float = 7.0,
    capsize: float = 5.0,
    linewidth: float = 1.6,
    seed: int = 0,
    xlabel: str | None = None,
    ylabel: str | None = None,
    stats: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path | None = None,
    bracket_kwargs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Render group center ± explicit uncertainty interval (SD, SEM, IQR, or CI)."""

    explicit_aliases = [v for v in (error, error_bar, uncertainty, summary) if v is not _UNSET]
    if explicit_aliases:
        resolved_err = explicit_aliases[0]
    else:
        resolved_err = error_type
    if resolved_err is None or not str(resolved_err).strip():
        raise ValueError("error_type must be explicitly declared (e.g. 'sd', 'sem', 'ci95', 'iqr')")

    names, arrays, missing_map = _normalize_grouped_input(groups, values, group_order=group_order)
    color_list = _resolve_colors(colors)
    xs = np.arange(len(names), dtype=float)

    if show_points:
        for i, (x0, arr) in enumerate(zip(xs, arrays)):
            if arr.size == 0:
                continue
            offsets = _deterministic_point_offsets(arr, layout=layout, width=0.35, seed=seed + i)
            ax.scatter(
                x0 + offsets,
                arr,
                s=20.0,
                alpha=0.45,
                color=color_list[i % len(color_list)],
                edgecolors="none",
                zorder=2,
            )

    summary_label = ""
    records: list[dict[str, float]] = []
    cap_hw = 0.09 if capsize > 0 else 0.0
    for i, (x0, arr) in enumerate(zip(xs, arrays)):
        if arr.size == 0:
            continue
        center, lo, hi, lbl = _compute_summary(arr, summary=resolved_err, ci_level=ci_level)
        summary_label = lbl
        records.append({"x": float(x0), "center": center, "lower": lo, "upper": hi, "n": int(arr.size)})
        col = color_list[i % len(color_list)]
        _draw_errorbar_lines(
            ax,
            float(x0),
            lo,
            hi,
            color=col,
            linewidth=linewidth,
            cap_half_width=cap_hw,
            zorder=4,
        )
        ax.plot(
            [x0],
            [center],
            marker=marker,
            linestyle="none",
            color=col,
            markersize=markersize,
            zorder=5,
            label=lbl if i == 0 else None,
        )

    ax.set_xticks(xs, names)
    ax.set_xlim(-0.6, len(names) - 0.4)
    if xlabel:
        ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)
    if summary_label:
        ax.legend(frameon=False, loc="best")

    brackets: list[dict[str, Any]] = []
    if stats is not None:
        pos_map = {name: float(x0) for name, x0 in zip(names, xs)}
        brackets = add_stat_brackets(ax, stats, group_positions=pos_map, **dict(bracket_kwargs or {}))

    return {
        "groups": names,
        "positions": {name: float(x0) for name, x0 in zip(names, xs)},
        "summary_label": summary_label,
        "summaries": records,
        "missing_n": missing_map,
        "brackets": brackets,
    }


# ---------------------------------------------------------------------------
# Feature #25: Barplot with individual observations
# ---------------------------------------------------------------------------


def make_bar_with_points(
    ax: Axes,
    groups: Mapping[str, Sequence[Any]] | Sequence[Any],
    values: Sequence[Any] | None = None,
    *,
    group_order: Sequence[str] | None = None,
    error_type: str = "sd",
    error: str | None = None,
    error_bar: str | None = None,
    uncertainty: str | None = None,
    summary: str | None = None,
    ci_level: float = 0.95,
    zero_baseline: bool = True,
    show_points: bool = True,
    layout: str = "beeswarm",
    colors: Sequence[str] | None = None,
    bar_width: float = 0.58,
    bar_alpha: float = 0.72,
    edgecolor: str = "#272727",
    linewidth: float = 1.2,
    point_size: float = 24.0,
    point_color: str = "#272727",
    capsize: float = 4.5,
    seed: int = 0,
    xlabel: str | None = None,
    ylabel: str | None = None,
    stats: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path | None = None,
    bracket_kwargs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Render bars with explicit uncertainty error bars and deterministic raw observations."""

    resolved_err = _resolve_error_alias(
        error_type, error=error, error_bar=error_bar, uncertainty=uncertainty, summary=summary
    )
    if resolved_err is None or not str(resolved_err).strip():
        raise ValueError("error_type must be explicitly declared (e.g. 'sd', 'sem', 'ci95', 'iqr')")

    names, arrays, missing_map = _normalize_grouped_input(groups, values, group_order=group_order)
    color_list = _resolve_colors(colors)
    xs = np.arange(len(names), dtype=float)

    centers: list[float] = []
    bounds: list[tuple[float, float]] = []
    summary_label = ""
    records: list[dict[str, float]] = []

    for i, (x0, arr) in enumerate(zip(xs, arrays)):
        center, lo, hi, lbl = _compute_summary(arr, summary=resolved_err, ci_level=ci_level)
        summary_label = lbl
        centers.append(center)
        bounds.append((lo, hi))
        records.append({"x": float(x0), "center": center, "lower": lo, "upper": hi, "n": int(arr.size)})

    bar_colors = [color_list[i % len(color_list)] for i in range(len(names))]
    bars = ax.bar(
        xs,
        centers,
        width=bar_width,
        color=bar_colors,
        alpha=bar_alpha,
        edgecolor=edgecolor,
        linewidth=linewidth,
        zorder=2,
    )
    cap_hw = min(bar_width * 0.18, 0.11) if capsize > 0 else 0.0
    for i, (x0, (lo, hi)) in enumerate(zip(xs, bounds)):
        _draw_errorbar_lines(
            ax,
            float(x0),
            lo,
            hi,
            color=edgecolor,
            linewidth=linewidth,
            cap_half_width=cap_hw,
            zorder=4,
            label=summary_label if i == 0 else None,
        )

    if show_points:
        for i, (x0, arr) in enumerate(zip(xs, arrays)):
            offsets = _deterministic_point_offsets(arr, layout=layout, width=bar_width * 0.68, seed=seed + i)
            ax.scatter(
                x0 + offsets,
                arr,
                s=point_size,
                color=point_color,
                alpha=0.78,
                edgecolors="white",
                linewidths=0.4,
                zorder=5,
            )

    ax.set_xticks(xs, names)
    ax.set_xlim(-0.6, len(names) - 0.4)
    if zero_baseline:
        y_lo, y_hi = ax.get_ylim()
        if y_lo > 0.0:
            ax.set_ylim(0.0, y_hi)
        elif y_hi < 0.0:
            ax.set_ylim(y_lo, 0.0)
        ax.axhline(0.0, color=edgecolor, linewidth=0.8, zorder=1)
    if xlabel:
        ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)
    if summary_label:
        ax.legend(frameon=False, loc="best")

    brackets: list[dict[str, Any]] = []
    if stats is not None:
        pos_map = {name: float(x0) for name, x0 in zip(names, xs)}
        brackets = add_stat_brackets(ax, stats, group_positions=pos_map, **dict(bracket_kwargs or {}))

    return {
        "groups": names,
        "positions": {name: float(x0) for name, x0 in zip(names, xs)},
        "summary_label": summary_label,
        "summaries": records,
        "missing_n": missing_map,
        "bars": bars,
        "brackets": brackets,
    }


# ---------------------------------------------------------------------------
# Feature #26: Boxplot & Violin with deterministic raw points
# ---------------------------------------------------------------------------


def make_box_plot(
    ax: Axes,
    groups: Mapping[str, Sequence[Any]] | Sequence[Any],
    values: Sequence[Any] | None = None,
    *,
    group_order: Sequence[str] | None = None,
    show_points: bool = True,
    layout: str = "beeswarm",
    colors: Sequence[str] | None = None,
    width: float = 0.52,
    point_size: float = 24.0,
    point_alpha: float = 0.68,
    seed: int = 0,
    xlabel: str | None = None,
    ylabel: str | None = None,
    stats: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path | None = None,
    bracket_kwargs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Render a boxplot with deterministic raw-observation overlay and optional brackets."""

    names, arrays, missing_map = _normalize_grouped_input(groups, values, group_order=group_order)
    if any(arr.size == 0 for arr in arrays):
        raise ValueError("box plot requires at least one finite observation per group")
    color_list = _resolve_colors(colors)
    xs = np.arange(1, len(names) + 1, dtype=float)

    box = ax.boxplot(
        [arr.tolist() for arr in arrays],
        positions=xs,
        widths=width,
        patch_artist=True,
        showfliers=not show_points,
    )
    for i, patch in enumerate(box["boxes"]):
        col = color_list[i % len(color_list)]
        patch.set(facecolor="white", edgecolor=col, linewidth=1.5)
    for i, med in enumerate(box["medians"]):
        med.set(color=color_list[i % len(color_list)], linewidth=1.8)
    for key in ("whiskers", "caps"):
        for idx, artist in enumerate(box[key]):
            col = color_list[(idx // 2) % len(color_list)]
            artist.set(color=col, linewidth=1.3)

    if show_points:
        for i, (x0, arr) in enumerate(zip(xs, arrays)):
            offsets = _deterministic_point_offsets(arr, layout=layout, width=width * 0.55, seed=seed + i)
            ax.scatter(
                x0 + offsets,
                arr,
                s=point_size,
                alpha=point_alpha,
                color=color_list[i % len(color_list)],
                edgecolors="white",
                linewidths=0.35,
                zorder=4,
            )

    ax.set_xticks(xs, names)
    if xlabel:
        ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)

    brackets: list[dict[str, Any]] = []
    if stats is not None:
        pos_map = {name: float(x0) for name, x0 in zip(names, xs)}
        brackets = add_stat_brackets(ax, stats, group_positions=pos_map, **dict(bracket_kwargs or {}))

    return {
        "groups": names,
        "positions": {name: float(x0) for name, x0 in zip(names, xs)},
        "missing_n": missing_map,
        "boxplot": box,
        "brackets": brackets,
    }


def make_violin_plot(
    ax: Axes,
    groups: Mapping[str, Sequence[Any]] | Sequence[Any],
    values: Sequence[Any] | None = None,
    *,
    group_order: Sequence[str] | None = None,
    show_points: bool = True,
    show_inner_box: bool = True,
    layout: str = "beeswarm",
    colors: Sequence[str] | None = None,
    width: float = 0.62,
    point_size: float = 20.0,
    point_alpha: float = 0.65,
    seed: int = 0,
    xlabel: str | None = None,
    ylabel: str | None = None,
    stats: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path | None = None,
    bracket_kwargs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Render a violin plot with inner median/IQR and deterministic raw points (requires n >= 2)."""

    names, arrays, missing_map = _normalize_grouped_input(groups, values, group_order=group_order)
    if any(arr.size < 2 for arr in arrays):
        raise ValueError("violin distribution requires at least two observations per group")
    color_list = _resolve_colors(colors)
    xs = np.arange(1, len(names) + 1, dtype=float)

    # Guard constant-valued groups so matplotlib gaussian_kde does not fail with singular matrix
    violin_inputs: list[np.ndarray] = []
    for arr in arrays:
        if float(np.ptp(arr)) == 0.0:
            eps = max(1e-6, abs(float(arr[0])) * 1e-6)
            perturbed = arr.copy()
            perturbed[0] -= eps
            perturbed[-1] += eps
            violin_inputs.append(perturbed)
        else:
            violin_inputs.append(arr)

    violin = ax.violinplot(
        violin_inputs,
        positions=xs,
        widths=width,
        showmeans=False,
        showmedians=False,
        showextrema=False,
    )
    # Convert PolyCollections to Polygon patches so ax.collections holds only raw scatter points
    polygon_bodies: list[Polygon] = []
    for i, body in enumerate(violin["bodies"]):
        col = color_list[i % len(color_list)]
        paths = body.get_paths()
        if paths:
            poly = Polygon(
                paths[0].vertices,
                closed=True,
                facecolor=col,
                edgecolor=col,
                alpha=0.32,
                linewidth=1.1,
                zorder=2,
            )
            ax.add_patch(poly)
            polygon_bodies.append(poly)
        body.remove()
    violin["bodies"] = polygon_bodies

    if show_inner_box:
        for x0, arr in zip(xs, arrays):
            q1, med, q3 = np.percentile(arr, [25.0, 50.0, 75.0])
            ax.plot(
                [x0, x0],
                [q1, q3],
                color=PALETTE["gray_deep"],
                linewidth=3.2,
                solid_capstyle="round",
                zorder=4,
            )
            ax.plot(
                [x0],
                [med],
                marker="o",
                linestyle="none",
                markersize=5.2,
                markerfacecolor="white",
                markeredgecolor=PALETTE["gray_deep"],
                markeredgewidth=1.2,
                zorder=5,
            )
    else:
        for x0, arr in zip(xs, arrays):
            lo_v, med, hi_v = float(np.min(arr)), float(np.median(arr)), float(np.max(arr))
            ax.plot([x0, x0], [lo_v, hi_v], color=PALETTE["gray_deep"], linewidth=1.2, zorder=4)
            ax.plot(
                [x0 - width * 0.16, x0 + width * 0.16],
                [med, med],
                color=PALETTE["gray_deep"],
                linewidth=1.6,
                zorder=5,
            )

    if show_points:
        for i, (x0, arr) in enumerate(zip(xs, arrays)):
            offsets = _deterministic_point_offsets(arr, layout=layout, width=width * 0.45, seed=seed + i)
            ax.scatter(
                x0 + offsets,
                arr,
                s=point_size,
                alpha=point_alpha,
                color=color_list[i % len(color_list)],
                edgecolors="white",
                linewidths=0.35,
                zorder=3,
            )

    ax.autoscale_view()
    ax.set_xlim(0.4, len(names) + 0.6)
    ax.set_xticks(xs, names)
    if xlabel:
        ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)

    brackets: list[dict[str, Any]] = []
    if stats is not None:
        pos_map = {name: float(x0) for name, x0 in zip(names, xs)}
        brackets = add_stat_brackets(ax, stats, group_positions=pos_map, **dict(bracket_kwargs or {}))

    return {
        "groups": names,
        "positions": {name: float(x0) for name, x0 in zip(names, xs)},
        "missing_n": missing_map,
        "violin": violin,
        "brackets": brackets,
    }


# ---------------------------------------------------------------------------
# Feature #27: Paired dot plot (upgraded paired-change)
# ---------------------------------------------------------------------------


def make_paired_plot(
    ax: Axes,
    subjects: Sequence[Any] | Mapping[str, Sequence[Any]],
    states: Sequence[Any] | None = None,
    values: Sequence[Any] | None = None,
    *,
    labels: Sequence[str] | None = None,
    state_order: Sequence[str] | None = None,
    groups: Sequence[Any] | None = None,
    colors: Sequence[str] | None = None,
    highlight_direction: bool = False,
    show_summary: bool = False,
    summary: str = "median_iqr",
    error: str | None = None,
    error_type: str | None = None,
    error_bar: str | None = None,
    uncertainty: str | None = None,
    ci_level: float = 0.95,
    point_size: float = 34.0,
    line_alpha: float = 0.6,
    xlabel: str | None = None,
    ylabel: str | None = None,
    stats: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path | None = None,
    bracket_kwargs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Render within-subject paired trajectories without fabricating missing observations.

    Accepts:
    - long-form ``(subjects, states, values)``;
    - wide-form 2-condition sequences ``(pre_values, post_values, labels=("Pre", "Post"))``;
    - a mapping ``{state: equal_length_values}``;
    - tidy row dicts ``[{"subject": ..., "state": ..., "value": ...}]``.
    """

    resolved_summary = _resolve_error_alias(
        summary, error=error, error_type=error_type, error_bar=error_bar, uncertainty=uncertainty
    ) or "median_iqr"

    inferred_state_order = list(state_order) if state_order is not None else None
    grp_list_input: list[str] | None = None

    if states is None and values is None:
        if isinstance(subjects, Mapping):
            if not subjects:
                raise ValueError("paired plot mapping must not be empty")
            state_keys = [str(k) for k in (inferred_state_order or list(subjects.keys()))]
            cols = [list(subjects[k]) for k in state_keys]
            lengths = {len(c) for c in cols}
            if len(lengths) != 1 or next(iter(lengths)) == 0:
                raise ValueError("All paired condition sequences in mapping must have equal non-zero length")
            n_subj = len(cols[0])
            subj_list = [f"S{i + 1}" for i in range(n_subj) for _ in state_keys]
            state_list = [sk for _ in range(n_subj) for sk in state_keys]
            val_list = [cols[j][i] for i in range(n_subj) for j in range(len(state_keys))]
            if inferred_state_order is None:
                inferred_state_order = state_keys
        elif _is_tidy_rows(subjects):
            rows = list(subjects)
            subj_key = _pick_row_key(
                rows[0], ("subject", "id", "patient", "sample", "donor", "pair"), label="subject"
            )
            state_key = _pick_row_key(
                rows[0],
                ("state", "condition", "timepoint", "time", "visit", "group"),
                label="state",
                exclude=(subj_key,),
            )
            val_key = _pick_row_key(
                rows[0],
                ("value", "y", "response", "measurement", "score"),
                label="value",
                exclude=(subj_key, state_key),
            )
            grp_key = _find_optional_row_key(
                rows[0], ("group", "arm", "cohort", "treatment"), exclude=(subj_key, state_key, val_key)
            )
            subj_list = [str(row[subj_key]) for row in rows]
            state_list = [str(row[state_key]) for row in rows]
            val_list = [row[val_key] for row in rows]
            if groups is None and grp_key is not None and any(row.get(grp_key) not in (None, "") for row in rows):
                grp_list_input = [str(row[grp_key]) for row in rows]
        else:
            raise ValueError(
                "make_paired_plot requires (subjects, states, values), (pre, post), a mapping, or tidy rows"
            )
    elif values is None:
        # Wide-form 2-condition paired sequences: make_paired_plot(ax, pre, post, labels=("pre", "post"))
        if isinstance(subjects, (str, bytes)) or isinstance(states, (str, bytes)):
            raise TypeError("Paired pre/post inputs must be sequences of numeric values")
        pre_vals = list(subjects)
        post_vals = list(states)  # type: ignore[arg-type]
        if len(pre_vals) != len(post_vals) or not pre_vals:
            raise ValueError("Paired pre and post sequences must be non-empty and have equal length")
        if labels is not None:
            pair_labels = [str(lb) for lb in labels]
        elif inferred_state_order is not None:
            pair_labels = [str(lb) for lb in inferred_state_order]
        else:
            pair_labels = ["Pre", "Post"]
        if len(pair_labels) != 2:
            raise ValueError(f"Paired (pre, post) mode requires exactly 2 labels, got {pair_labels!r}")
        subj_list = [f"S{i + 1}" for i in range(len(pre_vals)) for _ in range(2)]
        state_list = [pair_labels[0] if k == 0 else pair_labels[1] for _ in range(len(pre_vals)) for k in (0, 1)]
        val_list = [v for pair in zip(pre_vals, post_vals) for v in pair]
        inferred_state_order = pair_labels
    else:
        subj_list = [str(s) for s in subjects]
        state_list = [str(s) for s in states]  # type: ignore[union-attr]
        val_list = list(values)

    if not (len(subj_list) == len(state_list) == len(val_list)):
        raise ValueError("subjects, states, and values must have equal length")
    if not subj_list:
        raise ValueError("paired plot requires at least one observation")

    if groups is not None:
        grp_list: list[str] | None = [str(g) for g in groups]
    else:
        grp_list = grp_list_input
    if grp_list is not None and len(grp_list) != len(subj_list):
        raise ValueError("groups length must match subjects length")

    ordered_states = [str(s) for s in (inferred_state_order or list(dict.fromkeys(state_list)))]
    state_idx = {state: i for i, state in enumerate(ordered_states)}
    color_list = _resolve_colors(colors)

    by_subject: dict[str, list[tuple[int, float]]] = defaultdict(list)
    subject_group: dict[str, str] = {}
    state_buckets: dict[int, list[float]] = defaultdict(list)
    missing_n = 0

    for idx, (subj, st_name, raw_v) in enumerate(zip(subj_list, state_list, val_list)):
        if st_name not in state_idx:
            continue
        arr_v, miss = _clean_1d_finite([raw_v], name="value")
        if miss > 0:
            missing_n += 1
            continue
        v = float(arr_v[0])
        si = state_idx[st_name]
        by_subject[subj].append((si, v))
        state_buckets[si].append(v)
        if grp_list is not None:
            subject_group[subj] = grp_list[idx]

    group_names = list(dict.fromkeys(subject_group.values())) if grp_list is not None else []
    group_color = {g: color_list[i % len(color_list)] for i, g in enumerate(group_names)}
    seen_legend_labels: set[str] = set()

    complete_subjects: list[str] = []
    incomplete_subjects: list[str] = []

    for subj, pts in by_subject.items():
        pts_sorted = sorted(pts, key=lambda item: item[0])
        observed_states = {p[0] for p in pts_sorted}
        if len(observed_states) == len(ordered_states):
            complete_subjects.append(subj)
        else:
            incomplete_subjects.append(subj)

        xs_s = [p[0] for p in pts_sorted]
        ys_s = [p[1] for p in pts_sorted]

        label = None
        if grp_list is not None:
            gname = subject_group[subj]
            col = group_color[gname]
            if gname not in seen_legend_labels:
                label = gname
                seen_legend_labels.add(gname)
        elif highlight_direction and len(ys_s) >= 2:
            if ys_s[-1] > ys_s[0]:
                col = PALETTE["red_strong"]
                lbl = "Increase"
            elif ys_s[-1] < ys_s[0]:
                col = PALETTE["blue_main"]
                lbl = "Decrease"
            else:
                col = PALETTE["gray_mid"]
                lbl = "No change"
            if lbl not in seen_legend_labels:
                label = lbl
                seen_legend_labels.add(lbl)
        else:
            col = PALETTE["blue_main"]

        ax.plot(
            xs_s,
            ys_s,
            marker="o",
            markersize=math.sqrt(point_size),
            alpha=line_alpha,
            color=col,
            linewidth=1.3,
            label=label,
            zorder=3,
        )

    summary_label = None
    if show_summary:
        pos_s = [float(i) for i in range(len(ordered_states))]
        arrs_s = [np.asarray(state_buckets[i], dtype=float) for i in range(len(ordered_states))]
        summary_label, _ = _draw_summary_overlay(
            ax, pos_s, arrs_s, summary=resolved_summary, ci_level=ci_level, color=PALETTE["gray_deep"], zorder=5
        )

    xs = np.arange(len(ordered_states), dtype=float)
    ax.set_xticks(xs, ordered_states)
    ax.set_xlim(-0.45, len(ordered_states) - 0.55)
    if xlabel:
        ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)
    if seen_legend_labels or summary_label:
        ax.legend(frameon=False, loc="best")

    brackets: list[dict[str, Any]] = []
    if stats is not None:
        pos_map = {state: float(i) for i, state in enumerate(ordered_states)}
        brackets = add_stat_brackets(ax, stats, group_positions=pos_map, **dict(bracket_kwargs or {}))

    return {
        "states": ordered_states,
        "positions": {state: float(i) for i, state in enumerate(ordered_states)},
        "n_subjects": len(by_subject),
        "complete_subjects": complete_subjects,
        "incomplete_subjects": incomplete_subjects,
        "missing_n": missing_n,
        "summary_label": summary_label,
        "brackets": brackets,
    }


# ---------------------------------------------------------------------------
# Feature #28: Grouped scatter plot (group x subgroup)
# ---------------------------------------------------------------------------


def make_grouped_scatter(
    ax: Axes,
    groups: Mapping[str, Mapping[str, Sequence[Any]]] | Sequence[Any],
    subgroups: Sequence[Any] | None = None,
    values: Sequence[Any] | None = None,
    *,
    group_order: Sequence[str] | None = None,
    subgroup_order: Sequence[str] | None = None,
    layout: str = "beeswarm",
    summary: str | None = "mean_sd",
    error: str | None = None,
    error_type: str | None = None,
    error_bar: str | None = None,
    uncertainty: str | None = None,
    ci_level: float = 0.95,
    colors: Sequence[str] | None = None,
    point_size: float = 24.0,
    point_alpha: float = 0.78,
    group_width: float = 0.74,
    seed: int = 0,
    xlabel: str | None = None,
    ylabel: str | None = None,
    stats: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path | None = None,
    bracket_kwargs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Render a multi-factor dodged scatter plot (group x subgroup) with explicit summary.

    Accepts ``(groups, subgroups, values)``, nested ``{group: {subgroup: values}}``,
    or tidy row dicts ``[{"group": ..., "subgroup": ..., "value": ...}]``.
    """

    resolved_summary = _resolve_error_alias(
        summary, error=error, error_type=error_type, error_bar=error_bar, uncertainty=uncertainty
    )

    if subgroups is None and values is None:
        if isinstance(groups, Mapping):
            g_list: list[str] = []
            sg_list: list[str] = []
            v_list: list[Any] = []
            for g_k, sub_map in groups.items():
                if not isinstance(sub_map, Mapping):
                    raise ValueError(
                        f"Nested grouped scatter mapping expects dict[subgroup, values] under {g_k!r}"
                    )
                for sg_k, seq in sub_map.items():
                    for val in seq:
                        g_list.append(str(g_k))
                        sg_list.append(str(sg_k))
                        v_list.append(val)
        elif _is_tidy_rows(groups):
            rows = list(groups)
            g_key = _pick_row_key(rows[0], ("group", "factor", "condition", "x"), label="group")
            sg_key = _pick_row_key(
                rows[0],
                ("subgroup", "hue", "treatment", "subcondition", "arm", "series"),
                label="subgroup",
                exclude=(g_key,),
            )
            v_key = _pick_row_key(
                rows[0],
                ("value", "y", "response", "measurement", "score"),
                label="value",
                exclude=(g_key, sg_key),
            )
            g_list = [str(row[g_key]) for row in rows]
            sg_list = [str(row[sg_key]) for row in rows]
            v_list = [row[v_key] for row in rows]
        else:
            raise ValueError(
                "make_grouped_scatter requires (groups, subgroups, values), nested dict, or tidy rows"
            )
    else:
        if subgroups is None or values is None:
            raise ValueError("subgroups and values are required when groups is a sequence of labels")
        g_list = [str(g) for g in groups]
        sg_list = [str(s) for s in subgroups]
        v_list = list(values)

    if not (len(g_list) == len(sg_list) == len(v_list)):
        raise ValueError("groups, subgroups, and values must have equal length")
    if not g_list:
        raise ValueError("grouped scatter requires non-empty data")

    ordered_g = [str(g) for g in (group_order or list(dict.fromkeys(g_list)))]
    ordered_sg = [str(s) for s in (subgroup_order or list(dict.fromkeys(sg_list)))]
    color_list = _resolve_colors(colors)

    cells: dict[tuple[str, str], list[Any]] = defaultdict(list)
    for g, sg, v in zip(g_list, sg_list, v_list):
        cells[(g, sg)].append(v)

    n_sg = len(ordered_sg)
    slot_w = group_width / max(n_sg, 1)
    positions: dict[str, float] = {}
    summary_label = None
    seen_sg: set[str] = set()

    for g_idx, g_name in enumerate(ordered_g):
        for sg_idx, sg_name in enumerate(ordered_sg):
            center_x = float(g_idx) + (sg_idx - (n_sg - 1) / 2.0) * slot_w
            positions[f"{g_name}:{sg_name}"] = center_x
            raw_vals = cells.get((g_name, sg_name), [])
            arr, _ = _clean_1d_finite(raw_vals, name=f"values[{g_name}:{sg_name}]")
            if arr.size == 0:
                continue
            col = color_list[sg_idx % len(color_list)]
            offsets = _deterministic_point_offsets(
                arr, layout=layout, width=slot_w * 0.72, seed=seed + g_idx * 17 + sg_idx
            )
            lbl = sg_name if sg_name not in seen_sg else None
            seen_sg.add(sg_name)
            ax.scatter(
                center_x + offsets,
                arr,
                s=point_size,
                alpha=point_alpha,
                color=col,
                edgecolors="white",
                linewidths=0.35,
                label=lbl,
                zorder=3,
            )
            if resolved_summary is not None:
                c_val, lo, hi, s_lbl = _compute_summary(arr, summary=resolved_summary, ci_level=ci_level)
                summary_label = s_lbl
                ax.plot(
                    [center_x - slot_w * 0.3, center_x + slot_w * 0.3],
                    [c_val, c_val],
                    color=PALETTE["gray_deep"],
                    linewidth=1.5,
                    solid_capstyle="butt",
                    zorder=5,
                )
                _draw_errorbar_lines(
                    ax,
                    center_x,
                    lo,
                    hi,
                    color=PALETTE["gray_deep"],
                    linewidth=1.2,
                    cap_half_width=slot_w * 0.16,
                    zorder=5,
                )

    ax.set_xticks(np.arange(len(ordered_g), dtype=float), ordered_g)
    ax.set_xlim(-0.6, len(ordered_g) - 0.4)
    if xlabel:
        ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)
    ax.legend(frameon=False, title=summary_label, loc="best")

    brackets: list[dict[str, Any]] = []
    if stats is not None:
        all_pos = {**{g: float(i) for i, g in enumerate(ordered_g)}, **positions}
        brackets = add_stat_brackets(ax, stats, group_positions=all_pos, **dict(bracket_kwargs or {}))

    return {
        "groups": ordered_g,
        "subgroups": ordered_sg,
        "positions": positions,
        "summary_label": summary_label,
        "brackets": brackets,
    }


# ---------------------------------------------------------------------------
# Feature #29: SuperPlot — nested biological & technical replicates
# ---------------------------------------------------------------------------


def make_superplot(
    ax: Axes,
    groups: Mapping[str, Mapping[str, Sequence[Any]]] | Sequence[Any],
    values: Sequence[Any] | None = None,
    replicates: Sequence[Any] | None = None,
    *,
    group_order: Sequence[str] | None = None,
    replicate_order: Sequence[str] | None = None,
    summary: str = "mean_sd",
    error: str | None = None,
    error_type: str | None = None,
    error_bar: str | None = None,
    uncertainty: str | None = None,
    ci_level: float = 0.95,
    replicate_summary: str = "mean",
    replicate_colors: Sequence[str] | None = None,
    replicate_markers: Sequence[str] | None = None,
    tech_size: float = 18.0,
    tech_alpha: float = 0.42,
    bio_size: float = 78.0,
    width: float = 0.56,
    seed: int = 0,
    xlabel: str | None = None,
    ylabel: str | None = None,
    stats: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path | None = None,
    bracket_kwargs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Render a SuperPlot (Lord et al., JCB 2020) separating biological & technical replicates.

    Technical replicates are plotted transparently colored/shaped by biological
    replicate; biological-replicate summaries are drawn as prominent opaque
    markers; grand summary and error bars are computed **strictly across
    biological-replicate summaries (N)**, never pooled technical counts (n).

    Accepts ``(groups, values, replicates)``, tidy row dicts
    ``[{"group": ..., "replicate": ..., "value": ...}]``, or nested
    ``{group: {replicate: values}}``.
    """

    resolved_summary = _resolve_error_alias(
        summary, error=error, error_type=error_type, error_bar=error_bar, uncertainty=uncertainty
    ) or "mean_sd"

    if values is None and replicates is None:
        if isinstance(groups, Mapping):
            g_list: list[str] = []
            v_list: list[Any] = []
            r_list: list[str] = []
            for g_k, rep_map in groups.items():
                if not isinstance(rep_map, Mapping):
                    raise ValueError(
                        f"Nested SuperPlot mapping expects dict[replicate, values] under {g_k!r}"
                    )
                for r_k, seq in rep_map.items():
                    for val in seq:
                        g_list.append(str(g_k))
                        r_list.append(str(r_k))
                        v_list.append(val)
        elif _is_tidy_rows(groups):
            rows = list(groups)
            g_key = _pick_row_key(rows[0], ("group", "condition", "treatment", "arm"), label="group")
            r_key = _pick_row_key(
                rows[0],
                ("replicate", "bio_rep", "biological_replicate", "rep", "experiment", "donor", "batch"),
                label="replicate",
                exclude=(g_key,),
            )
            v_key = _pick_row_key(
                rows[0],
                ("value", "y", "response", "measurement", "score"),
                label="value",
                exclude=(g_key, r_key),
            )
            g_list = [str(row[g_key]) for row in rows]
            r_list = [str(row[r_key]) for row in rows]
            v_list = [row[v_key] for row in rows]
        else:
            raise ValueError(
                "make_superplot requires (groups, values, replicates), tidy rows, or nested dict"
            )
    else:
        if values is None or replicates is None:
            raise ValueError("values and replicates are required when groups is a sequence of labels")
        g_list = [str(g) for g in groups]
        v_list = list(values)
        r_list = [str(r) for r in replicates]

    if not (len(g_list) == len(v_list) == len(r_list)):
        raise ValueError("groups, values, and replicates must have equal length")
    if not g_list:
        raise ValueError("SuperPlot requires non-empty data")
    rep_stat = str(replicate_summary).strip().casefold()
    if rep_stat not in {"mean", "median"}:
        raise ValueError(f"replicate_summary must be 'mean' or 'median', got {replicate_summary!r}")

    ordered_g = [str(g) for g in (group_order or list(dict.fromkeys(g_list)))]
    ordered_r = [str(r) for r in (replicate_order or list(dict.fromkeys(r_list)))]
    rep_colors = _resolve_colors(replicate_colors)
    rep_markers = list(replicate_markers or _REPLICATE_MARKERS)

    nested: dict[tuple[str, str], list[Any]] = defaultdict(list)
    for g, r, v in zip(g_list, r_list, v_list):
        nested[(g, r)].append(v)

    xs = np.arange(len(ordered_g), dtype=float)
    bio_means: dict[str, dict[str, float]] = {g: {} for g in ordered_g}
    n_bio_per_group: dict[str, int] = {}
    n_tech_per_group: dict[str, int] = {}
    bio_arrays_for_grand: list[np.ndarray] = []
    seen_reps: set[str] = set()

    for g_idx, g_name in enumerate(ordered_g):
        x0 = xs[g_idx]
        # Collect all finite technical points for unified beeswarm across the column
        tech_vals_all: list[float] = []
        tech_reps_all: list[str] = []
        group_bio_vals: list[float] = []

        for r_name in ordered_r:
            raw_cell = nested.get((g_name, r_name), [])
            if not raw_cell:
                continue
            arr, _ = _clean_1d_finite(raw_cell, name=f"values[{g_name}:{r_name}]")
            if arr.size == 0:
                continue
            tech_vals_all.extend(arr.tolist())
            tech_reps_all.extend([r_name] * int(arr.size))
            rep_center = float(np.mean(arr)) if rep_stat == "mean" else float(np.median(arr))
            bio_means[g_name][r_name] = rep_center
            group_bio_vals.append(rep_center)

        n_bio_per_group[g_name] = len(group_bio_vals)
        n_tech_per_group[g_name] = len(tech_vals_all)
        bio_arr = np.asarray(group_bio_vals, dtype=np.float64)
        bio_arrays_for_grand.append(bio_arr)

        if tech_vals_all:
            tech_arr = np.asarray(tech_vals_all, dtype=np.float64)
            offsets = _deterministic_point_offsets(tech_arr, layout="beeswarm", width=width, seed=seed + g_idx)
            for r_idx, r_name in enumerate(ordered_r):
                mask = np.array([tr == r_name for tr in tech_reps_all], dtype=bool)
                if not np.any(mask):
                    continue
                col = rep_colors[r_idx % len(rep_colors)]
                mk = rep_markers[r_idx % len(rep_markers)]
                ax.scatter(
                    x0 + offsets[mask],
                    tech_arr[mask],
                    s=tech_size,
                    alpha=tech_alpha,
                    color=col,
                    marker=mk,
                    edgecolors="none",
                    zorder=2,
                )

        # Plot biological-replicate means prominently
        bio_rep_names = list(bio_means[g_name].keys())
        bio_offsets = (
            np.linspace(-width * 0.22, width * 0.22, len(bio_rep_names))
            if len(bio_rep_names) > 1
            else np.zeros(len(bio_rep_names))
        )
        for offset_b, r_name in zip(bio_offsets, bio_rep_names):
            r_idx = ordered_r.index(r_name)
            col = rep_colors[r_idx % len(rep_colors)]
            mk = rep_markers[r_idx % len(rep_markers)]
            lbl = r_name if r_name not in seen_reps else None
            seen_reps.add(r_name)
            ax.scatter(
                [x0 + float(offset_b)],
                [bio_means[g_name][r_name]],
                s=bio_size,
                color=col,
                marker=mk,
                edgecolors="black",
                linewidths=1.0,
                label=lbl,
                zorder=5,
            )

    # Grand summary STRICTLY over biological-replicate summaries (N), never technical points
    summary_label, grand_records = _draw_summary_overlay(
        ax,
        xs,
        bio_arrays_for_grand,
        summary=resolved_summary,
        ci_level=ci_level,
        color=PALETTE["gray_deep"],
        bar_half_width=0.25,
        linewidth=1.8,
        zorder=6,
    )

    rec_by_x = {round(float(r["x"]), 6): r for r in grand_records}
    summary_by_group: dict[str, dict[str, Any]] = {}
    for g_idx, (g_name, bio_arr) in enumerate(zip(ordered_g, bio_arrays_for_grand)):
        rec = rec_by_x.get(round(float(xs[g_idx]), 6))
        mean_v = float(np.mean(bio_arr)) if bio_arr.size > 0 else float("nan")
        sd_v = float(np.std(bio_arr, ddof=1)) if bio_arr.size >= 2 else 0.0
        sem_v = sd_v / math.sqrt(bio_arr.size) if bio_arr.size >= 2 else 0.0
        med_v = float(np.median(bio_arr)) if bio_arr.size > 0 else float("nan")
        summary_by_group[g_name] = {
            "group": g_name,
            "n_bio": n_bio_per_group[g_name],
            "n": n_bio_per_group[g_name],
            "n_tech": n_tech_per_group[g_name],
            "mean": mean_v,
            "sd": sd_v,
            "sem": sem_v,
            "median": med_v,
            "center": rec["center"] if rec else mean_v,
            "lower": rec["lower"] if rec else mean_v,
            "upper": rec["upper"] if rec else mean_v,
        }

    ax.set_xticks(xs, ordered_g)
    ax.set_xlim(-0.6, len(ordered_g) - 0.4)
    if xlabel:
        ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)
    ax.legend(frameon=False, title=f"Replicates ({summary_label} across bio N)", loc="best")

    brackets: list[dict[str, Any]] = []
    if stats is not None:
        pos_map = {name: float(x0) for name, x0 in zip(ordered_g, xs)}
        brackets = add_stat_brackets(ax, stats, group_positions=pos_map, **dict(bracket_kwargs or {}))

    return {
        "groups": ordered_g,
        "replicates": ordered_r,
        "positions": {name: float(x0) for name, x0 in zip(ordered_g, xs)},
        "bio_means": bio_means,
        "n_bio_per_group": n_bio_per_group,
        "n_tech_per_group": n_tech_per_group,
        "grand_summaries": grand_records,
        "summary": summary_by_group,
        "summary_label": summary_label,
        "brackets": brackets,
    }


# ---------------------------------------------------------------------------
# Feature #30: Estimation plot (Gardner-Altman / Cumming) — Fignimble-safe
# ---------------------------------------------------------------------------


def make_estimation_plot(
    target: AxesTarget,
    groups: Mapping[str, Sequence[Any]] | Sequence[Any],
    values: Sequence[Any] | None = None,
    *,
    group_order: Sequence[str] | None = None,
    control: str | None = None,
    effect: str = "mean_difference",
    ci_level: float = 0.95,
    seed: int = 0,
    n_resamples: int = 2000,
    colors: Sequence[str] | None = None,
    xlabel: str | None = None,
    ylabel: str | None = None,
    effect_label: str | None = None,
) -> dict[str, Any]:
    """Render a Fignimble-safe estimation plot (raw data + bootstrap effect-size CI).

    Uses :func:`subdivide_axes` on ``target`` (single ``Axes``, ``(ax_raw, ax_eff)``
    tuple, ``Figure``, ``SubFigure``, or ``GridSpec``) and never calls ``plt.figure()``.
    """

    names, arrays, missing_map = _normalize_grouped_input(groups, values, group_order=group_order)
    if len(names) < 2:
        raise ValueError("Estimation plot requires at least 2 groups")
    if any(arr.size < 2 for arr in arrays):
        raise ValueError("Estimation plot requires at least 2 finite observations per group")

    eff_key = str(effect).strip().casefold()
    if eff_key not in {"mean_difference", "median_difference"}:
        raise ValueError(f"Unsupported effect {effect!r}; expected 'mean_difference' or 'median_difference'")

    ctrl_name = str(control) if control is not None else names[0]
    if ctrl_name not in names:
        raise ValueError(f"control group {ctrl_name!r} not found in groups {names!r}")
    ctrl_idx = names.index(ctrl_name)
    ctrl_arr = arrays[ctrl_idx]
    test_pairs = [(name, arr) for i, (name, arr) in enumerate(zip(names, arrays)) if i != ctrl_idx]

    color_list = _resolve_colors(colors)
    rng = np.random.default_rng(int(seed))
    n_boot = max(200, int(n_resamples))
    alpha = 1.0 - float(ci_level)

    # Multi-group (>=3) uses stacked Cumming layout; 2-group uses side-by-side Gardner-Altman.
    # Leave wspace/hspace unset on FigureBase targets so tight_layout adjusts margins cleanly.
    is_two_group = len(names) == 2
    is_fig_target = isinstance(target, FigureBase)
    if is_two_group:
        ax_raw, ax_eff = subdivide_axes(
            target, nrows=1, ncols=2, width_ratios=[2.2, 1.0], wspace=None if is_fig_target else 0.35
        )
    else:
        ax_raw, ax_eff = subdivide_axes(
            target, nrows=2, ncols=1, height_ratios=[1.4, 1.0], hspace=None if is_fig_target else 0.35
        )

    # Top / left raw panel (pure Line2D summaries so ax_raw.collections holds only raw scatter points)
    xs_raw = np.arange(len(names), dtype=float)
    for i, (x0, arr) in enumerate(zip(xs_raw, arrays)):
        col = color_list[i % len(color_list)]
        offsets = _deterministic_point_offsets(arr, layout="beeswarm", width=0.48, seed=seed + i)
        ax_raw.scatter(
            x0 + offsets, arr, s=26.0, alpha=0.78, color=col, edgecolors="white", linewidths=0.35, zorder=3
        )
        center = float(np.mean(arr)) if eff_key == "mean_difference" else float(np.median(arr))
        sd_val = float(np.std(arr, ddof=1))
        ax_raw.plot(
            [x0 - 0.22, x0 + 0.22],
            [center, center],
            color=PALETTE["gray_deep"],
            linewidth=1.8,
            solid_capstyle="butt",
            zorder=4,
        )
        ax_raw.plot(
            [x0, x0],
            [center - sd_val, center + sd_val],
            color=PALETTE["gray_deep"],
            linewidth=1.2,
            solid_capstyle="butt",
            zorder=4,
        )

    ax_raw.set_xticks(xs_raw, names)
    ax_raw.set_xlim(-0.55, len(names) - 0.45)
    if xlabel:
        ax_raw.set_xlabel(xlabel)
    ax_raw.set_ylabel(ylabel or "Value")

    # Effect-size panel
    effect_records: list[dict[str, Any]] = []
    eff_xs = np.arange(len(test_pairs), dtype=float)
    eff_labels: list[str] = []

    for j, (t_name, t_arr) in enumerate(test_pairs):
        idx_t = rng.integers(0, t_arr.size, size=(n_boot, t_arr.size))
        idx_c = rng.integers(0, ctrl_arr.size, size=(n_boot, ctrl_arr.size))
        if eff_key == "mean_difference":
            point_est = float(np.mean(t_arr) - np.mean(ctrl_arr))
            boot_diffs = np.mean(t_arr[idx_t], axis=1) - np.mean(ctrl_arr[idx_c], axis=1)
        else:
            point_est = float(np.median(t_arr) - np.median(ctrl_arr))
            boot_diffs = np.median(t_arr[idx_t], axis=1) - np.median(ctrl_arr[idx_c], axis=1)

        ci_lo = float(np.percentile(boot_diffs, 100.0 * alpha / 2.0))
        ci_hi = float(np.percentile(boot_diffs, 100.0 * (1.0 - alpha / 2.0)))
        eff_labels.append(f"{t_name} − {ctrl_name}")

        # Draw clean half-density polygon using histogram bins (zero KDE singularity risk)
        hist_counts, hist_edges = np.histogram(boot_diffs, bins=24, density=True)
        if np.max(hist_counts) > 0:
            y_mid = 0.5 * (hist_edges[:-1] + hist_edges[1:])
            w_norm = (hist_counts / float(np.max(hist_counts))) * 0.34
            ax_eff.fill_betweenx(
                y_mid,
                eff_xs[j],
                eff_xs[j] + w_norm,
                color=color_list[(j + 1) % len(color_list)],
                alpha=0.32,
                linewidth=0.0,
                zorder=2,
            )

        ax_eff.errorbar(
            [eff_xs[j]],
            [point_est],
            yerr=np.array([[max(0.0, point_est - ci_lo)], [max(0.0, ci_hi - point_est)]], dtype=float),
            fmt="o",
            color=PALETTE["gray_deep"],
            ecolor=PALETTE["gray_deep"],
            markersize=6.5,
            elinewidth=1.8,
            capsize=4.0,
            zorder=4,
        )
        effect_records.append(
            {
                "group": t_name,
                "control": ctrl_name,
                "effect_name": eff_key,
                "estimate": point_est,
                "ci_lower": ci_lo,
                "ci_upper": ci_hi,
                "ci_level": float(ci_level),
                "seed": int(seed),
            }
        )

    ax_eff.axhline(0.0, color=PALETTE["gray_mid"], linestyle="--", linewidth=1.1, zorder=1)
    ax_eff.set_xticks(eff_xs, eff_labels)
    ax_eff.set_xlim(-0.45, len(test_pairs) - 0.35)
    default_eff_lbl = (
        f"Mean difference ({int(round(ci_level * 100))}% CI)"
        if eff_key == "mean_difference"
        else f"Median difference ({int(round(ci_level * 100))}% CI)"
    )
    ax_eff.set_ylabel(effect_label or default_eff_lbl)

    return {
        "axes": (ax_raw, ax_eff),
        "groups": names,
        "control": ctrl_name,
        "effect_size": effect_records[0]["estimate"] if effect_records else None,
        "effects": effect_records,
        "missing_n": missing_map,
    }


# ---------------------------------------------------------------------------
# Feature #31: XY kinetics & dose-response curves
# ---------------------------------------------------------------------------


def make_xy_kinetics(
    ax: Axes,
    x: Sequence[Any],
    y: Sequence[Any] | None = None,
    *,
    groups: Sequence[Any] | None = None,
    group_order: Sequence[str] | None = None,
    summary: str = "mean_sd",
    error: str | None = None,
    error_type: str | None = None,
    error_bar: str | None = None,
    uncertainty: str | None = None,
    ci_level: float = 0.95,
    band: bool = False,
    show_points: bool = False,
    colors: Sequence[str] | None = None,
    markers: Sequence[str] | None = None,
    xlabel: str | None = None,
    ylabel: str | None = None,
    capsize: float = 3.5,
) -> dict[str, Any]:
    """Render XY kinetic / time-course curves with explicit error bars or uncertainty bands.

    Accepts ``(x, y, groups=...)`` or tidy row dicts
    ``[{"time"|"x": ..., "value"|"y": ..., "group": ...}]``.
    """

    resolved_summary = _resolve_error_alias(
        summary, error=error, error_type=error_type, error_bar=error_bar, uncertainty=uncertainty
    ) or "mean_sd"

    if y is None:
        if _is_tidy_rows(x):
            rows = list(x)
            x_key = _pick_row_key(rows[0], ("x", "time", "t", "timepoint", "hour", "day"), label="x/time")
            y_key = _pick_row_key(
                rows[0], ("y", "value", "response", "measurement", "signal"), label="y/value", exclude=(x_key,)
            )
            g_key = _find_optional_row_key(
                rows[0], ("group", "series", "condition", "treatment", "arm"), exclude=(x_key, y_key)
            )
            x_list = [row[x_key] for row in rows]
            y_list = [row[y_key] for row in rows]
            if groups is None and g_key is not None and any(row.get(g_key) not in (None, "") for row in rows):
                groups = [row[g_key] for row in rows]
        else:
            raise ValueError("make_xy_kinetics requires (x, y) sequences or tidy row dicts")
    else:
        x_list = list(x)
        y_list = list(y)

    if len(x_list) != len(y_list) or not x_list:
        raise ValueError("x and y must be non-empty sequences of equal length")
    g_list = [str(g) for g in groups] if groups is not None else ["Series"] * len(x_list)
    if len(g_list) != len(x_list):
        raise ValueError("groups length must match x and y length")

    ordered_g = [str(g) for g in (group_order or list(dict.fromkeys(g_list)))]
    color_list = _resolve_colors(colors)
    marker_list = list(markers or _REPLICATE_MARKERS)

    grouped_xy: dict[str, dict[float, list[float]]] = {g: defaultdict(list) for g in ordered_g}
    missing_n = 0
    for xi, yi, gi in zip(x_list, y_list, g_list):
        if gi not in grouped_xy:
            continue
        x_clean, mx = _clean_1d_finite([xi], name="x")
        y_clean, my = _clean_1d_finite([yi], name="y")
        if mx > 0 or my > 0:
            missing_n += 1
            continue
        grouped_xy[gi][float(x_clean[0])].append(float(y_clean[0]))

    summary_label = ""
    series_summary: dict[str, list[dict[str, float]]] = {}

    for i, g_name in enumerate(ordered_g):
        col = color_list[i % len(color_list)]
        mk = marker_list[i % len(marker_list)]
        x_keys = sorted(grouped_xy[g_name].keys())
        if not x_keys:
            continue

        xs_plot: list[float] = []
        centers: list[float] = []
        lows: list[float] = []
        highs: list[float] = []
        recs: list[dict[str, float]] = []

        for xv in x_keys:
            arr = np.asarray(grouped_xy[g_name][xv], dtype=np.float64)
            c_val, lo, hi, lbl = _compute_summary(arr, summary=resolved_summary, ci_level=ci_level)
            summary_label = lbl
            xs_plot.append(xv)
            centers.append(c_val)
            lows.append(lo)
            highs.append(hi)
            recs.append({"x": xv, "center": c_val, "lower": lo, "upper": hi, "n": int(arr.size)})
            if show_points:
                ax.scatter([xv] * arr.size, arr, s=16.0, alpha=0.4, color=col, edgecolors="none", zorder=2)

        series_summary[g_name] = recs
        x_arr = np.asarray(xs_plot, dtype=float)
        c_arr = np.asarray(centers, dtype=float)
        lo_arr = np.asarray(lows, dtype=float)
        hi_arr = np.asarray(highs, dtype=float)
        legend_lbl = f"{g_name} ({summary_label})" if len(ordered_g) == 1 else g_name

        if band:
            ax.plot(x_arr, c_arr, color=col, marker=mk, markersize=5.0, linewidth=1.8, label=legend_lbl, zorder=4)
            ax.fill_between(x_arr, lo_arr, hi_arr, color=col, alpha=0.18, linewidth=0.0, zorder=2)
        else:
            ax.errorbar(
                x_arr,
                c_arr,
                yerr=np.vstack([np.maximum(0.0, c_arr - lo_arr), np.maximum(0.0, hi_arr - c_arr)]),
                color=col,
                marker=mk,
                markersize=5.0,
                linewidth=1.8,
                capsize=capsize,
                label=legend_lbl,
                zorder=4,
            )

    if xlabel:
        ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)
    if len(ordered_g) > 1:
        ax.legend(frameon=False, title=summary_label, loc="best")
    elif summary_label:
        ax.legend(frameon=False, loc="best")

    return {
        "groups": ordered_g,
        "summary_label": summary_label,
        "series": series_summary,
        "missing_n": missing_n,
    }


def make_dose_response(
    ax: Axes,
    dose: Sequence[Any] | str | Path,
    response: Sequence[Any] | None = None,
    *,
    groups: Sequence[Any] | None = None,
    group_col: str | None = None,
    group_order: Sequence[str] | None = None,
    fit_result: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path | None = None,
    stats: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path | None = None,
    stats_result: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path | None = None,
    fit: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path | None = None,
    fit_results_by_group: Mapping[str, Mapping[str, Any]] | None = None,
    log_x: bool = True,
    summary: str = "mean_sd",
    error: str | None = None,
    error_type: str | None = None,
    error_bar: str | None = None,
    uncertainty: str | None = None,
    ci_level: float = 0.95,
    show_points: bool = True,
    show_ic50: bool = True,
    colors: Sequence[str] | None = None,
    xlabel: str | None = None,
    ylabel: str | None = None,
) -> dict[str, Any]:
    """Render pharmacological dose-response curve(s) with log x-axis, explicit vehicle handling, and IC50/EC50.

    Accepts ``(dose, response, groups=...)``, tidy row dicts
    ``[{"dose": ..., "response": ..., "group": ...}]``, or a CSV/TSV file path.
    """

    import csv

    from ..stats.schema import load_stats_result

    resolved_summary = _resolve_error_alias(
        summary, error=error, error_type=error_type, error_bar=error_bar, uncertainty=uncertainty
    ) or "mean_sd"
    resolved_fit = fit_result if fit_result is not None else (
        stats if stats is not None else (stats_result if stats_result is not None else fit)
    )

    if response is None:
        if isinstance(dose, (str, Path)):
            table_path = Path(dose)
            if not table_path.is_file():
                raise FileNotFoundError(f"Dose-response input table not found: {table_path}")
            delim = "\t" if table_path.suffix.lower() in {".tsv", ".tab"} else ","
            with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle, delimiter=delim))
            if not rows:
                raise ValueError("Dose-response input table is empty")
        elif _is_tidy_rows(dose):
            rows = list(dose)
        else:
            raise ValueError("make_dose_response requires (dose, response) sequences, tidy row dicts, or a CSV/TSV path")

        d_key = _pick_row_key(rows[0], ("dose", "concentration", "conc", "x"), label="dose")
        r_key = _pick_row_key(
            rows[0], ("response", "value", "viability", "inhibition", "y"), label="response", exclude=(d_key,)
        )
        if group_col is not None and group_col in rows[0]:
            g_key: str | None = group_col
        else:
            g_key = _find_optional_row_key(
                rows[0], ("group", "compound", "drug", "series", "treatment"), exclude=(d_key, r_key)
            )
        d_list = [row[d_key] for row in rows]
        r_list = [row[r_key] for row in rows]
        if groups is None and g_key is not None and any(row.get(g_key) not in (None, "") for row in rows):
            groups = [row[g_key] for row in rows]
    else:
        d_list = list(dose)
        r_list = list(response)

    if len(d_list) != len(r_list) or not d_list:
        raise ValueError("dose and response must be non-empty sequences of equal length")
    g_list = [str(g) for g in groups] if groups is not None else ["Compound"] * len(d_list)
    if len(g_list) != len(d_list):
        raise ValueError("groups length must match dose and response length")

    ordered_g = [str(g) for g in (group_order or list(dict.fromkeys(g_list)))]
    color_list = _resolve_colors(colors)

    # Resolve fit results per group
    fits_map: dict[str, Mapping[str, Any]] = {}
    if fit_results_by_group is not None:
        fits_map = {str(k): v for k, v in fit_results_by_group.items()}
    elif resolved_fit is not None:
        loaded = load_stats_result(resolved_fit) if isinstance(resolved_fit, (str, Path)) else resolved_fit
        if isinstance(loaded, Mapping):
            model_top = loaded.get("model")
            per_grp = model_top.get("groups") if isinstance(model_top, Mapping) else None
            if isinstance(per_grp, Mapping):
                for gk, gmodel in per_grp.items():
                    if isinstance(gmodel, Mapping):
                        fits_map[str(gk)] = {"model": gmodel}
            elif isinstance(per_grp, Sequence) and not isinstance(per_grp, (str, bytes)):
                for gmodel in per_grp:
                    if isinstance(gmodel, Mapping) and gmodel.get("group"):
                        fits_map[str(gmodel["group"])] = {"model": gmodel}
            if not fits_map:
                fits_map[ordered_g[0]] = loaded
        elif isinstance(loaded, Sequence):
            for g_name, item in zip(ordered_g, loaded):
                if isinstance(item, Mapping):
                    fits_map[g_name] = item

    # Clean observations and identify positive doses vs vehicle (dose == 0)
    clean_records: list[tuple[str, float, float]] = []
    positive_doses: list[float] = []
    has_vehicle = False
    missing_n = 0
    for gi, di, ri in zip(g_list, d_list, r_list):
        if gi not in ordered_g:
            continue
        dc, md = _clean_1d_finite([di], name="dose")
        rc, mr = _clean_1d_finite([ri], name="response")
        if md > 0 or mr > 0:
            missing_n += 1
            continue
        dv, rv = float(dc[0]), float(rc[0])
        if dv < 0.0:
            raise ValueError(f"dose must be non-negative, got {dv}")
        if dv == 0.0:
            has_vehicle = True
        else:
            positive_doses.append(dv)
        clean_records.append((gi, dv, rv))

    if log_x and not positive_doses:
        raise ValueError("Log-scale dose-response plot requires at least one strictly positive dose")

    if log_x:
        ax.set_xscale("log")
        vehicle_x = min(positive_doses) / 10.0  # Strictly positive left slot for dose == 0 on log axis
    else:
        vehicle_x = 0.0

    def _transform_x(val: float) -> float:
        if not log_x:
            return val
        return vehicle_x if val == 0.0 else val

    summary_label = ""
    ic50_annotations: dict[str, dict[str, float | None]] = {}

    for i, g_name in enumerate(ordered_g):
        col = color_list[i % len(color_list)]
        by_dose: dict[float, list[float]] = defaultdict(list)
        for rec_g, dv, rv in clean_records:
            if rec_g == g_name:
                by_dose[dv].append(rv)

        xs_pts: list[float] = []
        centers: list[float] = []
        lows: list[float] = []
        highs: list[float] = []
        for dv in sorted(by_dose.keys()):
            arr = np.asarray(by_dose[dv], dtype=float)
            xv = _transform_x(dv)
            if show_points:
                ax.scatter([xv] * arr.size, arr, s=22.0, alpha=0.55, color=col, edgecolors="white", linewidths=0.3, zorder=3)
            c_val, lo, hi, lbl = _compute_summary(arr, summary=resolved_summary, ci_level=ci_level)
            summary_label = lbl
            xs_pts.append(xv)
            centers.append(c_val)
            lows.append(max(0.0, c_val - lo))
            highs.append(max(0.0, hi - c_val))

        fit_item = fits_map.get(g_name)
        model = (fit_item.get("model") or {}) if isinstance(fit_item, Mapping) else {}
        curve = model.get("fitted_curve") if isinstance(model, Mapping) else None

        if isinstance(curve, Sequence) and curve:
            cx = [float(pt["x"]) for pt in curve if float(pt["x"]) > 0 or not log_x]
            cy = [float(pt["y"]) for pt in curve if float(pt["x"]) > 0 or not log_x]
            ax.plot(cx, cy, color=col, linewidth=2.0, label=g_name, zorder=4)
            c_lo = [pt.get("ci_lower") for pt in curve if float(pt["x"]) > 0 or not log_x]
            c_hi = [pt.get("ci_upper") for pt in curve if float(pt["x"]) > 0 or not log_x]
            if all(v is not None for v in c_lo) and all(v is not None for v in c_hi):
                ax.fill_between(
                    cx,
                    [float(v) for v in c_lo],
                    [float(v) for v in c_hi],
                    color=col,
                    alpha=0.14,
                    linewidth=0.0,
                    zorder=2,
                )
            ax.errorbar(
                xs_pts,
                centers,
                yerr=np.vstack([lows, highs]),
                fmt="o",
                color=col,
                ecolor=col,
                markersize=5.0,
                capsize=3.0,
                zorder=5,
            )
        else:
            ax.errorbar(
                xs_pts,
                centers,
                yerr=np.vstack([lows, highs]),
                fmt="o-",
                color=col,
                ecolor=col,
                markersize=5.0,
                linewidth=1.6,
                capsize=3.0,
                label=g_name,
                zorder=4,
            )

        # IC50 / EC50 drop-line & annotation
        ic50_val = model.get("ic50") if isinstance(model, Mapping) else None
        is_ec50 = False
        if ic50_val is None and isinstance(model, Mapping):
            ic50_val = model.get("ec50")
            is_ec50 = ic50_val is not None
        top_v = model.get("top")
        bot_v = model.get("bottom")
        converged_ok = model.get("converged") is not False if isinstance(model, Mapping) else True
        span_ok = True
        if isinstance(top_v, (int, float)) and isinstance(bot_v, (int, float)):
            span_ok = abs(float(top_v) - float(bot_v)) >= 0.25 * max(abs(float(top_v)), abs(float(bot_v)), 1.0)
        if (
            show_ic50
            and converged_ok
            and span_ok
            and isinstance(ic50_val, (int, float))
            and math.isfinite(float(ic50_val))
            and float(ic50_val) > 0
        ):
            ic50_f = float(ic50_val)
            x_ic50 = ic50_f
            y_mid = (
                0.5 * (float(top_v) + float(bot_v))
                if isinstance(top_v, (int, float)) and isinstance(bot_v, (int, float))
                else float(np.median(centers))
            )
            y_drop_base = min(
                min(centers),
                float(bot_v) if isinstance(bot_v, (int, float)) else min(centers),
            )
            y_drop_floor = min(0.0, y_drop_base) if y_drop_base < 0 else 0.0
            ax.plot([x_ic50, x_ic50], [y_drop_floor, y_mid], color=col, linestyle=":", linewidth=1.1, alpha=0.8, zorder=2)
            ax.scatter([x_ic50], [y_mid], marker="D", s=42.0, color=col, edgecolors="black", linewidths=0.7, zorder=6)
            metric_tag = "EC50" if is_ec50 else "IC50"
            ic50_lbl = f"{metric_tag} = {ic50_f:.3g}"
            ic50_lo = model.get("ic50_ci_lower") or model.get("ec50_ci_lower")
            ic50_hi = model.get("ic50_ci_upper") or model.get("ec50_ci_upper")
            if isinstance(ic50_lo, (int, float)) and isinstance(ic50_hi, (int, float)):
                ic50_lbl += f" ({float(ic50_lo):.3g}-{float(ic50_hi):.3g})"
            ax.annotate(
                ic50_lbl,
                xy=(x_ic50, y_mid),
                xytext=(6, 6 + i * 12),
                textcoords="offset points",
                fontsize=8.5,
                color=col,
                bbox=dict(boxstyle="round,pad=0.14", facecolor="white", edgecolor="none", alpha=0.85),
                zorder=7,
            )
            ic50_annotations[g_name] = {
                "ic50": ic50_f,
                "ci_lower": float(ic50_lo) if isinstance(ic50_lo, (int, float)) else None,
                "ci_upper": float(ic50_hi) if isinstance(ic50_hi, (int, float)) else None,
            }

    if log_x and has_vehicle:
        pos_unique = sorted(set(positive_doses))
        tick_pos = [vehicle_x] + pos_unique
        tick_lbl = ["0 (Veh)"] + [f"{d:g}" for d in pos_unique]
        if len(tick_pos) <= 9:
            ax.set_xticks(tick_pos, tick_lbl)
            ax.xaxis.set_minor_formatter(NullFormatter())

    ax.set_xlabel(xlabel or "Dose")
    ax.set_ylabel(ylabel or "Response")
    if len(ordered_g) > 1 or fits_map:
        ax.legend(frameon=False, title=summary_label or None, loc="best")

    return {
        "groups": ordered_g,
        "has_vehicle": has_vehicle,
        "vehicle_x": vehicle_x if has_vehicle else None,
        "ic50": ic50_annotations,
        "summary_label": summary_label,
        "missing_n": missing_n,
    }


__all__ = [
    "make_bar_with_points",
    "make_box_plot",
    "make_column_scatter",
    "make_dose_response",
    "make_estimation_plot",
    "make_grouped_scatter",
    "make_paired_plot",
    "make_summary_errorbar",
    "make_superplot",
    "make_violin_plot",
    "make_xy_kinetics",
]
