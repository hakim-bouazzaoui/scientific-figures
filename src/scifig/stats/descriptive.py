"""Descriptive statistics for continuous variables and proportions (Feature #10).

All optional statistical dependencies (``scipy``, ``statsmodels``) are loaded
lazily inside function bodies.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from ._common import (
    _is_missing_label,
    bootstrap_ci,
    build_stats_result,
    clamp_bounds,
    clean_binary_array,
    engine_info,
    extract_grouped_values,
    get_scipy_stats,
    get_statsmodels_proportion,
    to_python_float,
    to_python_int,
    validate_ci_level,
    validate_domain_context,
    validate_group_name,
    validate_seed,
)
from .schema import require_stats_dep


def _normalize_ci_method(ci_method: str) -> str:
    key = ci_method.strip().casefold()
    if key in {"t", "t_interval"}:
        return "t_interval"
    if key == "bootstrap":
        return "bootstrap"
    raise ValueError(
        f"Unsupported ci_method: {ci_method!r}; expected 't_interval' (or 't') or 'bootstrap'"
    )


def _normalize_prop_method(method: str) -> tuple[str, str]:
    key = method.strip().casefold()
    if key == "wilson":
        return "wilson", "wilson"
    if key in {"clopper_pearson", "exact", "beta"}:
        return "clopper_pearson", "beta"
    raise ValueError(
        f"Unsupported proportion CI method: {method!r}; expected 'wilson' or 'clopper_pearson'"
    )


def summarize_group_array(
    group: str,
    arr: np.ndarray,
    *,
    missing_n: int = 0,
    ci_level: float = 0.95,
    ci_method: str = "t_interval",
    bootstrap_stat: str = "mean",
    seed: int = 0,
    n_resamples: int = 2000,
    warnings_list: list[str] | None = None,
) -> dict[str, Any]:
    """Compute a schema-compliant continuous descriptive entry for one cleaned group array."""

    gname = validate_group_name(group)
    level = validate_ci_level(ci_level)
    method_norm = _normalize_ci_method(ci_method)
    seed_int = validate_seed(seed)
    n = int(arr.size)
    if n == 0:
        raise ValueError(f"Group '{gname}' has no evaluable finite observations")

    warns = warnings_list if warnings_list is not None else []
    st = get_scipy_stats()

    mean_val = to_python_float(np.mean(arr), name="mean")
    median_val = to_python_float(np.median(arr), name="median")
    q1_val = to_python_float(np.percentile(arr, 25), name="q1")
    q3_val = to_python_float(np.percentile(arr, 75), name="q3")
    q1_val, q3_val = clamp_bounds(q1_val, q3_val)  # type: ignore[assignment]
    iqr_val = max(0.0, to_python_float(q3_val - q1_val, name="iqr"))
    min_val = to_python_float(np.min(arr), name="min")
    max_val = to_python_float(np.max(arr), name="max")

    sd_val: float | None
    sem_val: float | None
    ci_lo: float | None
    ci_hi: float | None
    recorded_ci_method: str | None

    if n == 1:
        sd_val = None
        sem_val = None
        ci_lo = None
        ci_hi = None
        recorded_ci_method = None
        pct = round(level * 100)
        warns.append(
            f"Group '{gname}' has n=1: sd, sem, and {pct}% CI are undefined (set to null)."
        )
    else:
        sd_val = max(0.0, to_python_float(np.std(arr, ddof=1), name="sd"))
        sem_val = max(0.0, to_python_float(sd_val / math.sqrt(n), name="sem"))
        if method_norm == "t_interval":
            recorded_ci_method = "t_interval"
            if sd_val == 0.0:
                ci_lo = mean_val
                ci_hi = mean_val
                warns.append(
                    f"Group '{gname}' has zero variance (sd=0): CI collapses to the sample mean."
                )
            else:
                t_crit = float(st.t.ppf(1.0 - (1.0 - level) / 2.0, df=n - 1))
                half = t_crit * sem_val
                ci_lo, ci_hi = clamp_bounds(mean_val - half, mean_val + half)
        else:
            bstat = bootstrap_stat.strip().casefold()
            if bstat not in {"mean", "median"}:
                raise ValueError(
                    f"Unsupported bootstrap_stat: {bootstrap_stat!r}; expected 'mean' or 'median'"
                )
            recorded_ci_method = (
                "bootstrap_percentile" if bstat == "mean" else "bootstrap_percentile_median"
            )
            if sd_val == 0.0:
                center = mean_val if bstat == "mean" else median_val
                ci_lo = center
                ci_hi = center
                warns.append(
                    f"Group '{gname}' has zero variance (sd=0): bootstrap CI collapses to {bstat}."
                )
            else:
                stat_fn = np.mean if bstat == "mean" else np.median
                ci_lo, ci_hi = bootstrap_ci(
                    (arr,),
                    stat_fn,
                    ci_level=level,
                    seed=seed_int,
                    n_resamples=n_resamples,
                )

    return {
        "group": gname,
        "n": n,
        "missing_n": int(missing_n),
        "mean": mean_val,
        "median": median_val,
        "sd": sd_val,
        "sem": sem_val,
        "q1": q1_val,
        "q3": q3_val,
        "iqr": iqr_val,
        "min": min_val,
        "max": max_val,
        "ci_lower": ci_lo,
        "ci_upper": ci_hi,
        "ci_level": level if ci_lo is not None else None,
        "ci_method": recorded_ci_method,
        "proportion": None,
        "events": None,
        "total": None,
    }


def describe(
    data: Any,
    *,
    value_col: str = "value",
    group_col: str | None = "group",
    groups: Sequence[str] | None = None,
    group_name: str = "all",
    ci_level: float = 0.95,
    ci_method: str = "t_interval",
    bootstrap_stat: str = "mean",
    seed: int = 0,
    n_resamples: int = 2000,
    analysis_id: str = "descriptive_summary",
    experimental_unit: str | None = None,
    replicate_structure: str | None = "independent",
    domain_context: str | None = "experimental",
    source_file: str | Path | None = None,
) -> dict[str, Any]:
    """Compute grouped or ungrouped continuous descriptive statistics as validated stats.json."""

    level = validate_ci_level(ci_level)
    method_norm = _normalize_ci_method(ci_method)
    seed_int = validate_seed(seed)
    domain_ctx = validate_domain_context(domain_context)

    scipy_mod = require_stats_dep("scipy")
    grouped, warnings_list = extract_grouped_values(
        data,
        value_col=value_col,
        group_col=group_col,
        groups=groups,
        default_group=group_name,
        binary=False,
    )

    descriptives: list[dict[str, Any]] = []
    total_n = 0
    evaluable_n = 0
    missing_n = 0
    n_per_group: dict[str, int] = {}

    for gname, (arr, g_total, g_missing) in grouped.items():
        if arr.size == 0:
            raise ValueError(f"Group '{gname}' has no evaluable finite observations")
        entry = summarize_group_array(
            gname,
            arr,
            missing_n=g_missing,
            ci_level=level,
            ci_method=method_norm,
            bootstrap_stat=bootstrap_stat,
            seed=seed_int,
            n_resamples=n_resamples,
            warnings_list=warnings_list,
        )
        descriptives.append(entry)
        total_n += int(g_total)
        evaluable_n += int(arr.size)
        missing_n += int(g_missing)
        n_per_group[gname] = int(arr.size)

    return build_stats_result(
        analysis_id=analysis_id,
        method="descriptive_continuous",
        engine=engine_info("scipy", scipy_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": False,
            "replicate_structure": replicate_structure,
            "groups": list(grouped.keys()),
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": total_n,
            "evaluable_n": evaluable_n,
            "missing_n": missing_n,
            "excluded_n": 0,
            "n_per_group": n_per_group,
        },
        parameters={
            "ci_level": level,
            "ci_method": method_norm,
            "bootstrap_stat": bootstrap_stat if method_norm == "bootstrap" else None,
            "seed": seed_int if method_norm == "bootstrap" else None,
            "n_resamples": int(n_resamples) if method_norm == "bootstrap" else None,
        },
        descriptives=descriptives,
        warnings=warnings_list,
        generated_by="scifig.stats.descriptive.describe",
        source_file=source_file,
    )


def proportion_ci(
    events: int,
    total: int,
    *,
    ci_level: float = 0.95,
    method: str = "wilson",
) -> tuple[float, float]:
    """Compute a binomial proportion confidence interval (Wilson or exact Clopper-Pearson)."""

    k = to_python_int(events, name="events")
    n = to_python_int(total, name="total")
    if n < 1:
        raise ValueError(f"total must be >= 1, got {n}")
    if k < 0 or k > n:
        raise ValueError(f"events ({k}) must satisfy 0 <= events <= total ({n})")
    level = validate_ci_level(ci_level)
    _, sm_method = _normalize_prop_method(method)

    prop_mod = get_statsmodels_proportion()
    lo_raw, hi_raw = prop_mod.proportion_confint(k, n, alpha=1.0 - level, method=sm_method)
    lo, hi = clamp_bounds(lo_raw, hi_raw, lower_limit=0.0, upper_limit=1.0)
    if lo is None or hi is None:
        raise ValueError("Proportion confidence interval calculation returned non-finite bounds")
    if k == 0:
        lo = 0.0
    if k == n:
        hi = 1.0
    return lo, hi


def _parse_count_entry(val: Any, gname: str) -> tuple[int, int, int]:
    """Parse (events, total) tuple/mapping -> (events, total, missing_n)."""

    if isinstance(val, Mapping):
        if "events" not in val or "total" not in val:
            raise ValueError(
                f"Group '{gname}' mapping must contain 'events' and 'total' keys"
            )
        k = to_python_int(val["events"], name=f"group '{gname}' events")
        n = to_python_int(val["total"], name=f"group '{gname}' total")
        missing = to_python_int(val.get("missing_n", 0), name=f"group '{gname}' missing_n")
        return k, n, missing
    if isinstance(val, tuple) and len(val) == 2:
        k = to_python_int(val[0], name=f"group '{gname}' events")
        n = to_python_int(val[1], name=f"group '{gname}' total")
        return k, n, 0
    arr, _total_n, missing_n = clean_binary_array(val, name=f"group '{gname}'")
    return int(np.sum(arr)), int(arr.size), int(missing_n)


def describe_proportions(
    data: Any = None,
    *,
    events: int | None = None,
    total: int | None = None,
    event_col: str = "event",
    group_col: str | None = "group",
    events_col: str | None = None,
    total_col: str | None = None,
    groups: Sequence[str] | None = None,
    group_name: str = "all",
    ci_level: float = 0.95,
    ci_method: str = "wilson",
    analysis_id: str = "proportion_summary",
    experimental_unit: str | None = None,
    replicate_structure: str | None = "independent",
    domain_context: str | None = "clinical",
    source_file: str | Path | None = None,
) -> dict[str, Any]:
    """Compute grouped or ungrouped proportions with Wilson or Clopper-Pearson CI."""

    level = validate_ci_level(ci_level)
    canonical_method, _ = _normalize_prop_method(ci_method)
    domain_ctx = validate_domain_context(domain_context)
    sm_mod = require_stats_dep("statsmodels")

    # Normalize inputs into ordered dict[str, tuple[events, total, missing_n]]
    group_counts: dict[str, tuple[int, int, int]] = {}
    warnings_list: list[str] = []

    if data is None:
        if events is None or total is None:
            raise ValueError(
                "Provide either 'data' or both scalar 'events' and 'total' arguments"
            )
        gname = validate_group_name(group_name)
        k = to_python_int(events, name="events")
        n = to_python_int(total, name="total")
        group_counts[gname] = (k, n, 0)
    elif isinstance(data, Mapping):
        if not data:
            raise ValueError("Input group mapping is empty")
        validated: dict[str, Any] = {}
        for raw_k, raw_v in data.items():
            gname = validate_group_name(raw_k)
            if gname in validated:
                raise ValueError(f"Duplicate group name after stripping whitespace: {gname!r}")
            validated[gname] = raw_v
        if groups is not None:
            if isinstance(groups, (str, bytes, bytearray)):
                raise TypeError(f"groups must be a sequence of group names, not {type(groups).__name__}")
            order = [validate_group_name(g) for g in groups]
            if len(set(order)) != len(order):
                raise ValueError(f"Duplicate group name(s) in groups after stripping whitespace: {order}")
            missing_keys = [g for g in order if g not in validated]
            if missing_keys:
                raise ValueError(f"Requested group(s) not found in input: {missing_keys}")
        else:
            order = list(validated.keys())
        for gname in order:
            group_counts[gname] = _parse_count_entry(validated[gname], gname)
    elif (
        events_col is not None
        and total_col is not None
        and (
            (hasattr(data, "to_dict") and hasattr(data, "columns"))
            or (
                isinstance(data, Sequence)
                and not isinstance(data, (str, bytes, bytearray))
                and len(data) > 0
                and isinstance(data[0], Mapping)
            )
        )
    ):
        rows = list(data.to_dict(orient="records")) if hasattr(data, "to_dict") else list(data)
        if not rows:
            raise ValueError("Input table is empty")
        first = rows[0]
        for col in (events_col, total_col):
            if col not in first:
                raise ValueError(
                    f"Required column {col!r} not found; available: {sorted(first.keys())}"
                )
        if group_col is not None and group_col not in first:
            raise ValueError(
                f"Required group column {group_col!r} not found; available: {sorted(first.keys())}"
            )
        agg: dict[str, tuple[int, int]] = {}
        for idx, row in enumerate(rows, start=1):
            if group_col is None:
                gname = validate_group_name(group_name)
            else:
                raw_g = row.get(group_col)
                if _is_missing_label(raw_g):
                    raise ValueError(
                        f"Missing or blank group label in column {group_col!r} at row {idx}"
                    )
                gname = validate_group_name(str(raw_g))
            rk = to_python_int(row[events_col], name=f"row {idx} {events_col}")
            rn = to_python_int(row[total_col], name=f"row {idx} {total_col}")
            if rn < 0:
                raise ValueError(f"Row {idx} (group {gname!r}) total ({rn}) must be >= 0")
            if rk < 0 or rk > rn:
                raise ValueError(
                    f"Row {idx} (group {gname!r}) events ({rk}) must satisfy 0 <= events <= total ({rn})"
                )
            prev_k, prev_n = agg.get(gname, (0, 0))
            agg[gname] = (prev_k + rk, prev_n + rn)
        if groups is not None:
            if isinstance(groups, (str, bytes, bytearray)):
                raise TypeError(f"groups must be a sequence of group names, not {type(groups).__name__}")
            order = [validate_group_name(g) for g in groups]
            if len(set(order)) != len(order):
                raise ValueError(f"Duplicate group name(s) in groups after stripping whitespace: {order}")
            missing_keys = [g for g in order if g not in agg]
            if missing_keys:
                raise ValueError(f"Requested group(s) not found in table: {missing_keys}")
        else:
            order = list(agg.keys())
        for gname in order:
            group_counts[gname] = (agg[gname][0], agg[gname][1], 0)
    else:
        grouped_bin, warnings_list = extract_grouped_values(
            data,
            value_col=event_col,
            group_col=group_col,
            groups=groups,
            default_group=group_name,
            binary=True,
        )
        for gname, (arr, _, g_missing) in grouped_bin.items():
            group_counts[gname] = (int(np.sum(arr)), int(arr.size), int(g_missing))

    descriptives: list[dict[str, Any]] = []
    total_n = 0
    evaluable_n = 0
    missing_n = 0
    n_per_group: dict[str, int] = {}

    for gname, (k, n, g_missing) in group_counts.items():
        if n < 1:
            raise ValueError(f"Group '{gname}' has total=0 evaluable observations")
        if k < 0 or k > n:
            raise ValueError(
                f"Group '{gname}' events ({k}) must satisfy 0 <= events <= total ({n})"
            )
        lo, hi = proportion_ci(k, n, ci_level=level, method=canonical_method)
        prop = float(k) / float(n)
        descriptives.append(
            {
                "group": gname,
                "n": int(n),
                "missing_n": int(g_missing),
                "mean": None,
                "median": None,
                "sd": None,
                "sem": None,
                "q1": None,
                "q3": None,
                "iqr": None,
                "min": None,
                "max": None,
                "ci_lower": lo,
                "ci_upper": hi,
                "ci_level": level,
                "ci_method": canonical_method,
                "proportion": min(1.0, max(0.0, prop)),
                "events": int(k),
                "total": int(n),
            }
        )
        evaluable_n += int(n)
        missing_n += int(g_missing)
        total_n += int(n) + int(g_missing)
        n_per_group[gname] = int(n)

    return build_stats_result(
        analysis_id=analysis_id,
        method="descriptive_proportion",
        engine=engine_info("statsmodels", sm_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": False,
            "replicate_structure": replicate_structure,
            "groups": list(group_counts.keys()),
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": total_n,
            "evaluable_n": evaluable_n,
            "missing_n": missing_n,
            "excluded_n": 0,
            "n_per_group": n_per_group,
        },
        parameters={
            "ci_level": level,
            "ci_method": canonical_method,
        },
        descriptives=descriptives,
        warnings=warnings_list,
        generated_by="scifig.stats.descriptive.describe_proportions",
        source_file=source_file,
    )
