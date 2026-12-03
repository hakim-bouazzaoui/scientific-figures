"""Agreement & inter-rater reliability statistical engine (Feature #33).

Provides Bland–Altman method-comparison statistics, Cohen's kappa (unweighted,
linear, and quadratic weighted), and all six explicit Shrout & Fleiss (1979)
Table 2 intraclass correlation coefficients (``ICC(1,1)``, ``ICC(2,1)``,
``ICC(3,1)``, ``ICC(1,k)``, ``ICC(2,k)``, ``ICC(3,k)``) with exact ANOVA mean
squares and F-based confidence intervals.

All optional statistical dependencies (``scipy``, ``statsmodels``) are loaded
strictly lazily inside function bodies.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from ._common import (
    _is_missing_label,
    _materialize_1d,
    _parse_numeric_element,
    build_stats_result,
    clamp_bounds,
    clamp_p,
    clean_paired_numeric_arrays,
    engine_info,
    finite_or_none,
    get_scipy_stats,
    to_python_float,
    to_python_int,
    validate_ci_level,
    validate_domain_context,
)
from .schema import require_stats_dep

VALID_ICC_MODELS: tuple[str, ...] = (
    "ICC(1,1)",
    "ICC(2,1)",
    "ICC(3,1)",
    "ICC(1,k)",
    "ICC(2,k)",
    "ICC(3,k)",
)
_ICC_MODEL_LOOKUP: dict[str, str] = {m.casefold(): m for m in VALID_ICC_MODELS}

VALID_KAPPA_WEIGHTS: frozenset[str] = frozenset({"unweighted", "linear", "quadratic"})


def _normalize_kappa_weighting(weights: str | None, weighting: str | None) -> tuple[str, str | None]:
    """Resolve weights/weighting aliases to (canonical_label, statsmodels_wt_arg)."""

    def _canonical(val: Any) -> str:
        if val is None:
            return "unweighted"
        if not isinstance(val, str):
            raise TypeError(f"weights must be a string or None, got {type(val).__name__}")
        tok = val.strip().casefold()
        if tok in {"", "none", "unweighted"}:
            return "unweighted"
        if tok in {"linear", "quadratic"}:
            return tok
        raise ValueError(
            f"Unsupported kappa weighting {val!r}; expected one of "
            f"{sorted(VALID_KAPPA_WEIGHTS)}"
        )

    if weights is not None and weighting is not None:
        c1, c2 = _canonical(weights), _canonical(weighting)
        if c1 != c2:
            raise ValueError(
                f"Conflicting kappa weighting arguments: weights={weights!r}, weighting={weighting!r}"
            )
        canon = c1
    else:
        canon = _canonical(weighting if weighting is not None else weights)

    sm_wt = None if canon == "unweighted" else canon
    return canon, sm_wt


def _normalize_icc_model(model: str | None, icc_model: str | None) -> str:
    """Validate and canonicalize an explicit Shrout & Fleiss (1979) ICC model."""

    valid_list = ", ".join(VALID_ICC_MODELS)
    if model is not None and icc_model is not None:
        m1 = str(model).strip().casefold()
        m2 = str(icc_model).strip().casefold()
        if m1 != m2:
            raise ValueError(
                f"Conflicting ICC model arguments: model={model!r}, icc_model={icc_model!r}"
            )
    chosen = icc_model if icc_model is not None else model
    if chosen is None or (isinstance(chosen, str) and not chosen.strip()):
        raise ValueError(
            "ICC requires an explicit Shrout & Fleiss (1979) model specification; "
            f"choose one of: {valid_list}"
        )
    if not isinstance(chosen, str):
        raise TypeError(
            f"ICC model must be a string naming one of ({valid_list}), got {type(chosen).__name__}"
        )
    key = chosen.strip().replace(" ", "").casefold()
    if key not in _ICC_MODEL_LOOKUP:
        raise ValueError(
            f"Unsupported ICC model {chosen!r}; valid Shrout & Fleiss (1979) models are: {valid_list}"
        )
    return _ICC_MODEL_LOOKUP[key]


def bland_altman(
    x: Sequence[Any],
    y: Sequence[Any],
    *,
    percent_diff: bool = False,
    ci_level: float = 0.95,
    loa_multiplier: float = 1.96,
    analysis_id: str = "bland_altman",
    experimental_unit: str | None = None,
    domain_context: str | None = "clinical",
    source_file: str | Path | None = None,
) -> dict[str, Any]:
    """Compute Bland–Altman method-comparison bias, LoA, 95% CIs, and proportional bias."""

    level = validate_ci_level(ci_level)
    loa_k = to_python_float(loa_multiplier, name="loa_multiplier")
    if loa_k <= 0.0:
        raise ValueError(f"loa_multiplier must be positive, got {loa_k}")
    domain_ctx = validate_domain_context(domain_context)

    scipy_mod = require_stats_dep("scipy")
    st = get_scipy_stats()

    xc, yc, total_pairs, excluded = clean_paired_numeric_arrays(x, y, name_x="x", name_y="y")
    n = int(xc.size)
    if n < 2:
        raise ValueError(f"Bland–Altman analysis requires at least 2 complete pairs, got {n}")

    warnings_list: list[str] = []
    if excluded > 0:
        warnings_list.append(
            f"Excluded {excluded} incomplete pair(s) with missing values from Bland–Altman analysis."
        )

    means = 0.5 * (xc + yc)
    if percent_diff:
        if np.any(np.isclose(means, 0.0, atol=1e-15)):
            raise ValueError(
                "Cannot compute percent difference when one or more pair means equal zero"
            )
        diffs = 100.0 * (xc - yc) / means
    else:
        diffs = xc - yc

    bias = to_python_float(np.mean(diffs), name="bias")
    sd_diff = max(0.0, to_python_float(np.std(diffs, ddof=1), name="sd_diff"))
    loa_lower = to_python_float(bias - loa_k * sd_diff, name="loa_lower")
    loa_upper = to_python_float(bias + loa_k * sd_diff, name="loa_upper")

    t_crit = float(st.t.ppf(1.0 - (1.0 - level) / 2.0, df=n - 1))
    se_bias = sd_diff / math.sqrt(n)
    se_loa = sd_diff * math.sqrt((1.0 / n) + (loa_k * loa_k) / (2.0 * (n - 1)))

    bias_lo, bias_hi = clamp_bounds(bias - t_crit * se_bias, bias + t_crit * se_bias)
    loa_lo_ci_l, loa_lo_ci_u = clamp_bounds(loa_lower - t_crit * se_loa, loa_lower + t_crit * se_loa)
    loa_hi_ci_l, loa_hi_ci_u = clamp_bounds(loa_upper - t_crit * se_loa, loa_upper + t_crit * se_loa)

    prop_slope: float | None = None
    prop_p: float | None = None
    if n >= 3 and float(np.std(means)) > 0.0 and sd_diff > 0.0:
        lr = st.linregress(means, diffs)
        prop_slope = finite_or_none(lr.slope, label="proportional_bias_slope", warnings_list=warnings_list)
        prop_p = clamp_p(lr.pvalue)
    elif n < 3:
        warnings_list.append("Proportional bias regression requires n >= 3 pairs; recorded as null.")
    else:
        warnings_list.append("Zero variance in pair means or differences; proportional bias recorded as null.")

    return build_stats_result(
        analysis_id=analysis_id,
        method="bland_altman",
        engine=engine_info("scipy", scipy_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": True,
            "replicate_structure": "repeated_measures",
            "groups": ["x", "y"],
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": int(total_pairs),
            "evaluable_n": n,
            "missing_n": int(excluded),
            "excluded_n": 0,
            "n_pairs": n,
            "excluded_incomplete_pairs": int(excluded),
        },
        parameters={
            "percent_diff": bool(percent_diff),
            "ci_level": level,
            "loa_multiplier": loa_k,
        },
        agreement={
            "method": "bland_altman",
            "bias": bias,
            "sd_diff": sd_diff,
            "loa_lower": loa_lower,
            "loa_upper": loa_upper,
            "bias_ci": [bias_lo, bias_hi],
            "loa_lower_ci": [loa_lo_ci_l, loa_lo_ci_u],
            "loa_upper_ci": [loa_hi_ci_l, loa_hi_ci_u],
            "proportional_bias_slope": prop_slope,
            "proportional_bias_p": prop_p,
            "percent_diff": bool(percent_diff),
            "loa_multiplier": loa_k,
            "se_bias": to_python_float(se_bias, name="se_bias"),
            "se_loa": to_python_float(se_loa, name="se_loa"),
        },
        warnings=warnings_list,
        generated_by="scifig.stats.agreement.bland_altman",
        source_file=source_file,
    )


def _sort_categories(raw_cats: set[str]) -> list[str]:
    """Deterministic ordering: numeric if all labels parse as finite numbers, else lexicographic."""

    parsed: list[tuple[float, str]] = []
    all_num = True
    for c in raw_cats:
        try:
            fv = float(c)
            if not math.isfinite(fv):
                all_num = False
                break
            parsed.append((fv, c))
        except ValueError:
            all_num = False
            break
    if all_num:
        parsed.sort(key=lambda pair: (pair[0], pair[1]))
        return [c for _, c in parsed]
    return sorted(raw_cats)


def _normalize_label(item: Any) -> str:
    if isinstance(item, (bool, np.bool_)):
        return "1" if bool(item) else "0"
    if isinstance(item, (int, np.integer)):
        return str(int(item))
    if isinstance(item, (float, np.floating)):
        fv = float(item)
        if fv.is_integer():
            return str(int(fv))
        return str(fv)
    return str(item).strip()


def cohens_kappa(
    rater1: Any,
    rater2: Any = None,
    *,
    weights: str | None = None,
    weighting: str | None = None,
    categories: Sequence[Any] | None = None,
    ci_level: float = 0.95,
    analysis_id: str = "cohens_kappa",
    experimental_unit: str | None = None,
    domain_context: str | None = "clinical",
    source_file: str | Path | None = None,
) -> dict[str, Any]:
    """Compute Cohen's kappa (unweighted, linear, or quadratic weighted) with CI.

    Accepts either two equal-length 1D rater sequences ``(rater1, rater2)`` or a
    square 2D confusion matrix as ``rater1`` (with ``rater2=None``).
    """

    level = validate_ci_level(ci_level)
    canon_weight, sm_wt = _normalize_kappa_weighting(weights, weighting)
    domain_ctx = validate_domain_context(domain_context)

    sm_mod = require_stats_dep("statsmodels")
    inter_rater = require_stats_dep("statsmodels.stats.inter_rater")
    st = get_scipy_stats()

    warnings_list: list[str] = []

    if rater2 is None:
        mat_arr = np.asarray(rater1, dtype=object)
        if mat_arr.ndim != 2 or mat_arr.shape[0] != mat_arr.shape[1]:
            raise ValueError(
                "When rater2 is None, rater1 must be a square 2D confusion matrix"
            )
        k_cat = int(mat_arr.shape[0])
        if k_cat < 2:
            raise ValueError(f"Confusion matrix must be at least 2x2, got {mat_arr.shape}")
        conf = np.zeros((k_cat, k_cat), dtype=np.int64)
        for i in range(k_cat):
            for j in range(k_cat):
                val = to_python_int(mat_arr[i, j], name=f"confusion_matrix[{i},{j}]")
                if val < 0:
                    raise ValueError(f"Confusion matrix counts must be non-negative, got {val}")
                conf[i, j] = val
        total_n = int(np.sum(conf))
        if total_n < 1:
            raise ValueError("Confusion matrix must have at least 1 observation")
        evaluable_n = total_n
        excluded = 0
        if categories is not None:
            cats = [_normalize_label(c) for c in categories]
            if len(cats) != k_cat:
                raise ValueError(
                    f"categories length ({len(cats)}) must match matrix dimension ({k_cat})"
                )
        else:
            cats = [str(i) for i in range(k_cat)]
    else:
        r1_raw = _materialize_1d(rater1, name="rater1")
        r2_raw = _materialize_1d(rater2, name="rater2")
        if len(r1_raw) != len(r2_raw):
            raise ValueError(
                f"rater1 (len={len(r1_raw)}) and rater2 (len={len(r2_raw)}) must have equal length"
            )
        total_n = len(r1_raw)
        if total_n == 0:
            raise ValueError("Rater sequences must not be empty")

        pairs_clean: list[tuple[str, str]] = []
        excluded = 0
        for a, b in zip(r1_raw, r2_raw):
            if _is_missing_label(a) or _is_missing_label(b):
                excluded += 1
                continue
            pairs_clean.append((_normalize_label(a), _normalize_label(b)))

        evaluable_n = len(pairs_clean)
        if evaluable_n < 1:
            raise ValueError("No complete paired ratings remain after excluding missing values")
        if excluded > 0:
            warnings_list.append(
                f"Excluded {excluded} incomplete rating pair(s) with missing values."
            )

        observed_cats = {a for a, _ in pairs_clean} | {b for _, b in pairs_clean}
        if categories is not None:
            cats = [_normalize_label(c) for c in categories]
            if len(set(cats)) != len(cats):
                raise ValueError(f"Duplicate entries in categories: {cats}")
            unseen = observed_cats - set(cats)
            if unseen:
                raise ValueError(f"Observed category label(s) not in categories: {sorted(unseen)}")
        else:
            cats = _sort_categories(observed_cats)

        if len(cats) < 2:
            raise ValueError(
                f"Cohen's kappa requires at least 2 distinct categories, got {len(cats)}"
            )

        cat_idx = {c: idx for idx, c in enumerate(cats)}
        conf = np.zeros((len(cats), len(cats)), dtype=np.int64)
        for a, b in pairs_clean:
            conf[cat_idx[a], cat_idx[b]] += 1

    res = inter_rater.cohens_kappa(conf, wt=sm_wt, return_results=True)
    kappa_val = finite_or_none(res.kappa, label="kappa", warnings_list=warnings_list)
    se_val = finite_or_none(getattr(res, "std_kappa", None), label="se", warnings_list=warnings_list)
    if kappa_val is None:
        raise ValueError(
            "Cohen's kappa is undefined (e.g., expected agreement equals 1.0 due to degenerate marginals)"
        )

    ci_lo: float | None = None
    ci_hi: float | None = None
    if se_val is not None:
        z_crit = float(st.norm.ppf(1.0 - (1.0 - level) / 2.0))
        ci_lo, ci_hi = clamp_bounds(
            kappa_val - z_crit * se_val,
            kappa_val + z_crit * se_val,
            lower_limit=-1.0,
            upper_limit=1.0,
        )

    return build_stats_result(
        analysis_id=analysis_id,
        method="cohens_kappa",
        engine=engine_info("statsmodels", sm_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": True,
            "replicate_structure": "repeated_measures",
            "groups": ["rater1", "rater2"],
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": int(total_n),
            "evaluable_n": int(evaluable_n),
            "missing_n": int(excluded),
            "excluded_n": 0,
            "n_pairs": int(evaluable_n),
            "excluded_incomplete_pairs": int(excluded),
        },
        parameters={
            "weights": canon_weight,
            "ci_level": level,
            "categories": cats,
        },
        agreement={
            "method": "cohens_kappa",
            "kappa": kappa_val,
            "se": se_val,
            "weighting": canon_weight,
            "ci_lower": ci_lo,
            "ci_upper": ci_hi,
            "categories": cats,
            "confusion_matrix": conf.tolist(),
        },
        warnings=warnings_list,
        generated_by="scifig.stats.agreement.cohens_kappa",
        source_file=source_file,
    )


def _clean_ratings_matrix(ratings: Any) -> tuple[np.ndarray, int, int]:
    """Validate and convert an (n_targets x k_raters) ratings table into a finite float64 2D array."""

    if hasattr(ratings, "to_numpy") and hasattr(ratings, "columns"):
        raw_rows = ratings.to_numpy(dtype=object).tolist()
    elif isinstance(ratings, np.ndarray):
        if ratings.ndim != 2:
            raise ValueError(f"ratings must be a 2D (targets x raters) matrix, got shape {ratings.shape}")
        raw_rows = ratings.tolist()
    elif isinstance(ratings, Sequence) and not isinstance(ratings, (str, bytes, bytearray)):
        raw_rows = list(ratings)
    else:
        raise TypeError(f"ratings must be a 2D array or sequence of rows, got {type(ratings).__name__}")

    if not raw_rows:
        raise ValueError("ratings matrix must not be empty")

    total_targets = len(raw_rows)
    row_lengths: set[int] = set()
    parsed_rows: list[list[float]] = []
    excluded_targets = 0

    for row_idx, row in enumerate(raw_rows):
        if isinstance(row, (str, bytes, bytearray)) or not isinstance(row, (Sequence, np.ndarray)):
            raise ValueError(f"ratings row {row_idx} must be a 1D sequence of rater scores")
        elems = row.tolist() if isinstance(row, np.ndarray) else list(row)
        row_lengths.add(len(elems))
        if len(row_lengths) > 1:
            raise ValueError("ratings matrix must be rectangular (all target rows must have equal length)")
        parsed_row: list[float | None] = [
            _parse_numeric_element(item, name=f"ratings[{row_idx},{col_idx}]")
            for col_idx, item in enumerate(elems)
        ]
        if any(v is None for v in parsed_row):
            excluded_targets += 1
            continue
        parsed_rows.append([float(v) for v in parsed_row if v is not None])

    k_raters = next(iter(row_lengths)) if row_lengths else 0
    if k_raters < 2:
        raise ValueError(f"ICC requires at least 2 raters (columns), got {k_raters}")
    if len(parsed_rows) < 2:
        raise ValueError(
            f"ICC requires at least 2 complete targets (rows), got {len(parsed_rows)}"
        )

    return np.asarray(parsed_rows, dtype=np.float64), total_targets, excluded_targets


def icc(
    ratings: Any,
    *,
    model: str | None = None,
    icc_model: str | None = None,
    ci_level: float = 0.95,
    analysis_id: str = "icc",
    experimental_unit: str | None = None,
    domain_context: str | None = "clinical",
    source_file: str | Path | None = None,
) -> dict[str, Any]:
    """Compute an explicit Shrout & Fleiss (1979) Table 2 Intraclass Correlation Coefficient.

    The ``model`` argument is **mandatory** (never silently defaulted) and must
    be one of: ``ICC(1,1)``, ``ICC(2,1)``, ``ICC(3,1)``, ``ICC(1,k)``,
    ``ICC(2,k)``, ``ICC(3,k)``.
    """

    chosen_model = _normalize_icc_model(model, icc_model)
    level = validate_ci_level(ci_level)
    domain_ctx = validate_domain_context(domain_context)

    scipy_mod = require_stats_dep("scipy")
    st = get_scipy_stats()

    mat, total_targets, excluded_targets = _clean_ratings_matrix(ratings)
    n, k = mat.shape
    alpha = 1.0 - level

    warnings_list: list[str] = []
    if excluded_targets > 0:
        warnings_list.append(
            f"Excluded {excluded_targets} target row(s) with missing ratings for complete-case ANOVA ICC."
        )

    # Exact ANOVA decomposition (Shrout & Fleiss 1979, Table 2)
    grand_mean = float(np.mean(mat))
    target_means = np.mean(mat, axis=1, keepdims=True)
    rater_means = np.mean(mat, axis=0, keepdims=True)

    ss_between = float(k * np.sum((target_means - grand_mean) ** 2))
    ss_judges = float(n * np.sum((rater_means - grand_mean) ** 2))
    ss_within = float(np.sum((mat - target_means) ** 2))
    ss_error = max(0.0, float(ss_within - ss_judges))

    df_b = n - 1
    df_j = k - 1
    df_w = n * (k - 1)
    df_e = (n - 1) * (k - 1)

    bms = ss_between / df_b
    jms = ss_judges / df_j
    wms = ss_within / df_w
    ems = ss_error / df_e

    if bms == 0.0 and wms == 0.0:
        raise ValueError("ICC is undefined when all ratings are identical (zero total variance)")

    f_stat: float | None = None
    p_raw: float | None = None
    ci_lo: float | None = None
    ci_hi: float | None = None

    if chosen_model in {"ICC(1,1)", "ICC(1,k)"}:
        df1 = float(df_b)
        df2 = float(df_w)
        if chosen_model == "ICC(1,1)":
            denom = bms + (k - 1) * wms
            if denom == 0.0:
                raise ValueError("ICC(1,1) denominator is zero")
            icc_val = (bms - wms) / denom
        else:
            if bms == 0.0:
                raise ValueError("ICC(1,k) is undefined when between-target mean square (BMS) is zero")
            icc_val = (bms - wms) / bms

        if wms > 0.0:
            f_obs = bms / wms
            f_stat = finite_or_none(f_obs)
            p_raw = clamp_p(st.f.sf(f_obs, df1, df2))
            f_crit_lo = float(st.f.ppf(1.0 - alpha / 2.0, df1, df2))
            f_crit_hi = float(st.f.ppf(1.0 - alpha / 2.0, df2, df1))
            f_l = f_obs / f_crit_lo
            f_u = f_obs * f_crit_hi
            if chosen_model == "ICC(1,1)":
                lo_raw = (f_l - 1.0) / (f_l + k - 1.0)
                hi_raw = (f_u - 1.0) / (f_u + k - 1.0)
            else:
                lo_raw = 1.0 - 1.0 / f_l if f_l > 0.0 else None
                hi_raw = 1.0 - 1.0 / f_u if f_u > 0.0 else None
            ci_lo, ci_hi = clamp_bounds(lo_raw, hi_raw, upper_limit=1.0)
        else:
            p_raw = 0.0
            ci_lo, ci_hi = 1.0, 1.0
            warnings_list.append("Within-target mean square (WMS) is zero; F-statistic is infinite.")

    elif chosen_model in {"ICC(3,1)", "ICC(3,k)"}:
        df1 = float(df_b)
        df2 = float(df_e)
        if chosen_model == "ICC(3,1)":
            denom = bms + (k - 1) * ems
            if denom == 0.0:
                raise ValueError("ICC(3,1) denominator is zero")
            icc_val = (bms - ems) / denom
        else:
            if bms == 0.0:
                raise ValueError("ICC(3,k) is undefined when between-target mean square (BMS) is zero")
            icc_val = (bms - ems) / bms

        if ems > 0.0:
            f_obs = bms / ems
            f_stat = finite_or_none(f_obs)
            p_raw = clamp_p(st.f.sf(f_obs, df1, df2))
            f_crit_lo = float(st.f.ppf(1.0 - alpha / 2.0, df1, df2))
            f_crit_hi = float(st.f.ppf(1.0 - alpha / 2.0, df2, df1))
            f_l = f_obs / f_crit_lo
            f_u = f_obs * f_crit_hi
            if chosen_model == "ICC(3,1)":
                lo_raw = (f_l - 1.0) / (f_l + k - 1.0)
                hi_raw = (f_u - 1.0) / (f_u + k - 1.0)
            else:
                lo_raw = 1.0 - 1.0 / f_l if f_l > 0.0 else None
                hi_raw = 1.0 - 1.0 / f_u if f_u > 0.0 else None
            ci_lo, ci_hi = clamp_bounds(lo_raw, hi_raw, upper_limit=1.0)
        else:
            p_raw = 0.0
            ci_lo, ci_hi = 1.0, 1.0
            warnings_list.append("Residual error mean square (EMS) is zero; F-statistic is infinite.")

    else:
        # ICC(2,1) and ICC(2,k): two-way random absolute agreement (Fleiss & Shrout 1978 / McGraw & Wong 1996)
        df1 = float(df_b)
        df2 = float(df_e)
        icc_val: float | None
        if chosen_model == "ICC(2,1)":
            denom = bms + (k - 1) * ems + (k / n) * (jms - ems)
            if denom <= 0.0:
                icc_val = None
                warnings_list.append(
                    "ICC(2,1) denominator BMS + (k-1)*EMS + (k/n)*(JMS-EMS) <= 0; ICC(2,1) is undefined."
                )
            else:
                icc_val = (bms - ems) / denom
        else:
            denom = bms + (jms - ems) / n
            if denom <= 0.0:
                icc_val = None
                warnings_list.append(
                    "ICC(2,k) denominator BMS + (JMS-EMS)/n <= 0 (between-target variance negligible relative to residual error); ICC(2,k) is undefined."
                )
            else:
                icc_val = (bms - ems) / denom

        if ems > 0.0:
            f_obs = bms / ems
            f_stat = finite_or_none(f_obs)
            p_raw = clamp_p(st.f.sf(f_obs, df1, df2))
            if icc_val is not None:
                if chosen_model == "ICC(2,1)":
                    r = icc_val
                    if abs(1.0 - r) > 1e-12:
                        a = (k * r) / (n * (1.0 - r))
                        b = 1.0 + (k * r * (n - 1.0)) / (n * (1.0 - r))
                        v_num = (a * jms + b * ems) ** 2
                        v_den = ((a * jms) ** 2) / df_j + ((b * ems) ** 2) / df_e
                        v_df = v_num / v_den if v_den > 0.0 else float("nan")
                        if math.isfinite(v_df) and v_df >= 1.0:
                            f_star_lo = float(st.f.ppf(1.0 - alpha / 2.0, df_b, v_df))
                            f_star_hi = float(st.f.ppf(1.0 - alpha / 2.0, v_df, df_b))
                            lo_den = f_star_lo * (k * jms + (k * n - k - n) * ems) + n * bms
                            hi_den = k * jms + (k * n - k - n) * ems + n * f_star_hi * bms
                            lo_raw = (n * (bms - f_star_lo * ems)) / lo_den if abs(lo_den) > 1e-15 else None
                            hi_raw = (n * (f_star_hi * bms - ems)) / hi_den if abs(hi_den) > 1e-15 else None
                            ci_lo, ci_hi = clamp_bounds(lo_raw, hi_raw, upper_limit=1.0)
                        else:
                            warnings_list.append(
                                "Satterthwaite degrees of freedom for ICC(2,1) CI broke down (< 1.0, typically when ICC < 0 with large rater variance); CI omitted (null)."
                            )
                else:
                    r_k = icc_val
                    if abs(1.0 - r_k) > 1e-12:
                        c = r_k / (n * (1.0 - r_k))
                        d = 1.0 + (r_k * (n - 1.0)) / (n * (1.0 - r_k))
                        v_num = (c * jms + d * ems) ** 2
                        v_den = ((c * jms) ** 2) / df_j + ((d * ems) ** 2) / df_e
                        v_df = v_num / v_den if v_den > 0.0 else float("nan")
                        if math.isfinite(v_df) and v_df >= 1.0:
                            f_star_lo = float(st.f.ppf(1.0 - alpha / 2.0, df_b, v_df))
                            f_star_hi = float(st.f.ppf(1.0 - alpha / 2.0, v_df, df_b))
                            lo_den = f_star_lo * (jms - ems) + n * bms
                            hi_den = (jms - ems) + n * f_star_hi * bms
                            lo_raw = (n * (bms - f_star_lo * ems)) / lo_den if abs(lo_den) > 1e-15 else None
                            hi_raw = (n * (f_star_hi * bms - ems)) / hi_den if abs(hi_den) > 1e-15 else None
                            ci_lo, ci_hi = clamp_bounds(lo_raw, hi_raw, upper_limit=1.0)
                        else:
                            warnings_list.append(
                                "Satterthwaite degrees of freedom for ICC(2,k) CI broke down (< 1.0, typically when ICC < 0 with large rater variance); CI omitted (null)."
                            )

                if (
                    ci_lo is not None
                    and ci_hi is not None
                    and not (ci_lo - 1e-12 <= icc_val <= ci_hi + 1e-12)
                ):
                    ci_lo, ci_hi = None, None
                    warnings_list.append(
                        f"Satterthwaite CI approximation for {chosen_model} failed to bracket the point estimate (ICC={icc_val:.4g}); CI omitted (null)."
                    )
        else:
            p_raw = 0.0
            warnings_list.append("Residual error mean square (EMS) is zero; F-statistic is infinite.")

    icc_clean = None if icc_val is None else to_python_float(icc_val, name="icc")

    return build_stats_result(
        analysis_id=analysis_id,
        method="icc",
        engine=engine_info("scipy", scipy_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": True,
            "replicate_structure": "repeated_measures",
            "groups": [f"rater_{j + 1}" for j in range(k)],
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": int(total_targets),
            "evaluable_n": int(n),
            "missing_n": int(excluded_targets),
            "excluded_n": 0,
            "n_targets": int(n),
            "k_raters": int(k),
        },
        parameters={
            "icc_model": chosen_model,
            "ci_level": level,
        },
        omnibus={
            "method": chosen_model,
            "statistic": f_stat,
            "df": df1,
            "df_denom": df2,
            "p_raw": p_raw,
            "effect_size": icc_clean,
            "effect_size_name": chosen_model,
            "ci_lower": ci_lo,
            "ci_upper": ci_hi,
        },
        agreement={
            "method": "icc",
            "icc_model": chosen_model,
            "icc": icc_clean,
            "f_statistic": f_stat,
            "df1": df1,
            "df2": df2,
            "p_raw": p_raw,
            "ci_lower": ci_lo,
            "ci_upper": ci_hi,
            "bms": to_python_float(bms, name="bms"),
            "wms": to_python_float(wms, name="wms"),
            "jms": to_python_float(jms, name="jms"),
            "ems": to_python_float(ems, name="ems"),
            "n_targets": int(n),
            "k_raters": int(k),
        },
        warnings=warnings_list,
        generated_by="scifig.stats.agreement.icc",
        source_file=source_file,
    )


# Convenient aliases for callers expecting alternate names
cohen_kappa = cohens_kappa
kappa = cohens_kappa
compute_kappa = cohens_kappa
compute_icc = icc

__all__ = [
    "VALID_ICC_MODELS",
    "VALID_KAPPA_WEIGHTS",
    "bland_altman",
    "cohen_kappa",
    "cohens_kappa",
    "compute_icc",
    "compute_kappa",
    "icc",
    "kappa",
]
