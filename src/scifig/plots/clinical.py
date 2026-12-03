"""Composable clinical, survival, agreement, and oncology plotting primitives (Features #34–#40).

Clean-room implementation built strictly on Matplotlib ``Axes``,
:func:`scifig.plots.core.subdivide_axes`, and :mod:`scifig.plots.annotations`
without importing ``matplotlib.pyplot``. Every primitive is safe inside
Fignimble ``def draw(fig):`` panels and standalone figures alike.

Descriptive Kaplan–Meier curves, Bland–Altman plots, and Wilson proportion CIs
work cleanly without requiring optional ``lifelines``, ``scipy``, or
``statsmodels`` dependencies, and never fabricate p-values when none are
supplied.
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
from matplotlib.lines import Line2D
from matplotlib.patches import Polygon
from matplotlib.ticker import FixedLocator, FuncFormatter

from ..stats.schema import load_stats_result
from ..style import DEFAULT_COLORS, PALETTE
from .annotations import add_stat_brackets, format_pvalue
from .core import AxesTarget, _resolve_colors, subdivide_axes

_MISSING_STR_TOKENS: frozenset[str] = frozenset(
    {"", "na", "n/a", "nan", "+nan", "-nan", "none", "null", "."}
)
_TRUE_TOKENS: frozenset[str] = frozenset({"1", "true", "yes", "event", "positive", "pos", "ongoing"})
_FALSE_TOKENS: frozenset[str] = frozenset({"0", "false", "no", "censored", "negative", "neg"})

_RECIST_COLORS: dict[str, str] = {
    "CR": PALETTE.get("teal", "#1B9E77"),
    "PR": PALETTE.get("blue_main", "#1F4E79"),
    "SD": PALETTE.get("gray_mid", "#767676"),
    "PD": PALETTE.get("red_strong", "#C62828"),
}

_EVENT_MARKERS: dict[str, tuple[str, str]] = {
    "CR": ("*", PALETTE.get("teal", "#1B9E77")),
    "PR": ("^", PALETTE.get("blue_main", "#1F4E79")),
    "SD": ("s", PALETTE.get("gray_dark", "#4D4D4D")),
    "PD": ("X", PALETTE.get("red_strong", "#C62828")),
}
_FALLBACK_MARKERS: tuple[str, ...] = ("D", "o", "^", "s", "v", "P", "X", "*")


# ---------------------------------------------------------------------------
# Pure-stdlib / NumPy math helpers (zero scipy/lifelines dependency)
# ---------------------------------------------------------------------------


def _normal_quantile(p: float) -> float:
    """Acklam rational approximation to the standard normal quantile (max error < 1.2e-9)."""

    if not (0.0 < p < 1.0):
        raise ValueError(f"Probability must be in (0, 1), got {p}")
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
        )
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q
        ) / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
        ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    )


def _wilson_ci(events: int, total: int, ci_level: float = 0.95) -> tuple[float, float]:
    """Closed-form Wilson score binomial confidence interval (zero external deps)."""

    if total < 1:
        raise ValueError(f"total must be >= 1, got {total}")
    if events < 0 or events > total:
        raise ValueError(f"events ({events}) must satisfy 0 <= events <= total ({total})")
    z = _normal_quantile(1.0 - (1.0 - ci_level) / 2.0)
    z2 = z * z
    p = events / total
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)) / denom
    lo = 0.0 if events == 0 else max(0.0, center - half)
    hi = 1.0 if events == total else min(1.0, center + half)
    return lo, hi


def _is_missing(item: Any) -> bool:
    if item is None:
        return True
    if isinstance(item, str):
        return item.strip().casefold() in _MISSING_STR_TOKENS
    if isinstance(item, (float, np.floating)):
        return math.isnan(float(item))
    return False


def _parse_float(item: Any, *, name: str = "value") -> float | None:
    if _is_missing(item):
        return None
    if isinstance(item, (bool, np.bool_)):
        raise TypeError(f"{name} must be numeric, not bool")
    val = float(item)
    if math.isnan(val):
        return None
    if not math.isfinite(val):
        raise ValueError(f"{name} contains non-finite value {item!r}")
    return val


def _parse_int(item: Any, *, name: str = "value") -> int:
    if isinstance(item, (bool, np.bool_)):
        raise TypeError(f"{name} must be an integer, not bool")
    if isinstance(item, (int, np.integer)):
        return int(item)
    val = float(item)
    if not math.isfinite(val) or not val.is_integer():
        raise ValueError(f"{name} must be an integer, got {item!r}")
    return int(val)


def _parse_binary(item: Any, *, name: str = "event") -> int | None:
    if _is_missing(item):
        return None
    if isinstance(item, (bool, np.bool_)):
        return 1 if bool(item) else 0
    if isinstance(item, (int, np.integer)):
        iv = int(item)
        if iv in (0, 1):
            return iv
        raise ValueError(f"{name} must be binary (0/1), got {item!r}")
    if isinstance(item, (float, np.floating)):
        fv = float(item)
        if not math.isfinite(fv):
            raise ValueError(f"{name} contains non-finite value {item!r}")
        if fv in (0.0, 1.0):
            return int(fv)
        raise ValueError(f"{name} must be binary (0/1), got {item!r}")
    if isinstance(item, str):
        tok = item.strip().casefold()
        if tok in _TRUE_TOKENS or tok == "1.0":
            return 1
        if tok in _FALSE_TOKENS or tok == "0.0":
            return 0
        raise ValueError(f"Unrecognized binary token for {name}: {item!r}")
    raise TypeError(f"{name} contains unsupported type {type(item).__name__}")


def _is_row_sequence(data: Any) -> bool:
    return (
        isinstance(data, Sequence)
        and not isinstance(data, (str, bytes, bytearray))
        and len(data) > 0
        and isinstance(data[0], Mapping)
    )


def _load_stats_if_needed(stats: Mapping[str, Any] | str | Path | None) -> dict[str, Any] | None:
    if stats is None:
        return None
    if isinstance(stats, (str, Path)):
        return load_stats_result(stats)
    if isinstance(stats, Mapping):
        return dict(stats)
    raise TypeError(f"stats must be a mapping or path to stats.json, got {type(stats).__name__}")


def _resolve_color_map(
    keys: Sequence[str],
    colors: Mapping[str, str] | Sequence[str] | None,
    *,
    preferred_map: Mapping[str, str] | None = None,
) -> dict[str, str]:
    if isinstance(colors, Mapping):
        fallback = list(DEFAULT_COLORS)
        out: dict[str, str] = {}
        for idx, key in enumerate(keys):
            out[key] = str(colors.get(key, fallback[idx % len(fallback)]))
        return out
    palette = _resolve_colors(colors)
    out = {}
    fallback_idx = 0
    for key in keys:
        if preferred_map is not None and key in preferred_map and colors is None:
            out[key] = preferred_map[key]
        else:
            out[key] = palette[fallback_idx % len(palette)]
            fallback_idx += 1
    return out


# ---------------------------------------------------------------------------
# Feature #34: Kaplan–Meier plot with censoring, 95% CI, and Fignimble risk table
# ---------------------------------------------------------------------------


def _descriptive_km_group(
    group_name: str,
    durations: np.ndarray,
    events: np.ndarray,
    *,
    ci_level: float = 0.95,
) -> dict[str, Any]:
    """Compute exact right-continuous KM curve and Greenwood log-log CI in pure NumPy."""

    if durations.size == 0:
        raise ValueError(f"Group {group_name!r} has no evaluable survival observations")
    if np.any(durations < 0.0):
        raise ValueError(f"Group {group_name!r} contains negative duration(s)")

    z = _normal_quantile(1.0 - (1.0 - ci_level) / 2.0)
    unique_times = sorted(set(float(t) for t in durations.tolist()))

    timeline: list[float] = [0.0]
    sf: list[float] = [1.0]
    ci_lo: list[float] = [1.0]
    ci_hi: list[float] = [1.0]
    at_risk_table: list[dict[str, Any]] = [
        {
            "time": 0.0,
            "at_risk": int(durations.size),
            "events": 0,
            "censored": 0,
        }
    ]

    surv = 1.0
    greenwood_sum = 0.0

    for t_val in unique_times:
        at_risk = int(np.sum(durations >= t_val - 1e-12))
        n_ev = int(np.sum((np.isclose(durations, t_val, atol=1e-12)) & (events == 1)))
        n_cens = int(np.sum((np.isclose(durations, t_val, atol=1e-12)) & (events == 0)))
        if t_val == 0.0:
            at_risk_table[0] = {
                "time": 0.0,
                "at_risk": at_risk,
                "events": n_ev,
                "censored": n_cens,
            }
        else:
            at_risk_table.append(
                {
                    "time": t_val,
                    "at_risk": at_risk,
                    "events": n_ev,
                    "censored": n_cens,
                }
            )
        if at_risk > 0 and n_ev > 0:
            surv = surv * (1.0 - n_ev / at_risk)
            if at_risk > n_ev:
                greenwood_sum += n_ev / (at_risk * (at_risk - n_ev))
            else:
                greenwood_sum = float("inf")

        if surv <= 0.0:
            lo_v, hi_v = 0.0, 0.0
        elif surv >= 1.0:
            lo_v, hi_v = 1.0, 1.0
        elif math.isfinite(greenwood_sum) and greenwood_sum > 0.0:
            log_s = math.log(surv)
            se_loglog = math.sqrt(greenwood_sum) / abs(log_s)
            lo_v = max(0.0, min(1.0, surv ** math.exp(z * se_loglog)))
            hi_v = max(0.0, min(1.0, surv ** math.exp(-z * se_loglog)))
        else:
            lo_v, hi_v = surv, surv

        if t_val == 0.0:
            sf[0] = surv
            ci_lo[0] = lo_v
            ci_hi[0] = hi_v
        else:
            timeline.append(t_val)
            sf.append(surv)
            ci_lo.append(lo_v)
            ci_hi.append(hi_v)

    censored_times = sorted(float(t) for t, e in zip(durations, events) if int(e) == 0)

    median_surv: float | None = None
    for t_val, s_val in zip(timeline, sf):
        if s_val <= 0.5 + 1e-12:
            median_surv = float(t_val)
            break

    return {
        "group": group_name,
        "n": int(durations.size),
        "events": int(np.sum(events)),
        "median_survival": median_surv,
        "timeline": timeline,
        "survival_function": sf,
        "ci_lower": ci_lo,
        "ci_upper": ci_hi,
        "censored_times": censored_times,
        "at_risk_table": at_risk_table,
        "_raw_durations": durations,
    }


def _eval_step(timeline: Sequence[float], values: Sequence[float], t: float) -> float:
    """Evaluate a right-continuous step function at time t."""

    best = float(values[0])
    for tv, sv in zip(timeline, values):
        if float(tv) <= t + 1e-12:
            best = float(sv)
        else:
            break
    return best


def _at_risk_at_time(group_rec: Mapping[str, Any], t: float) -> int:
    """Resolve exact number at risk at time t from raw durations or at_risk_table."""

    raw_durs = group_rec.get("_raw_durations")
    if isinstance(raw_durs, np.ndarray):
        return int(np.sum(raw_durs >= t - 1e-12))

    tbl = group_rec.get("at_risk_table") or []
    if not tbl:
        return int(group_rec.get("n", 0)) if t <= 1e-12 else 0

    ordered = sorted(tbl, key=lambda r: float(r["time"]))
    for row in ordered:
        rt = float(row["time"])
        if math.isclose(rt, t, abs_tol=1e-9):
            return int(row["at_risk"])
    for row in ordered:
        rt = float(row["time"])
        if rt > t + 1e-9:
            return int(row["at_risk"])
    # Beyond the last recorded follow-up timepoint
    last = ordered[-1]
    rem = int(last["at_risk"]) - int(last.get("events") or 0) - int(last.get("censored") or 0)
    return max(0, rem)


def _extract_km_pvalue(stats_payload: Mapping[str, Any] | None) -> float | None:
    if not isinstance(stats_payload, Mapping):
        return None
    surv = stats_payload.get("survival")
    if isinstance(surv, Mapping):
        lr = surv.get("logrank")
        if isinstance(lr, Mapping):
            for key in ("p_raw", "p_value", "p"):
                val = lr.get(key)
                if val is not None and not isinstance(val, bool):
                    fv = float(val)
                    if math.isfinite(fv) and 0.0 <= fv <= 1.0:
                        return fv
    omnibus = stats_payload.get("omnibus")
    if isinstance(omnibus, Mapping) and omnibus.get("p_raw") is not None:
        fv = float(omnibus["p_raw"])
        if math.isfinite(fv) and 0.0 <= fv <= 1.0:
            return fv
    comps = stats_payload.get("comparisons")
    if isinstance(comps, Sequence) and not isinstance(comps, (str, bytes)) and len(comps) == 1:
        c0 = comps[0]
        if isinstance(c0, Mapping):
            for key in ("p_adjusted", "p_raw"):
                val = c0.get(key)
                if val is not None and not isinstance(val, bool):
                    fv = float(val)
                    if math.isfinite(fv) and 0.0 <= fv <= 1.0:
                        return fv
    return None


def make_kaplan_meier(
    target: AxesTarget,
    durations: Any = None,
    events: Sequence[Any] | None = None,
    *,
    groups: Sequence[Any] | None = None,
    stats: Mapping[str, Any] | str | Path | None = None,
    show_censoring: bool = True,
    show_ci: bool | None = None,
    show_risk_table: bool | None = None,
    risk_table: bool | None = None,
    show_p: bool = True,
    p_style: str = "explicit_p",
    annotation_style: str | None = None,
    ci_level: float = 0.95,
    group_order: Sequence[str] | None = None,
    colors: Mapping[str, str] | Sequence[str] | None = None,
    xlabel: str = "Time",
    ylabel: str = "Survival probability",
    risk_table_times: Sequence[float] | None = None,
    height_ratios: Sequence[float] = (3.5, 1.0),
    hspace: float | None = 0.28,
    ci_alpha: float = 0.16,
    linewidth: float = 1.8,
    censor_size: float = 6.0,
    duration_col: str = "duration",
    event_col: str = "event",
    group_col: str = "group",
) -> dict[str, Any]:
    """Render a publication-grade Kaplan–Meier curve with censoring ticks, 95% CI, and optional risk table.

    Fignimble-safe: NEVER calls ``matplotlib.pyplot.figure()`` or ``subplots()``.
    Accepts either:
    - a validated survival ``stats.json`` dict/path as ``durations`` (or ``stats``);
    - row records ``[{"duration": ..., "event": ..., "group": ...}, ...]``; or
    - paired arrays ``(durations, events)`` with optional ``groups``.

    When ``stats`` is not provided, curves are computed descriptively without
    ``lifelines``, **zero** p-values are fabricated, and CI ribbons are omitted
    by default unless ``show_ci=True`` is explicitly requested.
    When a log-rank p-value is displayed, explicit Nature/NEJM formatting is
    mandatory (star-only notation raises ``ValueError``).
    """

    effective_p_style = annotation_style if annotation_style is not None else p_style

    # Validate mandatory explicit-p policy up front for survival figures
    if str(effective_p_style).strip().casefold() != "explicit_p":
        format_pvalue(0.05, style=effective_p_style, domain_context="survival")

    # Resolve stats payload when passed as positional 2nd argument or keyword
    stats_payload = _load_stats_if_needed(stats)
    if (
        events is None
        and stats_payload is None
        and (
            (isinstance(durations, Mapping) and "survival" in durations)
            or isinstance(durations, (str, Path))
        )
    ):
        stats_payload = _load_stats_if_needed(durations)
        durations = None

    resolved_show_ci = (stats_payload is not None) if show_ci is None else bool(show_ci)

    # Resolve risk table flag (auto-enable when caller supplies an explicit 2-axes tuple)
    if show_risk_table is not None and risk_table is not None and bool(show_risk_table) != bool(risk_table):
        raise ValueError(
            f"Conflicting risk table flags: show_risk_table={show_risk_table!r}, risk_table={risk_table!r}"
        )
    is_two_axes_target = (
        isinstance(target, np.ndarray)
        or (isinstance(target, Sequence) and not isinstance(target, (str, bytes)))
    ) and len(list(target.flat) if isinstance(target, np.ndarray) else list(target)) == 2
    if show_risk_table is not None:
        want_risk_table = bool(show_risk_table)
    elif risk_table is not None:
        want_risk_table = bool(risk_table)
    else:
        want_risk_table = bool(is_two_axes_target)

    # Extract survival group curves from stats_payload or raw inputs
    group_records: list[dict[str, Any]] = []
    if durations is not None:
        if _is_row_sequence(durations):
            rows = list(durations)
            first = rows[0]
            if duration_col not in first or event_col not in first:
                raise ValueError(
                    f"Row input requires {duration_col!r} and {event_col!r}; "
                    f"available: {sorted(first.keys())}"
                )
            d_raw = [row.get(duration_col) for row in rows]
            e_raw = [row.get(event_col) for row in rows]
            if groups is not None:
                g_raw: list[Any] | None = list(groups)
            else:
                resolved_group_col: str | None = None
                if group_col in first and any(not _is_missing(row.get(group_col)) for row in rows):
                    resolved_group_col = group_col
                elif group_col == "group":
                    for alias in ("arm", "treatment", "strata", "cohort"):
                        if alias in first and any(not _is_missing(row.get(alias)) for row in rows):
                            resolved_group_col = alias
                            break
                g_raw = [row.get(resolved_group_col) for row in rows] if resolved_group_col else None
        else:
            if events is None:
                raise ValueError("events is required when durations is a 1D sequence")
            d_raw = list(durations)
            e_raw = list(events)
            g_raw = list(groups) if groups is not None else None

        if len(d_raw) != len(e_raw):
            raise ValueError("durations and events must have equal length")
        if g_raw is not None and len(g_raw) != len(d_raw):
            raise ValueError("groups must match durations length")

        buckets: dict[str, tuple[list[float], list[int]]] = {}
        for idx in range(len(d_raw)):
            dv = _parse_float(d_raw[idx], name="durations")
            ev = _parse_binary(e_raw[idx], name="events")
            if dv is not None and dv < 0.0:
                raise ValueError(f"durations must be non-negative, got {dv}")
            if g_raw is not None:
                gv = None if _is_missing(g_raw[idx]) else str(g_raw[idx]).strip()
            else:
                gv = "All"
            if dv is None or ev is None or not gv:
                continue
            ds, es = buckets.setdefault(gv, ([], []))
            ds.append(dv)
            es.append(ev)

        if not buckets:
            raise ValueError("No evaluable survival observations found")
        ordered_names = [str(g) for g in (group_order or list(buckets.keys()))]
        for gname in ordered_names:
            if gname not in buckets:
                raise ValueError(f"Requested group {gname!r} not found in survival data")
            ds, es = buckets[gname]
            group_records.append(
                _descriptive_km_group(
                    gname,
                    np.asarray(ds, dtype=np.float64),
                    np.asarray(es, dtype=np.int64),
                    ci_level=ci_level,
                )
            )
    elif stats_payload is not None:
        surv_block = stats_payload.get("survival")
        raw_groups = surv_block.get("groups") if isinstance(surv_block, Mapping) else None
        if not raw_groups:
            raise ValueError("stats payload does not contain survival.groups curves")
        by_name = {str(item["group"]): dict(item) for item in raw_groups}
        ordered_names = [str(g) for g in (group_order or list(by_name.keys()))]
        for gname in ordered_names:
            if gname not in by_name:
                raise ValueError(f"Requested group {gname!r} not found in stats survival.groups")
            group_records.append(by_name[gname])
    else:
        raise ValueError("Provide either (durations, events), row records, or a survival stats payload")

    # Subdivide target safely (zero plt.figure() calls)
    if want_risk_table:
        ax_km, ax_risk = subdivide_axes(
            target,
            nrows=2,
            ncols=1,
            height_ratios=height_ratios,
            hspace=None if isinstance(target, FigureBase) else hspace,
            sharex=True,
        )
    else:
        if isinstance(target, Axes):
            ax_km = target
        else:
            (ax_km,) = subdivide_axes(target, nrows=1, ncols=1)
        ax_risk = None

    group_names = [str(rec["group"]) for rec in group_records]
    color_map = _resolve_color_map(group_names, colors)

    max_time = 0.0
    for rec in group_records:
        gname = str(rec["group"])
        color = color_map[gname]
        tl = [float(t) for t in (rec.get("timeline") or [])]
        sf = [float(s) for s in (rec.get("survival_function") or [])]
        if not tl or len(tl) != len(sf):
            raise ValueError(f"Group {gname!r} has missing or mismatched timeline/survival_function")
        max_time = max(max_time, max(tl))

        ax_km.step(
            tl,
            sf,
            where="post",
            color=color,
            linewidth=linewidth,
            label=gname,
            zorder=3,
        )

        if resolved_show_ci:
            ci_lo_raw = rec.get("ci_lower")
            ci_hi_raw = rec.get("ci_upper")
            if (
                ci_lo_raw is not None
                and ci_hi_raw is not None
                and len(ci_lo_raw) == len(tl)
                and len(ci_hi_raw) == len(tl)
            ):
                lo_arr = np.array(
                    [float(v) if v is not None else np.nan for v in ci_lo_raw], dtype=np.float64
                )
                hi_arr = np.array(
                    [float(v) if v is not None else np.nan for v in ci_hi_raw], dtype=np.float64
                )
                finite_mask = np.isfinite(lo_arr) & np.isfinite(hi_arr)
                if np.any(finite_mask):
                    ax_km.fill_between(
                        np.asarray(tl, dtype=np.float64),
                        lo_arr,
                        hi_arr,
                        where=finite_mask,
                        step="post",
                        color=color,
                        alpha=ci_alpha,
                        linewidth=0.0,
                        zorder=2,
                    )

        if show_censoring:
            cens_times = [float(t) for t in (rec.get("censored_times") or [])]
            if cens_times:
                cens_y = [_eval_step(tl, sf, tc) for tc in cens_times]
                ax_km.plot(
                    cens_times,
                    cens_y,
                    linestyle="none",
                    marker="+",
                    markersize=censor_size,
                    markeredgewidth=1.25,
                    color=color,
                    zorder=4,
                )

    x_upper = max(max_time * 1.04, 1.0)
    ax_km.set_xlim(0.0, x_upper)
    ax_km.set_ylim(-0.02, 1.04)
    ax_km.set_ylabel(ylabel)
    if ax_risk is None:
        ax_km.set_xlabel(xlabel)

    if len(group_names) > 1:
        ax_km.legend(frameon=False, loc="upper right")

    # Explicit log-rank p-value annotation ONLY when provided via real stats
    p_value = _extract_km_pvalue(stats_payload)
    p_text: str | None = None
    if show_p and p_value is not None:
        formatted = format_pvalue(p_value, style=effective_p_style, domain_context="survival")
        p_text = f"Log-rank {formatted}"
        ax_km.text(
            0.04,
            0.08,
            p_text,
            transform=ax_km.transAxes,
            ha="left",
            va="bottom",
            fontsize=9.0,
            color="#222222",
            zorder=5,
        )

    # Fignimble-safe aligned at-risk table
    risk_counts: dict[str, list[tuple[float, int]]] = {}
    if ax_risk is not None:
        if risk_table_times is not None:
            tick_times = sorted(set(float(t) for t in risk_table_times if float(t) >= 0.0))
        else:
            raw_ticks = [float(t) for t in ax_km.get_xticks() if 0.0 <= float(t) <= max_time + 1e-9]
            if not raw_ticks or raw_ticks[0] > 1e-9:
                raw_ticks = [0.0] + raw_ticks
            if len(raw_ticks) > 7:
                step = max(1, math.ceil(len(raw_ticks) / 6))
                raw_ticks = raw_ticks[::step]
            if len(raw_ticks) < 3 and max_time > 0:
                raw_ticks = [round(v, 4) for v in np.linspace(0.0, max_time, 5)]
            tick_times = sorted(set(raw_ticks))

        ax_km.set_xticks(tick_times)
        ax_risk.set_xlim(ax_km.get_xlim())
        ax_risk.set_ylim(-0.6, len(group_records) - 0.4)
        ax_risk.invert_yaxis()

        for row_idx, rec in enumerate(group_records):
            gname = str(rec["group"])
            g_counts: list[tuple[float, int]] = []
            for t_val in tick_times:
                n_ar = _at_risk_at_time(rec, t_val)
                g_counts.append((t_val, n_ar))
                ax_risk.text(
                    t_val,
                    row_idx,
                    str(n_ar),
                    ha="left" if abs(t_val) <= 1e-12 else "center",
                    va="center",
                    fontsize=8.5,
                    color="#222222",
                )
            risk_counts[gname] = g_counts

        ax_risk.set_yticks(list(range(len(group_names))))
        ax_risk.set_yticklabels(group_names, fontsize=8.5)
        ax_risk.tick_params(axis="y", length=0, pad=8)
        ax_risk.tick_params(axis="x", length=0, labelbottom=False)
        for spine in ax_risk.spines.values():
            spine.set_visible(False)
        ax_risk.set_title("Number at risk", loc="left", fontsize=8.5, fontweight="bold", pad=3)
        ax_risk.set_xlabel(xlabel)

    return {
        "ax": ax_km,
        "ax_km": ax_km,
        "ax_risk": ax_risk,
        "groups": group_names,
        "p_value": p_value,
        "p_text": p_text,
        "risk_counts": risk_counts,
    }


# ---------------------------------------------------------------------------
# Feature #35: Unified Forest plot (OR / RR / HR / MD)
# ---------------------------------------------------------------------------


def make_forest_plot_clinical(
    ax: Axes,
    labels: Sequence[str],
    estimates: Sequence[float | None],
    lower: Sequence[float | None],
    upper: Sequence[float | None],
    *,
    null_value: float = 1.0,
    null: float | None = None,
    color: str = PALETTE["blue_main"],
    colors: Sequence[str] | None = None,
    xlabel: str | None = None,
    log_scale: bool = False,
    measure: str | None = None,
    p_values: Sequence[float | None] | None = None,
    n_values: Sequence[int | str | None] | None = None,
    summary_rows: Sequence[int] | None = None,
    subgroup_headers: Sequence[int] | None = None,
    show_table: bool = True,
    digits: int = 2,
    domain_context: str = "clinical",
    marker_size: float = 5.5,
    linewidth: float = 1.4,
) -> Axes:
    """Render a unified clinical forest plot (OR, RR, HR, or MD) on an existing Axes.

    Backward-compatible with :func:`scifig.plots.core.make_forest_plot` while
    adding strict ``log_scale=True`` positive-value guards, aligned right-hand
    ``Estimate (95% CI)`` / ``p`` / ``n`` columns kept safely within the axes
    bounding box, subgroup headers, and summary diamonds.
    """

    if isinstance(labels, (str, bytes)):
        raise TypeError("labels must be a sequence of strings, not a single string")
    label_list = [str(lbl) for lbl in labels]
    est_raw = list(estimates)
    lo_raw = list(lower)
    hi_raw = list(upper)
    n_rows = len(label_list)
    if n_rows == 0:
        raise ValueError("labels must not be empty")
    if any(len(seq) != n_rows for seq in (est_raw, lo_raw, hi_raw)):
        raise ValueError("labels, estimates, lower, and upper must have equal length")

    p_raw_list: list[Any] | None = list(p_values) if p_values is not None else None
    if p_raw_list is not None and len(p_raw_list) != n_rows:
        raise ValueError("p_values must match labels length")

    n_raw_list: list[Any] | None = list(n_values) if n_values is not None else None
    if n_raw_list is not None and len(n_raw_list) != n_rows:
        raise ValueError("n_values must match labels length")

    resolved_null = float(null if null is not None else null_value)
    if not math.isfinite(resolved_null):
        raise ValueError(f"null_value must be finite, got {resolved_null!r}")
    if log_scale and resolved_null <= 0.0:
        raise ValueError(f"log_scale=True requires strictly positive null_value, got {resolved_null}")

    summary_set = {int(i) for i in (summary_rows or ())}
    header_set = {int(i) for i in (subgroup_headers or ())}
    row_colors = _resolve_colors(colors) if colors is not None else None

    parsed_rows: list[dict[str, Any]] = []
    data_lows: list[float] = []
    data_highs: list[float] = []

    for idx in range(n_rows):
        is_header = idx in header_set or (
            _is_missing(est_raw[idx]) and _is_missing(lo_raw[idx]) and _is_missing(hi_raw[idx])
        )
        if is_header:
            parsed_rows.append({"is_header": True, "label": label_list[idx]})
            continue

        est = _parse_float(est_raw[idx], name=f"estimates[{idx}]")
        lo = _parse_float(lo_raw[idx], name=f"lower[{idx}]")
        hi = _parse_float(hi_raw[idx], name=f"upper[{idx}]")
        if est is None or lo is None or hi is None:
            raise ValueError(
                f"Row {idx} ({label_list[idx]!r}) has incomplete estimate/CI bounds"
            )
        if lo > est or hi < est:
            raise ValueError(
                f"confidence interval bounds must bracket each estimate "
                f"(row {idx}: lower={lo}, estimate={est}, upper={hi})"
            )
        if log_scale and (lo <= 0.0 or est <= 0.0 or hi <= 0.0):
            raise ValueError(
                f"log_scale=True requires strictly positive estimates and confidence bounds "
                f"(row {idx} {label_list[idx]!r}: lower={lo}, estimate={est}, upper={hi})"
            )

        p_val: float | None = None
        if p_raw_list is not None and not _is_missing(p_raw_list[idx]):
            p_val = _parse_float(p_raw_list[idx], name=f"p_values[{idx}]")
            if p_val is not None and not (0.0 <= p_val <= 1.0):
                raise ValueError(f"p_values[{idx}] must be in [0, 1], got {p_val}")

        n_val = None if (n_raw_list is None or _is_missing(n_raw_list[idx])) else n_raw_list[idx]

        data_lows.append(lo)
        data_highs.append(hi)
        parsed_rows.append(
            {
                "is_header": False,
                "is_summary": idx in summary_set,
                "label": label_list[idx],
                "estimate": est,
                "lower": lo,
                "upper": hi,
                "p_value": p_val,
                "n_value": n_val,
                "color": (
                    row_colors[idx % len(row_colors)]
                    if row_colors is not None
                    else color
                ),
            }
        )

    if not data_lows:
        raise ValueError("Forest plot requires at least one non-header data row")

    y_coords = np.arange(n_rows, dtype=float)[::-1]

    # Vertical null line (2-point Line2D with both x-endpoints == resolved_null)
    ax.axvline(resolved_null, color=PALETTE["gray_mid"], linewidth=1.2, linestyle="--", zorder=1)

    for idx, rec in enumerate(parsed_rows):
        y = float(y_coords[idx])
        if rec["is_header"]:
            continue
        est = float(rec["estimate"])
        lo = float(rec["lower"])
        hi = float(rec["upper"])
        c = str(rec["color"])

        if rec["is_summary"]:
            diamond = Polygon(
                [(lo, y), (est, y + 0.24), (hi, y), (est, y - 0.24)],
                closed=True,
                facecolor=c,
                edgecolor="#1A1A1A",
                linewidth=0.9,
                zorder=4,
            )
            ax.add_patch(diamond)
        else:
            ax.errorbar(
                [est],
                [y],
                xerr=[[est - lo], [hi - est]],
                fmt="o",
                color=c,
                ecolor=c,
                markersize=marker_size,
                linewidth=linewidth,
                capsize=2.8,
                zorder=3,
            )

    ax.set_yticks(y_coords)
    ax.set_yticklabels(label_list)
    for tick_lbl, rec in zip(ax.get_yticklabels(), parsed_rows):
        if rec["is_header"] or rec.get("is_summary"):
            tick_lbl.set_fontweight("bold")

    data_min = min(min(data_lows), resolved_null)
    data_max = max(max(data_highs), resolved_null)

    if log_scale:
        ax.set_xscale("log")
        log_min = math.log10(data_min)
        log_max = math.log10(data_max)
        log_span = max(log_max - log_min, 0.35)
        left_lim = 10.0 ** (log_min - 0.08 * log_span)
        data_right = 10.0 ** (log_max + 0.08 * log_span)

        if show_table:
            has_p = p_raw_list is not None and any(not _is_missing(v) for v in p_raw_list)
            has_n = n_raw_list is not None and any(not _is_missing(v) for v in n_raw_list)
            est_x = 10.0 ** (log_max + 0.14 * log_span)
            p_x = 10.0 ** (log_max + 0.78 * log_span) if has_p else None
            n_x = 10.0 ** (log_max + (1.14 if has_p else 0.78) * log_span) if has_n else None
            extra_factor = 0.76 + (0.36 if has_p else 0.0) + (0.24 if has_n else 0.0)
            right_lim = 10.0 ** (log_max + extra_factor * log_span)
            ax.set_xlim(left_lim, right_lim)

            # Place crisp numeric x-ticks strictly across the data region
            candidate_ticks = [
                v for v in (0.1, 0.2, 0.25, 0.5, 1.0, 2.0, 4.0, 5.0, 10.0, 20.0)
                if left_lim <= v <= data_right
            ]
            if len(candidate_ticks) < 3:
                candidate_ticks = sorted(set([round(data_min, 2), resolved_null, round(data_max, 2)]))
            ax.xaxis.set_major_locator(FixedLocator(candidate_ticks))
            ax.xaxis.set_major_formatter(FuncFormatter(lambda val, _pos: f"{val:g}"))
            ax.xaxis.set_minor_locator(FixedLocator([]))
        else:
            ax.set_xlim(left_lim, data_right)
            est_x = p_x = n_x = None
    else:
        span = max(data_max - data_min, 1e-6)
        left_lim = data_min - 0.08 * span
        data_right = data_max + 0.08 * span
        if show_table:
            has_p = p_raw_list is not None and any(not _is_missing(v) for v in p_raw_list)
            has_n = n_raw_list is not None and any(not _is_missing(v) for v in n_raw_list)
            est_x = data_max + 0.14 * span
            p_x = data_max + 0.78 * span if has_p else None
            n_x = data_max + (1.14 if has_p else 0.78) * span if has_n else None
            extra_factor = 0.76 + (0.36 if has_p else 0.0) + (0.24 if has_n else 0.0)
            right_lim = data_max + extra_factor * span
            ax.set_xlim(left_lim, right_lim)
            data_ticks = [t for t in ax.get_xticks() if left_lim <= t <= data_right]
            if len(data_ticks) < 2:
                data_ticks = [round(v, 2) for v in np.linspace(data_min, data_max, 4)]
            ax.set_xticks(data_ticks)
        else:
            ax.set_xlim(left_lim, data_right)
            est_x = p_x = n_x = None

    if show_table and est_x is not None:
        header_y = float(n_rows - 0.18)
        est_header = f"{measure} (95% CI)" if measure else "Estimate (95% CI)"
        ax.text(est_x, header_y, est_header, ha="left", va="center", fontsize=8.5, fontweight="bold")
        if p_x is not None:
            ax.text(p_x, header_y, "p", ha="left", va="center", fontsize=8.5, fontweight="bold")
        if n_x is not None:
            ax.text(n_x, header_y, "n", ha="left", va="center", fontsize=8.5, fontweight="bold")
        ax.axhline(n_rows - 0.48, color=PALETTE["gray_mid"], linewidth=0.7, alpha=0.65)

        fmt_s = f".{digits}f"
        for idx, rec in enumerate(parsed_rows):
            if rec["is_header"]:
                continue
            y = float(y_coords[idx])
            weight = "bold" if rec.get("is_summary") else "normal"
            est_str = (
                f"{rec['estimate']:{fmt_s}} ({rec['lower']:{fmt_s}}, {rec['upper']:{fmt_s}})"
            )
            ax.text(est_x, y, est_str, ha="left", va="center", fontsize=8.2, fontweight=weight)
            if p_x is not None and rec["p_value"] is not None:
                p_str = format_pvalue(
                    rec["p_value"],
                    style="explicit_p",
                    domain_context=domain_context,
                    prefix="",
                ).lstrip("= ").strip()
                ax.text(p_x, y, p_str, ha="left", va="center", fontsize=8.2, fontweight=weight)
            if n_x is not None and rec["n_value"] is not None:
                ax.text(n_x, y, str(rec["n_value"]), ha="left", va="center", fontsize=8.2, fontweight=weight)

        ax.set_ylim(-0.7, n_rows + 0.35)
    else:
        ax.set_ylim(-0.7, n_rows - 0.3)

    if xlabel:
        ax.set_xlabel(xlabel)
    elif measure:
        ax.set_xlabel(f"{measure} (95% CI)")

    return ax


# Alias for direct clinical imports
make_forest_plot = make_forest_plot_clinical


# ---------------------------------------------------------------------------
# Feature #36: Bland–Altman agreement plot
# ---------------------------------------------------------------------------


def make_bland_altman(
    ax: Axes,
    x: Any,
    y: Sequence[Any] | None = None,
    *,
    percent_diff: bool = False,
    stats: Mapping[str, Any] | str | Path | None = None,
    show_ci: bool = True,
    ci_level: float = 0.95,
    loa_multiplier: float = 1.96,
    color: str = PALETTE["blue_main"],
    bias_color: str = PALETTE["red_strong"],
    loa_color: str = PALETTE["gray_dark"],
    xlabel: str | None = None,
    ylabel: str | None = None,
    col1: str | None = None,
    col2: str | None = None,
    size: float = 42.0,
    alpha: float = 0.78,
) -> dict[str, Any]:
    """Render a Bland–Altman method-comparison plot with bias, ±1.96 SD LoA, and optional 95% CI bands."""

    if y is None:
        if not _is_row_sequence(x):
            raise ValueError("Provide either paired sequences (x, y) or a sequence of row dicts")
        rows = list(x)
        first = rows[0]
        if col1 is not None and col2 is not None:
            c1, c2 = col1, col2
        else:
            candidates = (("method1", "method2"), ("m1", "m2"), ("x", "y"), ("rater1", "rater2"))
            matched = next(((a, b) for a, b in candidates if a in first and b in first), None)
            if matched is None:
                raise ValueError(
                    f"Could not infer paired columns for Bland–Altman from {sorted(first.keys())}; "
                    "pass col1 and col2 explicitly"
                )
            c1, c2 = matched
        x_raw = [row.get(c1) for row in rows]
        y_raw = [row.get(c2) for row in rows]
    else:
        x_raw = list(x)
        y_raw = list(y)
        if len(x_raw) != len(y_raw):
            raise ValueError(f"x (len={len(x_raw)}) and y (len={len(y_raw)}) must have equal length")

    xs: list[float] = []
    ys: list[float] = []
    missing_n = 0
    for xi, yi in zip(x_raw, y_raw):
        px = _parse_float(xi, name="x")
        py = _parse_float(yi, name="y")
        if px is None or py is None:
            missing_n += 1
            continue
        xs.append(px)
        ys.append(py)

    n = len(xs)
    if n < 2:
        raise ValueError(f"Bland–Altman plot requires at least 2 complete pairs, got {n}")

    x_arr = np.asarray(xs, dtype=np.float64)
    y_arr = np.asarray(ys, dtype=np.float64)
    means = 0.5 * (x_arr + y_arr)
    if percent_diff:
        if np.any(np.isclose(means, 0.0, atol=1e-15)):
            raise ValueError("Cannot compute percent difference when pair mean equals zero")
        diffs = 100.0 * (x_arr - y_arr) / means
    else:
        diffs = x_arr - y_arr

    bias = float(np.mean(diffs))
    sd_diff = float(np.std(diffs, ddof=1))
    loa_lower = bias - float(loa_multiplier) * sd_diff
    loa_upper = bias + float(loa_multiplier) * sd_diff

    stats_payload = _load_stats_if_needed(stats)
    ag = stats_payload.get("agreement") if isinstance(stats_payload, Mapping) else None

    bias_ci: tuple[float, float] | None = None
    loa_lo_ci: tuple[float, float] | None = None
    loa_hi_ci: tuple[float, float] | None = None

    if isinstance(ag, Mapping):
        if isinstance(ag.get("bias_ci"), Sequence) and len(ag["bias_ci"]) == 2:
            if ag["bias_ci"][0] is not None and ag["bias_ci"][1] is not None:
                bias_ci = (float(ag["bias_ci"][0]), float(ag["bias_ci"][1]))
        if isinstance(ag.get("loa_lower_ci"), Sequence) and len(ag["loa_lower_ci"]) == 2:
            if ag["loa_lower_ci"][0] is not None and ag["loa_lower_ci"][1] is not None:
                loa_lo_ci = (float(ag["loa_lower_ci"][0]), float(ag["loa_lower_ci"][1]))
        if isinstance(ag.get("loa_upper_ci"), Sequence) and len(ag["loa_upper_ci"]) == 2:
            if ag["loa_upper_ci"][0] is not None and ag["loa_upper_ci"][1] is not None:
                loa_hi_ci = (float(ag["loa_upper_ci"][0]), float(ag["loa_upper_ci"][1]))

    if show_ci and bias_ci is None and sd_diff > 0.0:
        # Use exact scipy t quantile if available; fall back cleanly to normal quantile
        try:
            from scipy import stats as scipy_stats

            crit = float(scipy_stats.t.ppf(1.0 - (1.0 - ci_level) / 2.0, df=n - 1))
        except ImportError:
            crit = _normal_quantile(1.0 - (1.0 - ci_level) / 2.0)
        se_bias = sd_diff / math.sqrt(n)
        se_loa = sd_diff * math.sqrt((1.0 / n) + (float(loa_multiplier) ** 2) / (2.0 * (n - 1)))
        bias_ci = (bias - crit * se_bias, bias + crit * se_bias)
        loa_lo_ci = (loa_lower - crit * se_loa, loa_lower + crit * se_loa)
        loa_hi_ci = (loa_upper - crit * se_loa, loa_upper + crit * se_loa)

    if show_ci:
        if bias_ci is not None:
            ax.axhspan(bias_ci[0], bias_ci[1], color=bias_color, alpha=0.11, linewidth=0, zorder=1)
        if loa_lo_ci is not None:
            ax.axhspan(loa_lo_ci[0], loa_lo_ci[1], color=loa_color, alpha=0.09, linewidth=0, zorder=1)
        if loa_hi_ci is not None:
            ax.axhspan(loa_hi_ci[0], loa_hi_ci[1], color=loa_color, alpha=0.09, linewidth=0, zorder=1)

    ax.scatter(
        means,
        diffs,
        color=color,
        s=size,
        alpha=alpha,
        edgecolors="white",
        linewidths=0.6,
        zorder=3,
    )

    ax.axhline(bias, color=bias_color, linewidth=1.6, linestyle="-", zorder=2)
    ax.axhline(loa_upper, color=loa_color, linewidth=1.3, linestyle="--", zorder=2)
    ax.axhline(loa_lower, color=loa_color, linewidth=1.3, linestyle="--", zorder=2)

    x_min, x_max = float(np.min(means)), float(np.max(means))
    x_span = max(x_max - x_min, 1.0)
    ax.set_xlim(x_min - 0.06 * x_span, x_max + 0.34 * x_span)

    y_vals_all = [float(np.min(diffs)), float(np.max(diffs)), loa_lower, loa_upper]
    if show_ci and loa_lo_ci is not None and loa_hi_ci is not None:
        y_vals_all.extend([loa_lo_ci[0], loa_hi_ci[1]])
    y_min, y_max = min(y_vals_all), max(y_vals_all)
    y_span = max(y_max - y_min, 1e-6)
    ax.set_ylim(y_min - 0.14 * y_span, y_max + 0.14 * y_span)

    annot_x = x_max + 0.05 * x_span
    ax.text(annot_x, loa_upper, f"+{loa_multiplier:g} SD: {loa_upper:.2f}", va="center", ha="left", fontsize=8.0, color=loa_color)
    ax.text(annot_x, bias, f"Bias: {bias:.2f}", va="center", ha="left", fontsize=8.2, fontweight="bold", color=bias_color)
    ax.text(annot_x, loa_lower, f"-{loa_multiplier:g} SD: {loa_lower:.2f}", va="center", ha="left", fontsize=8.0, color=loa_color)

    ax.set_xlabel(xlabel or "Mean of two methods")
    ax.set_ylabel(ylabel or ("Percent difference (%)" if percent_diff else "Difference (Method 1 - Method 2)"))

    return {
        "ax": ax,
        "n": n,
        "missing_n": missing_n,
        "bias": bias,
        "sd_diff": sd_diff,
        "loa_lower": loa_lower,
        "loa_upper": loa_upper,
        "percent_diff": bool(percent_diff),
    }


# ---------------------------------------------------------------------------
# Feature #37: Waterfall plot (RECIST best percent change)
# ---------------------------------------------------------------------------


def make_waterfall_plot(
    ax: Axes,
    data: Any,
    *,
    labels: Sequence[str] | None = None,
    groups: Sequence[str] | None = None,
    sort: str = "descending",
    recist_lines: bool = True,
    pr_threshold: float = -30.0,
    pd_threshold: float = 20.0,
    colors: Mapping[str, str] | Sequence[str] | None = None,
    xlabel: str = "Patients",
    ylabel: str = "Best change from baseline (%)",
    value_col: str | None = None,
    label_col: str | None = None,
    group_col: str | None = None,
    show_patient_labels: bool | None = None,
    bar_width: float = 0.78,
) -> dict[str, Any]:
    """Render an oncology RECIST waterfall plot sorted by best percent change."""

    if _is_row_sequence(data):
        rows = list(data)
        first = rows[0]
        vcol = value_col or next(
            (c for c in ("change", "pct_change", "best_change", "value") if c in first), None
        )
        if vcol is None:
            raise ValueError(
                f"Could not find percent change column in {sorted(first.keys())}; pass value_col"
            )
        lcol = label_col or next(
            (c for c in ("patient", "patient_id", "subject", "id", "label") if c in first), None
        )
        gcol = group_col or next(
            (c for c in ("response", "group", "arm", "subgroup") if c in first), None
        )
        raw_vals = [row.get(vcol) for row in rows]
        raw_labels = (
            list(labels)
            if labels is not None
            else ([str(row.get(lcol)) for row in rows] if lcol else [f"P{i + 1}" for i in range(len(rows))])
        )
        raw_groups = (
            list(groups)
            if groups is not None
            else (
                [str(row.get(gcol)) for row in rows]
                if gcol and any(not _is_missing(row.get(gcol)) for row in rows)
                else None
            )
        )
    else:
        raw_vals = list(data)
        if not raw_vals:
            raise ValueError("Waterfall data must not be empty")
        raw_labels = (
            [str(lbl) for lbl in labels]
            if labels is not None
            else [f"P{i + 1}" for i in range(len(raw_vals))]
        )
        raw_groups = [str(g) for g in groups] if groups is not None else None

    if len(raw_labels) != len(raw_vals):
        raise ValueError("labels must match data length")
    if raw_groups is not None and len(raw_groups) != len(raw_vals):
        raise ValueError("groups must match data length")

    records: list[dict[str, Any]] = []
    missing_n = 0
    for idx, val in enumerate(raw_vals):
        fv = _parse_float(val, name="change")
        if fv is None:
            missing_n += 1
            continue
        grp = raw_groups[idx].strip() if raw_groups is not None and not _is_missing(raw_groups[idx]) else "All"
        records.append({"label": raw_labels[idx], "change": fv, "group": grp, "_idx": idx})

    if not records:
        raise ValueError("No evaluable waterfall observations found")

    sort_key = str(sort).strip().casefold()
    if sort_key == "descending":
        records.sort(key=lambda r: (-r["change"], r["_idx"]))
    elif sort_key == "ascending":
        records.sort(key=lambda r: (r["change"], r["_idx"]))
    elif sort_key in {"none", "input"}:
        pass
    else:
        raise ValueError(f"Unsupported sort mode {sort!r}; expected 'descending', 'ascending', or 'none'")

    group_names = list(dict.fromkeys(r["group"] for r in records))
    color_map = _resolve_color_map(group_names, colors, preferred_map=_RECIST_COLORS)

    xs = np.arange(len(records), dtype=float)
    heights = [float(r["change"]) for r in records]
    bar_colors = [color_map[r["group"]] for r in records]

    ax.bar(
        xs,
        heights,
        width=bar_width,
        color=bar_colors,
        edgecolor="#222222",
        linewidth=0.5,
        zorder=3,
    )

    ax.axhline(0.0, color="#222222", linewidth=0.9, zorder=2)
    if recist_lines:
        ax.axhline(pd_threshold, color=PALETTE.get("red_strong", "#C62828"), linewidth=1.1, linestyle="--", zorder=2)
        ax.axhline(pr_threshold, color=PALETTE.get("teal", "#1B9E77"), linewidth=1.1, linestyle="--", zorder=2)

    if raw_groups is not None and len(group_names) > 1:
        handles = [
            Line2D([0], [0], color=color_map[g], linewidth=6, label=g)
            for g in group_names
        ]
        ax.legend(handles=handles, frameon=False, loc="upper right")

    want_labels = show_patient_labels if show_patient_labels is not None else (len(records) <= 18)
    if want_labels:
        ax.set_xticks(xs)
        ax.set_xticklabels([r["label"] for r in records], rotation=45, ha="right", fontsize=8.0)
    else:
        ax.set_xticks([])

    y_lo = min(min(heights), pr_threshold if recist_lines else 0.0, 0.0)
    y_hi = max(max(heights), pd_threshold if recist_lines else 0.0, 0.0)
    y_pad = max(0.1 * (y_hi - y_lo), 5.0)
    ax.set_ylim(y_lo - y_pad, y_hi + y_pad)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)

    return {
        "ax": ax,
        "n": len(records),
        "missing_n": missing_n,
        "order": [r["label"] for r in records],
        "changes": heights,
    }


# ---------------------------------------------------------------------------
# Feature #38: Swimmer plot (sorted durations, ongoing arrows, milestones)
# ---------------------------------------------------------------------------


def make_swimmer_plot(
    ax: Axes,
    data: Any,
    *,
    durations: Sequence[float] | None = None,
    groups: Sequence[str] | None = None,
    ongoing: Sequence[Any] | None = None,
    events: Sequence[Mapping[str, Any]] | None = None,
    sort: str = "descending",
    colors: Mapping[str, str] | Sequence[str] | None = None,
    xlabel: str = "Duration (months)",
    ylabel: str = "Patient",
    patient_col: str = "patient",
    duration_col: str = "duration",
    group_col: str = "group",
    ongoing_col: str = "ongoing",
    event_time_col: str = "event_time",
    event_label_col: str = "event_label",
    bar_height: float = 0.62,
) -> dict[str, Any]:
    """Render an oncology swimmer plot with sorted durations, ongoing arrows, and milestones."""

    patients_map: dict[str, dict[str, Any]] = {}
    if _is_row_sequence(data):
        rows = list(data)
        first = rows[0]
        pcol = patient_col if patient_col in first else next(
            (c for c in ("patient", "patient_id", "subject", "id", "row") if c in first), None
        )
        dcol = duration_col if duration_col in first else next(
            (c for c in ("duration", "time", "end") if c in first), None
        )
        if pcol is None or dcol is None:
            raise ValueError(
                f"Swimmer row input requires patient and duration columns; available: {sorted(first.keys())}"
            )
        for idx, row in enumerate(rows):
            pid = str(row.get(pcol, "")).strip()
            dur = _parse_float(row.get(dcol), name="duration")
            if not pid or dur is None:
                continue
            if dur < 0.0:
                raise ValueError(f"Swimmer duration must be non-negative, got {dur} for {pid!r}")
            grp_raw = row.get(group_col)
            grp = str(grp_raw).strip() if not _is_missing(grp_raw) else "All"
            ong_raw = row.get(ongoing_col)
            ong = bool(_parse_binary(ong_raw, name="ongoing")) if not _is_missing(ong_raw) else False

            rec = patients_map.get(pid)
            if rec is None:
                rec = {
                    "patient": pid,
                    "duration": dur,
                    "group": grp,
                    "ongoing": ong,
                    "milestones": [],
                    "_idx": idx,
                }
                patients_map[pid] = rec
            else:
                rec["duration"] = max(float(rec["duration"]), dur)
                rec["ongoing"] = bool(rec["ongoing"] or ong)

            ev_t = _parse_float(row.get(event_time_col), name="event_time")
            ev_lbl = row.get(event_label_col)
            if ev_t is not None and not _is_missing(ev_lbl):
                rec["milestones"].append((ev_t, str(ev_lbl).strip()))
    else:
        if durations is None:
            raise ValueError("Provide row dicts or (patients, durations=...)")
        p_list = [str(p) for p in data]
        d_list = list(durations)
        if len(p_list) != len(d_list):
            raise ValueError("patients and durations must have equal length")
        g_list = [str(g) for g in groups] if groups is not None else ["All"] * len(p_list)
        o_list = list(ongoing) if ongoing is not None else [False] * len(p_list)
        for idx, (pid, dur_raw, grp, ong_raw) in enumerate(zip(p_list, d_list, g_list, o_list)):
            dur = _parse_float(dur_raw, name="duration")
            if dur is None:
                continue
            if dur < 0.0:
                raise ValueError(f"Swimmer duration must be non-negative, got {dur} for {pid!r}")
            ong = bool(_parse_binary(ong_raw, name="ongoing")) if not _is_missing(ong_raw) else False
            patients_map[pid] = {
                "patient": pid,
                "duration": dur,
                "group": grp,
                "ongoing": ong,
                "milestones": [],
                "_idx": idx,
            }

    if events is not None:
        for ev in events:
            pid = str(ev.get(patient_col) or ev.get("patient") or ev.get("subject") or "").strip()
            ev_t = _parse_float(ev.get("time") if "time" in ev else ev.get(event_time_col), name="event_time")
            ev_lbl = ev.get("label") if "label" in ev else ev.get(event_label_col)
            if pid in patients_map and ev_t is not None and not _is_missing(ev_lbl):
                patients_map[pid]["milestones"].append((ev_t, str(ev_lbl).strip()))

    records = list(patients_map.values())
    if not records:
        raise ValueError("No evaluable swimmer observations found")

    sort_key = str(sort).strip().casefold()
    if sort_key == "descending":
        records.sort(key=lambda r: (-r["duration"], r["_idx"]))
    elif sort_key == "ascending":
        records.sort(key=lambda r: (r["duration"], r["_idx"]))
    elif sort_key in {"none", "input"}:
        pass
    else:
        raise ValueError(f"Unsupported sort mode {sort!r}; expected 'descending', 'ascending', or 'none'")

    group_names = list(dict.fromkeys(r["group"] for r in records))
    color_map = _resolve_color_map(group_names, colors)

    ys = np.arange(len(records), dtype=float)
    bar_widths = [float(r["duration"]) for r in records]
    bar_colors = [color_map[r["group"]] for r in records]
    max_dur = max(bar_widths) if bar_widths else 1.0

    ax.barh(
        ys,
        bar_widths,
        height=bar_height,
        color=bar_colors,
        edgecolor="#222222",
        linewidth=0.5,
        alpha=0.88,
        zorder=2,
    )

    # Ongoing right-arrows
    ongoing_xs = [float(r["duration"]) + 0.022 * max_dur for r in records if r["ongoing"]]
    ongoing_ys = [float(y) for y, r in zip(ys, records) if r["ongoing"]]
    has_ongoing = bool(ongoing_xs)
    if has_ongoing:
        ax.scatter(
            ongoing_xs,
            ongoing_ys,
            marker=">",
            s=44,
            color="#1F1F1F",
            zorder=4,
            label="Ongoing",
        )

    # Milestone / response event markers
    milestone_buckets: dict[str, tuple[list[float], list[float]]] = defaultdict(lambda: ([], []))
    for y_pos, rec in zip(ys, records):
        for ev_t, ev_lbl in rec["milestones"]:
            mx, my = milestone_buckets[ev_lbl]
            mx.append(ev_t)
            my.append(float(y_pos))

    milestone_handles: list[Line2D] = []
    for m_idx, (ev_lbl, (mx, my)) in enumerate(milestone_buckets.items()):
        if ev_lbl in _EVENT_MARKERS:
            mk, mc = _EVENT_MARKERS[ev_lbl]
        else:
            mk = _FALLBACK_MARKERS[m_idx % len(_FALLBACK_MARKERS)]
            mc = DEFAULT_COLORS[m_idx % len(DEFAULT_COLORS)]
        ax.scatter(
            mx,
            my,
            marker=mk,
            s=56 if mk != "*" else 82,
            color=mc,
            edgecolors="white",
            linewidths=0.6,
            zorder=5,
        )
        milestone_handles.append(
            Line2D(
                [0],
                [0],
                marker=mk,
                linestyle="none",
                markersize=6.5,
                markerfacecolor=mc,
                markeredgecolor="white",
                label=ev_lbl,
            )
        )

    ax.set_yticks(ys)
    ax.set_yticklabels([r["patient"] for r in records], fontsize=8.0)
    ax.invert_yaxis()
    ax.set_xlim(0.0, max_dur * 1.15)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)

    legend_handles: list[Line2D] = []
    if len(group_names) > 1:
        for g in group_names:
            legend_handles.append(Line2D([0], [0], color=color_map[g], linewidth=6, label=g))
    if has_ongoing:
        legend_handles.append(
            Line2D([0], [0], marker=">", linestyle="none", markersize=6.5, color="#1F1F1F", label="Ongoing")
        )
    legend_handles.extend(milestone_handles)
    if legend_handles:
        ax.legend(handles=legend_handles, frameon=False, loc="lower right", fontsize=8.0)

    return {
        "ax": ax,
        "n": len(records),
        "order": [r["patient"] for r in records],
        "durations": bar_widths,
    }


# ---------------------------------------------------------------------------
# Feature #39: Spider plot & longitudinal trajectories
# ---------------------------------------------------------------------------


def make_spider_plot(
    ax: Axes,
    data: Any,
    *,
    patient_col: str = "patient",
    time_col: str = "time",
    value_col: str = "change",
    group_col: str = "group",
    recist_lines: bool = True,
    pr_threshold: float = -30.0,
    pd_threshold: float = 20.0,
    colors: Mapping[str, str] | Sequence[str] | None = None,
    xlabel: str = "Time",
    ylabel: str = "Change from baseline (%)",
    linewidth: float = 1.4,
    marker: str = "o",
    markersize: float = 4.0,
    alpha: float = 0.84,
) -> dict[str, Any]:
    """Render per-patient longitudinal trajectories preserving missing-visit gaps honestly."""

    trajectories: dict[str, dict[str, Any]] = {}
    missing_n = 0

    if _is_row_sequence(data):
        rows = list(data)
        first = rows[0]
        pcol = patient_col if patient_col in first else next(
            (c for c in ("patient", "patient_id", "subject", "id") if c in first), None
        )
        tcol = time_col if time_col in first else next(
            (c for c in ("time", "week", "day", "visit", "x") if c in first), None
        )
        vcol = value_col if value_col in first else next(
            (c for c in ("change", "pct_change", "value", "y") if c in first), None
        )
        if pcol is None or tcol is None or vcol is None:
            raise ValueError(
                f"Spider plot requires patient, time, and value columns; available: {sorted(first.keys())}"
            )
        has_group_col = group_col in first
        for row in rows:
            pid = str(row.get(pcol, "")).strip()
            t_val = _parse_float(row.get(tcol), name="time")
            v_val = _parse_float(row.get(vcol), name="change")
            if not pid or t_val is None or v_val is None:
                missing_n += 1
                continue
            grp_raw = row.get(group_col) if has_group_col else None
            grp = str(grp_raw).strip() if not _is_missing(grp_raw) else "All"
            rec = trajectories.setdefault(pid, {"group": grp, "points": []})
            rec["points"].append((t_val, v_val))
    elif isinstance(data, Mapping):
        for pid, entry in data.items():
            if isinstance(entry, Mapping):
                ts = list(entry.get("time") or entry.get("x") or ())
                vs = list(entry.get("change") or entry.get("y") or ())
                grp = str(entry.get("group", "All"))
            elif isinstance(entry, tuple) and len(entry) == 2:
                ts, vs = list(entry[0]), list(entry[1])
                grp = "All"
            else:
                raise ValueError(f"Unsupported trajectory entry for patient {pid!r}")
            if len(ts) != len(vs):
                raise ValueError(f"Patient {pid!r} time and change lengths do not match")
            pts: list[tuple[float, float]] = []
            for ti, vi in zip(ts, vs):
                pt = _parse_float(ti, name="time")
                pv = _parse_float(vi, name="change")
                if pt is None or pv is None:
                    missing_n += 1
                    continue
                pts.append((pt, pv))
            if pts:
                trajectories[str(pid)] = {"group": grp, "points": pts}
    else:
        raise TypeError("data must be a sequence of row dicts or mapping of patient trajectories")

    if not trajectories:
        raise ValueError("No evaluable longitudinal trajectory observations found")

    group_names = list(dict.fromkeys(rec["group"] for rec in trajectories.values()))
    color_map = _resolve_color_map(group_names, colors)

    ax.axhline(0.0, color="#222222", linewidth=0.9, zorder=1)
    if recist_lines:
        ax.axhline(pd_threshold, color=PALETTE.get("red_strong", "#C62828"), linewidth=1.1, linestyle="--", zorder=1)
        ax.axhline(pr_threshold, color=PALETTE.get("teal", "#1B9E77"), linewidth=1.1, linestyle="--", zorder=1)

    labeled_groups: set[str] = set()
    all_ys: list[float] = []
    for rec in trajectories.values():
        pts_sorted = sorted(rec["points"], key=lambda pair: pair[0])
        tx = [p[0] for p in pts_sorted]
        ty = [p[1] for p in pts_sorted]
        all_ys.extend(ty)
        grp = rec["group"]
        lbl = grp if (len(group_names) > 1 and grp not in labeled_groups) else None
        if lbl is not None:
            labeled_groups.add(grp)
        ax.plot(
            tx,
            ty,
            color=color_map[grp],
            linewidth=linewidth,
            marker=marker,
            markersize=markersize,
            alpha=alpha,
            label=lbl,
            zorder=3,
        )

    y_lo = min(min(all_ys), pr_threshold if recist_lines else 0.0, 0.0)
    y_hi = max(max(all_ys), pd_threshold if recist_lines else 0.0, 0.0)
    y_pad = max(0.1 * (y_hi - y_lo), 5.0)
    ax.set_ylim(y_lo - y_pad, y_hi + y_pad)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    if len(group_names) > 1:
        ax.legend(frameon=False, loc="upper right")

    return {
        "ax": ax,
        "n_patients": len(trajectories),
        "missing_n": missing_n,
        "groups": group_names,
    }


# ---------------------------------------------------------------------------
# Feature #40: Proportions comparison with Wilson / Clopper–Pearson CI
# ---------------------------------------------------------------------------


def _compute_proportion_ci(events: int, total: int, *, ci_method: str, ci_level: float) -> tuple[float, float]:
    key = str(ci_method).strip().casefold()
    if key == "wilson":
        return _wilson_ci(events, total, ci_level=ci_level)
    if key in {"clopper_pearson", "exact", "beta"}:
        from ..stats.descriptive import proportion_ci

        return proportion_ci(events, total, ci_level=ci_level, method="clopper_pearson")
    raise ValueError(
        f"Unsupported ci_method {ci_method!r}; expected 'wilson' or 'clopper_pearson'"
    )


def make_proportions_plot(
    ax: Axes,
    data: Any,
    *,
    ci_method: str = "wilson",
    ci_level: float = 0.95,
    stats: Mapping[str, Any] | str | Path | None = None,
    stats_result: Mapping[str, Any] | str | Path | None = None,
    p_style: str = "explicit_p",
    domain_context: str = "clinical",
    group_order: Sequence[str] | None = None,
    colors: Mapping[str, str] | Sequence[str] | None = None,
    style: str = "point",
    show_counts: bool = True,
    xlabel: str | None = None,
    ylabel: str | None = None,
    group_col: str = "group",
    events_col: str = "events",
    total_col: str = "total",
    event_col: str = "event",
) -> dict[str, Any]:
    """Render grouped proportions with exact Wilson/Clopper-Pearson CI and explicit k/n denominators."""

    if stats is not None and stats_result is not None:
        raise ValueError("Pass either 'stats' or 'stats_result', not both")
    stats_payload = _load_stats_if_needed(stats if stats is not None else stats_result)

    counts_by_group: dict[str, tuple[int, int, int]] = {}

    if isinstance(data, Mapping) and "descriptives" in data:
        # Pre-computed stats.json payload
        descs = data.get("descriptives") or []
        for item in descs:
            gname = str(item["group"])
            k = _parse_int(item["events"], name=f"{gname}.events")
            n = _parse_int(item["total"], name=f"{gname}.total")
            miss = int(item.get("missing_n") or 0)
            counts_by_group[gname] = (k, n, miss)
    elif isinstance(data, Mapping):
        for raw_g, entry in data.items():
            gname = str(raw_g).strip()
            if isinstance(entry, Mapping):
                k = _parse_int(entry["events"], name=f"{gname}.events")
                n = _parse_int(entry["total"], name=f"{gname}.total")
                miss = int(entry.get("missing_n") or 0)
                counts_by_group[gname] = (k, n, miss)
            elif isinstance(entry, tuple) and len(entry) == 2:
                k = _parse_int(entry[0], name=f"{gname}.events")
                n = _parse_int(entry[1], name=f"{gname}.total")
                counts_by_group[gname] = (k, n, 0)
            else:
                vals = [_parse_binary(v, name=gname) for v in entry]
                kept = [v for v in vals if v is not None]
                miss = len(vals) - len(kept)
                counts_by_group[gname] = (int(sum(kept)), len(kept), miss)
    elif _is_row_sequence(data):
        rows = list(data)
        first = rows[0]
        gcol = group_col if group_col in first else next(
            (c for c in ("group", "arm", "cohort", "category") if c in first), None
        )
        if gcol is None:
            raise ValueError(f"Could not find group column in {sorted(first.keys())}")

        if events_col in first and total_col in first:
            for row in rows:
                gname = str(row.get(gcol, "")).strip()
                if not gname:
                    raise ValueError("Missing group label in proportions table")
                k = _parse_int(row[events_col], name=f"{gname}.{events_col}")
                n = _parse_int(row[total_col], name=f"{gname}.{total_col}")
                pk, pn, pm = counts_by_group.get(gname, (0, 0, 0))
                counts_by_group[gname] = (pk + k, pn + n, pm)
        else:
            ecol = event_col if event_col in first else next(
                (c for c in ("event", "responder", "outcome", "status", "positive") if c in first), None
            )
            if ecol is None:
                raise ValueError(
                    f"Proportions rows require ({events_col!r}, {total_col!r}) or binary {event_col!r}; "
                    f"available: {sorted(first.keys())}"
                )
            for row in rows:
                gname = str(row.get(gcol, "")).strip()
                if not gname:
                    continue
                ev = _parse_binary(row.get(ecol), name=ecol)
                pk, pn, pm = counts_by_group.get(gname, (0, 0, 0))
                if ev is None:
                    counts_by_group[gname] = (pk, pn, pm + 1)
                else:
                    counts_by_group[gname] = (pk + ev, pn + 1, pm)
    else:
        raise TypeError("data must be a sequence of row dicts or mapping of group counts/binary arrays")

    if not counts_by_group:
        raise ValueError("No evaluable proportion groups found")

    ordered_groups = [str(g) for g in (group_order or list(counts_by_group.keys()))]
    for gname in ordered_groups:
        if gname not in counts_by_group:
            raise ValueError(f"Requested group {gname!r} not found in data")

    prop_records: list[dict[str, Any]] = []
    for gname in ordered_groups:
        k, n, miss = counts_by_group[gname]
        if n < 1:
            raise ValueError(f"Group {gname!r} has total=0 evaluable observations")
        if k < 0 or k > n:
            raise ValueError(f"Group {gname!r} events ({k}) must satisfy 0 <= events <= total ({n})")
        p_hat = float(k) / float(n)
        lo, hi = _compute_proportion_ci(k, n, ci_method=ci_method, ci_level=ci_level)
        prop_records.append(
            {
                "group": gname,
                "events": k,
                "total": n,
                "missing_n": miss,
                "proportion": p_hat,
                "ci_lower": lo,
                "ci_upper": hi,
                "ci_method": str(ci_method).strip().casefold(),
                "ci_level": float(ci_level),
            }
        )

    color_map = _resolve_color_map(ordered_groups, colors)
    xs = np.arange(len(prop_records), dtype=float)
    plot_style = str(style).strip().casefold()
    if plot_style not in {"point", "bar"}:
        raise ValueError(f"Unsupported proportions style {style!r}; expected 'point' or 'bar'")

    for idx, rec in enumerate(prop_records):
        x = float(xs[idx])
        p_hat = float(rec["proportion"])
        lo = float(rec["ci_lower"])
        hi = float(rec["ci_upper"])
        c = color_map[rec["group"]]

        if plot_style == "bar":
            ax.bar(
                x,
                p_hat,
                width=0.56,
                color=c,
                alpha=0.72,
                edgecolor="#222222",
                linewidth=0.8,
                zorder=2,
            )
            ax.errorbar(
                [x],
                [p_hat],
                yerr=[[p_hat - lo], [hi - p_hat]],
                fmt="none",
                ecolor="#222222",
                elinewidth=1.4,
                capsize=4.0,
                zorder=3,
            )
        else:
            ax.errorbar(
                [x],
                [p_hat],
                yerr=[[p_hat - lo], [hi - p_hat]],
                fmt="o",
                color=c,
                ecolor=c,
                markersize=7.0,
                elinewidth=1.6,
                capsize=4.0,
                zorder=3,
            )

        if show_counts:
            label_y = min(0.99, hi + 0.035) if hi < 0.93 else max(0.03, lo - 0.065)
            va_align = "bottom" if hi < 0.93 else "top"
            ax.text(
                x,
                label_y,
                f"{rec['events']}/{rec['total']}",
                ha="center",
                va=va_align,
                fontsize=8.5,
                color="#222222",
                zorder=4,
            )

    ax.set_xticks(xs)
    ax.set_xticklabels(ordered_groups)
    ax.set_xlim(-0.55, len(prop_records) - 0.45)
    ax.set_ylim(-0.02, 1.06)

    ci_pct = int(round(ci_level * 100))
    method_label = "Wilson" if str(ci_method).strip().casefold() == "wilson" else "Clopper–Pearson"
    ax.set_ylabel(ylabel or f"Proportion ({ci_pct}% {method_label} CI)")
    if xlabel:
        ax.set_xlabel(xlabel)

    brackets: list[dict[str, Any]] = []
    if stats_payload is not None and stats_payload.get("comparisons"):
        pos_map = {rec["group"]: float(xs[idx]) for idx, rec in enumerate(prop_records)}
        brackets = add_stat_brackets(
            ax,
            stats_payload,
            group_positions=pos_map,
            style=p_style,
            domain_context=domain_context,
        )

    return {
        "ax": ax,
        "proportions": prop_records,
        "brackets": brackets,
    }


__all__ = [
    "make_bland_altman",
    "make_forest_plot",
    "make_forest_plot_clinical",
    "make_kaplan_meier",
    "make_proportions_plot",
    "make_spider_plot",
    "make_swimmer_plot",
    "make_waterfall_plot",
]
