"""Categorical association tests: Fisher's exact, Chi-square, and McNemar (Feature #16).

All optional statistical dependencies (``scipy``, ``statsmodels``) are loaded
lazily inside function bodies.
"""

from __future__ import annotations

import warnings
from collections.abc import Sequence
from typing import Any

import numpy as np

from ._common import (
    build_stats_result,
    clamp_bounds,
    clamp_p,
    engine_info,
    finite_or_none,
    get_scipy_stats,
    get_statsmodels_contingency,
    to_python_float,
    to_python_int,
    validate_alpha,
    validate_ci_level,
    validate_domain_context,
    validate_group_name,
)
from .schema import require_stats_dep

VALID_ALTERNATIVES: frozenset[str] = frozenset({"two-sided", "less", "greater"})


def _validate_contingency_table(
    table: Sequence[Sequence[Any]] | np.ndarray,
    *,
    require_2x2: bool = False,
    row_labels: Sequence[str] | None = None,
    col_labels: Sequence[str] | None = None,
) -> tuple[np.ndarray, list[str], list[str]]:
    if isinstance(table, (str, bytes, bytearray)):
        raise TypeError("Contingency table must be a 2D array of non-negative integers")
    rows = [list(r) for r in table]
    if not rows:
        raise ValueError("Contingency table is empty")
    col_counts = {len(r) for r in rows}
    if len(col_counts) != 1:
        raise ValueError("Contingency table rows must all have the same length")
    n_rows = len(rows)
    n_cols = next(iter(col_counts))
    if require_2x2:
        if (n_rows, n_cols) != (2, 2):
            raise ValueError(f"Expected a 2x2 contingency table, got shape ({n_rows}, {n_cols})")
    elif n_rows < 2 or n_cols < 2:
        raise ValueError(
            f"Contingency table must have at least 2 rows and 2 columns, got ({n_rows}, {n_cols})"
        )

    mat = np.empty((n_rows, n_cols), dtype=np.int64)
    for i in range(n_rows):
        for j in range(n_cols):
            val = to_python_int(rows[i][j], name=f"table[{i}][{j}]")
            if val < 0:
                raise ValueError(f"Contingency table counts must be non-negative, got {val}")
            mat[i, j] = val

    if int(mat.sum()) <= 0:
        raise ValueError("Contingency table total count must be > 0")

    if row_labels is not None:
        r_labels = [validate_group_name(r) for r in row_labels]
        if len(r_labels) != n_rows:
            raise ValueError(f"row_labels length ({len(r_labels)}) must match table rows ({n_rows})")
        if len(set(r_labels)) != len(r_labels):
            raise ValueError(f"Duplicate row label after stripping whitespace: {r_labels!r}")
    else:
        r_labels = [f"row_{i + 1}" for i in range(n_rows)]

    if col_labels is not None:
        c_labels = [validate_group_name(c) for c in col_labels]
        if len(c_labels) != n_cols:
            raise ValueError(f"col_labels length ({len(c_labels)}) must match table cols ({n_cols})")
        if len(set(c_labels)) != len(c_labels):
            raise ValueError(f"Duplicate column label after stripping whitespace: {c_labels!r}")
    else:
        c_labels = [f"col_{j + 1}" for j in range(n_cols)]

    return mat, r_labels, c_labels


def fisher_exact_test(
    table: Sequence[Sequence[Any]] | np.ndarray,
    *,
    alternative: str = "two-sided",
    ci_level: float = 0.95,
    alpha: float = 0.05,
    or_kind: str = "sample",
    row_labels: Sequence[str] | None = None,
    col_labels: Sequence[str] | None = None,
    analysis_id: str | None = None,
    experimental_unit: str | None = None,
    domain_context: str | None = "experimental",
) -> dict[str, Any]:
    """Run Fisher's exact test on a 2x2 contingency table with sample (default) or conditional OR and CI."""

    alt = alternative.strip().casefold()
    if alt not in VALID_ALTERNATIVES:
        raise ValueError(f"Unsupported alternative {alternative!r}; expected {sorted(VALID_ALTERNATIVES)}")
    kind = or_kind.strip().casefold()
    if kind not in {"conditional", "sample"}:
        raise ValueError(f"Unsupported or_kind {or_kind!r}; expected 'conditional' or 'sample'")
    level = validate_ci_level(ci_level)
    alpha_f = validate_alpha(alpha)
    domain_ctx = validate_domain_context(domain_context)

    mat, r_labels, c_labels = _validate_contingency_table(
        table, require_2x2=True, row_labels=row_labels, col_labels=col_labels
    )
    scipy_mod = require_stats_dep("scipy")
    st = get_scipy_stats()

    row_sums = mat.sum(axis=1)
    col_sums = mat.sum(axis=0)
    total_n = int(mat.sum())
    warnings_list: list[str] = []
    or_is_infinite = False

    if bool(np.any(row_sums == 0)) or bool(np.any(col_sums == 0)):
        raise ValueError(
            "Contingency table has a zero row or column total; Fisher's exact test requires positive marginals."
        )
    else:
        res = st.fisher_exact(mat, alternative=alt)
        p_raw = clamp_p(res.pvalue)
        ci_kind = kind
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", category=RuntimeWarning)
            or_res = st.contingency.odds_ratio(mat, kind=kind)
            or_ci = or_res.confidence_interval(confidence_level=level, alternative=alt)
            raw_lo = float(or_ci.low)
            raw_hi = float(or_ci.high)
            if kind == "sample" and (np.isnan(raw_lo) or np.isnan(raw_hi)):
                cond_ci = st.contingency.odds_ratio(mat, kind="conditional").confidence_interval(
                    confidence_level=level, alternative=alt
                )
                raw_lo = float(cond_ci.low)
                raw_hi = float(cond_ci.high)
                ci_kind = "conditional"
                warnings_list.append(
                    "Sample odds ratio CI returned NaN due to a zero cell; fell back to conditional exact CI (recorded in parameters.ci_kind)."
                )
        raw_or = float(or_res.statistic)
        if not np.isfinite(raw_or):
            or_is_infinite = True
        or_val = finite_or_none(raw_or)
        ci_lo, ci_hi = clamp_bounds(raw_lo, raw_hi, lower_limit=0.0)
        if or_val is None or ci_lo is None or ci_hi is None:
            warnings_list.append(
                "Zero cell or one-sided confidence bound yielded non-finite odds ratio or CI bound; non-finite values recorded as null in stats.json."
            )

    sig = bool(p_raw < alpha_f) if p_raw is not None else None
    return build_stats_result(
        analysis_id=analysis_id or "categorical_fisher_exact",
        method="fisher_exact",
        engine=engine_info("scipy", scipy_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": False,
            "replicate_structure": "independent",
            "groups": r_labels,
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": total_n,
            "evaluable_n": total_n,
            "missing_n": 0,
            "excluded_n": 0,
            "n_per_group": {r_labels[0]: int(row_sums[0]), r_labels[1]: int(row_sums[1])},
        },
        parameters={
            "alternative": alt,
            "ci_level": level,
            "alpha": alpha_f,
            "or_kind": kind,
            "ci_kind": ci_kind,
            "odds_ratio_is_infinite": or_is_infinite,
            "row_labels": r_labels,
            "col_labels": c_labels,
        },
        omnibus={
            "method": "fisher_exact",
            "statistic": or_val,
            "df": None,
            "df_denom": None,
            "p_raw": p_raw,
            "effect_size": or_val,
            "effect_size_name": "odds_ratio",
            "ci_lower": ci_lo,
            "ci_upper": ci_hi,
            "observed_table": mat.tolist(),
        },
        comparisons=[
            {
                "group1": r_labels[0],
                "group2": r_labels[1],
                "method": "fisher_exact",
                "statistic": or_val,
                "p_raw": p_raw,
                "p_adjusted": None,
                "adjustment_method": None,
                "significant": sig,
                "alpha": alpha_f,
                "effect_size": or_val,
                "effect_size_name": "odds_ratio",
                "ci_lower": ci_lo,
                "ci_upper": ci_hi,
                "ci_level": level if (ci_lo is not None or ci_hi is not None) else None,
                "alternative": alt,
                "n1": int(row_sums[0]),
                "n2": int(row_sums[1]),
            }
        ],
        warnings=warnings_list,
        generated_by="scifig.stats.categorical.fisher_exact_test",
    )


def chi2_test(
    table: Sequence[Sequence[Any]] | np.ndarray,
    *,
    correction: bool = True,
    alpha: float = 0.05,
    row_labels: Sequence[str] | None = None,
    col_labels: Sequence[str] | None = None,
    analysis_id: str | None = None,
    experimental_unit: str | None = None,
    domain_context: str | None = "experimental",
) -> dict[str, Any]:
    """Run Pearson's chi-square test of independence with expected-count < 5 check and Cramer's V."""

    alpha_f = validate_alpha(alpha)
    domain_ctx = validate_domain_context(domain_context)
    mat, r_labels, c_labels = _validate_contingency_table(
        table, require_2x2=False, row_labels=row_labels, col_labels=col_labels
    )
    row_sums = mat.sum(axis=1)
    col_sums = mat.sum(axis=0)
    if bool(np.any(row_sums == 0)) or bool(np.any(col_sums == 0)):
        raise ValueError(
            "Chi-square test requires all row and column totals to be > 0 (zero expected frequency)."
        )

    scipy_mod = require_stats_dep("scipy")
    st = get_scipy_stats()

    res = st.chi2_contingency(mat, correction=bool(correction))
    stat_val = finite_or_none(res.statistic)
    p_raw = clamp_p(res.pvalue)
    dof = int(res.dof)
    expected = np.asarray(res.expected_freq, dtype=np.float64)
    cramers_v = to_python_float(
        st.contingency.association(mat, method="cramer", correction=False), name="cramers_v"
    )

    cells_lt_5 = int(np.sum(expected < 5.0))
    min_exp = to_python_float(np.min(expected), name="min_expected_freq")
    warnings_list: list[str] = []
    if cells_lt_5 > 0:
        warnings_list.append(
            f"Expected cell count < 5 in {cells_lt_5}/{expected.size} cells "
            f"(min expected = {min_exp:.2f}); chi-square approximation may be inaccurate "
            "(consider Fisher's exact test)."
        )

    total_n = int(mat.sum())
    comparisons: list[dict[str, Any]] | None = None
    if mat.shape == (2, 2):
        comparisons = [
            {
                "group1": r_labels[0],
                "group2": r_labels[1],
                "method": "chi2_contingency",
                "statistic": stat_val,
                "p_raw": p_raw,
                "p_adjusted": None,
                "adjustment_method": None,
                "significant": bool(p_raw < alpha_f) if p_raw is not None else None,
                "alpha": alpha_f,
                "effect_size": cramers_v,
                "effect_size_name": "cramers_v",
                "ci_lower": None,
                "ci_upper": None,
                "ci_level": None,
                "alternative": "two-sided",
                "n1": int(row_sums[0]),
                "n2": int(row_sums[1]),
            }
        ]

    return build_stats_result(
        analysis_id=analysis_id or "categorical_chi2",
        method="chi2_contingency",
        engine=engine_info("scipy", scipy_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": False,
            "replicate_structure": "independent",
            "groups": r_labels,
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": total_n,
            "evaluable_n": total_n,
            "missing_n": 0,
            "excluded_n": 0,
            "n_per_group": {r_labels[i]: int(row_sums[i]) for i in range(len(r_labels))},
        },
        parameters={
            "continuity_correction": bool(correction),
            "yates_applied": bool(correction and dof == 1),
            "alpha": alpha_f,
            "row_labels": r_labels,
            "col_labels": c_labels,
        },
        omnibus={
            "method": "chi2_contingency",
            "statistic": stat_val,
            "df": dof,
            "df_denom": None,
            "p_raw": p_raw,
            "effect_size": cramers_v,
            "effect_size_name": "cramers_v",
            "ci_lower": None,
            "ci_upper": None,
            "expected_frequencies": [[float(x) for x in row] for row in expected.tolist()],
            "min_expected_freq": min_exp,
            "cells_expected_lt_5": cells_lt_5,
            "observed_table": mat.tolist(),
        },
        comparisons=comparisons,
        warnings=warnings_list,
        generated_by="scifig.stats.categorical.chi2_test",
    )


def mcnemar_test(
    table: Sequence[Sequence[Any]] | np.ndarray,
    *,
    exact: bool = True,
    correction: bool = True,
    alpha: float = 0.05,
    row_labels: Sequence[str] | None = None,
    col_labels: Sequence[str] | None = None,
    analysis_id: str | None = None,
    experimental_unit: str | None = None,
    domain_context: str | None = "experimental",
) -> dict[str, Any]:
    """Run paired McNemar's test (exact binomial or continuity-corrected chi-square)."""

    alpha_f = validate_alpha(alpha)
    domain_ctx = validate_domain_context(domain_context)
    mat, r_labels, c_labels = _validate_contingency_table(
        table, require_2x2=True, row_labels=row_labels, col_labels=col_labels
    )
    sm_mod = require_stats_dep("statsmodels")
    ct_mod = get_statsmodels_contingency()

    b = int(mat[0, 1])
    c = int(mat[1, 0])
    n_pairs = int(mat.sum())
    warnings_list: list[str] = []

    if b + c == 0:
        # Short-circuit BEFORE statsmodels.mcnemar to avoid the statsmodels 0.15
        # exact=False, correction=True bug returning statistic=inf, pvalue=0.0!
        stat_val: float | None = 0.0
        p_raw: float | None = 1.0
        paired_or: float | None = None
        warnings_list.append(
            "Zero discordant pairs (b = 0, c = 0); McNemar test is degenerate with p = 1.0."
        )
    else:
        if not exact and correction and abs(b - c) <= 1:
            # Edwards' continuity-corrected chi2 = max(0, |b - c| - 1)^2 / (b + c) = 0.0.
            # Short-circuit BEFORE statsmodels.mcnemar, which in statsmodels 0.15.0 omits
            # clamping at 0 and returns (0 - 1)^2 / (b + c) > 0 when b == c > 0.
            stat_val = 0.0
            p_raw = 1.0
        else:
            res = ct_mod.mcnemar(mat, exact=bool(exact), correction=bool(correction))
            stat_val = finite_or_none(res.statistic, label="mcnemar_statistic", warnings_list=warnings_list)
            p_raw = clamp_p(res.pvalue)
        if not exact and (b + c) < 25:
            warnings_list.append(
                f"Discordant pair count (b + c = {b + c} < 25) is small; exact binomial McNemar test (exact=True) is recommended."
            )
        if c > 0:
            paired_or = to_python_float(b / float(c), name="paired_odds_ratio")
        else:
            paired_or = None
            warnings_list.append(
                "Zero count in discordant cell c (c = 0); paired odds ratio (b / c) is infinite and recorded as null."
            )

    sig = bool(p_raw < alpha_f) if p_raw is not None else None
    return build_stats_result(
        analysis_id=analysis_id or "categorical_mcnemar",
        method="mcnemar",
        engine=engine_info("statsmodels", sm_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": True,
            "replicate_structure": "repeated_measures",
            "groups": r_labels,
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": n_pairs,
            "evaluable_n": n_pairs,
            "missing_n": 0,
            "excluded_n": 0,
            "n_pairs": n_pairs,
        },
        parameters={
            "exact": bool(exact),
            "continuity_correction": bool(correction) if not exact else False,
            "alpha": alpha_f,
            "row_labels": r_labels,
            "col_labels": c_labels,
        },
        omnibus={
            "method": "mcnemar",
            "statistic": stat_val,
            "df": None if exact else 1,
            "df_denom": None,
            "p_raw": p_raw,
            "effect_size": paired_or,
            "effect_size_name": "paired_odds_ratio",
            "ci_lower": None,
            "ci_upper": None,
            "discordant_b": b,
            "discordant_c": c,
            "observed_table": mat.tolist(),
        },
        comparisons=[
            {
                "group1": r_labels[0],
                "group2": r_labels[1],
                "method": "mcnemar",
                "statistic": stat_val,
                "p_raw": p_raw,
                "p_adjusted": None,
                "adjustment_method": None,
                "significant": sig,
                "alpha": alpha_f,
                "effect_size": paired_or,
                "effect_size_name": "paired_odds_ratio",
                "ci_lower": None,
                "ci_upper": None,
                "ci_level": None,
                "alternative": "two-sided",
                "n1": n_pairs,
                "n2": n_pairs,
            }
        ],
        warnings=warnings_list,
        generated_by="scifig.stats.categorical.mcnemar_test",
    )


# Convenient public aliases
fisher_exact = fisher_exact_test
chi_square = chi2_test
mcnemar = mcnemar_test

