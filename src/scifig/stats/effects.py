"""Effect size estimators and confidence intervals (Feature #20).

Sign convention for all 2-group comparisons: ``group1 - group2`` (i.e., ``x - y``).
All optional statistical dependencies (``scipy``, ``statsmodels``) are loaded
lazily inside function bodies.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np

from ._common import (
    _materialize_1d,
    bootstrap_ci as _common_bootstrap_ci,
    build_stats_result,
    clamp_bounds,
    clean_numeric_array,
    clean_paired_numeric_arrays,
    engine_info,
    finite_or_none,
    get_scipy_special,
    get_scipy_stats,
    get_statsmodels_contingency,
    get_statsmodels_proportion,
    to_python_float,
    to_python_int,
    validate_ci_level,
    validate_domain_context,
    validate_group_name,
    validate_seed,
)
from .schema import require_stats_dep


def _effect_dict(
    *,
    effect_size: float | None,
    effect_size_name: str,
    ci_lower: float | None,
    ci_upper: float | None,
    ci_level: float,
    ci_method: str | None,
    parameters: dict[str, Any],
    sample_sizes: dict[str, Any],
    warnings: list[str],
) -> dict[str, Any]:
    return {
        "effect_size": effect_size,
        "effect_size_name": effect_size_name,
        "ci_lower": ci_lower,
        "ci_upper": ci_upper,
        "ci_level": ci_level,
        "ci_method": ci_method,
        "parameters": parameters,
        "sample_sizes": sample_sizes,
        "warnings": warnings,
    }


def _bootstrap_2sample_custom(
    x: np.ndarray,
    y: np.ndarray,
    stat_fn: Any,
    *,
    paired: bool,
    ci_level: float,
    seed: int,
    n_resamples: int,
    lower_limit: float | None = None,
    upper_limit: float | None = None,
    warnings_list: list[str],
) -> tuple[float | None, float | None]:
    """Deterministic percentile bootstrap resilient to occasional zero-SD resamples."""

    rng = np.random.default_rng(validate_seed(seed))
    n_res = to_python_int(n_resamples, name="n_resamples")
    if n_res < 100:
        raise ValueError(f"n_resamples must be >= 100, got {n_res}")
    vals: list[float] = []
    if paired:
        n = x.size
        idx = rng.integers(0, n, size=(n_res, n))
        for row in idx:
            v = stat_fn(x[row], y[row])
            if v is not None and math.isfinite(v):
                vals.append(float(v))
    else:
        n1, n2 = x.size, y.size
        idx1 = rng.integers(0, n1, size=(n_res, n1))
        idx2 = rng.integers(0, n2, size=(n_res, n2))
        for r1, r2 in zip(idx1, idx2):
            v = stat_fn(x[r1], y[r2])
            if v is not None and math.isfinite(v):
                vals.append(float(v))
    if len(vals) < max(20, int(0.1 * n_res)):
        warnings_list.append(
            "Too few finite bootstrap resamples (degenerate variance); CI set to null."
        )
        return None, None
    alpha = 1.0 - ci_level
    arr_v = np.asarray(vals, dtype=np.float64)
    lo = float(np.percentile(arr_v, 100.0 * (alpha / 2.0)))
    hi = float(np.percentile(arr_v, 100.0 * (1.0 - alpha / 2.0)))
    return clamp_bounds(lo, hi, lower_limit=lower_limit, upper_limit=upper_limit)


def _normalize_multigroup_inputs(
    groups: Mapping[str, Sequence[Any]] | Sequence[Sequence[Any]],
) -> tuple[list[str], list[np.ndarray], int, int]:
    """Clean multi-group inputs into (names, cleaned_arrays, total_n, missing_n)."""

    names: list[str] = []
    arrays: list[np.ndarray] = []
    total_n = 0
    missing_n = 0
    if isinstance(groups, Mapping):
        if len(groups) < 2:
            raise ValueError("Omnibus effect size requires at least 2 groups")
        seen_names: set[str] = set()
        for k, v in groups.items():
            gname = validate_group_name(k)
            if gname in seen_names:
                raise ValueError(f"Duplicate group name after stripping whitespace: {gname!r}")
            seen_names.add(gname)
            arr, tn, mn = clean_numeric_array(v, name=f"group '{gname}'")
            if arr.size == 0:
                raise ValueError(f"Group '{gname}' has no evaluable observations")
            names.append(gname)
            arrays.append(arr)
            total_n += tn
            missing_n += mn
    else:
        if isinstance(groups, (str, bytes, bytearray)):
            raise TypeError("groups must be a mapping or sequence of group arrays")
        seq = list(groups)
        if len(seq) < 2:
            raise ValueError("Omnibus effect size requires at least 2 groups")
        for idx, v in enumerate(seq):
            gname = f"group_{idx + 1}"
            arr, tn, mn = clean_numeric_array(v, name=gname)
            if arr.size == 0:
                raise ValueError(f"Group '{gname}' has no evaluable observations")
            names.append(gname)
            arrays.append(arr)
            total_n += tn
            missing_n += mn
    return names, arrays, total_n, missing_n


# ---------------------------------------------------------------------------
# Standardized mean differences
# ---------------------------------------------------------------------------


def hedges_j(df: float) -> float:
    """Exact Hedges (1981) small-sample bias correction factor J(df) via gammaln."""

    nu = to_python_float(df, name="df")
    if nu < 2.0:
        raise ValueError(f"Exact Hedges' J(df) requires df >= 2, got {nu}")
    special = get_scipy_special()
    log_j = (
        float(special.gammaln(nu / 2.0))
        - 0.5 * math.log(nu / 2.0)
        - float(special.gammaln((nu - 1.0) / 2.0))
    )
    return to_python_float(math.exp(log_j), name="hedges_j")


def _cohens_d_point_ind(a: np.ndarray, b: np.ndarray) -> float | None:
    n1, n2 = a.size, b.size
    diff = float(np.mean(a) - np.mean(b))
    ss1 = float(np.sum((a - np.mean(a)) ** 2))
    ss2 = float(np.sum((b - np.mean(b)) ** 2))
    sp = math.sqrt((ss1 + ss2) / float(n1 + n2 - 2))
    if sp == 0.0:
        return 0.0 if diff == 0.0 else None
    return diff / sp


def _cohens_d_point_paired(a: np.ndarray, b: np.ndarray) -> float | None:
    d = a - b
    mean_d = float(np.mean(d))
    sd_d = float(np.std(d, ddof=1))
    if sd_d == 0.0:
        return 0.0 if mean_d == 0.0 else None
    return mean_d / sd_d


def cohens_d(
    x: Sequence[Any],
    y: Sequence[Any],
    *,
    paired: bool = False,
    ci_level: float = 0.95,
    ci_method: str = "analytic",
    seed: int = 0,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compute Cohen's d (independent) or Cohen's d_z (paired) with analytic or bootstrap CI."""

    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    if ci_method not in {"analytic", "bootstrap", None}:
        raise ValueError(f"Unsupported ci_method: {ci_method!r}; expected 'analytic', 'bootstrap', or None")

    st = get_scipy_stats()
    warnings_list: list[str] = []

    if paired:
        a, b, total_pairs, excl = clean_paired_numeric_arrays(x, y)
        n = int(a.size)
        if n < 2:
            raise ValueError(f"Paired Cohen's d requires at least 2 complete pairs, got {n}")
        d_arr = a - b
        mean_d = float(np.mean(d_arr))
        sd_d = float(np.std(d_arr, ddof=1))
        name = "cohens_dz"
        sample_sizes = {
            "total_n": int(2 * total_pairs),
            "evaluable_n": int(2 * n),
            "n_pairs": n,
            "excluded_incomplete_pairs": int(excl),
        }
        if sd_d == 0.0:
            if mean_d == 0.0:
                warnings_list.append("All paired differences are identically zero; Cohen's d_z is 0.0.")
                return _effect_dict(
                    effect_size=0.0,
                    effect_size_name=name,
                    ci_lower=0.0,
                    ci_upper=0.0,
                    ci_level=level,
                    ci_method=ci_method,
                    parameters={"paired": True, "seed": seed_int if ci_method == "bootstrap" else None},
                    sample_sizes=sample_sizes,
                    warnings=warnings_list,
                )
            warnings_list.append(
                "Paired differences have zero variance with non-zero mean; Cohen's d_z is undefined (null)."
            )
            return _effect_dict(
                effect_size=None,
                effect_size_name=name,
                ci_lower=None,
                ci_upper=None,
                ci_level=level,
                ci_method=ci_method,
                parameters={"paired": True, "seed": seed_int if ci_method == "bootstrap" else None},
                sample_sizes=sample_sizes,
                warnings=warnings_list,
            )
        est = to_python_float(mean_d / sd_d, name="cohens_dz")
        if ci_method == "analytic":
            z = float(st.norm.ppf(1.0 - (1.0 - level) / 2.0))
            se = math.sqrt(1.0 / n + (est ** 2) / (2.0 * n))
            ci_lo, ci_hi = clamp_bounds(est - z * se, est + z * se)
        elif ci_method == "bootstrap":
            ci_lo, ci_hi = _bootstrap_2sample_custom(
                a, b, _cohens_d_point_paired, paired=True, ci_level=level,
                seed=seed_int, n_resamples=n_resamples, warnings_list=warnings_list,
            )
        else:
            ci_lo, ci_hi = None, None
        return _effect_dict(
            effect_size=est,
            effect_size_name=name,
            ci_lower=ci_lo,
            ci_upper=ci_hi,
            ci_level=level,
            ci_method="bootstrap_percentile" if ci_method == "bootstrap" else ci_method,
            parameters={"paired": True, "seed": seed_int if ci_method == "bootstrap" else None},
            sample_sizes=sample_sizes,
            warnings=warnings_list,
        )

    # Independent
    a, t1, m1 = clean_numeric_array(x, name="x")
    b, t2, m2 = clean_numeric_array(y, name="y")
    n1, n2 = int(a.size), int(b.size)
    if n1 < 2 or n2 < 2:
        raise ValueError(f"Independent Cohen's d requires n1 >= 2 and n2 >= 2, got ({n1}, {n2})")
    sample_sizes = {
        "total_n": int(t1 + t2),
        "evaluable_n": int(n1 + n2),
        "missing_n": int(m1 + m2),
        "n1": n1,
        "n2": n2,
    }
    diff = float(np.mean(a) - np.mean(b))
    ss1 = float(np.sum((a - np.mean(a)) ** 2))
    ss2 = float(np.sum((b - np.mean(b)) ** 2))
    sp = math.sqrt((ss1 + ss2) / float(n1 + n2 - 2))
    if sp == 0.0:
        if diff == 0.0:
            warnings_list.append("Both groups have zero variance and identical means; Cohen's d is 0.0.")
            return _effect_dict(
                effect_size=0.0,
                effect_size_name="cohens_d",
                ci_lower=0.0,
                ci_upper=0.0,
                ci_level=level,
                ci_method=ci_method,
                parameters={"paired": False, "seed": seed_int if ci_method == "bootstrap" else None},
                sample_sizes=sample_sizes,
                warnings=warnings_list,
            )
        warnings_list.append(
            "Both groups have zero variance with unequal means; Cohen's d is undefined (null)."
        )
        return _effect_dict(
            effect_size=None,
            effect_size_name="cohens_d",
            ci_lower=None,
            ci_upper=None,
            ci_level=level,
            ci_method=ci_method,
            parameters={"paired": False, "seed": seed_int if ci_method == "bootstrap" else None},
            sample_sizes=sample_sizes,
            warnings=warnings_list,
        )

    est = to_python_float(diff / sp, name="cohens_d")
    if ci_method == "analytic":
        z = float(st.norm.ppf(1.0 - (1.0 - level) / 2.0))
        se = math.sqrt((n1 + n2) / (n1 * n2) + (est ** 2) / (2.0 * (n1 + n2)))
        ci_lo, ci_hi = clamp_bounds(est - z * se, est + z * se)
    elif ci_method == "bootstrap":
        ci_lo, ci_hi = _bootstrap_2sample_custom(
            a, b, _cohens_d_point_ind, paired=False, ci_level=level,
            seed=seed_int, n_resamples=n_resamples, warnings_list=warnings_list,
        )
    else:
        ci_lo, ci_hi = None, None

    return _effect_dict(
        effect_size=est,
        effect_size_name="cohens_d",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="bootstrap_percentile" if ci_method == "bootstrap" else ci_method,
        parameters={"paired": False, "seed": seed_int if ci_method == "bootstrap" else None},
        sample_sizes=sample_sizes,
        warnings=warnings_list,
    )


def hedges_g(
    x: Sequence[Any],
    y: Sequence[Any],
    *,
    paired: bool = False,
    ci_level: float = 0.95,
    ci_method: str = "analytic",
    seed: int = 0,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compute exact bias-corrected Hedges' g (independent) or g_z (paired)."""

    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    if ci_method not in {"analytic", "bootstrap", None}:
        raise ValueError(f"Unsupported ci_method: {ci_method!r}; expected 'analytic', 'bootstrap', or None")

    x_seq = _materialize_1d(x, name="x")
    y_seq = _materialize_1d(y, name="y")
    if paired:
        a, b, _, _ = clean_paired_numeric_arrays(x_seq, y_seq)
        df = int(a.size) - 1
        if df < 2:
            raise ValueError(
                f"Paired Hedges' g requires at least 3 complete pairs (df >= 2), got n={a.size}"
            )
    else:
        a, _, _ = clean_numeric_array(x_seq, name="x")
        b, _, _ = clean_numeric_array(y_seq, name="y")
        if a.size < 2 or b.size < 2:
            raise ValueError(
                f"Independent Hedges' g requires n1 >= 2 and n2 >= 2, got ({a.size}, {b.size})"
            )
        df = int(a.size + b.size - 2)

    j_factor = hedges_j(df)
    base = cohens_d(
        x_seq, y_seq, paired=paired, ci_level=level, ci_method=ci_method, seed=seed_int, n_resamples=n_resamples
    )
    name = "hedges_gz" if paired else "hedges_g"
    est = to_python_float(base["effect_size"] * j_factor) if base["effect_size"] is not None else None
    ci_lo = to_python_float(base["ci_lower"] * j_factor) if base["ci_lower"] is not None else None
    ci_hi = to_python_float(base["ci_upper"] * j_factor) if base["ci_upper"] is not None else None
    ci_lo, ci_hi = clamp_bounds(ci_lo, ci_hi)

    warns = [w.replace("Cohen's d_z", "Hedges' g_z").replace("Cohen's d", "Hedges' g") for w in base["warnings"]]
    params = dict(base["parameters"])
    params["df"] = df
    params["correction_factor_j"] = j_factor

    return _effect_dict(
        effect_size=est,
        effect_size_name=name,
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method=base["ci_method"],
        parameters=params,
        sample_sizes=base["sample_sizes"],
        warnings=warns,
    )


def glass_delta(
    x: Sequence[Any],
    y: Sequence[Any],
    *,
    control: str = "y",
    ci_level: float = 0.95,
    ci_method: str = "analytic",
    seed: int = 0,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compute Glass's Delta = (mean(x) - mean(y)) / sd(control)."""

    if control not in {"x", "y"}:
        raise ValueError(f"control must be 'x' or 'y', got {control!r}")
    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    if ci_method not in {"analytic", "bootstrap", None}:
        raise ValueError(f"Unsupported ci_method: {ci_method!r}")

    st = get_scipy_stats()
    a, t1, m1 = clean_numeric_array(x, name="x")
    b, t2, m2 = clean_numeric_array(y, name="y")
    n1, n2 = int(a.size), int(b.size)
    ctrl_arr = b if control == "y" else a
    other_arr = a if control == "y" else b
    if ctrl_arr.size < 2 or other_arr.size < 1:
        raise ValueError(
            f"Glass's Delta requires n_control >= 2 and n_other >= 1, got n_x={n1}, n_y={n2} (control={control!r})"
        )

    warnings_list: list[str] = []
    sample_sizes = {
        "total_n": int(t1 + t2),
        "evaluable_n": int(n1 + n2),
        "missing_n": int(m1 + m2),
        "n1": n1,
        "n2": n2,
    }
    diff = float(np.mean(a) - np.mean(b))
    s_ctrl = float(np.std(ctrl_arr, ddof=1))
    if s_ctrl == 0.0:
        if diff == 0.0:
            warnings_list.append("Control group has zero variance and means are equal; Glass's Delta is 0.0.")
            return _effect_dict(
                effect_size=0.0,
                effect_size_name="glass_delta",
                ci_lower=0.0,
                ci_upper=0.0,
                ci_level=level,
                ci_method=ci_method,
                parameters={"control": control, "seed": seed_int if ci_method == "bootstrap" else None},
                sample_sizes=sample_sizes,
                warnings=warnings_list,
            )
        warnings_list.append("Control group has zero variance with unequal means; Glass's Delta is undefined (null).")
        return _effect_dict(
            effect_size=None,
            effect_size_name="glass_delta",
            ci_lower=None,
            ci_upper=None,
            ci_level=level,
            ci_method=ci_method,
            parameters={"control": control, "seed": seed_int if ci_method == "bootstrap" else None},
            sample_sizes=sample_sizes,
            warnings=warnings_list,
        )

    est = to_python_float(diff / s_ctrl, name="glass_delta")
    if ci_method == "analytic":
        z = float(st.norm.ppf(1.0 - (1.0 - level) / 2.0))
        se = math.sqrt((n1 + n2) / (n1 * n2) + (est ** 2) / (2.0 * (ctrl_arr.size - 1)))
        ci_lo, ci_hi = clamp_bounds(est - z * se, est + z * se)
    elif ci_method == "bootstrap":
        if other_arr.size < 2:
            warnings_list.append("Non-control group has n=1; bootstrap CI set to null.")
            ci_lo, ci_hi = None, None
        else:
            def _glass_fn(xa: np.ndarray, yb: np.ndarray) -> float | None:
                sc = float(np.std(yb if control == "y" else xa, ddof=1))
                d = float(np.mean(xa) - np.mean(yb))
                if sc == 0.0:
                    return 0.0 if d == 0.0 else None
                return d / sc

            ci_lo, ci_hi = _bootstrap_2sample_custom(
                a, b, _glass_fn, paired=False, ci_level=level,
                seed=seed_int, n_resamples=n_resamples, warnings_list=warnings_list,
            )
    else:
        ci_lo, ci_hi = None, None

    return _effect_dict(
        effect_size=est,
        effect_size_name="glass_delta",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="bootstrap_percentile" if ci_method == "bootstrap" else ci_method,
        parameters={"control": control, "seed": seed_int if ci_method == "bootstrap" else None},
        sample_sizes=sample_sizes,
        warnings=warnings_list,
    )


# ---------------------------------------------------------------------------
# Mean difference & CI
# ---------------------------------------------------------------------------


def mean_difference(
    x: Sequence[Any],
    y: Sequence[Any],
    *,
    paired: bool = False,
    method: str = "welch",
    ci_level: float = 0.95,
    seed: int = 0,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compute raw mean difference mean(x) - mean(y) with Welch, Student, paired, or bootstrap CI."""

    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    m_key = method.strip().casefold()
    st = get_scipy_stats()
    warnings_list: list[str] = []

    if paired:
        if m_key == "welch":
            raise ValueError(
                "Welch method is only applicable to independent groups; use 'student'/'paired' or 'bootstrap' for paired data."
            )
        if m_key not in {"student", "paired", "bootstrap"}:
            raise ValueError(f"Unsupported paired mean_difference method: {method!r}")
        a, b, total_pairs, excl = clean_paired_numeric_arrays(x, y)
        n = int(a.size)
        if n < 2:
            raise ValueError(f"Paired mean_difference requires at least 2 complete pairs, got {n}")
        diffs = a - b
        est = to_python_float(np.mean(diffs), name="mean_difference")
        sd_d = float(np.std(diffs, ddof=1))
        sample_sizes = {
            "total_n": int(2 * total_pairs),
            "evaluable_n": int(2 * n),
            "n_pairs": n,
            "excluded_incomplete_pairs": int(excl),
        }
        if sd_d == 0.0:
            ci_lo, ci_hi = est, est
            warnings_list.append("Paired differences have zero variance; CI collapses to the mean difference.")
        elif m_key == "bootstrap":
            ci_lo, ci_hi = _common_bootstrap_ci(
                (a, b),
                lambda xa, yb, axis=-1: np.mean(xa - yb, axis=axis),
                ci_level=level,
                seed=seed_int,
                n_resamples=n_resamples,
                paired=True,
            )
        else:
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    message=r"Precision loss occurred in moment calculation.*",
                    category=RuntimeWarning,
                )
                ci = st.ttest_rel(a, b).confidence_interval(confidence_level=level)
            ci_lo, ci_hi = clamp_bounds(ci.low, ci.high)
        return _effect_dict(
            effect_size=est,
            effect_size_name="mean_difference",
            ci_lower=ci_lo,
            ci_upper=ci_hi,
            ci_level=level,
            ci_method="bootstrap_percentile" if m_key == "bootstrap" else "paired_t",
            parameters={"paired": True, "method": m_key, "seed": seed_int if m_key == "bootstrap" else None},
            sample_sizes=sample_sizes,
            warnings=warnings_list,
        )

    if m_key not in {"welch", "student", "bootstrap"}:
        raise ValueError(
            f"Unsupported independent mean_difference method: {method!r}; expected 'welch', 'student', or 'bootstrap'"
        )
    a, t1, m1 = clean_numeric_array(x, name="x")
    b, t2, m2 = clean_numeric_array(y, name="y")
    n1, n2 = int(a.size), int(b.size)
    if n1 < 2 or n2 < 2:
        raise ValueError(f"Independent mean_difference requires n1 >= 2 and n2 >= 2, got ({n1}, {n2})")
    est = to_python_float(np.mean(a) - np.mean(b), name="mean_difference")
    s1 = float(np.std(a, ddof=1))
    s2 = float(np.std(b, ddof=1))
    sample_sizes = {
        "total_n": int(t1 + t2),
        "evaluable_n": int(n1 + n2),
        "missing_n": int(m1 + m2),
        "n1": n1,
        "n2": n2,
    }
    if s1 == 0.0 and s2 == 0.0:
        ci_lo, ci_hi = est, est
        warnings_list.append("Both groups have zero variance; CI collapses to the mean difference.")
    elif m_key == "bootstrap":
        ci_lo, ci_hi = _common_bootstrap_ci(
            (a, b),
            lambda xa, yb, axis=-1: np.mean(xa, axis=axis) - np.mean(yb, axis=axis),
            ci_level=level,
            seed=seed_int,
            n_resamples=n_resamples,
            paired=False,
        )
    else:
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message=r"Precision loss occurred in moment calculation.*",
                category=RuntimeWarning,
            )
            ci = st.ttest_ind(a, b, equal_var=(m_key == "student")).confidence_interval(
                confidence_level=level
            )
        ci_lo, ci_hi = clamp_bounds(ci.low, ci.high)

    return _effect_dict(
        effect_size=est,
        effect_size_name="mean_difference",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="bootstrap_percentile" if m_key == "bootstrap" else m_key,
        parameters={"paired": False, "method": m_key, "seed": seed_int if m_key == "bootstrap" else None},
        sample_sizes=sample_sizes,
        warnings=warnings_list,
    )


# ---------------------------------------------------------------------------
# Nonparametric shift & dominance effects
# ---------------------------------------------------------------------------


def hodges_lehmann(
    x: Sequence[Any],
    y: Sequence[Any] | None = None,
    *,
    paired: bool = False,
    ci_level: float = 0.95,
    ci_method: str = "exact",
    seed: int = 0,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compute Hodges-Lehmann location shift (independent) or Walsh pseudomedian (paired/1-sample)."""

    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    if ci_method not in {"exact", "bootstrap", None}:
        raise ValueError(f"Unsupported ci_method: {ci_method!r}; expected 'exact', 'bootstrap', or None")

    st = get_scipy_stats()
    warnings_list: list[str] = []

    if paired or y is None:
        if y is not None:
            a, b, total_pairs, excl = clean_paired_numeric_arrays(x, y)
            d = a - b
            sample_sizes: dict[str, Any] = {
                "total_n": int(2 * total_pairs),
                "evaluable_n": int(2 * a.size),
                "n_pairs": int(a.size),
                "excluded_incomplete_pairs": int(excl),
            }
        else:
            d, tn, mn = clean_numeric_array(x, name="x")
            sample_sizes = {"total_n": int(tn), "evaluable_n": int(d.size), "missing_n": int(mn)}
        n = int(d.size)
        if n < 1:
            raise ValueError("Hodges-Lehmann estimator requires at least 1 evaluable observation")
        if n * (n + 1) // 2 > 10_000_000:
            raise ValueError("Sample too large for exact Walsh average matrix (>10M pairs)")
        ii, jj = np.triu_indices(n)
        walsh = np.sort(0.5 * (d[ii] + d[jj]))
        est = to_python_float(np.median(walsh), name="hodges_lehmann")
        ci_lo: float | None = None
        ci_hi: float | None = None
        if ci_method == "exact":
            m_tot = int(walsh.size)
            z = float(st.norm.ppf(1.0 - (1.0 - level) / 2.0))
            mu_t = n * (n + 1) / 4.0
            sd_t = math.sqrt(n * (n + 1) * (2 * n + 1) / 24.0)
            c = math.floor(mu_t - z * sd_t + 0.5)
            if 1 <= c <= m_tot // 2:
                ci_lo, ci_hi = clamp_bounds(walsh[c - 1], walsh[m_tot - c])
            else:
                warnings_list.append(
                    "Sample size too small for distribution-free Hodges-Lehmann CI at requested level; set to null (or use ci_method='bootstrap')."
                )
        elif ci_method == "bootstrap":
            n_res = to_python_int(n_resamples, name="n_resamples")
            if n_res < 100:
                raise ValueError(f"n_resamples must be >= 100, got {n_res}")
            if n < 2:
                warnings_list.append("Cannot compute bootstrap CI for n < 2; set to null.")
            else:
                def _walsh_med(arr: np.ndarray) -> float:
                    i0, j0 = np.triu_indices(arr.size)
                    return float(np.median(0.5 * (arr[i0] + arr[j0])))

                rng = np.random.default_rng(seed_int)
                idx = rng.integers(0, n, size=(n_res, n))
                boot_vals = np.array([_walsh_med(d[row]) for row in idx], dtype=np.float64)
                alpha = 1.0 - level
                ci_lo, ci_hi = clamp_bounds(
                    float(np.percentile(boot_vals, 100.0 * alpha / 2.0)),
                    float(np.percentile(boot_vals, 100.0 * (1.0 - alpha / 2.0))),
                )
        return _effect_dict(
            effect_size=est,
            effect_size_name="hodges_lehmann_pseudomedian",
            ci_lower=ci_lo,
            ci_upper=ci_hi,
            ci_level=level,
            ci_method="bootstrap_percentile" if ci_method == "bootstrap" else ci_method,
            parameters={"paired": bool(paired), "seed": seed_int if ci_method == "bootstrap" else None},
            sample_sizes=sample_sizes,
            warnings=warnings_list,
        )

    # Independent 2-sample
    a, t1, m1 = clean_numeric_array(x, name="x")
    b, t2, m2 = clean_numeric_array(y, name="y")
    n1, n2 = int(a.size), int(b.size)
    if n1 < 1 or n2 < 1:
        raise ValueError(f"Independent Hodges-Lehmann requires n1 >= 1 and n2 >= 1, got ({n1}, {n2})")
    if n1 * n2 > 10_000_000:
        raise ValueError("Sample sizes too large for full pairwise difference matrix (>10M pairs)")
    diffs = np.sort((a[:, None] - b[None, :]).ravel())
    est = to_python_float(np.median(diffs), name="hodges_lehmann")
    sample_sizes = {
        "total_n": int(t1 + t2),
        "evaluable_n": int(n1 + n2),
        "missing_n": int(m1 + m2),
        "n1": n1,
        "n2": n2,
    }
    ci_lo = None
    ci_hi = None
    if ci_method == "exact":
        n_tot = int(diffs.size)
        z = float(st.norm.ppf(1.0 - (1.0 - level) / 2.0))
        mu_u = n1 * n2 / 2.0
        sd_u = math.sqrt(n1 * n2 * (n1 + n2 + 1) / 12.0)
        c = math.floor(mu_u - z * sd_u + 0.5)
        if 1 <= c <= n_tot // 2:
            ci_lo, ci_hi = clamp_bounds(diffs[c - 1], diffs[n_tot - c])
        else:
            warnings_list.append(
                "Sample size too small for distribution-free Hodges-Lehmann CI at requested level; set to null (or use ci_method='bootstrap')."
            )
    elif ci_method == "bootstrap":
        if n1 < 2 and n2 < 2:
            warnings_list.append("Sample too small for bootstrap CI; set to null.")
        else:
            ci_lo, ci_hi = _bootstrap_2sample_custom(
                a,
                b,
                lambda xa, yb: float(np.median((xa[:, None] - yb[None, :]).ravel())),
                paired=False,
                ci_level=level,
                seed=seed_int,
                n_resamples=n_resamples,
                warnings_list=warnings_list,
            )

    return _effect_dict(
        effect_size=est,
        effect_size_name="hodges_lehmann_shift",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="bootstrap_percentile" if ci_method == "bootstrap" else ci_method,
        parameters={"paired": False, "seed": seed_int if ci_method == "bootstrap" else None},
        sample_sizes=sample_sizes,
        warnings=warnings_list,
    )


def _rank_biserial_ind_point(a: np.ndarray, b: np.ndarray, st: Any) -> float:
    u1 = float(st.mannwhitneyu(a, b, alternative="two-sided").statistic)
    r = 2.0 * u1 / float(a.size * b.size) - 1.0
    return max(-1.0, min(1.0, r))


def _rank_biserial_paired_point(a: np.ndarray, b: np.ndarray, st: Any) -> float:
    d = a - b
    d_nz = d[d != 0.0]
    if d_nz.size == 0:
        return 0.0
    ranks = st.rankdata(np.abs(d_nz), method="average")
    w_pos = float(np.sum(ranks[d_nz > 0]))
    w_neg = float(np.sum(ranks[d_nz < 0]))
    denom = w_pos + w_neg
    if denom == 0.0:
        return 0.0
    return max(-1.0, min(1.0, (w_pos - w_neg) / denom))


def rank_biserial(
    x: Sequence[Any],
    y: Sequence[Any],
    *,
    paired: bool = False,
    ci_level: float = 0.95,
    ci_method: str | None = "bootstrap",
    seed: int = 0,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compute rank-biserial correlation r in [-1, 1] (+1 when x > y)."""

    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    if ci_method not in {"bootstrap", None}:
        raise ValueError(f"Unsupported ci_method: {ci_method!r}; expected 'bootstrap' or None")

    st = get_scipy_stats()
    warnings_list: list[str] = []

    if paired:
        a, b, total_pairs, excl = clean_paired_numeric_arrays(x, y)
        n = int(a.size)
        if n < 1:
            raise ValueError("Paired rank-biserial requires at least 1 complete pair")
        sample_sizes: dict[str, Any] = {
            "total_n": int(2 * total_pairs),
            "evaluable_n": int(2 * n),
            "n_pairs": n,
            "excluded_incomplete_pairs": int(excl),
        }
        d = a - b
        if np.all(d == 0.0):
            warnings_list.append("All paired differences are zero; rank-biserial r set to 0.0.")
            return _effect_dict(
                effect_size=0.0,
                effect_size_name="rank_biserial_r",
                ci_lower=0.0 if ci_method else None,
                ci_upper=0.0 if ci_method else None,
                ci_level=level,
                ci_method="bootstrap_percentile" if ci_method == "bootstrap" else None,
                parameters={"paired": True, "seed": seed_int if ci_method == "bootstrap" else None},
                sample_sizes=sample_sizes,
                warnings=warnings_list,
            )
        est = to_python_float(_rank_biserial_paired_point(a, b, st), name="rank_biserial_r")
        ci_lo: float | None = None
        ci_hi: float | None = None
        if ci_method == "bootstrap":
            if n < 2:
                warnings_list.append("Paired sample size n < 2; bootstrap CI set to null.")
            else:
                ci_lo, ci_hi = _bootstrap_2sample_custom(
                    a, b, lambda xa, yb: _rank_biserial_paired_point(xa, yb, st),
                    paired=True, ci_level=level, seed=seed_int, n_resamples=n_resamples,
                    lower_limit=-1.0, upper_limit=1.0, warnings_list=warnings_list,
                )
        return _effect_dict(
            effect_size=est,
            effect_size_name="rank_biserial_r",
            ci_lower=ci_lo,
            ci_upper=ci_hi,
            ci_level=level,
            ci_method="bootstrap_percentile" if ci_method == "bootstrap" else None,
            parameters={"paired": True, "seed": seed_int if ci_method == "bootstrap" else None},
            sample_sizes=sample_sizes,
            warnings=warnings_list,
        )

    a, t1, m1 = clean_numeric_array(x, name="x")
    b, t2, m2 = clean_numeric_array(y, name="y")
    n1, n2 = int(a.size), int(b.size)
    if n1 < 1 or n2 < 1:
        raise ValueError(f"Independent rank-biserial requires n1 >= 1 and n2 >= 1, got ({n1}, {n2})")
    est = to_python_float(_rank_biserial_ind_point(a, b, st), name="rank_biserial_r")
    sample_sizes = {
        "total_n": int(t1 + t2),
        "evaluable_n": int(n1 + n2),
        "missing_n": int(m1 + m2),
        "n1": n1,
        "n2": n2,
    }
    ci_lo = None
    ci_hi = None
    if ci_method == "bootstrap":
        if n1 < 2 and n2 < 2:
            warnings_list.append("Sample size too small for bootstrap CI; set to null.")
        else:
            ci_lo, ci_hi = _bootstrap_2sample_custom(
                a, b, lambda xa, yb: _rank_biserial_ind_point(xa, yb, st),
                paired=False, ci_level=level, seed=seed_int, n_resamples=n_resamples,
                lower_limit=-1.0, upper_limit=1.0, warnings_list=warnings_list,
            )
    return _effect_dict(
        effect_size=est,
        effect_size_name="rank_biserial_r",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="bootstrap_percentile" if ci_method == "bootstrap" else None,
        parameters={"paired": False, "seed": seed_int if ci_method == "bootstrap" else None},
        sample_sizes=sample_sizes,
        warnings=warnings_list,
    )


def _cliffs_delta_components(a: np.ndarray, b: np.ndarray) -> tuple[float, np.ndarray, np.ndarray]:
    """Compute Cliff's delta and row/column dominance scores in O((n1+n2) log(n1+n2))."""

    a_sorted = np.sort(a)
    b_sorted = np.sort(b)
    n1, n2 = a.size, b.size

    # d_i = (count(b < a_i) - count(b > a_i)) / n2
    n_less = np.searchsorted(b_sorted, a, side="left")
    n_leq = np.searchsorted(b_sorted, a, side="right")
    d_i = (n_less - (n2 - n_leq)) / float(n2)

    # d_j = (count(a > b_j) - count(a < b_j)) / n1
    m_less = np.searchsorted(a_sorted, b, side="left")
    m_leq = np.searchsorted(a_sorted, b, side="right")
    d_j = ((n1 - m_leq) - m_less) / float(n1)

    delta = float(np.mean(d_i))
    return max(-1.0, min(1.0, delta)), d_i, d_j


def cliffs_delta(
    x: Sequence[Any],
    y: Sequence[Any],
    *,
    ci_level: float = 0.95,
    ci_method: str | None = "bootstrap",
    seed: int = 0,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compute Cliff's delta in [-1, 1] with deterministic bootstrap or Cliff-Feng analytic CI."""

    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    if ci_method not in {"bootstrap", "analytic", None}:
        raise ValueError(f"Unsupported ci_method: {ci_method!r}; expected 'bootstrap', 'analytic', or None")

    st = get_scipy_stats()
    a, t1, m1 = clean_numeric_array(x, name="x")
    b, t2, m2 = clean_numeric_array(y, name="y")
    n1, n2 = int(a.size), int(b.size)
    if n1 < 1 or n2 < 1:
        raise ValueError(f"Cliff's delta requires n1 >= 1 and n2 >= 1, got ({n1}, {n2})")

    delta, d_i, d_j = _cliffs_delta_components(a, b)
    est = to_python_float(delta, name="cliffs_delta")
    warnings_list: list[str] = []
    sample_sizes = {
        "total_n": int(t1 + t2),
        "evaluable_n": int(n1 + n2),
        "missing_n": int(m1 + m2),
        "n1": n1,
        "n2": n2,
    }

    ci_lo: float | None = None
    ci_hi: float | None = None
    if ci_method == "bootstrap":
        if n1 < 2 and n2 < 2:
            warnings_list.append("Sample size too small for bootstrap CI; set to null.")
        else:
            ci_lo, ci_hi = _bootstrap_2sample_custom(
                a, b, lambda xa, yb: _cliffs_delta_components(xa, yb)[0],
                paired=False, ci_level=level, seed=seed_int, n_resamples=n_resamples,
                lower_limit=-1.0, upper_limit=1.0, warnings_list=warnings_list,
            )
    elif ci_method == "analytic":
        if n1 < 2 or n2 < 2:
            warnings_list.append("Analytic Cliff's delta CI requires n1 >= 2 and n2 >= 2; set to null.")
        elif abs(est) >= 1.0 - 1e-12:
            ci_lo, ci_hi = est, est
        else:
            # Cliff (1996) / Feng & Cliff asymmetric CI strictly within [-1, 1]
            s_i2 = float(np.sum((d_i - est) ** 2)) / float(n1 - 1)
            s_j2 = float(np.sum((d_j - est) ** 2)) / float(n2 - 1)
            # Variance estimate bounded conservatively per Cliff (1996)
            var_d = (n2 * s_i2 + n1 * s_j2) / float(n1 * n2)
            var_d = max(var_d, (1.0 - est ** 2) / float(n1 * n2))
            sd_d = math.sqrt(var_d)
            z = float(st.norm.ppf(1.0 - (1.0 - level) / 2.0))
            denom = 1.0 - est ** 2 + (z ** 2) * var_d
            disc = math.sqrt(max(0.0, (1.0 - est ** 2) ** 2 + (z ** 2) * var_d))
            lo_raw = (est - (est ** 3) - z * sd_d * disc) / denom
            hi_raw = (est - (est ** 3) + z * sd_d * disc) / denom
            ci_lo, ci_hi = clamp_bounds(lo_raw, hi_raw, lower_limit=-1.0, upper_limit=1.0)

    if abs(est) >= 1.0 - 1e-12 and ci_method is not None and ci_lo is not None and ci_hi is not None:
        warnings_list.append(
            "Complete separation detected (|delta| = 1.0); confidence interval collapses to the boundary."
        )

    return _effect_dict(
        effect_size=est,
        effect_size_name="cliffs_delta",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="bootstrap_percentile" if ci_method == "bootstrap" else ci_method,
        parameters={"seed": seed_int if ci_method == "bootstrap" else None},
        sample_sizes=sample_sizes,
        warnings=warnings_list,
    )


# ---------------------------------------------------------------------------
# Omnibus multi-group effect sizes
# ---------------------------------------------------------------------------


def _stratified_group_bootstrap(
    arrays: list[np.ndarray],
    stat_fn: Any,
    *,
    ci_level: float,
    seed: int,
    n_resamples: int,
    lower_limit: float | None = None,
    upper_limit: float | None = None,
) -> tuple[float | None, float | None]:
    rng = np.random.default_rng(validate_seed(seed))
    n_res = to_python_int(n_resamples, name="n_resamples")
    if n_res < 100:
        raise ValueError(f"n_resamples must be >= 100, got {n_res}")
    vals = np.empty(n_res, dtype=np.float64)
    for i in range(n_res):
        sampled = [arr[rng.integers(0, arr.size, size=arr.size)] for arr in arrays]
        vals[i] = float(stat_fn(sampled))
    alpha = 1.0 - ci_level
    return clamp_bounds(
        float(np.percentile(vals, 100.0 * alpha / 2.0)),
        float(np.percentile(vals, 100.0 * (1.0 - alpha / 2.0))),
        lower_limit=lower_limit,
        upper_limit=upper_limit,
    )


def _eta2_from_arrays(arrays: list[np.ndarray]) -> float:
    all_vals = np.concatenate(arrays)
    grand_mean = float(np.mean(all_vals))
    ss_total = float(np.sum((all_vals - grand_mean) ** 2))
    if ss_total == 0.0:
        return 0.0
    ss_between = sum(float(a.size) * (float(np.mean(a)) - grand_mean) ** 2 for a in arrays)
    return max(0.0, min(1.0, ss_between / ss_total))


def _omega2_from_arrays(arrays: list[np.ndarray], *, clip_zero: bool) -> float:
    k = len(arrays)
    all_vals = np.concatenate(arrays)
    n_tot = int(all_vals.size)
    grand_mean = float(np.mean(all_vals))
    ss_total = float(np.sum((all_vals - grand_mean) ** 2))
    ss_between = sum(float(a.size) * (float(np.mean(a)) - grand_mean) ** 2 for a in arrays)
    ss_within = max(0.0, ss_total - ss_between)
    ms_within = ss_within / float(n_tot - k)
    denom = ss_total + ms_within
    if denom == 0.0:
        return 0.0
    val = (ss_between - float(k - 1) * ms_within) / denom
    return max(0.0, val) if clip_zero else val


def eta_squared(
    groups: Mapping[str, Sequence[Any]] | Sequence[Sequence[Any]],
    *,
    ci_level: float = 0.95,
    ci_method: str | None = None,
    seed: int = 0,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compute one-way ANOVA eta-squared = SS_between / SS_total."""

    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    if ci_method not in {"bootstrap", None}:
        raise ValueError(f"Unsupported ci_method: {ci_method!r}; expected 'bootstrap' or None")
    names, arrays, total_n, missing_n = _normalize_multigroup_inputs(groups)
    n_eval = sum(int(a.size) for a in arrays)
    if n_eval <= len(arrays):
        raise ValueError(f"eta_squared requires total N ({n_eval}) > k ({len(arrays)})")

    warnings_list: list[str] = []
    all_vals = np.concatenate(arrays)
    if float(np.ptp(all_vals)) == 0.0:
        est = 0.0
        warnings_list.append("All observations across groups are identical; eta_squared is 0.0.")
        ci_lo, ci_hi = (0.0, 0.0) if ci_method == "bootstrap" else (None, None)
    else:
        est = to_python_float(_eta2_from_arrays(arrays), name="eta_squared")
        if ci_method == "bootstrap":
            ci_lo, ci_hi = _stratified_group_bootstrap(
                arrays, _eta2_from_arrays, ci_level=level, seed=seed_int,
                n_resamples=n_resamples, lower_limit=0.0, upper_limit=1.0,
            )
        else:
            ci_lo, ci_hi = None, None

    return _effect_dict(
        effect_size=est,
        effect_size_name="eta_squared",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="bootstrap_percentile" if ci_method == "bootstrap" else None,
        parameters={"k_groups": len(arrays), "seed": seed_int if ci_method == "bootstrap" else None},
        sample_sizes={
            "total_n": total_n,
            "evaluable_n": n_eval,
            "missing_n": missing_n,
            "n_per_group": {g: int(a.size) for g, a in zip(names, arrays)},
        },
        warnings=warnings_list,
    )


def omega_squared(
    groups: Mapping[str, Sequence[Any]] | Sequence[Sequence[Any]],
    *,
    clip_zero: bool = False,
    ci_level: float = 0.95,
    ci_method: str | None = None,
    seed: int = 0,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compute one-way ANOVA unbiased omega-squared."""

    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    if ci_method not in {"bootstrap", None}:
        raise ValueError(f"Unsupported ci_method: {ci_method!r}; expected 'bootstrap' or None")
    names, arrays, total_n, missing_n = _normalize_multigroup_inputs(groups)
    n_eval = sum(int(a.size) for a in arrays)
    if n_eval <= len(arrays):
        raise ValueError(f"omega_squared requires total N ({n_eval}) > k ({len(arrays)})")

    warnings_list: list[str] = []
    all_vals = np.concatenate(arrays)
    if float(np.ptp(all_vals)) == 0.0:
        est = 0.0
        warnings_list.append("All observations across groups are identical; omega_squared is 0.0.")
        ci_lo, ci_hi = (0.0, 0.0) if ci_method == "bootstrap" else (None, None)
    else:
        est = to_python_float(_omega2_from_arrays(arrays, clip_zero=clip_zero), name="omega_squared")
        if ci_method == "bootstrap":
            ci_lo, ci_hi = _stratified_group_bootstrap(
                arrays,
                lambda s: _omega2_from_arrays(s, clip_zero=clip_zero),
                ci_level=level,
                seed=seed_int,
                n_resamples=n_resamples,
                lower_limit=0.0 if clip_zero else None,
                upper_limit=1.0,
            )
        else:
            ci_lo, ci_hi = None, None

    return _effect_dict(
        effect_size=est,
        effect_size_name="omega_squared",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="bootstrap_percentile" if ci_method == "bootstrap" else None,
        parameters={
            "k_groups": len(arrays),
            "clip_zero": bool(clip_zero),
            "seed": seed_int if ci_method == "bootstrap" else None,
        },
        sample_sizes={
            "total_n": total_n,
            "evaluable_n": n_eval,
            "missing_n": missing_n,
            "n_per_group": {g: int(a.size) for g, a in zip(names, arrays)},
        },
        warnings=warnings_list,
    )


def epsilon_squared(
    groups: Mapping[str, Sequence[Any]] | Sequence[Sequence[Any]],
    *,
    ci_level: float = 0.95,
    ci_method: str | None = None,
    seed: int = 0,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compute Kruskal-Wallis epsilon-squared = H / (N - 1), safely guarding constant arrays."""

    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    if ci_method not in {"bootstrap", None}:
        raise ValueError(f"Unsupported ci_method: {ci_method!r}; expected 'bootstrap' or None")
    st = get_scipy_stats()
    names, arrays, total_n, missing_n = _normalize_multigroup_inputs(groups)
    n_eval = sum(int(a.size) for a in arrays)
    if n_eval < 2:
        raise ValueError("epsilon_squared requires total N >= 2")

    def _eps_fn(arrs: list[np.ndarray]) -> float:
        pooled = np.concatenate(arrs)
        if np.unique(pooled).size <= 1:
            return 0.0
        h_val = float(st.kruskal(*arrs).statistic)
        if not math.isfinite(h_val):
            return 0.0
        return max(0.0, min(1.0, h_val / float(pooled.size - 1)))

    warnings_list: list[str] = []
    pooled_all = np.concatenate(arrays)
    if np.unique(pooled_all).size <= 1:
        est = 0.0
        warnings_list.append("All observations across groups are identical; epsilon_squared is 0.0.")
        ci_lo, ci_hi = (0.0, 0.0) if ci_method == "bootstrap" else (None, None)
    else:
        est = to_python_float(_eps_fn(arrays), name="epsilon_squared")
        if ci_method == "bootstrap":
            ci_lo, ci_hi = _stratified_group_bootstrap(
                arrays, _eps_fn, ci_level=level, seed=seed_int,
                n_resamples=n_resamples, lower_limit=0.0, upper_limit=1.0,
            )
        else:
            ci_lo, ci_hi = None, None

    return _effect_dict(
        effect_size=est,
        effect_size_name="epsilon_squared",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="bootstrap_percentile" if ci_method == "bootstrap" else None,
        parameters={"k_groups": len(arrays), "seed": seed_int if ci_method == "bootstrap" else None},
        sample_sizes={
            "total_n": total_n,
            "evaluable_n": n_eval,
            "missing_n": missing_n,
            "n_per_group": {g: int(a.size) for g, a in zip(names, arrays)},
        },
        warnings=warnings_list,
    )


def _kendalls_w_matrix(mat: np.ndarray, st: Any) -> tuple[float, bool]:
    """Compute tie-corrected Kendall's W on a clean 2D matrix (n_blocks, k_conditions)."""

    n, k = mat.shape
    ranks = np.empty_like(mat, dtype=np.float64)
    tie_sum = 0.0
    for i in range(n):
        row = mat[i]
        ranks[i] = st.rankdata(row, method="average")
        _, counts = np.unique(row, return_counts=True)
        tie_sum += float(np.sum(counts ** 3 - counts))
    col_sums = np.sum(ranks, axis=0)
    mean_r = n * (k + 1) / 2.0
    s_val = float(np.sum((col_sums - mean_r) ** 2))
    denom = float((n ** 2) * (k ** 3 - k) - n * tie_sum)
    if denom <= 0.0:
        return 0.0, True
    return max(0.0, min(1.0, (12.0 * s_val) / denom)), False


def kendalls_w(
    blocks: Mapping[str, Sequence[Any]] | Sequence[Sequence[Any]] | np.ndarray,
    *,
    ci_level: float = 0.95,
    ci_method: str | None = None,
    seed: int = 0,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compute tie-corrected Kendall's W for repeated-measures/blocked designs (k >= 2)."""

    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    if ci_method not in {"bootstrap", None}:
        raise ValueError(f"Unsupported ci_method: {ci_method!r}; expected 'bootstrap' or None")
    st = get_scipy_stats()

    if isinstance(blocks, Mapping):
        if len(blocks) < 2:
            raise ValueError("Kendall's W requires at least 2 conditions")
        cond_names: list[str] = []
        seen_conds: set[str] = set()
        cols_raw: list[list[Any]] = []
        for k, v in blocks.items():
            cname = validate_group_name(k)
            if cname in seen_conds:
                raise ValueError(f"Duplicate condition name after stripping whitespace: {cname!r}")
            seen_conds.add(cname)
            if isinstance(v, (str, bytes, bytearray)):
                raise TypeError(
                    f"Condition '{cname}' must be a sequence of numeric values, not {type(v).__name__}"
                )
            cond_names.append(cname)
            cols_raw.append(list(v))
        lengths = {len(c) for c in cols_raw}
        if len(lengths) != 1:
            raise ValueError("All condition columns for Kendall's W must have equal length")
        n_total_blocks = next(iter(lengths))
        rows_raw = [[cols_raw[j][i] for j in range(len(cond_names))] for i in range(n_total_blocks)]
    else:
        if isinstance(blocks, (str, bytes, bytearray)):
            raise TypeError("blocks must be a 2D array-like or dict of condition columns")
        rows_raw = [list(r) for r in blocks]
        if not rows_raw:
            raise ValueError("blocks input is empty")
        k_lens = {len(r) for r in rows_raw}
        if len(k_lens) != 1:
            raise ValueError("All rows in blocks matrix must have equal length")
        k_cond = next(iter(k_lens))
        if k_cond < 2:
            raise ValueError(f"Kendall's W requires k >= 2 conditions, got {k_cond}")
        cond_names = [f"condition_{j + 1}" for j in range(k_cond)]
        n_total_blocks = len(rows_raw)

    # Filter incomplete blocks while rejecting bool/inf/non-numeric
    complete_rows: list[list[float]] = []
    excl_blocks = 0
    for row in rows_raw:
        arr, _tn, mn = clean_numeric_array(row, name="block_row")
        if mn > 0:
            excl_blocks += 1
        else:
            complete_rows.append(arr.tolist())

    if len(complete_rows) < 2:
        raise ValueError(f"Kendall's W requires at least 2 complete blocks, got {len(complete_rows)}")
    mat = np.asarray(complete_rows, dtype=np.float64)
    n_blocks, k_cond = mat.shape

    w_val, all_tied = _kendalls_w_matrix(mat, st)
    warnings_list: list[str] = []
    if excl_blocks > 0:
        warnings_list.append(f"Excluded {excl_blocks} incomplete block(s) with missing observations.")
    if all_tied:
        warnings_list.append("Every block has completely tied values; Kendall's W is 0.0.")

    ci_lo: float | None = None
    ci_hi: float | None = None
    if ci_method == "bootstrap":
        if all_tied:
            ci_lo, ci_hi = 0.0, 0.0
        else:
            rng = np.random.default_rng(seed_int)
            n_res = to_python_int(n_resamples, name="n_resamples")
            if n_res < 100:
                raise ValueError(f"n_resamples must be >= 100, got {n_res}")
            boot = np.empty(n_res, dtype=np.float64)
            for i in range(n_res):
                idx = rng.integers(0, n_blocks, size=n_blocks)
                boot[i] = _kendalls_w_matrix(mat[idx], st)[0]
            alpha = 1.0 - level
            ci_lo, ci_hi = clamp_bounds(
                float(np.percentile(boot, 100.0 * alpha / 2.0)),
                float(np.percentile(boot, 100.0 * (1.0 - alpha / 2.0))),
                lower_limit=0.0,
                upper_limit=1.0,
            )

    return _effect_dict(
        effect_size=to_python_float(w_val, name="kendalls_w"),
        effect_size_name="kendalls_w",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="bootstrap_percentile" if ci_method == "bootstrap" else None,
        parameters={
            "k_conditions": int(k_cond),
            "conditions": cond_names,
            "seed": seed_int if ci_method == "bootstrap" else None,
        },
        sample_sizes={
            "total_n": int(n_total_blocks * k_cond),
            "evaluable_n": int(n_blocks * k_cond),
            "n_blocks": int(n_blocks),
            "excluded_incomplete_blocks": int(excl_blocks),
        },
        warnings=warnings_list,
    )


# ---------------------------------------------------------------------------
# 2x2 Binary Association Effects: OR, RR, RD
# ---------------------------------------------------------------------------


def _validate_2x2_counts(table: Sequence[Sequence[Any]] | np.ndarray) -> np.ndarray:
    if isinstance(table, (str, bytes, bytearray)):
        raise TypeError("table must be a 2x2 array of non-negative integers")
    rows = [list(r) for r in table]
    if len(rows) != 2 or any(len(r) != 2 for r in rows):
        raise ValueError("2x2 contingency table must have shape (2, 2)")
    mat = np.empty((2, 2), dtype=np.int64)
    for i in range(2):
        for j in range(2):
            v = to_python_int(rows[i][j], name=f"table[{i}][{j}]")
            if v < 0:
                raise ValueError(f"Contingency table counts must be non-negative, got {v}")
            mat[i, j] = v
    if int(mat[0, 0] + mat[0, 1]) < 1 or int(mat[1, 0] + mat[1, 1]) < 1:
        raise ValueError("Each row of a 2x2 table must have sum >= 1")
    return mat


def _resolve_2x2_table_arg(
    table_or_a: Sequence[Sequence[Any]] | np.ndarray | int,
    b: int | None = None,
    c: int | None = None,
    d: int | None = None,
    *,
    fn_name: str = "odds_ratio",
) -> np.ndarray:
    if b is None and c is None and d is None:
        return _validate_2x2_counts(table_or_a)
    if b is None or c is None or d is None:
        raise ValueError(
            f"{fn_name} requires either a 2x2 table or all four integer counts (a, b, c, d)"
        )
    return _validate_2x2_counts([[table_or_a, b], [c, d]])


def _resolve_2x2_events_totals(
    events1_or_table: Sequence[Sequence[Any]] | np.ndarray | int,
    total1_or_b: int | None = None,
    events2_or_c: int | None = None,
    total2_or_d: int | None = None,
    *,
    input_format: str = "auto",
    fn_name: str = "risk_ratio",
) -> tuple[int, int, int, int]:
    """Resolve (k1, n1, k2, n2) from a 2x2 table, (events1, total1, events2, total2), or 2x2 cells (a, b, c, d)."""

    fmt = str(input_format).strip().casefold()
    if fmt not in {"auto", "totals", "cells"}:
        raise ValueError(
            f"Unsupported input_format {input_format!r}; expected 'auto', 'totals', or 'cells'"
        )
    if total1_or_b is None and events2_or_c is None and total2_or_d is None:
        mat = _validate_2x2_counts(events1_or_table)
        k1 = int(mat[0, 0])
        n1 = int(mat[0, 0] + mat[0, 1])
        k2 = int(mat[1, 0])
        n2 = int(mat[1, 0] + mat[1, 1])
        return k1, n1, k2, n2
    if total1_or_b is None or events2_or_c is None or total2_or_d is None:
        raise ValueError(
            f"{fn_name} requires either a 2x2 table or four integer counts "
            "(events1, total1, events2, total2) / (a, b, c, d)"
        )

    v1 = to_python_int(events1_or_table, name="events1")
    v2 = to_python_int(total1_or_b, name="total1")
    v3 = to_python_int(events2_or_c, name="events2")
    v4 = to_python_int(total2_or_d, name="total2")
    if min(v1, v2, v3, v4) < 0:
        raise ValueError("Counts must be non-negative integers")

    use_cells = fmt == "cells" or (fmt == "auto" and (v1 > v2 or v3 > v4))
    if use_cells:
        k1, n1 = v1, v1 + v2
        k2, n2 = v3, v3 + v4
        if n1 < 1 or n2 < 1:
            raise ValueError(f"Each row of a 2x2 table must have sum >= 1, got row sums ({n1}, {n2})")
        return k1, n1, k2, n2

    if v2 < 1 or v4 < 1:
        raise ValueError(f"Group totals must be >= 1, got total1={v2}, total2={v4}")
    if not (0 <= v1 <= v2) or not (0 <= v3 <= v4):
        raise ValueError("Event counts must satisfy 0 <= events <= total")
    return v1, v2, v3, v4


def odds_ratio(
    table: Sequence[Sequence[Any]] | np.ndarray | int,
    b: int | None = None,
    c: int | None = None,
    d: int | None = None,
    *,
    ci_level: float = 0.95,
    haldane_correction: bool = True,
) -> dict[str, Any]:
    """Compute sample odds ratio and Woolf log-OR CI with explicit Haldane-Anscombe handling.

    Accepts either a 2x2 table ``[[a, b], [c, d]]`` or four scalar cell counts ``(a, b, c, d)``.
    """

    level = validate_ci_level(ci_level)
    mat = _resolve_2x2_table_arg(table, b, c, d, fn_name="odds_ratio")
    ct_mod = get_statsmodels_contingency()
    warnings_list: list[str] = []
    has_zero = bool(np.any(mat == 0))
    haldane_applied = False

    if has_zero and haldane_correction:
        adj = mat.astype(np.float64) + 0.5
        t2 = ct_mod.Table2x2(adj, shift_zeros=False)
        est = finite_or_none(t2.oddsratio, label="odds_ratio", warnings_list=warnings_list)
        lo_raw, hi_raw = t2.oddsratio_confint(alpha=1.0 - level)
        ci_lo, ci_hi = clamp_bounds(lo_raw, hi_raw, lower_limit=0.0)
        haldane_applied = True
        warnings_list.append(
            "Zero cell detected in 2x2 table: applied Haldane-Anscombe (+0.5 to all 4 cells) correction for OR and CI."
        )
    elif has_zero:
        a_f, b_f, c_f, d_f = [float(x) for x in mat.ravel()]
        raw_or = (a_f * d_f) / (b_f * c_f) if (b_f * c_f) > 0.0 else float("inf")
        est = finite_or_none(raw_or, label="odds_ratio", warnings_list=warnings_list)
        # Woolf log-OR standard error sqrt(1/a + 1/b + 1/c + 1/d) is undefined when any cell is 0.
        ci_lo, ci_hi = None, None
        warnings_list.append(
            "Zero cell detected in 2x2 table with haldane_correction=False; non-finite OR/CI bounds recorded as null."
        )
    else:
        t2 = ct_mod.Table2x2(mat.astype(np.float64), shift_zeros=False)
        est = finite_or_none(t2.oddsratio, label="odds_ratio", warnings_list=warnings_list)
        lo_raw, hi_raw = t2.oddsratio_confint(alpha=1.0 - level)
        ci_lo, ci_hi = clamp_bounds(lo_raw, hi_raw, lower_limit=0.0)

    n1 = int(mat[0, 0] + mat[0, 1])
    n2 = int(mat[1, 0] + mat[1, 1])
    return _effect_dict(
        effect_size=est,
        effect_size_name="odds_ratio",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="woolf_log_or",
        parameters={
            "haldane_correction_requested": bool(haldane_correction),
            "haldane_correction_applied": haldane_applied,
        },
        sample_sizes={"total_n": n1 + n2, "evaluable_n": n1 + n2, "n1": n1, "n2": n2},
        warnings=warnings_list,
    )


def risk_ratio(
    events1: Sequence[Sequence[Any]] | np.ndarray | int,
    total1: int | None = None,
    events2: int | None = None,
    total2: int | None = None,
    *,
    ci_level: float = 0.95,
    haldane_correction: bool = True,
    input_format: str = "auto",
) -> dict[str, Any]:
    """Compute risk ratio (relative risk) and Katz log-RR CI with explicit Haldane-Anscombe handling.

    Accepts ``(events1, total1, events2, total2)``, a 2x2 table ``[[a, b], [c, d]]``, or
    2x2 cell counts ``(a, b, c, d)`` when ``input_format='cells'`` or ``a > b`` / ``c > d``.
    """

    k1, n1, k2, n2 = _resolve_2x2_events_totals(
        events1,
        total1,
        events2,
        total2,
        input_format=input_format,
        fn_name="risk_ratio",
    )
    level = validate_ci_level(ci_level)

    mat = np.array([[k1, n1 - k1], [k2, n2 - k2]], dtype=np.int64)
    ct_mod = get_statsmodels_contingency()
    warnings_list: list[str] = []
    has_zero = bool(np.any(mat == 0))
    haldane_applied = False

    if has_zero and haldane_correction:
        adj = mat.astype(np.float64) + 0.5
        t2 = ct_mod.Table2x2(adj, shift_zeros=False)
        est = finite_or_none(t2.riskratio, label="risk_ratio", warnings_list=warnings_list)
        lo_raw, hi_raw = t2.riskratio_confint(alpha=1.0 - level)
        ci_lo, ci_hi = clamp_bounds(lo_raw, hi_raw, lower_limit=0.0)
        haldane_applied = True
        warnings_list.append(
            "Zero cell detected in 2x2 table: applied Haldane-Anscombe (+0.5 to all 4 cells) correction for RR and CI."
        )
    elif has_zero:
        p1 = k1 / float(n1)
        p2 = k2 / float(n2)
        raw_rr = (p1 / p2) if p2 > 0.0 else float("inf")
        est = finite_or_none(raw_rr, label="risk_ratio", warnings_list=warnings_list)
        if k1 > 0 and k2 > 0:
            # Katz log-RR SE = sqrt((n1-k1)/(n1*k1) + (n2-k2)/(n2*k2)) is finite when k1>0 and k2>0
            st = get_scipy_stats()
            z = float(st.norm.ppf(1.0 - (1.0 - level) / 2.0))
            se = math.sqrt((n1 - k1) / float(n1 * k1) + (n2 - k2) / float(n2 * k2))
            log_rr = math.log(raw_rr)
            ci_lo, ci_hi = clamp_bounds(math.exp(log_rr - z * se), math.exp(log_rr + z * se), lower_limit=0.0)
        else:
            ci_lo, ci_hi = None, None
        if est is None or ci_lo is None or ci_hi is None:
            warnings_list.append(
                "Zero cell detected in 2x2 table with haldane_correction=False; non-finite RR/CI bounds recorded as null."
            )
        else:
            warnings_list.append(
                "Zero non-event cell detected in 2x2 table with haldane_correction=False; finite Katz log-RR bounds computed without Haldane-Anscombe adjustment."
            )
    else:
        t2 = ct_mod.Table2x2(mat.astype(np.float64), shift_zeros=False)
        est = finite_or_none(t2.riskratio, label="risk_ratio", warnings_list=warnings_list)
        lo_raw, hi_raw = t2.riskratio_confint(alpha=1.0 - level)
        ci_lo, ci_hi = clamp_bounds(lo_raw, hi_raw, lower_limit=0.0)

    return _effect_dict(
        effect_size=est,
        effect_size_name="risk_ratio",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="katz_log_rr",
        parameters={
            "haldane_correction_requested": bool(haldane_correction),
            "haldane_correction_applied": haldane_applied,
        },
        sample_sizes={"total_n": n1 + n2, "evaluable_n": n1 + n2, "n1": n1, "n2": n2},
        warnings=warnings_list,
    )


def risk_difference(
    events1: Sequence[Sequence[Any]] | np.ndarray | int,
    total1: int | None = None,
    events2: int | None = None,
    total2: int | None = None,
    *,
    ci_level: float = 0.95,
    ci_method: str = "newcombe",
    input_format: str = "auto",
) -> dict[str, Any]:
    """Compute risk difference p1 - p2 with Newcombe (default) or Wald CI in [-1, 1].

    Accepts ``(events1, total1, events2, total2)``, a 2x2 table ``[[a, b], [c, d]]``, or
    2x2 cell counts ``(a, b, c, d)`` when ``input_format='cells'`` or ``a > b`` / ``c > d``.
    """

    k1, n1, k2, n2 = _resolve_2x2_events_totals(
        events1,
        total1,
        events2,
        total2,
        input_format=input_format,
        fn_name="risk_difference",
    )
    level = validate_ci_level(ci_level)
    cm = ci_method.strip().casefold()
    if cm not in {"newcombe", "wald"}:
        raise ValueError(f"Unsupported ci_method: {ci_method!r}; expected 'newcombe' or 'wald'")

    prop_mod = get_statsmodels_proportion()
    rd = (k1 / float(n1)) - (k2 / float(n2))
    lo_raw, hi_raw = prop_mod.confint_proportions_2indep(
        k1, n1, k2, n2, method=cm, compare="diff", alpha=1.0 - level
    )
    ci_lo, ci_hi = clamp_bounds(lo_raw, hi_raw, lower_limit=-1.0, upper_limit=1.0)
    return _effect_dict(
        effect_size=to_python_float(rd, name="risk_difference"),
        effect_size_name="risk_difference",
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method=cm,
        parameters={"ci_method": cm},
        sample_sizes={"total_n": n1 + n2, "evaluable_n": n1 + n2, "n1": n1, "n2": n2},
        warnings=[],
    )


def bootstrap_ci(
    x: Sequence[Any],
    y: Sequence[Any] | None = None,
    *,
    stat_fn: Callable[..., float] | None = None,
    paired: bool = False,
    ci_level: float = 0.95,
    seed: int = 0,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Deterministic percentile bootstrap CI for 1-sample or 2-sample statistics.

    - 1-sample (``y is None``): defaults to ``mean(x)`` when ``stat_fn is None``.
    - 2-sample (``y is not None``): defaults to ``mean(x) - mean(y)`` (independent)
      or ``mean(x - y)`` (when ``paired=True``) when ``stat_fn is None``.
    - Uses ``numpy.random.default_rng(seed)`` for bit-for-bit reproducibility.
    """

    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    n_res = to_python_int(n_resamples, name="n_resamples")
    if n_res < 100:
        raise ValueError(f"n_resamples must be >= 100, got {n_res}")

    warnings_list: list[str] = []
    alpha = 1.0 - level

    if y is None:
        a, t1, m1 = clean_numeric_array(x, name="x")
        n = int(a.size)
        if n < 2:
            raise ValueError(f"1-sample bootstrap_ci requires at least 2 evaluable observations, got {n}")
        eff_name = "bootstrap_mean" if stat_fn is None else "bootstrap_statistic"
        fn_1 = (lambda arr: float(np.mean(arr))) if stat_fn is None else stat_fn
        est = finite_or_none(fn_1(a), label=eff_name, warnings_list=warnings_list)
        rng = np.random.default_rng(seed_int)
        idx = rng.integers(0, n, size=(n_res, n))
        if stat_fn is None:
            boot_vals = np.mean(a[idx], axis=1)
        else:
            vals = [float(v) for row in idx if (v := fn_1(a[row])) is not None and math.isfinite(float(v))]
            if len(vals) < max(20, int(0.1 * n_res)):
                warnings_list.append("Too few finite bootstrap resamples; CI set to null.")
                return _effect_dict(
                    effect_size=est,
                    effect_size_name=eff_name,
                    ci_lower=None,
                    ci_upper=None,
                    ci_level=level,
                    ci_method="bootstrap_percentile",
                    parameters={"paired": False, "seed": seed_int, "n_resamples": n_res},
                    sample_sizes={"total_n": int(t1), "evaluable_n": n, "missing_n": int(m1)},
                    warnings=warnings_list,
                )
            boot_vals = np.asarray(vals, dtype=np.float64)
        ci_lo, ci_hi = clamp_bounds(
            float(np.percentile(boot_vals, 100.0 * alpha / 2.0)),
            float(np.percentile(boot_vals, 100.0 * (1.0 - alpha / 2.0))),
        )
        return _effect_dict(
            effect_size=est,
            effect_size_name=eff_name,
            ci_lower=ci_lo,
            ci_upper=ci_hi,
            ci_level=level,
            ci_method="bootstrap_percentile",
            parameters={"paired": False, "seed": seed_int, "n_resamples": n_res},
            sample_sizes={"total_n": int(t1), "evaluable_n": n, "missing_n": int(m1)},
            warnings=warnings_list,
        )

    eff_name = "mean_difference" if stat_fn is None else "bootstrap_statistic"
    if paired:
        a, b_arr, total_pairs, excl = clean_paired_numeric_arrays(x, y)
        n = int(a.size)
        if n < 2:
            raise ValueError(f"Paired bootstrap_ci requires at least 2 complete pairs, got {n}")
        sample_sizes: dict[str, Any] = {
            "total_n": int(2 * total_pairs),
            "evaluable_n": int(2 * n),
            "n_pairs": n,
            "excluded_incomplete_pairs": int(excl),
        }
        if stat_fn is None:
            diffs = a - b_arr
            est = to_python_float(np.mean(diffs), name=eff_name)
            rng = np.random.default_rng(seed_int)
            idx = rng.integers(0, n, size=(n_res, n))
            boot_vals = np.mean(diffs[idx], axis=1)
            ci_lo, ci_hi = clamp_bounds(
                float(np.percentile(boot_vals, 100.0 * alpha / 2.0)),
                float(np.percentile(boot_vals, 100.0 * (1.0 - alpha / 2.0))),
            )
        else:
            est = finite_or_none(stat_fn(a, b_arr), label=eff_name, warnings_list=warnings_list)
            ci_lo, ci_hi = _bootstrap_2sample_custom(
                a,
                b_arr,
                stat_fn,
                paired=True,
                ci_level=level,
                seed=seed_int,
                n_resamples=n_res,
                warnings_list=warnings_list,
            )
        return _effect_dict(
            effect_size=est,
            effect_size_name=eff_name,
            ci_lower=ci_lo,
            ci_upper=ci_hi,
            ci_level=level,
            ci_method="bootstrap_percentile",
            parameters={"paired": True, "seed": seed_int, "n_resamples": n_res},
            sample_sizes=sample_sizes,
            warnings=warnings_list,
        )

    a, t1, m1 = clean_numeric_array(x, name="x")
    b_arr, t2, m2 = clean_numeric_array(y, name="y")
    n1, n2 = int(a.size), int(b_arr.size)
    if n1 < 2 or n2 < 2:
        raise ValueError(f"Independent bootstrap_ci requires n1 >= 2 and n2 >= 2, got ({n1}, {n2})")
    sample_sizes = {
        "total_n": int(t1 + t2),
        "evaluable_n": int(n1 + n2),
        "missing_n": int(m1 + m2),
        "n1": n1,
        "n2": n2,
    }
    if stat_fn is None:
        est = to_python_float(np.mean(a) - np.mean(b_arr), name=eff_name)
        rng = np.random.default_rng(seed_int)
        idx1 = rng.integers(0, n1, size=(n_res, n1))
        idx2 = rng.integers(0, n2, size=(n_res, n2))
        boot_vals = np.mean(a[idx1], axis=1) - np.mean(b_arr[idx2], axis=1)
        ci_lo, ci_hi = clamp_bounds(
            float(np.percentile(boot_vals, 100.0 * alpha / 2.0)),
            float(np.percentile(boot_vals, 100.0 * (1.0 - alpha / 2.0))),
        )
    else:
        est = finite_or_none(stat_fn(a, b_arr), label=eff_name, warnings_list=warnings_list)
        ci_lo, ci_hi = _bootstrap_2sample_custom(
            a,
            b_arr,
            stat_fn,
            paired=False,
            ci_level=level,
            seed=seed_int,
            n_resamples=n_res,
            warnings_list=warnings_list,
        )
    return _effect_dict(
        effect_size=est,
        effect_size_name=eff_name,
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        ci_level=level,
        ci_method="bootstrap_percentile",
        parameters={"paired": False, "seed": seed_int, "n_resamples": n_res},
        sample_sizes=sample_sizes,
        warnings=warnings_list,
    )


# ---------------------------------------------------------------------------
# Full schema-validated wrapper
# ---------------------------------------------------------------------------

_PAIRWISE_EFFECT_DISPATCH: dict[str, Any] = {
    "cohens_d": cohens_d,
    "hedges_g": hedges_g,
    "glass_delta": glass_delta,
    "mean_difference": mean_difference,
    "hodges_lehmann": hodges_lehmann,
    "rank_biserial": rank_biserial,
    "cliffs_delta": cliffs_delta,
    "odds_ratio": odds_ratio,
    "risk_ratio": risk_ratio,
    "risk_difference": risk_difference,
}
_OMNIBUS_EFFECT_DISPATCH: dict[str, Any] = {
    "eta_squared": eta_squared,
    "omega_squared": omega_squared,
    "epsilon_squared": epsilon_squared,
    "kendalls_w": kendalls_w,
}


def estimate_effect(
    method: str,
    *args: Any,
    analysis_id: str | None = None,
    group1: str = "group1",
    group2: str = "group2",
    domain_context: str | None = "experimental",
    experimental_unit: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Compute any supported effect size and wrap it into a schema-validated stats.json dict."""

    key = method.strip().casefold()
    domain_ctx = validate_domain_context(domain_context)
    aid = analysis_id or f"effect_{key}"

    if key in _PAIRWISE_EFFECT_DISPATCH:
        g1 = validate_group_name(group1)
        g2 = validate_group_name(group2)
        if g1 == g2:
            raise ValueError(
                f"group1 and group2 must be distinct after stripping whitespace, got {g1!r}"
            )
        fn = _PAIRWISE_EFFECT_DISPATCH[key]
        eff = fn(*args, **kwargs)
        eng_name = "statsmodels" if key in {"odds_ratio", "risk_ratio", "risk_difference"} else "scipy"
        eng_mod = require_stats_dep(eng_name)
        ss = dict(eff["sample_sizes"])
        n1 = ss.get("n1") or ss.get("n_pairs")
        n2 = ss.get("n2") or ss.get("n_pairs")
        paired = bool(eff["parameters"].get("paired", False))
        return build_stats_result(
            analysis_id=aid,
            method=eff["effect_size_name"],
            engine=engine_info(eng_name, eng_mod),
            design={
                "experimental_unit": experimental_unit,
                "paired": paired,
                "replicate_structure": "repeated_measures" if paired else "independent",
                "groups": [g1, g2],
                "control_group": (
                    (g1 if eff["parameters"].get("control") == "x" else g2)
                    if key == "glass_delta"
                    else None
                ),
                "domain_context": domain_ctx,
            },
            sample_sizes={
                "total_n": ss.get("total_n"),
                "evaluable_n": ss.get("evaluable_n"),
                "missing_n": ss.get("missing_n"),
                "n_pairs": ss.get("n_pairs"),
                "excluded_incomplete_pairs": ss.get("excluded_incomplete_pairs"),
                "n_per_group": {g1: int(n1), g2: int(n2)} if (n1 is not None and n2 is not None) else None,
            },
            parameters={
                "ci_level": eff["ci_level"],
                "ci_method": eff["ci_method"],
                **eff["parameters"],
            },
            comparisons=[
                {
                    "group1": g1,
                    "group2": g2,
                    "method": eff["effect_size_name"],
                    "statistic": None,
                    "p_raw": None,
                    "p_adjusted": None,
                    "adjustment_method": None,
                    "significant": None,
                    "alpha": None,
                    "effect_size": eff["effect_size"],
                    "effect_size_name": eff["effect_size_name"],
                    "ci_lower": eff["ci_lower"],
                    "ci_upper": eff["ci_upper"],
                    "ci_level": eff["ci_level"] if eff["ci_lower"] is not None else None,
                    "alternative": None,
                    "n1": int(n1) if n1 is not None else None,
                    "n2": int(n2) if n2 is not None else None,
                }
            ],
            warnings=eff["warnings"],
            generated_by="scifig.stats.effects.estimate_effect",
        )

    if key in _OMNIBUS_EFFECT_DISPATCH:
        fn = _OMNIBUS_EFFECT_DISPATCH[key]
        eff = fn(*args, **kwargs)
        eng_name = "scipy" if key in {"epsilon_squared", "kendalls_w"} else "numpy"
        eng_mod = require_stats_dep("scipy") if eng_name == "scipy" else np
        ss = dict(eff["sample_sizes"])
        groups_list = (
            list(ss["n_per_group"].keys())
            if isinstance(ss.get("n_per_group"), dict)
            else eff["parameters"].get("conditions")
        )
        return build_stats_result(
            analysis_id=aid,
            method=eff["effect_size_name"],
            engine=engine_info(eng_name, eng_mod),
            design={
                "experimental_unit": experimental_unit,
                "paired": key == "kendalls_w",
                "replicate_structure": "repeated_measures" if key == "kendalls_w" else "independent",
                "groups": groups_list,
                "control_group": None,
                "domain_context": domain_ctx,
            },
            sample_sizes={
                "total_n": ss.get("total_n"),
                "evaluable_n": ss.get("evaluable_n"),
                "missing_n": ss.get("missing_n"),
                "n_per_group": ss.get("n_per_group"),
                "n_pairs": ss.get("n_blocks"),
                "excluded_incomplete_pairs": ss.get("excluded_incomplete_blocks"),
            },
            parameters={
                "ci_level": eff["ci_level"],
                "ci_method": eff["ci_method"],
                **eff["parameters"],
            },
            omnibus={
                "method": eff["effect_size_name"],
                "statistic": None,
                "df": None,
                "df_denom": None,
                "p_raw": None,
                "effect_size": eff["effect_size"],
                "effect_size_name": eff["effect_size_name"],
                "ci_lower": eff["ci_lower"],
                "ci_upper": eff["ci_upper"],
            },
            warnings=eff["warnings"],
            generated_by="scifig.stats.effects.estimate_effect",
        )

    valid = sorted(list(_PAIRWISE_EFFECT_DISPATCH) + list(_OMNIBUS_EFFECT_DISPATCH))
    raise ValueError(f"Unsupported effect size method {method!r}; expected one of {valid}")
