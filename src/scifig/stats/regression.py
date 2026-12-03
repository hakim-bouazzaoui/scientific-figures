"""Linear (OLS) and logistic regression plus LMM/GLMM external stats.json guidance (Feature #18).

Per project policy (User Decision #1), linear and generalized linear mixed models
(LMM/GLMM) are NOT fitted internally in Python. Instead, callers fit them in
established R engines (``lme4``, ``lmerTest``, ``glmmTMB``, ``nlme``) and import
validated results via ``stats.json`` (``import_external_stats`` /
``load_stats_result`` / ``scifig stats validate``).

All optional statistical dependencies (``scipy``, ``statsmodels``) are imported
lazily inside function bodies.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Mapping, Sequence
from typing import Any, NoReturn

import numpy as np

from ._common import (
    _is_missing_scalar,
    build_stats_result,
    clamp_bounds,
    clamp_p,
    engine_info,
    finite_or_none,
    get_scipy_special,
    get_scipy_stats,
    get_statsmodels_api,
    get_statsmodels_stattools,
    to_python_float,
    to_python_int,
    validate_ci_level,
    validate_domain_context,
    validate_group_name,
)
from .schema import require_stats_dep

VALID_COV_TYPES: frozenset[str] = frozenset({"nonrobust", "HC0", "HC1", "HC2", "HC3"})
_MIXED_MODEL_ALIASES: frozenset[str] = frozenset({"lmm", "glmm", "mixed", "lmer", "glmer", "mixedlm"})


class MixedModelImportRequiredError(ValueError):
    """Raised when a mixed-effects model (LMM/GLMM) is requested internally instead of imported via stats.json."""


def reject_mixed_model(model_type: str = "lmm", *, formula: str | None = None) -> NoReturn:
    """Reject internal LMM/GLMM fitting and guide callers to R + validated stats.json import."""

    formula_note = f" (formula={formula!r})" if formula else ""
    raise MixedModelImportRequiredError(
        f"Mixed-effects model {model_type!r}{formula_note} is intentionally not fitted internally by scifig. "
        "Fit your LMM/GLMM using a dedicated R engine such as lme4 (lmer/glmer), lmerTest, glmmTMB, or nlme, "
        "export results conforming to schemas/stats-result.schema.json (with engine.name='R' and "
        "model.model_type='lmm' or 'glmm'), and ingest them via scifig.stats.import_external_stats(...), "
        "scifig.stats.load_stats_result(...), or `scifig stats validate <stats.json> --import-external`."
    )


def _safe_exp(value: float | None, *, label: str, warnings_list: list[str]) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    if value > 709.0:
        warnings_list.append(
            f"Exponentiating {label} ({value:.2f}) overflows float64 (possible separation); recorded as null."
        )
        return None
    if value < -745.0:
        return 0.0
    out = math.exp(value)
    return out if math.isfinite(out) else None


def _parse_xy_regression(
    x: Any,
    y: Any,
    *,
    feature_names: Sequence[str] | None = None,
    binary_y: bool = False,
) -> tuple[np.ndarray, np.ndarray, list[str], int, int]:
    """Parse predictor matrix X (n, k) and response y (n,) with complete-case NA filtering."""

    if isinstance(y, (str, bytes, bytearray)):
        raise TypeError("y must be a 1D sequence")
    y_list = list(y)
    n_total = len(y_list)
    if n_total == 0:
        raise ValueError("Regression inputs are empty")

    if isinstance(x, Mapping):
        if not x:
            raise ValueError("Predictor mapping x is empty")
        names = [validate_group_name(k) for k in x]
        if len(set(names)) != len(names):
            raise ValueError(f"Duplicate predictor name(s) in x after stripping whitespace: {names}")
        cols_raw = [list(v) for v in x.values()]
        if any(len(c) != n_total for c in cols_raw):
            raise ValueError("All predictor columns in x must have the same length as y")
        x_rows = [[cols_raw[j][i] for j in range(len(names))] for i in range(n_total)]
    else:
        if isinstance(x, (str, bytes, bytearray)):
            raise TypeError("x must be a 1D/2D numeric array or mapping")
        x_arr_obj = np.asarray(x, dtype=object)
        if x_arr_obj.ndim == 1:
            if x_arr_obj.shape[0] != n_total:
                raise ValueError(f"x length ({x_arr_obj.shape[0]}) must match y length ({n_total})")
            x_rows = [[val] for val in x_arr_obj.tolist()]
            k = 1
        elif x_arr_obj.ndim == 2:
            if x_arr_obj.shape[0] != n_total:
                raise ValueError(f"x row count ({x_arr_obj.shape[0]}) must match y length ({n_total})")
            k = int(x_arr_obj.shape[1])
            if k < 1:
                raise ValueError("x must have at least 1 predictor column")
            x_rows = x_arr_obj.tolist()
        else:
            raise ValueError(f"x must be 1D or 2D, got {x_arr_obj.ndim}D")
        if feature_names is not None:
            if isinstance(feature_names, (str, bytes, bytearray)):
                raise TypeError(
                    f"feature_names must be a sequence of predictor names, not {type(feature_names).__name__}"
                )
            names = [validate_group_name(fn) for fn in feature_names]
            if len(names) != k:
                raise ValueError(f"feature_names length ({len(names)}) must match predictor count ({k})")
        else:
            names = ["x"] if k == 1 else [f"x{j + 1}" for j in range(k)]

    if feature_names is not None and isinstance(x, Mapping):
        if isinstance(feature_names, (str, bytes, bytearray)):
            raise TypeError(
                f"feature_names must be a sequence of predictor names, not {type(feature_names).__name__}"
            )
        names = [validate_group_name(fn) for fn in feature_names]
        if len(names) != len(x):
            raise ValueError("feature_names length must match number of predictors in x")

    if len(set(names)) != len(names):
        raise ValueError(f"Duplicate predictor name(s) after stripping whitespace: {names}")

    def _parse_cell(val: Any, allow_bool: bool = False) -> float | None:
        if _is_missing_scalar(val):
            return None
        if isinstance(val, (bool, np.bool_)):
            if allow_bool:
                return 1.0 if bool(val) else 0.0
            raise TypeError("Predictor/continuous outcome values cannot be bool")
        if isinstance(val, str):
            tok = val.strip().casefold()
            if allow_bool:
                if tok in {"1", "1.0", "true", "yes", "event", "positive", "pos", "case"}:
                    return 1.0
                if tok in {"0", "0.0", "false", "no", "censored", "negative", "neg", "control"}:
                    return 0.0
            fv = float(val.strip())
            if math.isnan(fv):
                return None
            if not math.isfinite(fv):
                raise ValueError(f"Non-finite value {val!r} is not allowed in regression inputs")
            return fv
        fv = float(val)
        if math.isnan(fv):
            return None
        if not math.isfinite(fv):
            raise ValueError(f"Non-finite value {val!r} is not allowed in regression inputs")
        return fv

    clean_x: list[list[float]] = []
    clean_y: list[float] = []
    missing_n = 0
    for row_x, raw_y in zip(x_rows, y_list):
        py = _parse_cell(raw_y, allow_bool=binary_y)
        px = [_parse_cell(v, allow_bool=False) for v in row_x]
        if py is None or any(v is None for v in px):
            missing_n += 1
            continue
        clean_x.append([float(v) for v in px])  # type: ignore[arg-type]
        clean_y.append(float(py))

    if not clean_y:
        raise ValueError("No complete finite observations remain for regression")

    return (
        np.asarray(clean_x, dtype=np.float64),
        np.asarray(clean_y, dtype=np.float64),
        names,
        n_total,
        missing_n,
    )


def linear_regression(
    x: Any,
    y: Any,
    *,
    feature_names: Sequence[str] | None = None,
    add_intercept: bool = True,
    ci_level: float = 0.95,
    cov_type: str = "nonrobust",
    analysis_id: str = "linear_regression",
    domain_context: str | None = "experimental",
    experimental_unit: str | None = None,
    n_curve_points: int = 50,
) -> dict[str, Any]:
    """Fit ordinary least squares (OLS) linear regression via statsmodels."""

    level = validate_ci_level(ci_level)
    domain_ctx = validate_domain_context(domain_context)
    if cov_type not in VALID_COV_TYPES:
        raise ValueError(f"Unsupported cov_type {cov_type!r}; expected one of {sorted(VALID_COV_TYPES)}")

    sm = get_statsmodels_api()
    sm_mod = require_stats_dep("statsmodels")
    stattools = get_statsmodels_stattools()
    st = get_scipy_stats()

    X_raw, y_clean, pred_names, total_n, missing_n = _parse_xy_regression(
        x, y, feature_names=feature_names, binary_y=False
    )
    n_obs, k = X_raw.shape
    warnings_list: list[str] = []
    if missing_n > 0:
        warnings_list.append(
            f"Excluded {missing_n} incomplete/non-finite observation(s) (evaluable_n={n_obs}, total_n={total_n})."
        )

    if add_intercept:
        colliding = [name for name in pred_names if name.lower() == "intercept"]
        if colliding:
            raise ValueError(
                f"Predictor name {colliding[0]!r} collides with the synthesized 'intercept' term "
                "(rename the predictor or set add_intercept=False)."
            )
        X_design = np.column_stack([np.ones(n_obs, dtype=np.float64), X_raw])
        term_names = ["intercept", *pred_names]
        formula = "y ~ " + " + ".join(pred_names)
    else:
        X_design = X_raw
        term_names = list(pred_names)
        formula = "y ~ 0 + " + " + ".join(pred_names)

    n_params = X_design.shape[1]
    if n_obs <= n_params:
        raise ValueError(
            f"OLS regression requires evaluable_n ({n_obs}) > number of parameters ({n_params}) so df_resid >= 1."
        )

    rank = int(np.linalg.matrix_rank(X_design))
    if rank < n_params:
        warnings_list.append(
            f"Design matrix is rank-deficient (rank={rank} < {n_params}): predictors are collinear; standard errors and p-values may be unreliable."
        )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        res = sm.OLS(y_clean, X_design).fit(cov_type=cov_type)
        ci_arr = np.asarray(res.conf_int(alpha=1.0 - level), dtype=np.float64)

    for w in caught:
        msg = str(w.message)
        if "singular" in msg.lower() or "rank" in msg.lower():
            note = f"Multicollinearity / singular design matrix warning: {msg}"
            if note not in warnings_list:
                warnings_list.append(note)

    y_var_zero = float(np.ptp(y_clean)) == 0.0
    if y_var_zero:
        warnings_list.append("Outcome y has zero variance; R-squared and F-statistic are undefined (recorded as null).")

    r2 = None if y_var_zero else finite_or_none(res.rsquared)
    adj_r2 = None if y_var_zero else finite_or_none(res.rsquared_adj)
    cond_num = finite_or_none(res.condition_number)
    if cond_num is not None and cond_num > 1e10 and rank == n_params:
        warnings_list.append(
            f"High design matrix condition number ({cond_num:.2e} > 1e10); potential multicollinearity."
        )

    coefficients: list[dict[str, Any]] = []
    for idx, term in enumerate(term_names):
        est = finite_or_none(res.params[idx])
        se = finite_or_none(res.bse[idx])
        tstat = finite_or_none(res.tvalues[idx])
        pval = clamp_p(res.pvalues[idx])
        lo, hi = clamp_bounds(ci_arr[idx, 0], ci_arr[idx, 1])
        coefficients.append(
            {
                "term": term,
                "estimate": est,
                "std_error": se,
                "statistic": tstat,
                "p_raw": pval,
                "p_adjusted": None,
                "ci_lower": lo,
                "ci_upper": hi,
                "odds_ratio": None,
                "hazard_ratio": None,
            }
        )

    # Diagnostics (strictly sanitized; never used as a test-selection gate)
    resid = np.asarray(res.resid, dtype=np.float64)
    ss_resid = float(np.sum(resid ** 2))
    df_resid = int(res.df_resid)
    df_model = finite_or_none(res.df_model)
    rse = finite_or_none(math.sqrt(ss_resid / float(df_resid))) if df_resid > 0 else None

    dw_val = (
        finite_or_none(stattools.durbin_watson(resid))
        if (n_obs >= 2 and ss_resid > 0.0)
        else None
    )
    shapiro_diag: dict[str, float | None] | None = None
    if 3 <= n_obs <= 5000 and float(np.ptp(resid)) > 0.0:
        sw = st.shapiro(resid)
        shapiro_diag = {
            "statistic": finite_or_none(sw.statistic),
            "p_raw": clamp_p(sw.pvalue),
        }
    jb_diag: dict[str, float | None] | None = None
    if n_obs >= 3 and ss_resid > 0.0:
        jb_stat, jb_p, skew, kurt = stattools.jarque_bera(resid)
        jb_diag = {
            "statistic": finite_or_none(jb_stat),
            "p_raw": clamp_p(jb_p),
            "skew": finite_or_none(skew),
            "kurtosis": finite_or_none(kurt),
        }

    # Omnibus F-test
    omnibus: dict[str, Any] | None = None
    if add_intercept and (df_model is not None and df_model >= 1) and not y_var_zero:
        omnibus = {
            "method": "ols_f_test",
            "statistic": finite_or_none(res.fvalue),
            "df": df_model,
            "df_denom": float(df_resid),
            "p_raw": clamp_p(res.f_pvalue),
            "effect_size": r2,
            "effect_size_name": "r_squared",
            "ci_lower": None,
            "ci_upper": None,
        }

    # Fitted curve for 1D simple linear regression
    fitted_curve: list[dict[str, Any]] | None = None
    if k == 1 and n_curve_points >= 2:
        x_min, x_max = float(np.min(X_raw[:, 0])), float(np.max(X_raw[:, 0]))
        x_grid = np.linspace(x_min, x_max, int(n_curve_points))
        X_grid = np.column_stack([np.ones_like(x_grid), x_grid]) if add_intercept else x_grid[:, None]
        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            pred = res.get_prediction(X_grid)
            mean_pred = np.asarray(pred.predicted_mean, dtype=np.float64)
            ci_pred = np.asarray(pred.conf_int(obs=False, alpha=1.0 - level), dtype=np.float64)
        fitted_curve = []
        for xi, yi, lo_i, hi_i in zip(x_grid, mean_pred, ci_pred[:, 0], ci_pred[:, 1]):
            if math.isfinite(float(yi)):
                c_lo, c_hi = clamp_bounds(lo_i, hi_i)
                fitted_curve.append(
                    {
                        "x": to_python_float(xi),
                        "y": to_python_float(yi),
                        "ci_lower": c_lo,
                        "ci_upper": c_hi,
                    }
                )

    return build_stats_result(
        analysis_id=analysis_id,
        method="linear_ols",
        engine=engine_info("statsmodels", sm_mod),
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
            "evaluable_n": int(n_obs),
            "missing_n": int(missing_n),
            "excluded_n": 0,
        },
        parameters={
            "model_type": "linear_ols",
            "add_intercept": bool(add_intercept),
            "ci_level": level,
            "cov_type": cov_type,
            "predictors": pred_names,
            "normality_gate_used": False,
        },
        omnibus=omnibus,
        model={
            "model_type": "linear_ols",
            "formula": formula,
            "converged": True,
            "r_squared": r2,
            "adj_r_squared": adj_r2,
            "pseudo_r_squared": None,
            "concordance": None,
            "ic50": None,
            "ec50": None,
            "log10_ic50": None,
            "pic50": None,
            "hill_slope": None,
            "bottom": None,
            "top": None,
            "coefficients": coefficients,
            "fitted_curve": fitted_curve,
            "diagnostics": {
                "n_obs": int(n_obs),
                "df_model": df_model,
                "df_resid": df_resid,
                "residual_std_error": rse,
                "aic": finite_or_none(res.aic),
                "bic": finite_or_none(res.bic),
                "durbin_watson": dw_val,
                "residual_normality_shapiro": shapiro_diag,
                "residual_normality_note": "Diagnostic only; never used to auto-select statistical tests.",
                "jarque_bera": jb_diag,
                "condition_number": cond_num,
                "design_matrix_rank": rank,
                "cov_type": cov_type,
            },
        },
        warnings=warnings_list,
        generated_by="scifig.stats.regression.linear_regression",
    )


def logistic_regression(
    x: Any,
    y: Any,
    *,
    feature_names: Sequence[str] | None = None,
    add_intercept: bool = True,
    ci_level: float = 0.95,
    maxiter: int = 100,
    method: str = "newton",
    analysis_id: str = "logistic_regression",
    domain_context: str | None = "clinical",
    experimental_unit: str | None = None,
    n_curve_points: int = 50,
) -> dict[str, Any]:
    """Fit binary logistic regression via statsmodels Logit with OR + 95% CI and separation guards."""

    level = validate_ci_level(ci_level)
    maxiter_int = to_python_int(maxiter, name="maxiter")
    if maxiter_int < 1:
        raise ValueError(f"maxiter must be >= 1, got {maxiter_int}")
    domain_ctx = validate_domain_context(domain_context)

    sm = get_statsmodels_api()
    sm_mod = require_stats_dep("statsmodels")
    special = get_scipy_special()
    st = get_scipy_stats()

    X_raw, y_clean, pred_names, total_n, missing_n = _parse_xy_regression(
        x, y, feature_names=feature_names, binary_y=True
    )
    n_obs, k = X_raw.shape
    warnings_list: list[str] = []
    if missing_n > 0:
        warnings_list.append(
            f"Excluded {missing_n} incomplete/non-finite observation(s) (evaluable_n={n_obs}, total_n={total_n})."
        )

    # Strict binary validation: only {0, 1} and both classes present
    unique_y = set(np.unique(y_clean).tolist())
    if not unique_y.issubset({0.0, 1.0}):
        raise ValueError(
            f"Logistic regression requires strictly binary outcome values in {{0, 1}}, got {sorted(unique_y)}"
        )
    if unique_y != {0.0, 1.0}:
        raise ValueError(
            f"Logistic regression requires both classes 0 and 1 to be present in y, got only {sorted(unique_y)}"
        )

    if add_intercept:
        colliding = [name for name in pred_names if name.lower() == "intercept"]
        if colliding:
            raise ValueError(
                f"Predictor name {colliding[0]!r} collides with the synthesized 'intercept' term "
                "(rename the predictor or set add_intercept=False)."
            )
        X_design = np.column_stack([np.ones(n_obs, dtype=np.float64), X_raw])
        term_names = ["intercept", *pred_names]
        formula = "y ~ " + " + ".join(pred_names)
    else:
        X_design = X_raw
        term_names = list(pred_names)
        formula = "y ~ 0 + " + " + ".join(pred_names)

    n_params = X_design.shape[1]
    if n_obs <= n_params:
        raise ValueError(
            f"Logistic regression requires evaluable_n ({n_obs}) > number of parameters ({n_params})."
        )

    events_n = int(np.sum(y_clean == 1.0))
    non_events_n = int(n_obs - events_n)
    perfect_sep = False
    converged = False
    res: Any = None

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            res = sm.Logit(y_clean, X_design).fit(disp=False, maxiter=maxiter_int, method=method)
            converged = bool((res.mle_retvals or {}).get("converged", False))
        except Exception as exc:
            err_name = type(exc).__name__
            if "PerfectSeparation" in err_name or isinstance(exc, np.linalg.LinAlgError):
                perfect_sep = True
                converged = False
                warnings_list.append(
                    f"Logistic regression failed due to separation or singular Hessian ({err_name}: {exc})."
                )
            else:
                raise

    for w in caught:
        cat_name = w.category.__name__
        if "PerfectSeparation" in cat_name:
            perfect_sep = True
        if any(tok in cat_name for tok in ("PerfectSeparation", "Convergence", "HessianInversion")):
            msg = f"{cat_name}: {w.message}"
            if msg not in warnings_list:
                warnings_list.append(msg)

    coefficients: list[dict[str, Any]] = []
    fitted_curve: list[dict[str, Any]] | None = None
    omnibus: dict[str, Any] | None = None
    pseudo_r2: float | None = None
    diagnostics: dict[str, Any] = {
        "n_obs": int(n_obs),
        "df_model": int(k),
        "df_resid": int(n_obs - n_params),
        "events": events_n,
        "non_events": non_events_n,
        "perfect_separation_detected": perfect_sep,
    }

    if res is not None:
        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            ci_arr = np.asarray(res.conf_int(alpha=1.0 - level), dtype=np.float64)
            params = np.asarray(res.params, dtype=np.float64)
            bse = np.asarray(res.bse, dtype=np.float64)
            zvals = np.asarray(res.tvalues, dtype=np.float64)
            pvals = np.asarray(res.pvalues, dtype=np.float64)

        eta_obs = X_design @ params
        max_abs_eta = float(np.max(np.abs(eta_obs))) if bool(np.all(np.isfinite(eta_obs))) else float("inf")

        # Scale- and shift-invariant separation check using standardized slope SEs
        # on non-constant predictor columns (excluding the intercept column).
        slope_start = 1 if add_intercept else 0
        std_bse_vals: list[float] = []
        for col_idx in range(slope_start, X_design.shape[1]):
            col_sd = float(np.std(X_design[:, col_idx], ddof=0))
            if col_sd > 0.0:
                std_bse_vals.append(float(bse[col_idx]) * col_sd)
        max_std_bse = max(std_bse_vals) if std_bse_vals else 0.0
        bse_non_finite = not bool(np.all(np.isfinite(bse)))

        if (
            bse_non_finite
            or max_std_bse > 1e3
            or (max_abs_eta > 25.0 and (not converged or max_std_bse > 50.0))
        ):
            perfect_sep = True
            converged = False
            msg = (
                "Quasi-complete or complete separation detected "
                "(extreme linear predictor or standardized standard errors); marking converged=False."
            )
            if msg not in warnings_list:
                warnings_list.append(msg)

        if perfect_sep:
            converged = False

        if not converged and not any("converg" in w.lower() for w in warnings_list):
            warnings_list.append(
                f"Logistic regression did not converge within maxiter={maxiter_int}."
            )

        for idx, term in enumerate(term_names):
            est = finite_or_none(params[idx])
            se = finite_or_none(bse[idx])
            zstat = finite_or_none(zvals[idx])
            pval = clamp_p(pvals[idx])
            lo, hi = clamp_bounds(ci_arr[idx, 0], ci_arr[idx, 1])
            or_val = _safe_exp(est, label=f"odds_ratio[{term}]", warnings_list=warnings_list)
            or_lo = _safe_exp(lo, label=f"odds_ratio_ci_lower[{term}]", warnings_list=warnings_list)
            or_hi = _safe_exp(hi, label=f"odds_ratio_ci_upper[{term}]", warnings_list=warnings_list)
            or_lo, or_hi = clamp_bounds(or_lo, or_hi, lower_limit=0.0)
            coefficients.append(
                {
                    "term": term,
                    "estimate": est,
                    "std_error": se,
                    "statistic": zstat,
                    "p_raw": pval,
                    "p_adjusted": None,
                    "ci_lower": lo,
                    "ci_upper": hi,
                    "odds_ratio": or_val,
                    "odds_ratio_ci_lower": or_lo,
                    "odds_ratio_ci_upper": or_hi,
                    "hazard_ratio": None,
                }
            )

        pseudo_r2 = finite_or_none(res.prsquared)
        llr = finite_or_none(res.llr)
        llr_p = clamp_p(res.llr_pvalue)
        retvals = res.mle_retvals or {}
        diagnostics.update(
            {
                "df_model": finite_or_none(res.df_model),
                "df_resid": int(res.df_resid),
                "llf": finite_or_none(res.llf),
                "llnull": finite_or_none(res.llnull),
                "llr": llr,
                "llr_pvalue": llr_p,
                "aic": finite_or_none(res.aic),
                "bic": finite_or_none(res.bic),
                "iterations": int(retvals["iterations"]) if "iterations" in retvals else None,
                "warnflag": int(retvals["warnflag"]) if "warnflag" in retvals else None,
                "perfect_separation_detected": perfect_sep,
            }
        )
        omnibus = {
            "method": "likelihood_ratio_test",
            "statistic": llr,
            "df": finite_or_none(res.df_model),
            "df_denom": None,
            "p_raw": llr_p,
            "effect_size": pseudo_r2,
            "effect_size_name": "mcfadden_pseudo_r_squared",
            "ci_lower": None,
            "ci_upper": None,
        }

        if k == 1 and converged and n_curve_points >= 2 and np.all(np.isfinite(params)):
            x_min, x_max = float(np.min(X_raw[:, 0])), float(np.max(X_raw[:, 0]))
            x_grid = np.linspace(x_min, x_max, int(n_curve_points))
            X_grid = np.column_stack([np.ones_like(x_grid), x_grid]) if add_intercept else x_grid[:, None]
            eta = X_grid @ params
            probs = special.expit(eta)
            cov = np.asarray(res.cov_params(), dtype=np.float64)
            cov_ok = bool(np.all(np.isfinite(cov)))
            z_crit = float(st.norm.ppf(1.0 - (1.0 - level) / 2.0))
            fitted_curve = []
            for idx_g in range(x_grid.size):
                p_hat = float(probs[idx_g])
                if cov_ok:
                    g_vec = X_grid[idx_g]
                    var_eta = float(g_vec @ cov @ g_vec)
                    if var_eta >= 0.0 and math.isfinite(var_eta):
                        se_eta = math.sqrt(var_eta)
                        lo_p = float(special.expit(float(eta[idx_g]) - z_crit * se_eta))
                        hi_p = float(special.expit(float(eta[idx_g]) + z_crit * se_eta))
                        c_lo, c_hi = clamp_bounds(lo_p, hi_p, lower_limit=0.0, upper_limit=1.0)
                    else:
                        c_lo, c_hi = None, None
                else:
                    c_lo, c_hi = None, None
                fitted_curve.append(
                    {
                        "x": to_python_float(x_grid[idx_g]),
                        "y": to_python_float(p_hat),
                        "ci_lower": c_lo,
                        "ci_upper": c_hi,
                    }
                )
    else:
        coefficients = [
            {
                "term": term,
                "estimate": None,
                "std_error": None,
                "statistic": None,
                "p_raw": None,
                "p_adjusted": None,
                "ci_lower": None,
                "ci_upper": None,
                "odds_ratio": None,
                "odds_ratio_ci_lower": None,
                "odds_ratio_ci_upper": None,
                "hazard_ratio": None,
            }
            for term in term_names
        ]

    return build_stats_result(
        analysis_id=analysis_id,
        method="logistic",
        engine=engine_info("statsmodels", sm_mod),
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
            "evaluable_n": int(n_obs),
            "missing_n": int(missing_n),
            "excluded_n": 0,
        },
        parameters={
            "model_type": "logistic",
            "add_intercept": bool(add_intercept),
            "ci_level": level,
            "maxiter": maxiter_int,
            "optimizer_method": method,
            "predictors": pred_names,
        },
        omnibus=omnibus,
        model={
            "model_type": "logistic",
            "formula": formula,
            "converged": converged,
            "r_squared": None,
            "adj_r_squared": None,
            "pseudo_r_squared": pseudo_r2,
            "concordance": None,
            "ic50": None,
            "ec50": None,
            "log10_ic50": None,
            "pic50": None,
            "hill_slope": None,
            "bottom": None,
            "top": None,
            "coefficients": coefficients,
            "fitted_curve": fitted_curve,
            "diagnostics": diagnostics,
        },
        warnings=warnings_list,
        generated_by="scifig.stats.regression.logistic_regression",
    )


def run_regression(
    model_type: str,
    x: Any = None,
    y: Any = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Unified regression dispatcher routing linear/logistic and rejecting internal LMM/GLMM."""

    key = model_type.strip().casefold()
    if key in _MIXED_MODEL_ALIASES:
        reject_mixed_model(model_type, formula=kwargs.get("formula"))
    if key in {"linear", "ols", "linear_ols"}:
        return linear_regression(x, y, **kwargs)
    if key in {"logistic", "logit"}:
        return logistic_regression(x, y, **kwargs)
    raise ValueError(
        f"Unsupported regression model_type {model_type!r}; expected 'linear'/'ols', 'logistic', "
        "or external import for 'lmm'/'glmm'."
    )
