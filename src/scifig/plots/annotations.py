"""Clean-room statistical significance formatting and anti-collision bracket placement.

All annotations must originate from real validated statistical results
(``stats.json`` / ``scifig.stats`` outputs or validated comparison dicts with
finite numeric p-values). Fabricated labels without real p-values are rejected.
This module never imports ``matplotlib.pyplot`` so it remains safe inside
Fignimble ``def draw(fig):`` panels.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from matplotlib.axes import Axes

from ..stats.schema import load_stats_result

MANDATORY_EXPLICIT_P_DOMAINS: frozenset[str] = frozenset({"survival", "oncology"})
VALID_ANNOTATION_STYLES: frozenset[str] = frozenset({"explicit_p", "stars", "both"})

DEFAULT_STAR_THRESHOLDS: tuple[tuple[float, str], ...] = (
    (1e-4, "****"),
    (1e-3, "***"),
    (1e-2, "**"),
    (5e-2, "*"),
)


def _validate_finite_p(p_value: Any, *, name: str = "p_value") -> float:
    if isinstance(p_value, bool) or not isinstance(p_value, (int, float)):
        raise ValueError(f"{name} must be a finite numeric probability in [0, 1], got {p_value!r}")
    val = float(p_value)
    if (not math.isfinite(val)) or val < 0.0 or val > 1.0:
        raise ValueError(f"{name} must be a finite numeric probability in [0, 1], got {p_value!r}")
    return val


def _stars_for_p(
    p: float,
    thresholds: Sequence[tuple[float, str]] = DEFAULT_STAR_THRESHOLDS,
    *,
    ns_label: str = "ns",
) -> str:
    ordered = sorted(thresholds, key=lambda item: float(item[0]))
    for cutoff, symbol in ordered:
        if p < float(cutoff):
            return str(symbol)
    return ns_label


def format_pvalue(
    p_value: float,
    *,
    style: str = "explicit_p",
    domain_context: str = "experimental",
    min_threshold: float = 1e-3,
    nejm_style: bool = True,
    thresholds: Sequence[tuple[float, str]] = DEFAULT_STAR_THRESHOLDS,
    ns_label: str = "ns",
    prefix: str = "p",
) -> str:
    """Format a validated numeric p-value using Nature/NEJM conventions.

    - ``style="explicit_p"`` (default): explicit Nature/NEJM formatting
      (e.g. ``p < 0.001``, ``p = 0.004``, ``p = 0.031``, ``p = 0.42``).
    - ``style="stars"``: star notation (``ns``, ``*``, ``**``, ``***``, ``****``),
      permitted for experimental biology and **forbidden** in ``survival`` or
      ``oncology`` contexts (raises ``ValueError``).
    - ``style="both"``: explicit p-value followed by stars in parentheses when
      permitted; forbidden in ``survival`` or ``oncology`` contexts.
    """

    p = _validate_finite_p(p_value)
    st = str(style).strip().casefold()
    if st not in VALID_ANNOTATION_STYLES:
        raise ValueError(
            f"Unsupported annotation style {style!r}; expected one of {sorted(VALID_ANNOTATION_STYLES)}"
        )
    ctx = str(domain_context or "experimental").strip().casefold()
    if ctx in MANDATORY_EXPLICIT_P_DOMAINS and st != "explicit_p":
        raise ValueError(
            f"Explicit p-values are mandatory for domain_context={ctx!r}; "
            f"star notation ({style!r}) is not permitted for survival/oncology figures."
        )

    if st == "stars":
        return _stars_for_p(p, thresholds=thresholds, ns_label=ns_label)

    # Nature/NEJM explicit p-value formatting
    if p < min_threshold:
        if min_threshold == 1e-4:
            explicit = f"{prefix} < 0.0001"
        elif min_threshold == 1e-3:
            explicit = f"{prefix} < 0.001"
        else:
            explicit = f"{prefix} < {min_threshold:g}"
    elif nejm_style and p < 1e-3:
        explicit = f"{prefix} < 0.001"
    elif p < 0.01:
        explicit = f"{prefix} = {p:.4f}" if not nejm_style else f"{prefix} = {p:.3f}"
    elif p < 0.1:
        explicit = f"{prefix} = {p:.3f}"
    else:
        explicit = f"{prefix} = {p:.2f}"

    if st == "both":
        stars = _stars_for_p(p, thresholds=thresholds, ns_label=ns_label)
        return f"{explicit} ({stars})"
    return explicit


def _resolve_group_positions(
    ax: Axes,
    group_positions: Mapping[str, float] | Sequence[str] | None,
    *,
    orientation: str,
) -> dict[str, float]:
    if isinstance(group_positions, Mapping):
        return {str(k): float(v) for k, v in group_positions.items()}
    if group_positions is not None and not isinstance(group_positions, (str, bytes)):
        return {str(name): float(idx) for idx, name in enumerate(group_positions)}

    # Infer from axis tick labels/locations
    if orientation == "horizontal":
        ticks = list(ax.get_yticks())
        labels = [tick.get_text() for tick in ax.get_yticklabels()]
    else:
        ticks = list(ax.get_xticks())
        labels = [tick.get_text() for tick in ax.get_xticklabels()]

    inferred: dict[str, float] = {}
    for pos, text in zip(ticks, labels):
        cleaned = text.strip()
        if cleaned:
            inferred[cleaned] = float(pos)
    return inferred


def _extract_comparisons_and_context(
    stats_result: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path,
    domain_context: str | None,
) -> tuple[list[dict[str, Any]], str]:
    if isinstance(stats_result, (str, Path)):
        candidate = Path(stats_result)
        if not candidate.is_file():
            raise ValueError(
                f"stats_result must be a validated StatsResult mapping, sequence of comparisons, "
                f"or path to an existing stats.json file; got {stats_result!r}"
            )
        payload: Any = load_stats_result(candidate)
    else:
        payload = stats_result

    ctx = domain_context
    if isinstance(payload, Mapping):
        if ctx is None:
            design = payload.get("design")
            if isinstance(design, Mapping) and design.get("domain_context"):
                ctx = str(design["domain_context"])
        comps = payload.get("comparisons")
        if comps is None:
            raise ValueError(
                "stats_result mapping must contain a 'comparisons' list with real p-values"
            )
        if not isinstance(comps, Sequence) or isinstance(comps, (str, bytes)):
            raise ValueError("stats_result['comparisons'] must be a sequence of comparison records")
        records = [dict(item) for item in comps]
    elif isinstance(payload, Sequence) and not isinstance(payload, (str, bytes)):
        records = []
        for item in payload:
            if not isinstance(item, Mapping):
                raise ValueError(
                    "Each comparison entry must be a mapping with real numeric p-values; "
                    f"bare strings or scalars ({item!r}) are not permitted"
                )
            records.append(dict(item))
    else:
        raise ValueError(
            "stats_result must be a validated stats.json path, StatsResult mapping, "
            "or sequence of comparison mappings"
        )

    resolved_ctx = str(ctx or "experimental").strip().casefold()
    return records, resolved_ctx


def _data_span_bounds(ax: Axes, *, orientation: str) -> tuple[float, float]:
    if orientation == "horizontal":
        lo, hi = ax.get_xlim()
    else:
        lo, hi = ax.get_ylim()
    lo_f, hi_f = float(lo), float(hi)
    if not (math.isfinite(lo_f) and math.isfinite(hi_f)) or hi_f <= lo_f:
        return (0.0, 1.0)
    return (lo_f, hi_f)


def add_stat_brackets(
    ax: Axes,
    stats_result: Mapping[str, Any] | Sequence[Mapping[str, Any]] | str | Path,
    *,
    group_positions: Mapping[str, float] | Sequence[str] | None = None,
    style: str = "explicit_p",
    domain_context: str | None = None,
    use_adjusted: bool = True,
    show_ns: bool = True,
    p_threshold: float | None = None,
    alpha: float = 0.05,
    orientation: str = "vertical",
    pairs: Sequence[tuple[str, str]] | None = None,
    step_fraction: float = 0.085,
    tip_fraction: float = 0.02,
    text_pad_fraction: float = 0.014,
    headroom_fraction: float = 0.11,
    linewidth: float = 1.0,
    color: str = "#272727",
    fontsize: float | None = None,
    min_threshold: float = 1e-3,
    nejm_style: bool = True,
    ns_label: str = "ns",
) -> list[dict[str, Any]]:
    """Draw non-overlapping significance brackets strictly from real statistical results.

    - Enforces Nature/NEJM explicit p-values by default (``style="explicit_p"``).
    - Raises ``ValueError`` if star notation is requested for ``survival`` or ``oncology``.
    - Raises ``ValueError`` if any comparison lacks a real finite numeric p-value or
      references a group missing from ``group_positions`` / axis tick labels.
    - Uses greedy horizontal interval tiering so brackets never overlap and expands
      axis headroom automatically so brackets and text never clip outside the axes.
    """

    orient = str(orientation).strip().casefold()
    if orient not in {"vertical", "horizontal"}:
        raise ValueError(f"orientation must be 'vertical' or 'horizontal', got {orientation!r}")

    records, resolved_ctx = _extract_comparisons_and_context(stats_result, domain_context)

    # Validate style + domain_context up front (even if records end up filtered)
    st = str(style).strip().casefold()
    if st not in VALID_ANNOTATION_STYLES:
        raise ValueError(
            f"Unsupported annotation style {style!r}; expected one of {sorted(VALID_ANNOTATION_STYLES)}"
        )
    if resolved_ctx in MANDATORY_EXPLICIT_P_DOMAINS and st != "explicit_p":
        raise ValueError(
            f"Explicit p-values are mandatory for domain_context={resolved_ctx!r}; "
            f"star notation ({style!r}) is not permitted for survival/oncology figures."
        )

    pos_map = _resolve_group_positions(ax, group_positions, orientation=orient)
    if not records:
        raise ValueError("stats_result contains no comparison records to annotate")

    pair_filter: set[frozenset[str]] | None = None
    if pairs is not None:
        pair_filter = {frozenset((str(a), str(b))) for a, b in pairs}

    # Validate and collect candidate brackets
    candidates: list[dict[str, Any]] = []
    for idx, rec in enumerate(records):
        g1 = rec.get("group1")
        g2 = rec.get("group2")
        if not isinstance(g1, str) or not g1.strip() or not isinstance(g2, str) or not g2.strip():
            raise ValueError(f"comparisons[{idx}] must define non-empty string 'group1' and 'group2'")
        g1_s, g2_s = g1.strip(), g2.strip()
        if pair_filter is not None and frozenset((g1_s, g2_s)) not in pair_filter:
            continue

        if g1_s not in pos_map or g2_s not in pos_map:
            missing = [g for g in (g1_s, g2_s) if g not in pos_map]
            raise ValueError(
                f"Comparison group(s) {missing!r} not found in group_positions {sorted(pos_map)!r}"
            )

        p_adj = rec.get("p_adjusted")
        p_raw = rec.get("p_raw")
        if use_adjusted and p_adj is not None:
            p_val = _validate_finite_p(p_adj, name=f"comparisons[{idx}].p_adjusted")
            p_source = "p_adjusted"
        elif p_raw is not None:
            p_val = _validate_finite_p(p_raw, name=f"comparisons[{idx}].p_raw")
            p_source = "p_raw"
        else:
            raise ValueError(
                f"comparisons[{idx}] ({g1_s} vs {g2_s}) has no finite numeric p_raw or p_adjusted; "
                "fabricated annotations are not permitted."
            )

        cutoff = float(p_threshold) if p_threshold is not None else float(alpha)
        if not show_ns and p_val >= cutoff:
            continue

        x1 = float(pos_map[g1_s])
        x2 = float(pos_map[g2_s])
        lo_x, hi_x = (x1, x2) if x1 <= x2 else (x2, x1)
        if math.isclose(lo_x, hi_x, abs_tol=1e-12):
            raise ValueError(f"Comparison groups {g1_s!r} and {g2_s!r} map to the same position {lo_x}")

        label = format_pvalue(
            p_val,
            style=st,
            domain_context=resolved_ctx,
            min_threshold=min_threshold,
            nejm_style=nejm_style,
            ns_label=ns_label,
        )
        candidates.append(
            {
                "group1": g1_s,
                "group2": g2_s,
                "x1": lo_x,
                "x2": hi_x,
                "span": hi_x - lo_x,
                "p_value": p_val,
                "p_source": p_source,
                "label": label,
            }
        )

    if not candidates:
        return []

    # Sort shortest span first, then left-to-right for clean pyramid stacking
    candidates.sort(key=lambda item: (item["span"], item["x1"], item["x2"]))

    # Greedy anti-collision interval tiering with small horizontal padding
    min_gap = max(0.08, 0.04 * (max(c["x2"] for c in candidates) - min(c["x1"] for c in candidates)))
    tiers: list[list[tuple[float, float]]] = []
    for item in candidates:
        assigned_tier: int | None = None
        for t_idx, intervals in enumerate(tiers):
            overlaps = any(
                not (item["x2"] + min_gap <= iv_lo or item["x1"] - min_gap >= iv_hi)
                for iv_lo, iv_hi in intervals
            )
            if not overlaps:
                intervals.append((item["x1"], item["x2"]))
                assigned_tier = t_idx
                break
        if assigned_tier is None:
            assigned_tier = len(tiers)
            tiers.append([(item["x1"], item["x2"])])
        item["tier"] = assigned_tier

    lo_val, hi_val = _data_span_bounds(ax, orientation=orient)
    base_span = max(hi_val - lo_val, 1e-9)
    base_offset = base_span * 0.045
    tier_step = base_span * max(step_fraction, 0.03)
    tip_len = base_span * max(tip_fraction, 0.005)
    text_pad = base_span * max(text_pad_fraction, 0.005)

    # Resolve legible fontsize without overriding explicit caller choice
    if fontsize is None:
        base_fs = float(ax.yaxis.label.get_fontsize() or 10.0)
        resolved_fs = max(7.0, min(base_fs * 0.85, 11.0))
    else:
        resolved_fs = float(fontsize)

    drawn: list[dict[str, Any]] = []
    max_top = hi_val
    for item in candidates:
        tier = int(item["tier"])
        level = hi_val + base_offset + tier * tier_step
        x1, x2 = item["x1"], item["x2"]
        mid = 0.5 * (x1 + x2)

        if orient == "vertical":
            (line,) = ax.plot(
                [x1, x1, x2, x2],
                [level - tip_len, level, level, level - tip_len],
                color=color,
                linewidth=linewidth,
                solid_capstyle="butt",
                clip_on=False,
                zorder=6,
            )
            text = ax.text(
                mid,
                level + text_pad,
                item["label"],
                ha="center",
                va="bottom",
                color=color,
                fontsize=resolved_fs,
                clip_on=False,
                zorder=6,
            )
        else:
            (line,) = ax.plot(
                [level - tip_len, level, level, level - tip_len],
                [x1, x1, x2, x2],
                color=color,
                linewidth=linewidth,
                solid_capstyle="butt",
                clip_on=False,
                zorder=6,
            )
            text = ax.text(
                level + text_pad,
                mid,
                item["label"],
                ha="left",
                va="center",
                color=color,
                fontsize=resolved_fs,
                clip_on=False,
                zorder=6,
            )

        top_needed = level + text_pad + base_span * max(headroom_fraction, 0.06)
        if top_needed > max_top:
            max_top = top_needed

        drawn.append(
            {
                "group1": item["group1"],
                "group2": item["group2"],
                "p_value": item["p_value"],
                "p_source": item["p_source"],
                "label": item["label"],
                "tier": tier,
                "level": level,
                "line": line,
                "text": text,
            }
        )

    if orient == "vertical":
        ax.set_ylim(lo_val, max_top)
    else:
        ax.set_xlim(lo_val, max_top)

    return drawn


__all__ = [
    "DEFAULT_STAR_THRESHOLDS",
    "MANDATORY_EXPLICIT_P_DOMAINS",
    "VALID_ANNOTATION_STYLES",
    "add_stat_brackets",
    "format_pvalue",
]
