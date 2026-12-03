"""Group comparison tests, post-hoc tests, and multiple-testing corrections (Features #11-#15).

Scientific integrity guarantees:
- Never auto-selects tests via a normality-test gate; callers choose explicit tests.
- Preserves raw and adjusted p-values, sample sizes, effect sizes, and CIs.
- Excludes non-evaluable/missing p-values from multiple-testing denominators.
- Lazy-loads ``scipy`` and ``statsmodels`` strictly inside function bodies.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Mapping, Sequence
from copy import deepcopy
from typing import Any

import numpy as np

from ._common import (
    _is_missing_label,
    _is_missing_scalar,
    _materialize_1d,
    build_stats_result,
    clamp_bounds,
    clamp_p,
    clean_numeric_array,
    clean_paired_numeric_arrays,
    engine_info,
    finite_or_none,
    get_scipy_stats,
    get_statsmodels_multitest,
    get_statsmodels_oneway,
    scipy_rng_kwarg,
    to_python_float,
    validate_alpha,
    validate_ci_level,
    validate_domain_context,
    validate_group_name,
    validate_seed,
)
from .descriptive import summarize_group_array
from .effects import cohens_d, hedges_g, hodges_lehmann, rank_biserial
from .schema import require_stats_dep, validate_stats_result

VALID_ALTERNATIVES: frozenset[str] = frozenset({"two-sided", "less", "greater"})
VALID_CORRECTIONS: frozenset[str] = frozenset({"holm", "bonferroni", "fdr_bh"})


def _degenerate_zero_var_p(diff: float, alt: str) -> float:
    """Direction-aware p-value when within-group variance is identically zero."""

    if diff == 0.0:
        return 1.0
    if alt == "two-sided":
        return 0.0
    if alt == "greater":
        return 0.0 if diff > 0.0 else 1.0
    return 0.0 if diff < 0.0 else 1.0


# ---------------------------------------------------------------------------
# Feature #15: Multiple-testing p-value corrections
# ---------------------------------------------------------------------------


def adjust_pvalues(
    pvalues: Sequence[float | None],
    *,
    method: str = "holm",
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Adjust raw p-values using Holm, Bonferroni, or Benjamini-Hochberg (fdr_bh).

    Missing/NaN p-values are excluded from the multiple-testing denominator
    (``evaluable_m``) and preserved as ``math.nan`` at their original indices.
    """

    m_key = method.strip().casefold()
    if m_key not in VALID_CORRECTIONS:
        raise ValueError(
            f"Unsupported multiple-testing correction {method!r}; expected one of {sorted(VALID_CORRECTIONS)}"
        )
    alpha_f = validate_alpha(alpha)
    if isinstance(pvalues, (str, bytes, bytearray)):
        raise TypeError("pvalues must be a 1D sequence of numbers or None")
    raw_seq = list(pvalues)
    total_m = len(raw_seq)

    p_raw_list: list[float] = []
    valid_indices: list[int] = []
    valid_values: list[float] = []

    for idx, val in enumerate(raw_seq):
        if val is None:
            p_raw_list.append(math.nan)
            continue
        if isinstance(val, (bool, np.bool_)):
            raise TypeError(f"pvalues[{idx}] cannot be bool")
        fval = float(val)
        if math.isnan(fval):
            p_raw_list.append(math.nan)
            continue
        if not math.isfinite(fval) or not (0.0 <= fval <= 1.0):
            raise ValueError(
                f"pvalues[{idx}] must be finite in [0, 1] or NaN/None, got {val!r}"
            )
        p_raw_list.append(fval)
        valid_indices.append(idx)
        valid_values.append(fval)

    evaluable_m = len(valid_indices)
    missing_m = total_m - evaluable_m
    p_adj_list: list[float] = [math.nan] * total_m
    sig_list: list[bool | None] = [None] * total_m

    if evaluable_m > 0:
        mt = get_statsmodels_multitest()
        reject, p_corr, _, _ = mt.multipletests(valid_values, alpha=alpha_f, method=m_key)
        for pos, orig_idx in enumerate(valid_indices):
            adj_val = min(1.0, max(0.0, float(p_corr[pos])))
            p_adj_list[orig_idx] = adj_val
            sig_list[orig_idx] = bool(reject[pos])

    return {
        "method": m_key,
        "alpha": alpha_f,
        "total_m": total_m,
        "evaluable_m": evaluable_m,
        "missing_m": missing_m,
        "p_raw": p_raw_list,
        "p_adjusted": p_adj_list,
        "significant": sig_list,
    }


def apply_pvalue_adjustment(
    stats_result: dict[str, Any],
    *,
    method: str = "holm",
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Return a deep-copied, schema-validated stats.json with adjusted comparison p-values."""

    updated = deepcopy(stats_result)
    comparisons = updated.get("comparisons")
    if not isinstance(comparisons, list) or not comparisons:
        raise ValueError("stats_result has no 'comparisons' list to adjust")

    raw_p = [comp.get("p_raw") for comp in comparisons]
    adj = adjust_pvalues(raw_p, method=method, alpha=alpha)

    for idx, comp in enumerate(comparisons):
        comp["p_raw"] = clamp_p(adj["p_raw"][idx])
        comp["p_adjusted"] = clamp_p(adj["p_adjusted"][idx])
        comp["adjustment_method"] = adj["method"]
        comp["significant"] = adj["significant"][idx]
        comp["alpha"] = adj["alpha"]

    params = dict(updated.get("parameters") or {})
    params["correction"] = adj["method"]
    params["evaluable_m"] = adj["evaluable_m"]
    params["total_m"] = adj["total_m"]
    params["missing_p_count"] = adj["missing_m"]
    updated["parameters"] = params

    warns = list(updated.get("warnings") or [])
    if adj["missing_m"] > 0:
        warns.append(
            f"Excluded {adj['missing_m']} non-evaluable/missing p-value(s) from multiple-testing "
            f"denominator (evaluable_m={adj['evaluable_m']}, total_m={adj['total_m']}); "
            "represented as null in stats.json."
        )
    updated["warnings"] = warns
    validate_stats_result(updated)
    return updated


# ---------------------------------------------------------------------------
# Internal helpers for paired / blocked alignment and multi-group parsing
# ---------------------------------------------------------------------------


def _validate_alternative(alternative: str) -> str:
    alt = alternative.strip().casefold()
    if alt not in VALID_ALTERNATIVES:
        raise ValueError(
            f"Unsupported alternative {alternative!r}; expected one of {sorted(VALID_ALTERNATIVES)}"
        )
    return alt


def _align_long_form_blocks(
    subjects: Sequence[Any],
    groups: Sequence[Any],
    values: Sequence[Any],
    *,
    group_order: Sequence[str] | None = None,
) -> tuple[list[str], np.ndarray, int, int, int, int]:
    """Align long-form repeated-measures records by subject ID, rejecting duplicate (subject, state).

    Returns ``(ordered_groups, complete_matrix[n_complete, k], total_n, missing_n,
    n_complete_subjects, excluded_incomplete_subjects)``.
    """

    subjs = list(subjects)
    grps = list(groups)
    vals = list(values)
    if not (len(subjs) == len(grps) == len(vals)):
        raise ValueError("subjects, groups, and values must have identical lengths")
    if len(vals) == 0:
        raise ValueError("Long-form repeated-measures inputs are empty")

    # Parse values individually (preserving missingness while rejecting bool/inf/bad strings)
    parsed_vals: list[float | None] = []
    missing_n = 0
    for idx, v in enumerate(vals):
        arr, _, mn = clean_numeric_array([v], name=f"values[{idx}]")
        if mn > 0:
            parsed_vals.append(None)
            missing_n += 1
        else:
            parsed_vals.append(float(arr[0]))

    seen_groups: list[str] = []
    seen_subjects: list[str] = []
    table: dict[str, dict[str, float | None]] = {}

    for idx, (raw_s, raw_g, pval) in enumerate(zip(subjs, grps, parsed_vals), start=1):
        if _is_missing_label(raw_s):
            raise ValueError(f"Missing or blank subject ID at row {idx}")
        if _is_missing_label(raw_g):
            raise ValueError(f"Missing or blank group label at row {idx}")
        s_key = str(raw_s).strip()
        g_key = validate_group_name(str(raw_g))
        if g_key not in seen_groups:
            seen_groups.append(g_key)
        if s_key not in table:
            table[s_key] = {}
            seen_subjects.append(s_key)
        if g_key in table[s_key]:
            raise ValueError(
                f"Duplicate (subject, state) observation detected for subject={s_key!r}, state={g_key!r}."
            )
        table[s_key][g_key] = pval

    if group_order is not None:
        if isinstance(group_order, (str, bytes, bytearray)):
            raise TypeError(f"group_order must be a sequence of group names, not {type(group_order).__name__}")
        ordered_groups = [validate_group_name(g) for g in group_order]
        if len(set(ordered_groups)) != len(ordered_groups):
            raise ValueError(
                f"Duplicate group name(s) in group_order after stripping whitespace: {ordered_groups}"
            )
        missing_grps = [g for g in ordered_groups if g not in seen_groups]
        if missing_grps:
            raise ValueError(f"Requested group(s) not found in data: {missing_grps}")
    else:
        ordered_groups = seen_groups

    complete_rows: list[list[float]] = []
    for s_key in seen_subjects:
        row_map = table[s_key]
        if all(g in row_map and row_map[g] is not None for g in ordered_groups):
            complete_rows.append([float(row_map[g]) for g in ordered_groups])  # type: ignore[arg-type]

    n_complete = len(complete_rows)
    excl_incomplete = len(seen_subjects) - n_complete
    mat = (
        np.asarray(complete_rows, dtype=np.float64)
        if complete_rows
        else np.empty((0, len(ordered_groups)), dtype=np.float64)
    )
    return ordered_groups, mat, len(vals), missing_n, n_complete, excl_incomplete


def _parse_independent_groups(
    groups_data: Mapping[str, Sequence[Any]],
    *,
    group_order: Sequence[str] | None = None,
) -> tuple[list[str], list[np.ndarray], list[int], list[int]]:
    if not isinstance(groups_data, Mapping) or not groups_data:
        raise ValueError("groups_data must be a non-empty mapping of {group_name: values}")
    cleaned_keys: dict[str, Any] = {}
    for k, v in groups_data.items():
        gname = validate_group_name(k)
        if gname in cleaned_keys:
            raise ValueError(f"Duplicate group name after stripping whitespace: {gname!r}")
        cleaned_keys[gname] = v
    if group_order is not None:
        if isinstance(group_order, (str, bytes, bytearray)):
            raise TypeError(f"group_order must be a sequence of group names, not {type(group_order).__name__}")
        order = [validate_group_name(g) for g in group_order]
        if len(set(order)) != len(order):
            raise ValueError(f"Duplicate group name(s) in group_order after stripping whitespace: {order}")
        missing = [g for g in order if g not in cleaned_keys]
        if missing:
            raise ValueError(f"Requested group(s) not found: {missing}")
    else:
        order = list(cleaned_keys.keys())

    arrays: list[np.ndarray] = []
    totals: list[int] = []
    missings: list[int] = []
    for gname in order:
        arr, tn, mn = clean_numeric_array(cleaned_keys[gname], name=f"group '{gname}'")
        arrays.append(arr)
        totals.append(tn)
        missings.append(mn)
    return order, arrays, totals, missings


def _parse_blocked_groups(
    groups_data: Mapping[str, Sequence[Any]] | None,
    *,
    subjects: Sequence[Any] | None = None,
    groups: Sequence[Any] | None = None,
    values: Sequence[Any] | None = None,
    group_order: Sequence[str] | None = None,
) -> tuple[list[str], np.ndarray, int, int, int, int]:
    if subjects is not None or groups is not None or values is not None:
        if groups_data is not None:
            raise ValueError("Provide either groups_data mapping OR long-form (subjects, groups, values), not both")
        if subjects is None or groups is None or values is None:
            raise ValueError("Long-form repeated-measures input requires subjects, groups, and values")
        return _align_long_form_blocks(subjects, groups, values, group_order=group_order)

    if not isinstance(groups_data, Mapping) or not groups_data:
        raise ValueError("Blocked comparison requires a non-empty mapping of equal-length condition arrays")
    cleaned_keys: dict[str, list[Any]] = {}
    for k, v in groups_data.items():
        gname = validate_group_name(k)
        if gname in cleaned_keys:
            raise ValueError(f"Duplicate group/condition name after stripping whitespace: {gname!r}")
        if isinstance(v, (str, bytes, bytearray)):
            raise TypeError(
                f"Condition '{gname}' must be a sequence of numeric values, not {type(v).__name__}"
            )
        cleaned_keys[gname] = list(v)
    if group_order is not None:
        if isinstance(group_order, (str, bytes, bytearray)):
            raise TypeError(f"group_order must be a sequence of group names, not {type(group_order).__name__}")
        order = [validate_group_name(g) for g in group_order]
        if len(set(order)) != len(order):
            raise ValueError(f"Duplicate group name(s) in group_order after stripping whitespace: {order}")
        missing = [g for g in order if g not in cleaned_keys]
        if missing:
            raise ValueError(f"Requested group(s) not found: {missing}")
    else:
        order = list(cleaned_keys.keys())

    lengths = {len(cleaned_keys[g]) for g in order}
    if len(lengths) != 1:
        raise ValueError("All condition sequences for repeated-measures comparison must have equal length")
    n_rows = next(iter(lengths))
    total_n = n_rows * len(order)
    complete_rows: list[list[float]] = []
    missing_n = 0
    for i in range(n_rows):
        row_vals = [cleaned_keys[g][i] for g in order]
        arr, _, mn = clean_numeric_array(row_vals, name=f"block[{i}]")
        missing_n += mn
        if mn == 0:
            complete_rows.append(arr.tolist())
    n_complete = len(complete_rows)
    excl = n_rows - n_complete
    mat = (
        np.asarray(complete_rows, dtype=np.float64)
        if complete_rows
        else np.empty((0, len(order)), dtype=np.float64)
    )
    return order, mat, total_n, missing_n, n_complete, excl


# ---------------------------------------------------------------------------
# Feature #11: Independent 2-group comparisons
# ---------------------------------------------------------------------------


def compare_independent(
    group1: Sequence[Any],
    group2: Sequence[Any],
    *,
    group_names: tuple[str, str] = ("group1", "group2"),
    method: str = "welch_t",
    alternative: str = "two-sided",
    alpha: float = 0.05,
    ci_level: float = 0.95,
    effect_size: str | None = None,
    analysis_id: str | None = None,
    experimental_unit: str | None = None,
    domain_context: str | None = "experimental",
) -> dict[str, Any]:
    """Compare two independent groups via Welch's t-test, Student's t-test, or Mann-Whitney U."""

    m_key = method.strip().casefold()
    if m_key not in {"welch_t", "student_t", "mann_whitney"}:
        raise ValueError(
            f"Unsupported independent comparison method {method!r}; expected 'welch_t', 'student_t', or 'mann_whitney'"
        )
    alt = _validate_alternative(alternative)
    alpha_f = validate_alpha(alpha)
    level = validate_ci_level(ci_level)
    domain_ctx = validate_domain_context(domain_context)
    if isinstance(group_names, (str, bytes, bytearray)):
        raise TypeError("group_names must be a 2-tuple (group1_name, group2_name)")
    names = list(group_names)
    if len(names) != 2:
        raise ValueError("group_names must be a 2-tuple (group1_name, group2_name)")
    g1 = validate_group_name(names[0])
    g2 = validate_group_name(names[1])
    if g1 == g2:
        raise ValueError("group_names must contain two distinct group names")

    scipy_mod = require_stats_dep("scipy")
    st = get_scipy_stats()

    a, t1, m1 = clean_numeric_array(group1, name=f"group '{g1}'")
    b, t2, m2 = clean_numeric_array(group2, name=f"group '{g2}'")
    n1, n2 = int(a.size), int(b.size)
    warnings_list: list[str] = []

    if m_key in {"welch_t", "student_t"}:
        if n1 < 2 or n2 < 2:
            raise ValueError(f"{m_key} requires n1 >= 2 and n2 >= 2, got ({n1}, {n2})")
    else:
        if n1 < 1 or n2 < 1:
            raise ValueError(f"mann_whitney requires n1 >= 1 and n2 >= 1, got ({n1}, {n2})")
        if n1 < 2 or n2 < 2:
            warnings_list.append("At least one group has n < 2; Mann-Whitney power is minimal.")

    desc1 = summarize_group_array(g1, a, missing_n=m1, ci_level=level, warnings_list=warnings_list)
    desc2 = summarize_group_array(g2, b, missing_n=m2, ci_level=level, warnings_list=warnings_list)

    method_label = {
        "welch_t": "welch_t_test",
        "student_t": "student_t_test",
        "mann_whitney": "mann_whitney_u",
    }[m_key]

    comp: dict[str, Any] = {
        "group1": g1,
        "group2": g2,
        "method": method_label,
        "statistic": None,
        "p_raw": None,
        "p_adjusted": None,
        "adjustment_method": None,
        "significant": None,
        "alpha": alpha_f,
        "effect_size": None,
        "effect_size_name": None,
        "ci_lower": None,
        "ci_upper": None,
        "ci_level": level,
        "alternative": alt,
        "n1": n1,
        "n2": n2,
    }

    if m_key in {"welch_t", "student_t"}:
        equal_var = m_key == "student_t"
        s1 = float(np.std(a, ddof=1))
        s2 = float(np.std(b, ddof=1))
        diff = float(np.mean(a) - np.mean(b))

        if s1 == 0.0 and s2 == 0.0:
            comp["df"] = float(n1 + n2 - 2)
            if diff == 0.0:
                comp["statistic"] = None
                comp["p_raw"] = None
                comp["significant"] = None
                warnings_list.append(
                    "Both groups have zero variance with identical means; t-statistic and p-value are undefined."
                )
            else:
                p_deg = _degenerate_zero_var_p(diff, alt)
                comp["statistic"] = None
                comp["p_raw"] = p_deg
                comp["significant"] = bool(p_deg < alpha_f)
                warnings_list.append(
                    "Both groups have zero variance with distinct means; t-statistic is infinite and recorded as null."
                )
            ci_md = (diff, diff)
        else:
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    message=r"Precision loss occurred in moment calculation.*",
                    category=RuntimeWarning,
                )
                res = st.ttest_ind(a, b, equal_var=equal_var, alternative=alt)
                ci_raw = res.confidence_interval(confidence_level=level)
            comp["statistic"] = finite_or_none(res.statistic, label="t_statistic", warnings_list=warnings_list)
            comp["df"] = finite_or_none(res.df, label="df", warnings_list=warnings_list)
            comp["p_raw"] = clamp_p(res.pvalue)
            comp["significant"] = bool(comp["p_raw"] < alpha_f) if comp["p_raw"] is not None else None
            ci_md = clamp_bounds(ci_raw.low, ci_raw.high)

        g_eff = hedges_g(a, b, paired=False, ci_level=level, ci_method="analytic")
        eff_choice = (effect_size or "mean_difference").strip().casefold()
        if eff_choice == "mean_difference":
            comp["effect_size"] = to_python_float(diff, name="mean_difference")
            comp["effect_size_name"] = "mean_difference"
            comp["ci_lower"], comp["ci_upper"] = ci_md
            comp["standardized_effect_size"] = g_eff["effect_size"]
            comp["standardized_effect_size_name"] = "hedges_g"
        elif eff_choice == "hedges_g":
            comp["effect_size"] = g_eff["effect_size"]
            comp["effect_size_name"] = "hedges_g"
            comp["ci_lower"] = g_eff["ci_lower"]
            comp["ci_upper"] = g_eff["ci_upper"]
        elif eff_choice == "cohens_d":
            d_eff = cohens_d(a, b, paired=False, ci_level=level, ci_method="analytic")
            comp["effect_size"] = d_eff["effect_size"]
            comp["effect_size_name"] = "cohens_d"
            comp["ci_lower"] = d_eff["ci_lower"]
            comp["ci_upper"] = d_eff["ci_upper"]
        else:
            raise ValueError(
                f"Unsupported effect_size {effect_size!r} for t-test; expected 'mean_difference', 'hedges_g', or 'cohens_d'"
            )
    else:
        # Mann-Whitney U
        pooled = np.concatenate([a, b])
        if np.unique(pooled).size <= 1:
            u_stat = float(n1 * n2) / 2.0
            comp["statistic"] = u_stat
            comp["p_raw"] = 1.0
            comp["significant"] = False
            warnings_list.append(
                "All values across both groups are identical; Mann-Whitney U test yields p = 1.0."
            )
            rb_val = 0.0
            hl_eff = hodges_lehmann(a, b, paired=False, ci_level=level, ci_method="exact")
        else:
            res = st.mannwhitneyu(a, b, alternative=alt, method="auto")
            u_stat = to_python_float(res.statistic, name="mann_whitney_u")
            comp["statistic"] = u_stat
            comp["p_raw"] = clamp_p(res.pvalue)
            comp["significant"] = bool(comp["p_raw"] < alpha_f) if comp["p_raw"] is not None else None
            rb_val = max(-1.0, min(1.0, (2.0 * u_stat) / float(n1 * n2) - 1.0))
            hl_eff = hodges_lehmann(a, b, paired=False, ci_level=level, ci_method="exact")

        eff_choice = (effect_size or "rank_biserial").strip().casefold()
        if eff_choice in {"rank_biserial", "rank_biserial_r"}:
            comp["effect_size"] = to_python_float(rb_val, name="rank_biserial_r")
            comp["effect_size_name"] = "rank_biserial_r"
            comp["ci_lower"] = None
            comp["ci_upper"] = None
            comp["ci_level"] = None
            comp["hodges_lehmann_shift"] = hl_eff["effect_size"]
            comp["hodges_lehmann_ci_lower"] = hl_eff["ci_lower"]
            comp["hodges_lehmann_ci_upper"] = hl_eff["ci_upper"]
        elif eff_choice == "hodges_lehmann":
            comp["effect_size"] = hl_eff["effect_size"]
            comp["effect_size_name"] = "hodges_lehmann_shift"
            comp["ci_lower"] = hl_eff["ci_lower"]
            comp["ci_upper"] = hl_eff["ci_upper"]
            if hl_eff["ci_lower"] is None:
                comp["ci_level"] = None
            warnings_list.extend(hl_eff["warnings"])
        else:
            raise ValueError(
                f"Unsupported effect_size {effect_size!r} for Mann-Whitney; expected 'rank_biserial' or 'hodges_lehmann'"
            )

    if comp["ci_lower"] is None and comp["ci_upper"] is None:
        comp["ci_level"] = None

    return build_stats_result(
        analysis_id=analysis_id or f"compare_{m_key}",
        method=method_label,
        engine=engine_info("scipy", scipy_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": False,
            "replicate_structure": "independent",
            "groups": [g1, g2],
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": int(t1 + t2),
            "evaluable_n": int(n1 + n2),
            "missing_n": int(m1 + m2),
            "excluded_n": 0,
            "n_per_group": {g1: n1, g2: n2},
        },
        parameters={
            "alternative": alt,
            "equal_var": (m_key == "student_t") if m_key != "mann_whitney" else None,
            "ci_level": level,
            "alpha": alpha_f,
            "normality_gate_used": False,
        },
        descriptives=[desc1, desc2],
        comparisons=[comp],
        warnings=warnings_list,
        generated_by="scifig.stats.compare.compare_independent",
    )


# ---------------------------------------------------------------------------
# Feature #12: Paired 2-group comparisons
# ---------------------------------------------------------------------------


def compare_paired(
    x: Sequence[Any] | None = None,
    y: Sequence[Any] | None = None,
    *,
    subjects: Sequence[Any] | None = None,
    groups: Sequence[Any] | None = None,
    values: Sequence[Any] | None = None,
    group_names: tuple[str, str] | None = None,
    method: str = "paired_t",
    alternative: str = "two-sided",
    alpha: float = 0.05,
    ci_level: float = 0.95,
    zero_method: str = "wilcox",
    analysis_id: str | None = None,
    experimental_unit: str | None = None,
    domain_context: str | None = "experimental",
) -> dict[str, Any]:
    """Compare two paired/matched conditions via paired Student's t-test or Wilcoxon signed-rank."""

    m_key = method.strip().casefold()
    if m_key not in {"paired_t", "wilcoxon"}:
        raise ValueError(
            f"Unsupported paired comparison method {method!r}; expected 'paired_t' or 'wilcoxon'"
        )
    alt = _validate_alternative(alternative)
    alpha_f = validate_alpha(alpha)
    level = validate_ci_level(ci_level)
    domain_ctx = validate_domain_context(domain_context)

    scipy_mod = require_stats_dep("scipy")
    st = get_scipy_stats()

    long_mode = groups is not None or values is not None
    vec_mode = x is not None or y is not None
    if long_mode and vec_mode:
        raise ValueError("Provide either (x, y) vectors OR long-form (subjects, groups, values), not both")
    if not long_mode and not vec_mode:
        raise ValueError("Provide either (x, y) vectors or long-form (subjects, groups, values)")

    warnings_list: list[str] = []

    if long_mode:
        if subjects is None or groups is None or values is None:
            raise ValueError("Long-form paired comparison requires subjects, groups, and values")
        ordered_groups, mat, total_n, missing_n, n_pairs, excl_pairs = _align_long_form_blocks(
            subjects, groups, values, group_order=group_names
        )
        if len(ordered_groups) != 2:
            raise ValueError(
                f"Paired comparison requires exactly 2 states/groups, got {len(ordered_groups)}: {ordered_groups}"
            )
        g1, g2 = ordered_groups[0], ordered_groups[1]
        x_arr = mat[:, 0] if n_pairs > 0 else np.empty(0, dtype=np.float64)
        y_arr = mat[:, 1] if n_pairs > 0 else np.empty(0, dtype=np.float64)
        evaluable_n = 2 * n_pairs
        excluded_n = max(0, total_n - evaluable_n)
    else:
        if x is None or y is None:
            raise ValueError("Vector-mode paired comparison requires both x and y")
        if group_names is not None:
            if isinstance(group_names, (str, bytes, bytearray)):
                raise TypeError("group_names must be a 2-tuple (group1_name, group2_name)")
            names = list(group_names)
            if len(names) != 2:
                raise ValueError("group_names must be a 2-tuple (group1_name, group2_name)")
            g1 = validate_group_name(names[0])
            g2 = validate_group_name(names[1])
        else:
            g1, g2 = ("group1", "group2")
        if g1 == g2:
            raise ValueError("group_names must contain two distinct names")
        x_seq = _materialize_1d(x, name=g1)
        y_seq = _materialize_1d(y, name=g2)
        if subjects is not None:
            raw_subjs = _materialize_1d(subjects, name="subjects")
            if len(raw_subjs) != len(x_seq):
                raise ValueError("subjects length must match x and y lengths")
            s_list: list[str] = []
            for idx, s in enumerate(raw_subjs, start=1):
                if _is_missing_label(s):
                    raise ValueError(f"Missing or blank subject ID at index {idx}")
                s_list.append(str(s).strip())
            if len(set(s_list)) != len(s_list):
                raise ValueError("Duplicate subject ID detected in paired vector input")
        x_arr, y_arr, total_pairs, excl_pairs = clean_paired_numeric_arrays(
            x_seq, y_seq, name_x=g1, name_y=g2
        )
        n_pairs = int(x_arr.size)
        total_n = 2 * total_pairs
        evaluable_n = 2 * n_pairs
        missing_n = sum(1 for v in x_seq if _is_missing_scalar(v)) + sum(
            1 for v in y_seq if _is_missing_scalar(v)
        )
        excluded_n = 2 * excl_pairs

    if n_pairs < 2:
        raise ValueError(f"Paired comparison requires at least 2 complete pairs, got {n_pairs}")
    if excl_pairs > 0:
        warnings_list.append(
            f"Excluded {excl_pairs} incomplete subject(s) missing one or both paired states."
        )

    desc1 = summarize_group_array(g1, x_arr, missing_n=0, ci_level=level, warnings_list=warnings_list)
    desc2 = summarize_group_array(g2, y_arr, missing_n=0, ci_level=level, warnings_list=warnings_list)

    diffs = x_arr - y_arr
    method_label = "paired_t_test" if m_key == "paired_t" else "wilcoxon_signed_rank"
    comp: dict[str, Any] = {
        "group1": g1,
        "group2": g2,
        "method": method_label,
        "statistic": None,
        "p_raw": None,
        "p_adjusted": None,
        "adjustment_method": None,
        "significant": None,
        "alpha": alpha_f,
        "effect_size": None,
        "effect_size_name": None,
        "ci_lower": None,
        "ci_upper": None,
        "ci_level": level,
        "alternative": alt,
        "n1": n_pairs,
        "n2": n_pairs,
    }

    all_zero = bool(np.all(diffs == 0.0))
    sd_diff = float(np.std(diffs, ddof=1))
    mean_diff = float(np.mean(diffs))

    if m_key == "paired_t":
        comp["df"] = n_pairs - 1
        comp["effect_size"] = to_python_float(mean_diff, name="mean_difference")
        comp["effect_size_name"] = "mean_difference"
        if all_zero:
            comp["statistic"] = None
            comp["p_raw"] = None
            comp["significant"] = None
            comp["ci_lower"] = 0.0
            comp["ci_upper"] = 0.0
            comp["standardized_effect_size"] = 0.0
            comp["standardized_effect_size_name"] = "cohens_dz"
            warnings_list.append(
                "All paired differences are identically zero (zero variance); paired t-statistic and p-value are undefined (recorded as null)."
            )
        elif sd_diff == 0.0:
            p_deg = _degenerate_zero_var_p(mean_diff, alt)
            comp["statistic"] = None
            comp["p_raw"] = p_deg
            comp["significant"] = bool(p_deg < alpha_f)
            comp["ci_lower"] = to_python_float(mean_diff)
            comp["ci_upper"] = to_python_float(mean_diff)
            comp["standardized_effect_size"] = None
            comp["standardized_effect_size_name"] = "cohens_dz"
            warnings_list.append(
                "Paired differences have zero variance with non-zero mean; t-statistic is infinite and recorded as null."
            )
        else:
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    message=r"Precision loss occurred in moment calculation.*",
                    category=RuntimeWarning,
                )
                res = st.ttest_rel(x_arr, y_arr, alternative=alt)
                ci_raw = res.confidence_interval(confidence_level=level)
            comp["statistic"] = finite_or_none(res.statistic, label="t_statistic", warnings_list=warnings_list)
            comp["p_raw"] = clamp_p(res.pvalue)
            comp["significant"] = bool(comp["p_raw"] < alpha_f) if comp["p_raw"] is not None else None
            comp["ci_lower"], comp["ci_upper"] = clamp_bounds(ci_raw.low, ci_raw.high)
            comp["standardized_effect_size"] = to_python_float(mean_diff / sd_diff, name="cohens_dz")
            comp["standardized_effect_size_name"] = "cohens_dz"
    else:
        # Wilcoxon signed-rank
        if all_zero:
            comp["statistic"] = 0.0
            comp["p_raw"] = 1.0
            comp["significant"] = False
            comp["effect_size"] = 0.0
            comp["effect_size_name"] = "rank_biserial_r"
            comp["median_difference"] = 0.0
            comp["ci_lower"] = 0.0
            comp["ci_upper"] = 0.0
            warnings_list.append(
                "All paired differences are identically zero; Wilcoxon signed-rank test is degenerate (statistic=0.0, p=1.0)."
            )
        else:
            res = st.wilcoxon(x_arr, y_arr, zero_method=zero_method, alternative=alt, method="auto")
            comp["statistic"] = finite_or_none(res.statistic, label="wilcoxon_statistic", warnings_list=warnings_list)
            comp["p_raw"] = clamp_p(res.pvalue)
            comp["significant"] = bool(comp["p_raw"] < alpha_f) if comp["p_raw"] is not None else None
            rb = rank_biserial(x_arr, y_arr, paired=True, ci_method=None)
            comp["effect_size"] = rb["effect_size"]
            comp["effect_size_name"] = "rank_biserial_r"
            comp["median_difference"] = to_python_float(np.median(diffs), name="median_difference")
            hl = hodges_lehmann(x_arr, y_arr, paired=True, ci_level=level, ci_method="exact")
            comp["hodges_lehmann_pseudomedian"] = hl["effect_size"]
            comp["ci_lower"] = None
            comp["ci_upper"] = None
            comp["ci_level"] = None

    return build_stats_result(
        analysis_id=analysis_id or f"compare_{m_key}",
        method=method_label,
        engine=engine_info("scipy", scipy_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": True,
            "replicate_structure": "repeated_measures",
            "groups": [g1, g2],
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": int(total_n),
            "evaluable_n": int(evaluable_n),
            "missing_n": int(missing_n),
            "excluded_n": int(excluded_n),
            "n_per_group": {g1: n_pairs, g2: n_pairs},
            "n_pairs": n_pairs,
            "excluded_incomplete_pairs": int(excl_pairs),
        },
        parameters={
            "alternative": alt,
            "ci_level": level,
            "alpha": alpha_f,
            "zero_method": zero_method if m_key == "wilcoxon" else None,
            "normality_gate_used": False,
        },
        descriptives=[desc1, desc2],
        comparisons=[comp],
        warnings=warnings_list,
        generated_by="scifig.stats.compare.compare_paired",
    )


# ---------------------------------------------------------------------------
# Feature #13: Multi-group omnibus comparisons
# ---------------------------------------------------------------------------


def compare_omnibus(
    groups_data: Mapping[str, Sequence[Any]] | None = None,
    *,
    method: str = "one_way_anova",
    subjects: Sequence[Any] | None = None,
    groups: Sequence[Any] | None = None,
    values: Sequence[Any] | None = None,
    group_order: Sequence[str] | None = None,
    alpha: float = 0.05,
    ci_level: float = 0.95,
    analysis_id: str | None = None,
    experimental_unit: str | None = None,
    domain_context: str | None = "experimental",
) -> dict[str, Any]:
    """Run multi-group omnibus test: one-way ANOVA, Welch ANOVA, Kruskal-Wallis, or Friedman."""

    m_norm = method.strip().casefold()
    alias_map = {
        "anova": "one_way_anova",
        "one_way_anova": "one_way_anova",
        "welch_anova": "welch_anova",
        "kruskal": "kruskal_wallis",
        "kruskal_wallis": "kruskal_wallis",
        "friedman": "friedman",
    }
    if m_norm not in alias_map:
        raise ValueError(
            f"Unsupported omnibus method {method!r}; expected one of 'one_way_anova', 'welch_anova', 'kruskal_wallis', 'friedman'"
        )
    m_key = alias_map[m_norm]
    alpha_f = validate_alpha(alpha)
    level = validate_ci_level(ci_level)
    domain_ctx = validate_domain_context(domain_context)

    scipy_mod = require_stats_dep("scipy")
    st = get_scipy_stats()
    warnings_list: list[str] = []

    if m_key == "friedman":
        order, mat, total_n, missing_n, n_blocks, excl_blocks = _parse_blocked_groups(
            groups_data, subjects=subjects, groups=groups, values=values, group_order=group_order
        )
        k = len(order)
        if k < 3:
            raise ValueError(f"Friedman test requires at least 3 conditions/groups, got {k}")
        if n_blocks < 2:
            raise ValueError(f"Friedman test requires at least 2 complete blocks/subjects, got {n_blocks}")
        if excl_blocks > 0:
            warnings_list.append(
                f"Excluded {excl_blocks} incomplete subject(s)/block(s) missing one or more conditions."
            )
        arrays = [mat[:, j] for j in range(k)]
        descriptives = [
            summarize_group_array(g, arr, missing_n=0, ci_level=level, warnings_list=warnings_list)
            for g, arr in zip(order, arrays)
        ]
        all_rows_const = bool(np.all(np.ptp(mat, axis=1) == 0.0))
        if all_rows_const:
            stat_val: float | None = 0.0
            p_val: float | None = 1.0
            w_val: float | None = 0.0
            warnings_list.append(
                "All within-block values are identical across conditions; Friedman test yields statistic=0.0, p=1.0."
            )
        else:
            res = st.friedmanchisquare(*arrays)
            stat_val = finite_or_none(res.statistic, label="friedman_q", warnings_list=warnings_list)
            p_val = clamp_p(res.pvalue)
            w_val = (
                min(1.0, max(0.0, stat_val / float(n_blocks * (k - 1))))
                if stat_val is not None
                else None
            )

        return build_stats_result(
            analysis_id=analysis_id or "compare_friedman",
            method="friedman",
            engine=engine_info("scipy", scipy_mod),
            design={
                "experimental_unit": experimental_unit,
                "paired": True,
                "replicate_structure": "repeated_measures",
                "groups": order,
                "control_group": None,
                "domain_context": domain_ctx,
            },
            sample_sizes={
                "total_n": int(total_n),
                "evaluable_n": int(n_blocks * k),
                "missing_n": int(missing_n),
                "excluded_n": int(max(0, total_n - n_blocks * k)),
                "n_per_group": {g: n_blocks for g in order},
                "n_pairs": n_blocks,
                "excluded_incomplete_pairs": int(excl_blocks),
            },
            parameters={"alpha": alpha_f, "ci_level": level, "normality_gate_used": False},
            descriptives=descriptives,
            omnibus={
                "method": "friedman",
                "statistic": stat_val,
                "df": k - 1,
                "df_denom": None,
                "p_raw": p_val,
                "effect_size": w_val,
                "effect_size_name": "kendalls_w",
                "ci_lower": None,
                "ci_upper": None,
            },
            warnings=warnings_list,
            generated_by="scifig.stats.compare.compare_omnibus",
        )

    # Independent omnibus tests
    if groups_data is None:
        raise ValueError(f"{m_key} requires a mapping groups_data={{group: values}}")
    order, arrays, totals, missings = _parse_independent_groups(groups_data, group_order=group_order)
    k = len(order)
    if k < 2:
        raise ValueError(f"{m_key} requires at least 2 groups, got {k}")
    min_per_group = 2 if m_key in {"one_way_anova", "welch_anova"} else 1
    for g, arr in zip(order, arrays):
        if arr.size < min_per_group:
            raise ValueError(
                f"{m_key} requires at least {min_per_group} observations per group; group '{g}' has {arr.size}"
            )

    descriptives = [
        summarize_group_array(g, arr, missing_n=mn, ci_level=level, warnings_list=warnings_list)
        for g, arr, mn in zip(order, arrays, missings)
    ]
    n_eval = sum(int(a.size) for a in arrays)
    total_n = sum(totals)
    missing_n = sum(missings)
    n_per_group = {g: int(a.size) for g, a in zip(order, arrays)}

    if m_key == "one_way_anova":
        all_vals = np.concatenate(arrays)
        grand_mean = float(np.mean(all_vals))
        ss_total = float(np.sum((all_vals - grand_mean) ** 2))
        ss_between = sum(float(a.size) * (float(np.mean(a)) - grand_mean) ** 2 for a in arrays)
        ss_within = max(0.0, ss_total - ss_between)
        df_num = k - 1
        df_den = n_eval - k
        if ss_total == 0.0:
            f_stat: float | None = None
            p_raw: float | None = None
            eta2: float | None = 0.0
            omega2: float | None = 0.0
            warnings_list.append(
                "All observations across groups are identical (zero variance); F-statistic and p-value are undefined."
            )
        elif ss_within == 0.0:
            f_stat = None
            p_raw = 0.0
            eta2 = 1.0
            omega2 = 1.0
            warnings_list.append(
                "Zero within-group variance with distinct group means; F-statistic is infinite and recorded as null."
            )
        else:
            res = st.f_oneway(*arrays)
            f_stat = finite_or_none(res.statistic, label="f_statistic", warnings_list=warnings_list)
            p_raw = clamp_p(res.pvalue)
            eta2 = max(0.0, min(1.0, ss_between / ss_total))
            ms_within = ss_within / float(df_den)
            omega2 = max(0.0, (ss_between - float(df_num) * ms_within) / (ss_total + ms_within))

        omnibus = {
            "method": "one_way_anova",
            "statistic": f_stat,
            "df": df_num,
            "df_denom": df_den,
            "p_raw": p_raw,
            "effect_size": omega2,
            "effect_size_name": "omega_squared",
            "eta_squared": eta2,
            "ci_lower": None,
            "ci_upper": None,
        }
        eng = engine_info("scipy", scipy_mod)

    elif m_key == "welch_anova":
        sm_mod = require_stats_dep("statsmodels")
        oneway_mod = get_statsmodels_oneway()
        zero_var_groups = [g for g, a in zip(order, arrays) if float(np.var(a, ddof=1)) == 0.0]
        if zero_var_groups:
            warnings_list.append(
                f"Zero within-group variance in group(s) {zero_var_groups}; Welch ANOVA is undefined (recorded as null)."
            )
            omnibus = {
                "method": "welch_anova",
                "statistic": None,
                "df": float(k - 1),
                "df_denom": None,
                "p_raw": None,
                "effect_size": None,
                "effect_size_name": "est_omega_squared",
                "ci_lower": None,
                "ci_upper": None,
            }
        else:
            res = oneway_mod.anova_oneway(arrays, use_var="unequal", welch_correction=True)
            f_stat = finite_or_none(res.statistic, label="welch_f_statistic", warnings_list=warnings_list)
            df_n = finite_or_none(res.df_num, label="df_num", warnings_list=warnings_list)
            df_d = finite_or_none(res.df_denom, label="df_denom", warnings_list=warnings_list)
            p_raw = clamp_p(res.pvalue)
            if f_stat is not None and df_n is not None:
                est_w2 = max(0.0, (df_n * (f_stat - 1.0)) / (df_n * (f_stat - 1.0) + float(n_eval)))
            else:
                est_w2 = None
            omnibus = {
                "method": "welch_anova",
                "statistic": f_stat,
                "df": df_n,
                "df_denom": df_d,
                "p_raw": p_raw,
                "effect_size": est_w2,
                "effect_size_name": "est_omega_squared",
                "ci_lower": None,
                "ci_upper": None,
            }
        eng = engine_info("statsmodels", sm_mod)

    else:
        # Kruskal-Wallis
        pooled = np.concatenate(arrays)
        if np.unique(pooled).size <= 1:
            raise ValueError(
                "All observations across groups are identical; Kruskal-Wallis test is undefined (zero rank variance)."
            )
        else:
            res = st.kruskal(*arrays)
            h_stat = finite_or_none(res.statistic, label="kruskal_h", warnings_list=warnings_list)
            p_raw = clamp_p(res.pvalue)
            eps2 = min(1.0, max(0.0, h_stat / float(n_eval - 1))) if h_stat is not None else None
            eta2_h = (
                max(0.0, (h_stat - float(k) + 1.0) / float(n_eval - k))
                if (h_stat is not None and n_eval > k)
                else None
            )
        omnibus = {
            "method": "kruskal_wallis",
            "statistic": h_stat,
            "df": k - 1,
            "df_denom": None,
            "p_raw": p_raw,
            "effect_size": eps2,
            "effect_size_name": "epsilon_squared",
            "eta_squared_h": eta2_h,
            "ci_lower": None,
            "ci_upper": None,
        }
        eng = engine_info("scipy", scipy_mod)

    return build_stats_result(
        analysis_id=analysis_id or f"compare_{m_key}",
        method=m_key,
        engine=eng,
        design={
            "experimental_unit": experimental_unit,
            "paired": False,
            "replicate_structure": "independent",
            "groups": order,
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": int(total_n),
            "evaluable_n": int(n_eval),
            "missing_n": int(missing_n),
            "excluded_n": 0,
            "n_per_group": n_per_group,
        },
        parameters={"alpha": alpha_f, "ci_level": level, "normality_gate_used": False},
        descriptives=descriptives,
        omnibus=omnibus,
        warnings=warnings_list,
        generated_by="scifig.stats.compare.compare_omnibus",
    )


# ---------------------------------------------------------------------------
# Feature #14: Post-hoc pairwise comparisons
# ---------------------------------------------------------------------------


def compare_posthoc(
    groups_data: Mapping[str, Sequence[Any]] | None = None,
    *,
    method: str = "tukey_hsd",
    control: str | None = None,
    correction: str = "holm",
    paired_test: str = "wilcoxon",
    alternative: str = "two-sided",
    alpha: float = 0.05,
    ci_level: float = 0.95,
    seed: int = 0,
    subjects: Sequence[Any] | None = None,
    groups: Sequence[Any] | None = None,
    values: Sequence[Any] | None = None,
    group_order: Sequence[str] | None = None,
    analysis_id: str | None = None,
    experimental_unit: str | None = None,
    domain_context: str | None = "experimental",
) -> dict[str, Any]:
    """Run post-hoc pairwise comparisons: Tukey HSD, Dunnett, Dunn (tie-corrected), or Friedman post-hoc."""

    m_norm = method.strip().casefold()
    alias_map = {
        "tukey": "tukey_hsd",
        "tukey_hsd": "tukey_hsd",
        "dunnett": "dunnett",
        "dunn": "dunn",
        "friedman_posthoc": "friedman_posthoc",
        "paired_t": "friedman_posthoc",
        "wilcoxon": "friedman_posthoc",
    }
    if m_norm not in alias_map:
        raise ValueError(
            f"Unsupported post-hoc method {method!r}; expected 'tukey_hsd', 'dunnett', 'dunn', or 'friedman_posthoc'"
        )
    m_key = alias_map[m_norm]
    if m_norm in {"paired_t", "wilcoxon"}:
        paired_test = m_norm

    alt = _validate_alternative(alternative)
    if m_key in {"tukey_hsd", "dunn"} and alt != "two-sided":
        raise ValueError(
            f"Post-hoc method {m_key!r} only supports alternative='two-sided', got {alternative!r}"
        )
    alpha_f = validate_alpha(alpha)
    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    domain_ctx = validate_domain_context(domain_context)

    scipy_mod = require_stats_dep("scipy")
    st = get_scipy_stats()
    warnings_list: list[str] = []

    if m_key == "friedman_posthoc":
        corr_key = correction.strip().casefold()
        if corr_key not in VALID_CORRECTIONS:
            raise ValueError(
                f"Unsupported correction {correction!r}; expected one of {sorted(VALID_CORRECTIONS)}"
            )
        pt_key = paired_test.strip().casefold()
        if pt_key not in {"wilcoxon", "paired_t"}:
            raise ValueError(f"Unsupported paired_test {paired_test!r}; expected 'wilcoxon' or 'paired_t'")

        order, mat, total_n, missing_n, n_blocks, excl_blocks = _parse_blocked_groups(
            groups_data, subjects=subjects, groups=groups, values=values, group_order=group_order
        )
        k = len(order)
        if k < 3:
            raise ValueError(f"Friedman post-hoc requires at least 3 conditions, got {k}")
        if n_blocks < 2:
            raise ValueError(f"Friedman post-hoc requires at least 2 complete blocks, got {n_blocks}")
        if excl_blocks > 0:
            warnings_list.append(
                f"Excluded {excl_blocks} incomplete subject(s)/block(s) missing one or more conditions."
            )
        arrays = [mat[:, j] for j in range(k)]
        descriptives = [
            summarize_group_array(g, arr, missing_n=0, ci_level=level, warnings_list=warnings_list)
            for g, arr in zip(order, arrays)
        ]

        if control is not None:
            ctrl_name = validate_group_name(control)
            if ctrl_name not in order:
                raise ValueError(f"control group {ctrl_name!r} not found in conditions {order}")
            ctrl_idx = order.index(ctrl_name)
            pairs = [(i, ctrl_idx) for i in range(k) if i != ctrl_idx]
        else:
            ctrl_name = None
            pairs = [(i, j) for i in range(k) for j in range(i + 1, k)]

        comparisons: list[dict[str, Any]] = []
        raw_pvals: list[float | None] = []
        for i, j in pairs:
            sub = compare_paired(
                arrays[i],
                arrays[j],
                group_names=(order[i], order[j]),
                method=pt_key,
                alternative=alt,
                alpha=alpha_f,
                ci_level=level,
            )
            comp = dict(sub["comparisons"][0])
            raw_pvals.append(comp.get("p_raw"))
            comparisons.append(comp)
            for w in sub["warnings"]:
                msg = f"[{order[i]} vs {order[j]}] {w}"
                if msg not in warnings_list:
                    warnings_list.append(msg)

        adj = adjust_pvalues(raw_pvals, method=corr_key, alpha=alpha_f)
        for idx, comp in enumerate(comparisons):
            comp["p_adjusted"] = clamp_p(adj["p_adjusted"][idx])
            comp["adjustment_method"] = corr_key
            comp["significant"] = adj["significant"][idx]
            comp["alpha"] = alpha_f
        if adj["missing_m"] > 0:
            warnings_list.append(
                f"Excluded {adj['missing_m']} non-evaluable p-value(s) from post-hoc adjustment denominator "
                f"(evaluable_m={adj['evaluable_m']}, total_m={adj['total_m']})."
            )

        return build_stats_result(
            analysis_id=analysis_id or "posthoc_friedman",
            method="friedman_posthoc",
            engine=engine_info("scipy", scipy_mod),
            design={
                "experimental_unit": experimental_unit,
                "paired": True,
                "replicate_structure": "repeated_measures",
                "groups": order,
                "control_group": ctrl_name,
                "domain_context": domain_ctx,
            },
            sample_sizes={
                "total_n": int(total_n),
                "evaluable_n": int(n_blocks * k),
                "missing_n": int(missing_n),
                "excluded_n": int(max(0, total_n - n_blocks * k)),
                "n_per_group": {g: n_blocks for g in order},
                "n_pairs": n_blocks,
                "excluded_incomplete_pairs": int(excl_blocks),
            },
            parameters={
                "paired_test": pt_key,
                "correction": corr_key,
                "alternative": alt,
                "alpha": alpha_f,
                "ci_level": level,
                "evaluable_m": adj["evaluable_m"],
                "total_m": adj["total_m"],
                "normality_gate_used": False,
            },
            descriptives=descriptives,
            comparisons=comparisons,
            warnings=warnings_list,
            generated_by="scifig.stats.compare.compare_posthoc",
        )

    # Independent post-hoc methods
    if groups_data is None:
        raise ValueError(f"{m_key} requires a mapping groups_data={{group: values}}")
    order, arrays, totals, missings = _parse_independent_groups(groups_data, group_order=group_order)
    k = len(order)
    if k < 2:
        raise ValueError(f"{m_key} requires at least 2 groups, got {k}")

    min_per_group = 2 if m_key in {"tukey_hsd", "dunnett"} else 1
    for g, arr in zip(order, arrays):
        if arr.size < min_per_group:
            raise ValueError(
                f"{m_key} requires at least {min_per_group} observations per group; group '{g}' has {arr.size}"
            )

    descriptives = [
        summarize_group_array(g, arr, missing_n=mn, ci_level=level, warnings_list=warnings_list)
        for g, arr, mn in zip(order, arrays, missings)
    ]
    n_eval = sum(int(a.size) for a in arrays)
    total_n = sum(totals)
    missing_n = sum(missings)
    n_per_group = {g: int(a.size) for g, a in zip(order, arrays)}
    comparisons = []
    extra_params: dict[str, Any] = {}
    ctrl_name = None

    if m_key == "tukey_hsd":
        ss_within = sum(float(np.sum((a - np.mean(a)) ** 2)) for a in arrays)
        df_resid = n_eval - k
        if ss_within == 0.0:
            warnings_list.append(
                "Zero pooled within-group variance; Tukey HSD p-values and CIs cannot be estimated normally."
            )
            for i in range(k):
                for j in range(i + 1, k):
                    diff = float(np.mean(arrays[i]) - np.mean(arrays[j]))
                    comparisons.append(
                        {
                            "group1": order[i],
                            "group2": order[j],
                            "method": "tukey_hsd",
                            "statistic": to_python_float(diff),
                            "p_raw": 1.0 if diff == 0.0 else 0.0,
                            "p_adjusted": 1.0 if diff == 0.0 else 0.0,
                            "adjustment_method": "tukey_hsd",
                            "significant": diff != 0.0,
                            "alpha": alpha_f,
                            "effect_size": to_python_float(diff),
                            "effect_size_name": "mean_difference",
                            "ci_lower": to_python_float(diff),
                            "ci_upper": to_python_float(diff),
                            "ci_level": level,
                            "alternative": "two-sided",
                            "n1": int(arrays[i].size),
                            "n2": int(arrays[j].size),
                        }
                    )
        else:
            res = st.tukey_hsd(*arrays)
            ci = res.confidence_interval(confidence_level=level)
            mse = ss_within / float(df_resid)
            for i in range(k):
                for j in range(i + 1, k):
                    diff = to_python_float(res.statistic[i, j], name="mean_difference")
                    se = math.sqrt(mse * (1.0 / arrays[i].size + 1.0 / arrays[j].size))
                    t_pair = diff / se if se > 0.0 else 0.0
                    p_raw = clamp_p(2.0 * float(st.t.sf(abs(t_pair), df=df_resid)))
                    p_adj = clamp_p(res.pvalue[i, j])
                    lo, hi = clamp_bounds(ci.low[i, j], ci.high[i, j])
                    comparisons.append(
                        {
                            "group1": order[i],
                            "group2": order[j],
                            "method": "tukey_hsd",
                            "statistic": diff,
                            "p_raw": p_raw,
                            "p_adjusted": p_adj,
                            "adjustment_method": "tukey_hsd",
                            "significant": bool(p_adj < alpha_f) if p_adj is not None else None,
                            "alpha": alpha_f,
                            "effect_size": diff,
                            "effect_size_name": "mean_difference",
                            "ci_lower": lo,
                            "ci_upper": hi,
                            "ci_level": level if lo is not None else None,
                            "alternative": "two-sided",
                            "n1": int(arrays[i].size),
                            "n2": int(arrays[j].size),
                        }
                    )
        extra_params["correction"] = "tukey_hsd"

    elif m_key == "dunnett":
        if control is None:
            raise ValueError(
                "Dunnett's test requires an explicit 'control' group name present in the input groups."
            )
        ctrl_name = validate_group_name(control)
        if ctrl_name not in order:
            raise ValueError(
                f"Dunnett's test requires an explicit 'control' group name present in the input groups; "
                f"{ctrl_name!r} not in {order}."
            )
        ctrl_idx = order.index(ctrl_name)
        ctrl_arr = arrays[ctrl_idx]
        trt_indices = [i for i in range(k) if i != ctrl_idx]
        trt_names = [order[i] for i in trt_indices]
        trt_arrays = [arrays[i] for i in trt_indices]

        ss_within = sum(float(np.sum((a - np.mean(a)) ** 2)) for a in arrays)
        df_resid = n_eval - k
        if ss_within == 0.0:
            warnings_list.append(
                "Zero pooled within-group variance; Dunnett t-statistics are infinite/degenerate."
            )
            for trt_name, trt_arr in zip(trt_names, trt_arrays):
                diff = float(np.mean(trt_arr) - np.mean(ctrl_arr))
                p_deg = _degenerate_zero_var_p(diff, alt)
                comparisons.append(
                    {
                        "group1": trt_name,
                        "group2": ctrl_name,
                        "method": "dunnett",
                        "statistic": None,
                        "p_raw": p_deg,
                        "p_adjusted": p_deg,
                        "adjustment_method": "dunnett",
                        "significant": bool(p_deg < alpha_f),
                        "alpha": alpha_f,
                        "effect_size": to_python_float(diff),
                        "effect_size_name": "mean_difference",
                        "ci_lower": to_python_float(diff),
                        "ci_upper": to_python_float(diff),
                        "ci_level": level,
                        "alternative": alt,
                        "n1": int(trt_arr.size),
                        "n2": int(ctrl_arr.size),
                    }
                )
        else:
            rng = np.random.default_rng(seed_int)
            dn_kwargs = scipy_rng_kwarg(st.dunnett, rng)
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    message=r"Precision loss occurred in moment calculation.*",
                    category=RuntimeWarning,
                )
                res = st.dunnett(*trt_arrays, control=ctrl_arr, alternative=alt, **dn_kwargs)
                ci = res.confidence_interval(confidence_level=level)
            for idx, (trt_name, trt_arr) in enumerate(zip(trt_names, trt_arrays)):
                t_val = finite_or_none(res.statistic[idx], label="dunnett_t", warnings_list=warnings_list)
                if t_val is None:
                    p_raw = None
                elif alt == "two-sided":
                    p_raw = clamp_p(2.0 * float(st.t.sf(abs(t_val), df=df_resid)))
                elif alt == "greater":
                    p_raw = clamp_p(float(st.t.sf(t_val, df=df_resid)))
                else:
                    p_raw = clamp_p(float(st.t.cdf(t_val, df=df_resid)))
                p_adj = clamp_p(res.pvalue[idx])
                lo, hi = clamp_bounds(ci.low[idx], ci.high[idx])
                diff = to_python_float(np.mean(trt_arr) - np.mean(ctrl_arr), name="mean_difference")
                comparisons.append(
                    {
                        "group1": trt_name,
                        "group2": ctrl_name,
                        "method": "dunnett",
                        "statistic": t_val,
                        "p_raw": p_raw,
                        "p_adjusted": p_adj,
                        "adjustment_method": "dunnett",
                        "significant": bool(p_adj < alpha_f) if p_adj is not None else None,
                        "alpha": alpha_f,
                        "effect_size": diff,
                        "effect_size_name": "mean_difference",
                        "ci_lower": lo,
                        "ci_upper": hi,
                        "ci_level": level if (lo is not None or hi is not None) else None,
                        "alternative": alt,
                        "n1": int(trt_arr.size),
                        "n2": int(ctrl_arr.size),
                    }
                )
        extra_params["correction"] = "dunnett"
        extra_params["seed"] = seed_int

    else:
        # Dunn's rank-sum post-hoc with exact tie correction
        corr_key = correction.strip().casefold()
        if corr_key not in VALID_CORRECTIONS:
            raise ValueError(
                f"Unsupported correction {correction!r}; expected one of {sorted(VALID_CORRECTIONS)}"
            )
        if control is not None:
            ctrl_name = validate_group_name(control)
            if ctrl_name not in order:
                raise ValueError(f"control group {ctrl_name!r} not found in groups {order}")
            ctrl_idx = order.index(ctrl_name)
            pairs = [(i, ctrl_idx) for i in range(k) if i != ctrl_idx]
        else:
            pairs = [(i, j) for i in range(k) for j in range(i + 1, k)]

        pooled = np.concatenate(arrays)
        n_total = int(pooled.size)
        ranks = st.rankdata(pooled, method="average")
        _, tie_counts = np.unique(pooled, return_counts=True)
        tie_sum = float(np.sum(tie_counts ** 3 - tie_counts))
        denom_ties = float(n_total ** 3 - n_total)
        tie_corr = 1.0 - (tie_sum / denom_ties) if denom_ties > 0.0 else 0.0
        var_base = (n_total * (n_total + 1) / 12.0) * tie_corr

        # Slice mean ranks per group
        mean_ranks: list[float] = []
        offset = 0
        for arr in arrays:
            mean_ranks.append(float(np.mean(ranks[offset : offset + arr.size])))
            offset += arr.size

        if tie_corr <= 0.0:
            raise ValueError(
                "All values across groups are identical; Dunn's post-hoc test is undefined (zero rank variance)."
            )

        raw_pvals = []
        for i, j in pairs:
            rank_diff = mean_ranks[i] - mean_ranks[j]
            if tie_corr <= 0.0:
                z_val = 0.0
                p_raw = 1.0
            else:
                se = math.sqrt(var_base * (1.0 / arrays[i].size + 1.0 / arrays[j].size))
                z_val = rank_diff / se if se > 0.0 else 0.0
                p_raw = clamp_p(2.0 * float(st.norm.sf(abs(z_val))))
            raw_pvals.append(p_raw)
            comparisons.append(
                {
                    "group1": order[i],
                    "group2": order[j],
                    "method": "dunn",
                    "statistic": to_python_float(z_val, name="dunn_z"),
                    "p_raw": p_raw,
                    "p_adjusted": None,
                    "adjustment_method": corr_key,
                    "significant": None,
                    "alpha": alpha_f,
                    "effect_size": to_python_float(rank_diff, name="mean_rank_difference"),
                    "effect_size_name": "mean_rank_difference",
                    "ci_lower": None,
                    "ci_upper": None,
                    "ci_level": None,
                    "alternative": "two-sided",
                    "n1": int(arrays[i].size),
                    "n2": int(arrays[j].size),
                }
            )

        adj = adjust_pvalues(raw_pvals, method=corr_key, alpha=alpha_f)
        for idx, comp in enumerate(comparisons):
            comp["p_adjusted"] = clamp_p(adj["p_adjusted"][idx])
            comp["significant"] = adj["significant"][idx]
        extra_params["correction"] = corr_key
        extra_params["tie_correction_factor"] = to_python_float(tie_corr, name="tie_correction_factor")
        extra_params["evaluable_m"] = adj["evaluable_m"]
        extra_params["total_m"] = adj["total_m"]

    return build_stats_result(
        analysis_id=analysis_id or f"posthoc_{m_key}",
        method=m_key,
        engine=engine_info("scipy", scipy_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": False,
            "replicate_structure": "independent",
            "groups": order,
            "control_group": ctrl_name,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": int(total_n),
            "evaluable_n": int(n_eval),
            "missing_n": int(missing_n),
            "excluded_n": 0,
            "n_per_group": n_per_group,
        },
        parameters={
            "alternative": alt if m_key == "dunnett" else "two-sided",
            "alpha": alpha_f,
            "ci_level": level,
            "normality_gate_used": False,
            **extra_params,
        },
        descriptives=descriptives,
        comparisons=comparisons,
        warnings=warnings_list,
        generated_by="scifig.stats.compare.compare_posthoc",
    )


def compare_multi(
    groups_data: Mapping[str, Sequence[Any]] | None = None,
    *,
    omnibus_method: str = "one_way_anova",
    posthoc_method: str | None = None,
    control: str | None = None,
    correction: str = "holm",
    paired_test: str = "wilcoxon",
    alternative: str = "two-sided",
    alpha: float = 0.05,
    ci_level: float = 0.95,
    seed: int = 0,
    subjects: Sequence[Any] | None = None,
    groups: Sequence[Any] | None = None,
    values: Sequence[Any] | None = None,
    group_order: Sequence[str] | None = None,
    analysis_id: str | None = None,
    experimental_unit: str | None = None,
    domain_context: str | None = "experimental",
) -> dict[str, Any]:
    """Run an omnibus test and optional post-hoc test, merging them into one validated stats.json."""

    has_posthoc = posthoc_method is not None and posthoc_method.strip().casefold() != "none"
    if has_posthoc:
        omni_norm = omnibus_method.strip().casefold()
        ph_norm = posthoc_method.strip().casefold()  # type: ignore[union-attr]
        paired_omni = {"friedman"}
        indep_omni = {"anova", "one_way_anova", "welch_anova", "kruskal", "kruskal_wallis"}
        paired_ph = {"friedman_posthoc", "paired_t", "wilcoxon"}
        indep_ph = {"tukey", "tukey_hsd", "dunnett", "dunn"}
        if omni_norm in paired_omni and ph_norm in indep_ph:
            raise ValueError(
                f"Design mismatch in compare_multi: paired/repeated-measures omnibus {omnibus_method!r} "
                f"cannot be combined with independent-samples post-hoc {posthoc_method!r}; "
                "use 'friedman_posthoc' ('wilcoxon' or 'paired_t')."
            )
        if omni_norm in indep_omni and ph_norm in paired_ph:
            raise ValueError(
                f"Design mismatch in compare_multi: independent-samples omnibus {omnibus_method!r} "
                f"cannot be combined with paired/repeated-measures post-hoc {posthoc_method!r}; "
                "use 'tukey_hsd', 'dunnett', or 'dunn'."
            )
        if isinstance(groups_data, Mapping):
            groups_data = {
                k: _materialize_1d(v, name=f"group '{k}'") for k, v in groups_data.items()
            }
        if subjects is not None:
            subjects = _materialize_1d(subjects, name="subjects")
        if groups is not None:
            groups = _materialize_1d(groups, name="groups")
        if values is not None:
            values = _materialize_1d(values, name="values")
        if group_order is not None:
            group_order = _materialize_1d(group_order, name="group_order")

    omni = compare_omnibus(
        groups_data,
        method=omnibus_method,
        subjects=subjects,
        groups=groups,
        values=values,
        group_order=group_order,
        alpha=alpha,
        ci_level=ci_level,
        analysis_id=analysis_id,
        experimental_unit=experimental_unit,
        domain_context=domain_context,
    )
    if not has_posthoc:
        return omni

    ph = compare_posthoc(
        groups_data,
        method=posthoc_method,  # type: ignore[arg-type]
        control=control,
        correction=correction,
        paired_test=paired_test,
        alternative=alternative,
        alpha=alpha,
        ci_level=ci_level,
        seed=seed,
        subjects=subjects,
        groups=groups,
        values=values,
        group_order=group_order,
        analysis_id=analysis_id,
        experimental_unit=experimental_unit,
        domain_context=domain_context,
    )
    if bool(omni["design"]["paired"]) != bool(ph["design"]["paired"]):
        raise ValueError(
            f"Design mismatch between omnibus ({omni['method']}, paired={omni['design']['paired']}) "
            f"and post-hoc ({ph['method']}, paired={ph['design']['paired']})."
        )

    merged = deepcopy(omni)
    merged["comparisons"] = ph["comparisons"]
    if ph["design"] and ph["design"].get("control_group"):
        merged["design"]["control_group"] = ph["design"]["control_group"]
    merged_params = dict(merged.get("parameters") or {})
    merged_params["posthoc_method"] = ph["method"]
    for k, v in (ph.get("parameters") or {}).items():
        if k not in merged_params or merged_params[k] is None:
            merged_params[k] = v
    merged["parameters"] = merged_params

    warns = list(merged.get("warnings") or [])
    for w in ph.get("warnings") or []:
        if w not in warns:
            warns.append(w)
    merged["warnings"] = warns
    validate_stats_result(merged)
    return merged
