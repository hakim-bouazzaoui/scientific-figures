"""Survival analysis statistical engine (Feature #32).

Provides Kaplan–Meier survival estimation, two-group and k-group log-rank tests,
and Cox proportional hazards regression as schema-validated ``stats.json``
payloads.

All optional survival dependencies (``lifelines``, ``pandas``) are imported
strictly lazily via :func:`scifig.stats.schema.require_survival_dep` inside
function bodies. Never import ``lifelines`` at module top level.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from ._common import (
    _is_missing_label,
    _is_missing_scalar,
    _materialize_1d,
    _parse_numeric_element,
    BINARY_FALSE_TOKENS,
    BINARY_TRUE_TOKENS,
    build_stats_result,
    clamp_bounds,
    clamp_p,
    engine_info,
    finite_or_none,
    to_python_float,
    validate_alpha,
    validate_ci_level,
    validate_domain_context,
    validate_group_name,
)
from .schema import require_survival_dep

VALID_LOGRANK_WEIGHTS: frozenset[str] = frozenset(
    {"wilcoxon", "tarone-ware", "peto", "fleming-harrington"}
)


def _parse_binary_event(item: Any, *, name: str = "events") -> int | None:
    """Parse a single binary event indicator to 0/1, None if missing, or raise."""

    if _is_missing_scalar(item):
        return None
    if isinstance(item, (bool, np.bool_)):
        return 1 if bool(item) else 0
    if isinstance(item, (int, np.integer)):
        iv = int(item)
        if iv in (0, 1):
            return iv
        raise ValueError(f"{name} contains non-binary integer {item!r}")
    if isinstance(item, (float, np.floating)):
        fv = float(item)
        if not math.isfinite(fv):
            raise ValueError(f"{name} contains non-finite value {item!r}")
        if fv in (0.0, 1.0):
            return int(fv)
        raise ValueError(f"{name} contains non-binary float {item!r}")
    if isinstance(item, str):
        tok = item.strip().casefold()
        if tok in BINARY_TRUE_TOKENS or tok == "1.0":
            return 1
        if tok in BINARY_FALSE_TOKENS or tok == "0.0":
            return 0
        raise ValueError(f"{name} contains unrecognized binary token {item!r}")
    raise TypeError(f"{name} contains unsupported element type {type(item).__name__}")


def _normalize_weights(weights: str | None) -> str | None:
    if weights is None:
        return None
    if not isinstance(weights, str):
        raise TypeError(f"weights must be a string or None, got {type(weights).__name__}")
    key = weights.strip().casefold().replace("_", "-")
    if key in {"", "none", "unweighted", "logrank"}:
        return None
    if key not in VALID_LOGRANK_WEIGHTS:
        raise ValueError(
            f"Unsupported log-rank weighting {weights!r}; expected None or one of "
            f"{sorted(VALID_LOGRANK_WEIGHTS)}"
        )
    return key


def _clean_survival_vectors(
    durations: Sequence[Any],
    events: Sequence[Any],
    groups: Sequence[Any] | None = None,
    *,
    group_order: Sequence[str] | None = None,
    default_group: str = "all",
) -> tuple[np.ndarray, np.ndarray, list[str], list[str], int, int]:
    """Validate and listwise-clean (durations, events, optional groups).

    Returns ``(dur_arr, evt_arr, grp_list, ordered_groups, total_n, missing_n)``.
    """

    d_raw = _materialize_1d(durations, name="durations")
    e_raw = _materialize_1d(events, name="events")
    if len(d_raw) != len(e_raw):
        raise ValueError(
            f"durations (len={len(d_raw)}) and events (len={len(e_raw)}) must have equal length"
        )
    if groups is not None:
        g_raw = _materialize_1d(groups, name="groups")
        if len(g_raw) != len(d_raw):
            raise ValueError(
                f"groups (len={len(g_raw)}) must match durations (len={len(d_raw)})"
            )
    else:
        g_raw = None

    total_n = len(d_raw)
    if total_n == 0:
        raise ValueError("Survival input sequences must not be empty")

    d_clean: list[float] = []
    e_clean: list[int] = []
    g_clean: list[str] = []
    missing_n = 0

    for idx in range(total_n):
        d_val = _parse_numeric_element(d_raw[idx], name="durations")
        e_val = _parse_binary_event(e_raw[idx], name="events")
        if d_val is not None and d_val < 0.0:
            raise ValueError(f"durations must be non-negative, got {d_val} at index {idx}")

        if g_raw is not None:
            raw_g = g_raw[idx]
            g_missing = _is_missing_label(raw_g)
            g_val = None if g_missing else validate_group_name(str(raw_g))
        else:
            g_val = validate_group_name(default_group)

        if d_val is None or e_val is None or g_val is None:
            missing_n += 1
            continue

        d_clean.append(d_val)
        e_clean.append(e_val)
        g_clean.append(g_val)

    if not d_clean:
        raise ValueError("No evaluable survival observations remain after excluding missing values")

    seen_groups = list(dict.fromkeys(g_clean))
    if group_order is not None:
        if isinstance(group_order, (str, bytes, bytearray)):
            raise TypeError("group_order must be a sequence of group names, not str/bytes")
        ordered = [validate_group_name(g) for g in group_order]
        if len(set(ordered)) != len(ordered):
            raise ValueError(f"Duplicate group names in group_order: {ordered}")
        missing_groups = [g for g in ordered if g not in seen_groups]
        if missing_groups:
            raise ValueError(f"Requested group(s) not found in data: {missing_groups}")
        keep_mask = [g in set(ordered) for g in g_clean]
        d_clean = [d for d, keep in zip(d_clean, keep_mask) if keep]
        e_clean = [e for e, keep in zip(e_clean, keep_mask) if keep]
        g_clean = [g for g, keep in zip(g_clean, keep_mask) if keep]
    else:
        ordered = seen_groups

    dur_arr = np.asarray(d_clean, dtype=np.float64)
    evt_arr = np.asarray(e_clean, dtype=np.int64)
    return dur_arr, evt_arr, g_clean, ordered, total_n, missing_n


def _fit_single_km(
    group_name: str,
    dur_g: np.ndarray,
    evt_g: np.ndarray,
    *,
    ci_level: float,
    timeline_grid: Sequence[float] | None,
    warnings_list: list[str],
) -> dict[str, Any]:
    """Fit one group's Kaplan–Meier curve with lifelines and return schema dict."""

    lifelines_mod = require_survival_dep("lifelines")
    utils_mod = require_survival_dep("lifelines.utils")

    alpha = 1.0 - ci_level
    n_obs = int(dur_g.size)
    n_events = int(np.sum(evt_g))
    if n_obs < 1:
        raise ValueError(f"Group {group_name!r} has no evaluable survival observations")

    grid_arr: np.ndarray | None = None
    if timeline_grid is not None:
        raw_grid = _materialize_1d(timeline_grid, name="timeline_grid")
        parsed_grid: list[float] = []
        for item in raw_grid:
            val = to_python_float(item, name="timeline_grid")
            if val < 0.0:
                raise ValueError(f"timeline_grid values must be non-negative, got {val}")
            parsed_grid.append(val)
        if not parsed_grid:
            raise ValueError("timeline_grid must not be empty when provided")
        grid_arr = np.asarray(sorted(set(parsed_grid)), dtype=np.float64)

    kmf_exact = lifelines_mod.KaplanMeierFitter(alpha=alpha)
    kmf_exact.fit(dur_g, event_observed=evt_g, label=group_name)

    median_raw = kmf_exact.median_survival_time_
    median_val = finite_or_none(
        median_raw,
        label=f"median_survival for group '{group_name}'",
        warnings_list=warnings_list,
    )

    med_ci_lo: float | None = None
    med_ci_hi: float | None = None
    try:
        med_ci_df = utils_mod.median_survival_times(kmf_exact.confidence_interval_)
        if hasattr(med_ci_df, "iloc") and med_ci_df.shape[1] >= 2:
            lo_raw = med_ci_df.iloc[0, 0]
            hi_raw = med_ci_df.iloc[0, 1]
            med_ci_lo = finite_or_none(lo_raw)
            med_ci_hi = finite_or_none(hi_raw)
            med_ci_lo, med_ci_hi = clamp_bounds(med_ci_lo, med_ci_hi, lower_limit=0.0)
    except Exception as exc:
        med_ci_lo, med_ci_hi = None, None
        warnings_list.append(
            f"Could not compute median survival CI for group '{group_name}': {exc}"
        )

    if grid_arr is not None:
        kmf_eval = lifelines_mod.KaplanMeierFitter(alpha=alpha)
        kmf_eval.fit(dur_g, event_observed=evt_g, timeline=grid_arr, label=group_name)
    else:
        kmf_eval = kmf_exact

    sf_df = kmf_eval.survival_function_
    ci_df = kmf_eval.confidence_interval_

    timeline = [to_python_float(t, name="timeline") for t in sf_df.index.to_numpy()]
    sf_vals = [
        min(1.0, max(0.0, to_python_float(v, name="survival_function")))
        for v in sf_df.iloc[:, 0].to_numpy()
    ]

    ci_lo_list: list[float | None] = []
    ci_hi_list: list[float | None] = []
    lo_col = ci_df.iloc[:, 0].to_numpy()
    hi_col = ci_df.iloc[:, 1].to_numpy()
    for lo_v, hi_v in zip(lo_col, hi_col):
        lo_c, hi_c = clamp_bounds(lo_v, hi_v, lower_limit=0.0, upper_limit=1.0)
        ci_lo_list.append(lo_c)
        ci_hi_list.append(hi_c)

    censored_times = sorted(float(t) for t, e in zip(dur_g, evt_g) if int(e) == 0)

    # Exact right-continuous at-risk table:
    # 'events' and 'censored' are ALWAYS interval/instantaneous counts (t_prev < t <= t_val),
    # while 'cumulative_events' and 'cumulative_censored' report cumulative totals up to t_val.
    at_risk_table: list[dict[str, Any]] = []
    if grid_arr is not None:
        eval_times = sorted(set([0.0] + [float(t) for t in grid_arr]))
        prev_cum_events = 0
        prev_cum_cens = 0
        for t_val in eval_times:
            at_risk = int(np.sum(dur_g >= t_val - 1e-12))
            cum_events = int(np.sum((dur_g <= t_val + 1e-12) & (evt_g == 1)))
            cum_cens = int(np.sum((dur_g <= t_val + 1e-12) & (evt_g == 0)))
            at_risk_table.append(
                {
                    "time": float(t_val),
                    "at_risk": at_risk,
                    "events": int(cum_events - prev_cum_events),
                    "censored": int(cum_cens - prev_cum_cens),
                    "cumulative_events": cum_events,
                    "cumulative_censored": cum_cens,
                }
            )
            prev_cum_events = cum_events
            prev_cum_cens = cum_cens
    else:
        ev_tbl = kmf_exact.event_table
        cum_events = 0
        cum_cens = 0
        for t_idx, row in ev_tbl.iterrows():
            obs_t = int(row["observed"])
            cens_t = int(row["censored"])
            cum_events += obs_t
            cum_cens += cens_t
            at_risk_table.append(
                {
                    "time": to_python_float(t_idx, name="at_risk_time"),
                    "at_risk": int(row["at_risk"]),
                    "events": obs_t,
                    "censored": cens_t,
                    "cumulative_events": cum_events,
                    "cumulative_censored": cum_cens,
                }
            )

    if n_events == 0:
        warnings_list.append(
            f"Group '{group_name}' has 0 observed events (all {n_obs} observations censored)."
        )

    return {
        "group": group_name,
        "n": n_obs,
        "events": n_events,
        "median_survival": median_val,
        "median_ci_lower": med_ci_lo,
        "median_ci_upper": med_ci_hi,
        "timeline": timeline,
        "survival_function": sf_vals,
        "ci_lower": ci_lo_list,
        "ci_upper": ci_hi_list,
        "censored_times": censored_times,
        "at_risk_table": at_risk_table,
    }


def _compute_logrank(
    dur_arr: np.ndarray,
    evt_arr: np.ndarray,
    grp_list: list[str],
    ordered_groups: list[str],
    *,
    weights: str | None,
    alpha: float,
    p: float | None = None,
    q: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]] | None]:
    """Run lifelines 2-group or k-group log-rank test and return (logrank, omnibus, comparisons)."""

    stats_mod = require_survival_dep("lifelines.statistics")

    k = len(ordered_groups)
    if k < 2:
        raise ValueError(f"Log-rank test requires at least 2 groups, got {k}")

    fh_kwargs: dict[str, float] = {}
    if weights == "fleming-harrington":
        fh_p = 0.0 if p is None else to_python_float(p, name="p")
        fh_q = 0.0 if q is None else to_python_float(q, name="q")
        if fh_p < 0.0 or fh_q < 0.0:
            raise ValueError(f"Fleming-Harrington parameters must be >= 0, got p={fh_p}, q={fh_q}")
        fh_kwargs = {"p": fh_p, "q": fh_q}

    grp_arr = np.asarray(grp_list, dtype=object)
    method_label = "logrank" if weights is None else f"logrank_{weights.replace('-', '_')}"

    if k == 2:
        g1, g2 = ordered_groups[0], ordered_groups[1]
        m1 = grp_arr == g1
        m2 = grp_arr == g2
        res = stats_mod.logrank_test(
            dur_arr[m1],
            dur_arr[m2],
            event_observed_A=evt_arr[m1],
            event_observed_B=evt_arr[m2],
            weightings=weights,
            **fh_kwargs,
        )
        df = 1
        stat_val = finite_or_none(res.test_statistic)
        p_val = clamp_p(res.p_value)
        comparisons: list[dict[str, Any]] | None = [
            {
                "group1": g1,
                "group2": g2,
                "method": method_label,
                "statistic": stat_val,
                "p_raw": p_val,
                "p_adjusted": p_val,
                "adjustment_method": "none",
                "significant": bool(p_val is not None and p_val < alpha),
                "alpha": alpha,
                "effect_size": None,
                "effect_size_name": None,
                "ci_lower": None,
                "ci_upper": None,
                "ci_level": None,
                "alternative": "two-sided",
                "n1": int(np.sum(m1)),
                "n2": int(np.sum(m2)),
            }
        ]
    else:
        res = stats_mod.multivariate_logrank_test(
            dur_arr,
            grp_list,
            event_observed=evt_arr,
            weightings=weights,
            **fh_kwargs,
        )
        df = k - 1
        stat_val = finite_or_none(res.test_statistic)
        p_val = clamp_p(res.p_value)
        comparisons = None

    logrank_block = {
        "method": method_label,
        "statistic": stat_val,
        "df": int(df),
        "p_raw": p_val,
        "weights": weights,
        **({"p": fh_kwargs["p"], "q": fh_kwargs["q"]} if fh_kwargs else {}),
    }
    omnibus_block = {
        "method": method_label,
        "statistic": stat_val,
        "df": int(df),
        "df_denom": None,
        "p_raw": p_val,
        "effect_size": None,
        "effect_size_name": None,
        "ci_lower": None,
        "ci_upper": None,
    }
    return logrank_block, omnibus_block, comparisons


def kaplan_meier(
    durations: Sequence[Any],
    events: Sequence[Any],
    *,
    groups: Sequence[Any] | None = None,
    ci_level: float = 0.95,
    timeline_grid: Sequence[float] | None = None,
    group_order: Sequence[str] | None = None,
    include_logrank: bool = True,
    weights: str | None = None,
    p: float | None = None,
    q: float | None = None,
    alpha: float = 0.05,
    analysis_id: str = "kaplan_meier",
    experimental_unit: str | None = None,
    domain_context: str | None = "survival",
    source_file: str | Path | None = None,
) -> dict[str, Any]:
    """Estimate Kaplan–Meier survival curves (plus optional log-rank test) via lifelines."""

    level = validate_ci_level(ci_level)
    alpha_val = validate_alpha(alpha)
    weight_norm = _normalize_weights(weights)
    domain_ctx = validate_domain_context(domain_context)

    lifelines_mod = require_survival_dep("lifelines")

    dur_arr, evt_arr, grp_list, ordered_groups, total_n, missing_n = _clean_survival_vectors(
        durations,
        events,
        groups,
        group_order=group_order,
    )

    if int(np.sum(evt_arr)) == 0:
        raise ValueError(
            "Survival analysis requires at least one observed event (all observations are censored)"
        )

    warnings_list: list[str] = []
    if missing_n > 0:
        warnings_list.append(
            f"Excluded {missing_n} observation(s) with missing duration, event, or group label."
        )

    grp_arr = np.asarray(grp_list, dtype=object)
    km_groups: list[dict[str, Any]] = []
    n_per_group: dict[str, int] = {}

    for gname in ordered_groups:
        mask = grp_arr == gname
        dur_g = dur_arr[mask]
        evt_g = evt_arr[mask]
        if dur_g.size == 0:
            raise ValueError(f"Group {gname!r} has no evaluable survival observations")
        km_groups.append(
            _fit_single_km(
                gname,
                dur_g,
                evt_g,
                ci_level=level,
                timeline_grid=timeline_grid,
                warnings_list=warnings_list,
            )
        )
        n_per_group[gname] = int(dur_g.size)

    logrank_block: dict[str, Any] | None = None
    omnibus_block: dict[str, Any] | None = None
    comparisons: list[dict[str, Any]] | None = None
    method_name = "kaplan_meier"

    if groups is not None and len(ordered_groups) >= 2 and include_logrank:
        logrank_block, omnibus_block, comparisons = _compute_logrank(
            dur_arr,
            evt_arr,
            grp_list,
            ordered_groups,
            weights=weight_norm,
            alpha=alpha_val,
            p=p,
            q=q,
        )
        method_name = "kaplan_meier_logrank"

    return build_stats_result(
        analysis_id=analysis_id,
        method=method_name,
        engine=engine_info("lifelines", lifelines_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": False,
            "replicate_structure": "independent",
            "groups": ordered_groups,
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": int(total_n),
            "evaluable_n": int(dur_arr.size),
            "missing_n": int(missing_n),
            "excluded_n": int(total_n - dur_arr.size - missing_n),
            "n_per_group": n_per_group,
        },
        parameters={
            "ci_level": level,
            "alpha": alpha_val,
            "weights": weight_norm,
            "timeline_grid": [float(t) for t in timeline_grid] if timeline_grid is not None else None,
        },
        omnibus=omnibus_block,
        comparisons=comparisons,
        survival={
            "groups": km_groups,
            "logrank": logrank_block,
            "cox": None,
        },
        warnings=warnings_list,
        generated_by="scifig.stats.survival.kaplan_meier",
        source_file=source_file,
    )


def logrank_test(
    durations: Sequence[Any],
    events: Sequence[Any],
    groups: Sequence[Any],
    *,
    weights: str | None = None,
    p: float | None = None,
    q: float | None = None,
    group_order: Sequence[str] | None = None,
    ci_level: float = 0.95,
    alpha: float = 0.05,
    analysis_id: str = "logrank_test",
    experimental_unit: str | None = None,
    domain_context: str | None = "survival",
    source_file: str | Path | None = None,
) -> dict[str, Any]:
    """Perform a 2-group or k-group Mantel–Haenszel log-rank test via lifelines."""

    level = validate_ci_level(ci_level)
    alpha_val = validate_alpha(alpha)
    weight_norm = _normalize_weights(weights)
    domain_ctx = validate_domain_context(domain_context)

    lifelines_mod = require_survival_dep("lifelines")

    if groups is None:
        raise ValueError("logrank_test requires a 'groups' sequence with at least 2 distinct groups")

    dur_arr, evt_arr, grp_list, ordered_groups, total_n, missing_n = _clean_survival_vectors(
        durations,
        events,
        groups,
        group_order=group_order,
    )

    if len(ordered_groups) < 2:
        raise ValueError(
            f"logrank_test requires at least 2 distinct groups, got {len(ordered_groups)}"
        )
    if int(np.sum(evt_arr)) == 0:
        raise ValueError(
            "Survival analysis requires at least one observed event (all observations are censored)"
        )

    warnings_list: list[str] = []
    if missing_n > 0:
        warnings_list.append(
            f"Excluded {missing_n} observation(s) with missing duration, event, or group label."
        )

    grp_arr = np.asarray(grp_list, dtype=object)
    km_groups: list[dict[str, Any]] = []
    n_per_group: dict[str, int] = {}
    for gname in ordered_groups:
        mask = grp_arr == gname
        km_groups.append(
            _fit_single_km(
                gname,
                dur_arr[mask],
                evt_arr[mask],
                ci_level=level,
                timeline_grid=None,
                warnings_list=warnings_list,
            )
        )
        n_per_group[gname] = int(np.sum(mask))

    logrank_block, omnibus_block, comparisons = _compute_logrank(
        dur_arr,
        evt_arr,
        grp_list,
        ordered_groups,
        weights=weight_norm,
        alpha=alpha_val,
        p=p,
        q=q,
    )

    return build_stats_result(
        analysis_id=analysis_id,
        method=logrank_block["method"],
        engine=engine_info("lifelines", lifelines_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": False,
            "replicate_structure": "independent",
            "groups": ordered_groups,
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": int(total_n),
            "evaluable_n": int(dur_arr.size),
            "missing_n": int(missing_n),
            "excluded_n": int(total_n - dur_arr.size - missing_n),
            "n_per_group": n_per_group,
        },
        parameters={
            "weights": weight_norm,
            "ci_level": level,
            "alpha": alpha_val,
        },
        omnibus=omnibus_block,
        comparisons=comparisons,
        survival={
            "groups": km_groups,
            "logrank": logrank_block,
            "cox": None,
        },
        warnings=warnings_list,
        generated_by="scifig.stats.survival.logrank_test",
        source_file=source_file,
    )


def _extract_covariates(
    covariates: Any,
    n_rows: int,
    covariate_names: Sequence[str] | None,
) -> tuple[list[str], list[list[Any]]]:
    """Normalize covariates into (column_names, row_wise_raw_values)."""

    if hasattr(covariates, "to_dict") and hasattr(covariates, "columns"):
        cols = [str(c) for c in covariates.columns]
        if not cols:
            raise ValueError("covariates DataFrame has no columns")
        if len(covariates) != n_rows:
            raise ValueError(
                f"covariates has {len(covariates)} rows, expected {n_rows} to match durations"
            )
        records = covariates.to_dict(orient="records")
        rows_out = [[rec[c] for c in cols] for rec in records]
        return cols, rows_out

    if isinstance(covariates, Mapping):
        if not covariates:
            raise ValueError("covariates mapping must not be empty")
        cols = [validate_group_name(str(k)) for k in covariates.keys()]
        col_seqs = [_materialize_1d(v, name=f"covariates[{k!r}]") for k, v in covariates.items()]
        for col, seq in zip(cols, col_seqs):
            if len(seq) != n_rows:
                raise ValueError(
                    f"covariate {col!r} has length {len(seq)}, expected {n_rows} to match durations"
                )
        rows_out = [[col_seqs[j][i] for j in range(len(cols))] for i in range(n_rows)]
        return cols, rows_out

    if (
        isinstance(covariates, Sequence)
        and not isinstance(covariates, (str, bytes, bytearray))
        and len(covariates) > 0
        and isinstance(covariates[0], Mapping)
    ):
        if len(covariates) != n_rows:
            raise ValueError(
                f"covariates has {len(covariates)} rows, expected {n_rows} to match durations"
            )
        if covariate_names is not None:
            cols = [validate_group_name(str(c)) for c in covariate_names]
        else:
            cols = [validate_group_name(str(k)) for k in covariates[0].keys()]
        if not cols:
            raise ValueError("covariates records contain no columns")
        for col in cols:
            if col not in covariates[0]:
                raise ValueError(f"Requested covariate {col!r} not found in records")
        rows_out = [[rec.get(c) for c in cols] for rec in covariates]
        return cols, rows_out

    arr = np.asarray(covariates, dtype=object)
    if arr.ndim == 1:
        if arr.shape[0] != n_rows:
            raise ValueError(
                f"covariates has length {arr.shape[0]}, expected {n_rows} to match durations"
            )
        cols = (
            [validate_group_name(str(c)) for c in covariate_names]
            if covariate_names is not None
            else ["x1"]
        )
        if len(cols) != 1:
            raise ValueError(f"Expected 1 covariate name for 1D covariates, got {len(cols)}")
        return cols, [[v] for v in arr.tolist()]

    if arr.ndim == 2:
        if arr.shape[0] != n_rows:
            raise ValueError(
                f"covariates has {arr.shape[0]} rows, expected {n_rows} to match durations"
            )
        n_cols = int(arr.shape[1])
        if n_cols == 0:
            raise ValueError("covariates matrix has 0 columns")
        if covariate_names is not None:
            cols = [validate_group_name(str(c)) for c in covariate_names]
            if len(cols) != n_cols:
                raise ValueError(
                    f"covariate_names length ({len(cols)}) must match covariate columns ({n_cols})"
                )
        else:
            cols = [f"x{j + 1}" for j in range(n_cols)]
        return cols, arr.tolist()

    raise ValueError(f"covariates must be a 1D/2D array, mapping, or DataFrame; got ndim={arr.ndim}")


def cox_ph(
    durations: Sequence[Any],
    events: Sequence[Any],
    covariates: Any,
    *,
    covariate_names: Sequence[str] | None = None,
    ci_level: float = 0.95,
    penalizer: float = 0.0,
    l1_ratio: float = 0.0,
    alpha: float = 0.05,
    analysis_id: str = "cox_ph",
    experimental_unit: str | None = None,
    domain_context: str | None = "survival",
    source_file: str | Path | None = None,
) -> dict[str, Any]:
    """Fit a Cox proportional hazards regression model via lifelines.CoxPHFitter."""

    level = validate_ci_level(ci_level)
    alpha_val = validate_alpha(alpha)
    pen_val = to_python_float(penalizer, name="penalizer")
    l1_val = to_python_float(l1_ratio, name="l1_ratio")
    if pen_val < 0.0:
        raise ValueError(f"penalizer must be >= 0, got {pen_val}")
    if not (0.0 <= l1_val <= 1.0):
        raise ValueError(f"l1_ratio must be in [0, 1], got {l1_val}")
    domain_ctx = validate_domain_context(domain_context)

    lifelines_mod = require_survival_dep("lifelines")
    import pandas as pd  # lifelines depends on pandas; imported strictly lazily after guard

    d_raw = _materialize_1d(durations, name="durations")
    e_raw = _materialize_1d(events, name="events")
    if len(d_raw) != len(e_raw):
        raise ValueError(
            f"durations (len={len(d_raw)}) and events (len={len(e_raw)}) must have equal length"
        )
    total_n = len(d_raw)
    if total_n == 0:
        raise ValueError("Survival input sequences must not be empty")

    cov_names, cov_rows_raw = _extract_covariates(covariates, total_n, covariate_names)
    if len(set(cov_names)) != len(cov_names):
        raise ValueError(f"Duplicate covariate names are not allowed: {cov_names}")

    # Reserve internal duration/event names that cannot collide with user covariates
    dur_col = "__scifig_duration__"
    evt_col = "__scifig_event__"

    d_clean: list[float] = []
    e_clean: list[int] = []
    cov_clean: list[list[float]] = []
    missing_n = 0

    for idx in range(total_n):
        d_val = _parse_numeric_element(d_raw[idx], name="durations")
        e_val = _parse_binary_event(e_raw[idx], name="events")
        if d_val is not None and d_val < 0.0:
            raise ValueError(f"durations must be non-negative, got {d_val} at index {idx}")

        parsed_covs: list[float | None] = [
            _parse_numeric_element(cov_rows_raw[idx][j], name=f"covariate '{cov_names[j]}'")
            for j in range(len(cov_names))
        ]
        if d_val is None or e_val is None or any(v is None for v in parsed_covs):
            missing_n += 1
            continue

        d_clean.append(d_val)
        e_clean.append(e_val)
        cov_clean.append([float(v) for v in parsed_covs if v is not None])

    evaluable_n = len(d_clean)
    if evaluable_n < 2:
        raise ValueError(
            f"Cox PH regression requires at least 2 complete observations, got {evaluable_n}"
        )
    total_events = int(sum(e_clean))
    if total_events == 0:
        raise ValueError(
            "Survival analysis requires at least one observed event (all observations are censored)"
        )

    cov_mat = np.asarray(cov_clean, dtype=np.float64)
    for j, name in enumerate(cov_names):
        if float(np.std(cov_mat[:, j])) == 0.0:
            raise ValueError(f"Covariate {name!r} has zero variance and cannot be fitted in Cox PH")

    df_dict: dict[str, Any] = {
        dur_col: np.asarray(d_clean, dtype=np.float64),
        evt_col: np.asarray(e_clean, dtype=np.int64),
    }
    for j, name in enumerate(cov_names):
        df_dict[name] = cov_mat[:, j]
    df = pd.DataFrame(df_dict)

    warnings_list: list[str] = []
    if missing_n > 0:
        warnings_list.append(
            f"Excluded {missing_n} observation(s) with missing duration, event, or covariate value."
        )

    cph = lifelines_mod.CoxPHFitter(
        alpha=1.0 - level,
        penalizer=pen_val,
        l1_ratio=l1_val,
    )
    converged = True
    separation_detected = False
    try:
        with warnings.catch_warnings(record=True) as caught_warnings:
            warnings.simplefilter("always")
            cph.fit(df, duration_col=dur_col, event_col=evt_col)
    except Exception as exc:
        raise ValueError(f"Cox PH model failed to converge: {exc}") from exc

    for w_item in caught_warnings:
        w_cls = w_item.category.__name__
        w_msg = str(w_item.message).strip()
        w_lower = w_msg.lower()
        if "convergence" in w_cls.lower() or "convergence" in w_lower or "complete separation" in w_lower:
            converged = False
            if "separation" in w_lower:
                separation_detected = True
            note = f"Cox PH {w_cls}: {w_msg}"
            if note not in warnings_list:
                warnings_list.append(note)

    summary = cph.summary
    cols = list(summary.columns)
    exp_lo_col = next((c for c in cols if c.startswith("exp(coef) lower")), None)
    exp_hi_col = next((c for c in cols if c.startswith("exp(coef) upper")), None)
    coef_lo_col = next((c for c in cols if c.startswith("coef lower")), None)
    coef_hi_col = next((c for c in cols if c.startswith("coef upper")), None)

    coefficients: list[dict[str, Any]] = []
    for term in summary.index:
        row = summary.loc[term]
        est = finite_or_none(row["coef"], label=f"coef({term})", warnings_list=warnings_list)
        se = finite_or_none(row["se(coef)"], label=f"se({term})", warnings_list=warnings_list)
        z_stat = finite_or_none(row["z"], label=f"z({term})", warnings_list=warnings_list)
        p_raw = clamp_p(row["p"])
        hr = finite_or_none(row["exp(coef)"], label=f"hazard_ratio({term})", warnings_list=warnings_list)

        if se is None or se > 100.0 or (est is not None and abs(est) > 15.0 and se > 20.0):
            converged = False
            separation_detected = True

        hr_lo_raw = row[exp_lo_col] if exp_lo_col is not None else None
        hr_hi_raw = row[exp_hi_col] if exp_hi_col is not None else None
        hr_lo, hr_hi = clamp_bounds(
            finite_or_none(hr_lo_raw, label=f"hr_ci_lower({term})", warnings_list=warnings_list),
            finite_or_none(hr_hi_raw, label=f"hr_ci_upper({term})", warnings_list=warnings_list),
            lower_limit=0.0,
        )

        beta_lo_raw = row[coef_lo_col] if coef_lo_col is not None else None
        beta_hi_raw = row[coef_hi_col] if coef_hi_col is not None else None
        beta_lo, beta_hi = clamp_bounds(
            finite_or_none(beta_lo_raw),
            finite_or_none(beta_hi_raw),
        )

        coefficients.append(
            {
                "term": str(term),
                "estimate": est,
                "std_error": se,
                "statistic": z_stat,
                "p_raw": p_raw,
                "p_adjusted": None,
                "ci_lower": hr_lo,
                "ci_upper": hr_hi,
                "ci_scale": "hazard_ratio",
                "odds_ratio": None,
                "hazard_ratio": hr,
                "hazard_ratio_ci_lower": hr_lo,
                "hazard_ratio_ci_upper": hr_hi,
                "coef_ci_lower": beta_lo,
                "coef_ci_upper": beta_hi,
            }
        )

    if separation_detected and not any("separation" in w.lower() for w in warnings_list):
        warnings_list.append(
            "Complete or quasi-complete separation detected in Cox PH model (inflated log-HR / SE); marking converged=False."
        )

    concordance = finite_or_none(
        getattr(cph, "concordance_index_", None),
        label="concordance",
        warnings_list=warnings_list,
    )
    log_lik = finite_or_none(getattr(cph, "log_likelihood_", None))
    aic_partial = finite_or_none(getattr(cph, "AIC_partial_", None))

    lrt_stat: float | None = None
    lrt_p: float | None = None
    lrt_df = len(cov_names)
    try:
        lrt = cph.log_likelihood_ratio_test()
        lrt_stat = finite_or_none(lrt.test_statistic)
        lrt_p = clamp_p(lrt.p_value)
    except Exception as exc:
        warnings_list.append(f"Cox PH log-likelihood ratio test could not be computed: {exc}")

    diagnostics = {
        "log_likelihood": log_lik,
        "aic_partial": aic_partial,
        "log_likelihood_ratio_stat": lrt_stat,
        "log_likelihood_ratio_df": int(lrt_df),
        "log_likelihood_ratio_p": lrt_p,
        "n_events": total_events,
        "n_observations": evaluable_n,
        "separation_detected": separation_detected,
    }

    formula_str = "Surv(duration, event) ~ " + " + ".join(cov_names)
    model_block = {
        "model_type": "cox_ph",
        "formula": formula_str,
        "converged": converged,
        "r_squared": None,
        "adj_r_squared": None,
        "pseudo_r_squared": None,
        "concordance": concordance,
        "ic50": None,
        "ec50": None,
        "log10_ic50": None,
        "pic50": None,
        "hill_slope": None,
        "bottom": None,
        "top": None,
        "coefficients": coefficients,
        "fitted_curve": None,
        "diagnostics": diagnostics,
    }
    cox_block = {
        "model_type": "cox_ph",
        "formula": formula_str,
        "concordance": concordance,
        "n_observations": evaluable_n,
        "n_events": total_events,
        "coefficients": coefficients,
        "diagnostics": diagnostics,
    }
    omnibus_block = {
        "method": "cox_ph_lrt",
        "statistic": lrt_stat,
        "df": float(lrt_df),
        "df_denom": None,
        "p_raw": lrt_p,
        "effect_size": concordance,
        "effect_size_name": "concordance_index",
        "ci_lower": None,
        "ci_upper": None,
    }

    return build_stats_result(
        analysis_id=analysis_id,
        method="cox_ph",
        engine=engine_info("lifelines", lifelines_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": False,
            "replicate_structure": "independent",
            "groups": None,
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": int(total_n),
            "evaluable_n": int(evaluable_n),
            "missing_n": int(missing_n),
            "excluded_n": 0,
            "n_events": total_events,
        },
        parameters={
            "ci_level": level,
            "alpha": alpha_val,
            "penalizer": pen_val,
            "l1_ratio": l1_val,
            "model_type": "cox_ph",
            "covariates": cov_names,
        },
        omnibus=omnibus_block,
        model=model_block,
        survival={
            "groups": None,
            "logrank": None,
            "cox": cox_block,
        },
        warnings=warnings_list,
        generated_by="scifig.stats.survival.cox_ph",
        source_file=source_file,
    )


__all__ = [
    "VALID_LOGRANK_WEIGHTS",
    "cox_ph",
    "kaplan_meier",
    "logrank_test",
]
