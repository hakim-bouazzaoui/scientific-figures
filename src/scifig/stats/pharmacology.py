"""Dose-response curve fitting (4PL & 3PL Hill models) and IC50/EC50 estimation (Feature #19).

Uses an overflow-safe ``scipy.special.expit`` parameterization on ``log10(dose)``,
handles vehicle controls (``dose == 0``) explicitly without ``log10(0)`` warnings,
and never fabricates IC50/EC50 estimates on flat or non-convergent curves.

All optional statistical dependencies (``scipy``) are loaded lazily inside function bodies.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Sequence
from typing import Any

import numpy as np

from ._common import (
    _is_missing_label,
    _is_missing_scalar,
    build_stats_result,
    clamp_bounds,
    clamp_p,
    engine_info,
    finite_or_none,
    get_scipy_optimize,
    get_scipy_special,
    get_scipy_stats,
    to_python_float,
    to_python_int,
    validate_ci_level,
    validate_domain_context,
    validate_group_name,
)
from .compare import adjust_pvalues
from .schema import require_stats_dep

_LN10: float = math.log(10.0)
_MOLAR_UNIT_EXPONENTS: dict[str, int] = {
    "M": 0,
    "mM": -3,
    "uM": -6,
    "µM": -6,
    "μM": -6,
    "nM": -9,
    "pM": -12,
    "fM": -15,
}


def _safe_pow10(log10_val: float | None) -> float | None:
    if log10_val is None or not math.isfinite(log10_val) or abs(log10_val) > 300.0:
        return None
    val = 10.0 ** log10_val
    return val if math.isfinite(val) else None


def _fit_single_dose_response(
    doses: np.ndarray,
    responses: np.ndarray,
    *,
    model: str,
    response_type: str,
    vehicle_handling: str,
    vehicle_log10_offset_decades: float,
    dose_unit: str | None,
    ci_level: float,
    n_curve_points: int,
    maxfev: int,
    strict_convergence: bool,
) -> tuple[dict[str, Any], dict[str, Any], int, list[str]]:
    """Fit one 4PL or 3PL Hill curve, returning (model_dict, fit_params, excluded_n, warnings)."""

    optimize = get_scipy_optimize()
    special = get_scipy_special()
    st = get_scipy_stats()

    warns: list[str] = []
    if bool(np.any(doses < 0.0)):
        raise ValueError("Negative dose values are not allowed in dose-response fitting.")

    veh_mask = doses == 0.0
    pos_mask = doses > 0.0
    n_veh = int(np.sum(veh_mask))
    n_pos = int(np.sum(pos_mask))
    if n_pos == 0:
        raise ValueError(
            "Dose-response fitting requires positive dose concentrations (all doses are zero)."
        )

    pos_doses = doses[pos_mask]
    pos_responses = responses[pos_mask]
    log_pos = np.log10(pos_doses)  # Strictly positive -> zero divide-by-zero RuntimeWarning!

    vehicle_baseline: dict[str, Any] | None = None
    vehicle_log10_x: float | None = None
    excluded_n = 0

    if n_veh > 0:
        y_veh = responses[veh_mask]
        vehicle_baseline = {
            "n": n_veh,
            "mean": to_python_float(np.mean(y_veh)),
            "sd": to_python_float(np.std(y_veh, ddof=1)) if n_veh > 1 else None,
        }
        if vehicle_handling == "error":
            raise ValueError(
                f"Found {n_veh} vehicle (dose == 0) observation(s) with vehicle_handling='error'."
            )
        if vehicle_handling == "exclude":
            log_x_fit = log_pos
            y_fit = pos_responses
            excluded_n = n_veh
            warns.append(
                f"Excluded {n_veh} vehicle (dose == 0) observation(s) from log-dose curve fitting "
                f"(vehicle baseline mean={vehicle_baseline['mean']:.4g})."
            )
        else:
            # Explicit offset below lowest positive dose
            min_log_pos = float(np.min(log_pos))
            vehicle_log10_x = min_log_pos - vehicle_log10_offset_decades
            log_x_fit = np.concatenate([np.full(n_veh, vehicle_log10_x, dtype=np.float64), log_pos])
            y_fit = np.concatenate([y_veh, pos_responses])
            warns.append(
                f"Placed {n_veh} vehicle (dose == 0) observation(s) at log10(dose)={vehicle_log10_x:.3f} "
                f"({vehicle_log10_offset_decades:g} decades below min positive dose)."
            )
    else:
        log_x_fit = log_pos
        y_fit = pos_responses

    n_params = 4 if model == "4pl" else 3
    unique_x = np.unique(log_x_fit)
    if unique_x.size < n_params:
        raise ValueError(
            f"{model.upper()} dose-response fit requires at least {n_params} unique dose levels, "
            f"got {unique_x.size}."
        )

    # Resolve direction
    if response_type == "auto":
        low_thresh = float(unique_x[0])
        high_thresh = float(unique_x[-1])
        mean_low = float(np.mean(y_fit[log_x_fit == low_thresh]))
        mean_high = float(np.mean(y_fit[log_x_fit == high_thresh]))
        resolved_type = "inhibition" if mean_low >= mean_high else "activation"
    else:
        resolved_type = response_type
    direction_sign = 1.0 if resolved_type == "inhibition" else -1.0

    unit_clean = dose_unit.strip() if isinstance(dose_unit, str) else dose_unit
    if unit_clean == "":
        unit_clean = None

    fit_params: dict[str, Any] = {
        "model_type": f"hill_{model}",
        "response_type": response_type,
        "resolved_response_type": resolved_type,
        "vehicle_handling": vehicle_handling,
        "vehicle_n": n_veh,
        "vehicle_log10_x": vehicle_log10_x,
        "vehicle_log10_offset_decades": vehicle_log10_offset_decades if n_veh > 0 else None,
        "dose_unit": unit_clean,
    }
    if unit_clean is None:
        fit_params["pic50_note"] = "dose_unit unspecified; computed as -log10(xc50) in input units"
    elif unit_clean not in _MOLAR_UNIT_EXPONENTS:
        non_molar_note = (
            f"pIC50/pEC50 omitted because dose_unit={unit_clean!r} is not a recognized SI molar unit "
            "(M, mM, uM/µM, nM, pM, fM)."
        )
        fit_params["pic50_note"] = non_molar_note
        warns.append(non_molar_note)

    def _non_converged_result(reason: str) -> tuple[dict[str, Any], dict[str, Any], int, list[str]]:
        if strict_convergence:
            raise ValueError(reason)
        warns.append(reason)
        return (
            {
                "model_type": f"hill_{model}",
                "formula": f"response ~ bottom + (top - bottom) * expit(-ln(10)*({direction_sign:+.0f})*(log10(dose)-log10_xc50)*hill_slope)",
                "converged": False,
                "r_squared": None,
                "adj_r_squared": None,
                "pseudo_r_squared": None,
                "concordance": None,
                "ic50": None,
                "ec50": None,
                "log10_ic50": None,
                "log10_ec50": None,
                "pic50": None,
                "pec50": None,
                "ic50_ci_lower": None,
                "ic50_ci_upper": None,
                "ec50_ci_lower": None,
                "ec50_ci_upper": None,
                "hill_slope": None,
                "bottom": None,
                "top": None,
                "coefficients": None,
                "fitted_curve": None,
                "diagnostics": {
                    "n_fit": int(y_fit.size),
                    "n_unique_doses": int(unique_x.size),
                    "vehicle_baseline": vehicle_baseline,
                    "failure_reason": reason,
                },
            },
            fit_params,
            excluded_n,
            warns,
        )

    # Flat/constant response upfront guard -> never fabricate IC50/EC50!
    y_ptp = float(np.ptp(y_fit))
    ss_tot = float(np.sum((y_fit - float(np.mean(y_fit))) ** 2))
    if y_ptp <= 1e-12 or ss_tot <= 1e-24:
        return _non_converged_result(
            "Dose-response fit did not converge or response is flat/unidentifiable; IC50/EC50 not estimated."
        )

    def _hill_4pl(lx: np.ndarray, bottom: float, span: float, log_xc50: float, hill: float) -> np.ndarray:
        return bottom + span * special.expit(-_LN10 * direction_sign * (lx - log_xc50) * hill)

    def _hill_3pl(lx: np.ndarray, bottom: float, span: float, log_xc50: float) -> np.ndarray:
        return bottom + span * special.expit(-_LN10 * direction_sign * (lx - log_xc50))

    x_min, x_max = float(np.min(log_x_fit)), float(np.max(log_x_fit))
    bottom0 = float(np.min(y_fit))
    span0 = max(y_ptp, 1e-3)
    mid_y = bottom0 + 0.5 * span0
    # Initial log_xc50 near observation closest to midpoint
    mid_idx = int(np.argmin(np.abs(y_fit - mid_y)))
    log_xc50_0 = float(log_x_fit[mid_idx])
    log_x_lo, log_x_hi = x_min - 5.0, x_max + 5.0

    if model == "4pl":
        p0 = [bottom0, span0, log_xc50_0, 1.0]
        bounds = ([-np.inf, 0.0, log_x_lo, 0.01], [np.inf, np.inf, log_x_hi, 20.0])
        fit_fn = _hill_4pl
    else:
        p0 = [bottom0, span0, log_xc50_0]
        bounds = ([-np.inf, 0.0, log_x_lo], [np.inf, np.inf, log_x_hi])
        fit_fn = _hill_3pl

    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        try:
            popt, pcov = optimize.curve_fit(
                fit_fn,
                log_x_fit,
                y_fit,
                p0=p0,
                bounds=bounds,
                method="trf",
                maxfev=maxfev,
            )
        except (RuntimeError, ValueError) as exc:
            return _non_converged_result(
                f"Dose-response optimizer did not converge ({exc}); IC50/EC50 not estimated."
            )

    popt = np.asarray(popt, dtype=np.float64)
    pcov = np.asarray(pcov, dtype=np.float64)
    if not bool(np.all(np.isfinite(popt))):
        return _non_converged_result(
            "Dose-response fit produced non-finite parameters; IC50/EC50 not estimated."
        )

    bottom_hat = float(popt[0])
    span_hat = float(popt[1])
    top_hat = bottom_hat + span_hat
    log_xc50_hat = float(popt[2])
    hill_hat = float(popt[3]) if model == "4pl" else 1.0

    if span_hat <= 1e-9:
        return _non_converged_result(
            "Dose-response fit collapsed to a flat curve (span ~ 0); IC50/EC50 not estimated."
        )

    pcov_valid = (
        pcov.shape == (n_params, n_params)
        and bool(np.all(np.isfinite(pcov)))
        and bool(np.all(np.diag(pcov) >= 0.0))
    )
    pinned_xc50 = (abs(log_xc50_hat - log_x_lo) < 1e-4) or (abs(log_xc50_hat - log_x_hi) < 1e-4)
    if pinned_xc50:
        return _non_converged_result(
            "Dose-response midpoint hit optimization boundary; IC50/EC50 is unidentifiable and not estimated."
        )

    y_pred = fit_fn(log_x_fit, *popt)
    ss_res = float(np.sum((y_fit - y_pred) ** 2))
    r2 = 1.0 - (ss_res / ss_tot)
    if not math.isfinite(r2) or r2 <= 0.0:
        return _non_converged_result(
            f"Dose-response fit is no better than a flat mean response (R^2={r2:.4g} <= 0); IC50/EC50 not estimated."
        )
    n_fit = int(y_fit.size)
    df_resid = n_fit - n_params

    se_bottom: float | None = None
    se_span: float | None = None
    se_top: float | None = None
    se_log_xc50: float | None = None
    se_hill: float | None = None
    t_crit: float | None = None

    if pcov_valid and df_resid >= 1:
        t_crit = float(st.t.ppf(0.5 + ci_level / 2.0, df=df_resid))
        se_bottom = math.sqrt(max(0.0, float(pcov[0, 0])))
        se_span = math.sqrt(max(0.0, float(pcov[1, 1])))
        var_top = float(pcov[0, 0] + pcov[1, 1] + 2.0 * pcov[0, 1])
        se_top = math.sqrt(max(0.0, var_top))
        se_log_xc50 = math.sqrt(max(0.0, float(pcov[2, 2])))
        if model == "4pl":
            se_hill = math.sqrt(max(0.0, float(pcov[3, 3])))
        if se_log_xc50 <= 1e-12 and ss_res > 1e-12:
            return _non_converged_result(
                "Dose-response midpoint covariance is degenerate (SE(log10 XC50) = 0 despite non-zero residuals); IC50/EC50 is unidentifiable and not estimated."
            )
        if se_log_xc50 > 5.0:
            return _non_converged_result(
                f"Dose-response midpoint is unidentifiable (SE(log10 XC50) = {se_log_xc50:.3g} > 5.0 decades); IC50/EC50 not estimated."
            )
    else:
        warns.append(
            "Parameter covariance could not be reliably estimated (insufficient df or non-finite pcov); 95% CIs omitted."
        )

    if log_xc50_hat < x_min or log_xc50_hat > x_max:
        warns.append(
            f"Estimated log10(XC50) ({log_xc50_hat:.3f}) is extrapolated outside the tested log10(dose) range [{x_min:.3f}, {x_max:.3f}]."
        )
    if r2 < 0.3:
        warns.append(
            f"Low goodness-of-fit (R^2 = {r2:.3f} < 0.3); interpret IC50/EC50 estimate with caution."
        )
    if abs(top_hat - bottom_hat) < 0.25 * max(abs(top_hat), abs(bottom_hat), 1.0):
        warns.append(
            "Shallow response span (< 25% of maximum response); relative XC50 may not reflect 50% absolute biological effect."
        )

    def _param_ci(est: float, se: float | None) -> tuple[float | None, float | None]:
        if se is None or t_crit is None:
            return None, None
        return clamp_bounds(est - t_crit * se, est + t_crit * se)

    b_lo, b_hi = _param_ci(bottom_hat, se_bottom)
    t_lo, t_hi = _param_ci(top_hat, se_top)
    lx_lo, lx_hi = _param_ci(log_xc50_hat, se_log_xc50)
    h_lo, h_hi = _param_ci(hill_hat, se_hill)

    xc50 = _safe_pow10(log_xc50_hat)
    xc50_lo = _safe_pow10(lx_lo)
    xc50_hi = _safe_pow10(lx_hi)
    xc50_lo, xc50_hi = clamp_bounds(xc50_lo, xc50_hi, lower_limit=0.0)
    xc50_se_delta = (
        finite_or_none(xc50 * _LN10 * se_log_xc50)
        if (xc50 is not None and se_log_xc50 is not None)
        else None
    )

    if unit_clean is None:
        pxc50: float | None = to_python_float(-log_xc50_hat)
    elif unit_clean in _MOLAR_UNIT_EXPONENTS:
        unit_exp = _MOLAR_UNIT_EXPONENTS[unit_clean]
        pxc50 = to_python_float(-(log_xc50_hat + float(unit_exp)))
    else:
        pxc50 = None

    is_inhib = resolved_type == "inhibition"
    xc_term = "log10_ic50" if is_inhib else "log10_ec50"
    coefficients: list[dict[str, Any]] = [
        {
            "term": "bottom",
            "estimate": to_python_float(bottom_hat),
            "std_error": finite_or_none(se_bottom),
            "statistic": None,
            "p_raw": None,
            "p_adjusted": None,
            "ci_lower": b_lo,
            "ci_upper": b_hi,
            "odds_ratio": None,
            "hazard_ratio": None,
        },
        {
            "term": "top",
            "estimate": to_python_float(top_hat),
            "std_error": finite_or_none(se_top),
            "statistic": None,
            "p_raw": None,
            "p_adjusted": None,
            "ci_lower": t_lo,
            "ci_upper": t_hi,
            "odds_ratio": None,
            "hazard_ratio": None,
        },
        {
            "term": xc_term,
            "estimate": to_python_float(log_xc50_hat),
            "std_error": finite_or_none(se_log_xc50),
            "statistic": None,
            "p_raw": None,
            "p_adjusted": None,
            "ci_lower": lx_lo,
            "ci_upper": lx_hi,
            "odds_ratio": None,
            "hazard_ratio": None,
        },
        {
            "term": "hill_slope",
            "estimate": to_python_float(hill_hat),
            "std_error": finite_or_none(se_hill),
            "statistic": None,
            "p_raw": None,
            "p_adjusted": None,
            "ci_lower": h_lo,
            "ci_upper": h_hi,
            "odds_ratio": None,
            "hazard_ratio": None,
        },
    ]

    # Fitted curve + delta-method confidence band
    fitted_curve: list[dict[str, Any]] | None = None
    if n_curve_points >= 2:
        lx_grid = np.linspace(x_min, x_max, int(n_curve_points))
        p_grid = special.expit(-_LN10 * direction_sign * (lx_grid - log_xc50_hat) * hill_hat)
        y_grid = bottom_hat + span_hat * p_grid
        fitted_curve = []
        for idx_g in range(lx_grid.size):
            lx_i = float(lx_grid[idx_g])
            x_lin = _safe_pow10(lx_i)
            if x_lin is None:
                continue
            p_i = float(p_grid[idx_g])
            y_i = float(y_grid[idx_g])
            c_lo: float | None = None
            c_hi: float | None = None
            if pcov_valid and t_crit is not None:
                dp_dlx = p_i * (1.0 - p_i) * _LN10 * direction_sign * hill_hat
                if model == "4pl":
                    dp_dh = -p_i * (1.0 - p_i) * _LN10 * direction_sign * (lx_i - log_xc50_hat)
                    g_vec = np.array([1.0, p_i, span_hat * dp_dlx, span_hat * dp_dh], dtype=np.float64)
                else:
                    g_vec = np.array([1.0, p_i, span_hat * dp_dlx], dtype=np.float64)
                var_y = float(g_vec @ pcov @ g_vec)
                if var_y >= 0.0 and math.isfinite(var_y):
                    se_y = math.sqrt(var_y)
                    c_lo, c_hi = clamp_bounds(y_i - t_crit * se_y, y_i + t_crit * se_y)
            fitted_curve.append(
                {
                    "x": to_python_float(x_lin),
                    "log10_x": to_python_float(lx_i),
                    "y": to_python_float(y_i),
                    "ci_lower": c_lo,
                    "ci_upper": c_hi,
                }
            )

    model_dict: dict[str, Any] = {
        "model_type": f"hill_{model}",
        "formula": f"response ~ bottom + (top - bottom) / (1 + 10^(({direction_sign:+.0f})*(log10(dose) - log10_xc50)*hill_slope))",
        "converged": True,
        "r_squared": finite_or_none(r2),
        "adj_r_squared": finite_or_none(1.0 - (1.0 - r2) * (n_fit - 1) / float(df_resid))
        if df_resid >= 1
        else None,
        "pseudo_r_squared": None,
        "concordance": None,
        "ic50": xc50 if is_inhib else None,
        "ec50": xc50 if not is_inhib else None,
        "log10_ic50": to_python_float(log_xc50_hat) if is_inhib else None,
        "log10_ec50": to_python_float(log_xc50_hat) if not is_inhib else None,
        "pic50": pxc50 if is_inhib else None,
        "pec50": pxc50 if not is_inhib else None,
        "ic50_ci_lower": xc50_lo if is_inhib else None,
        "ic50_ci_upper": xc50_hi if is_inhib else None,
        "ec50_ci_lower": xc50_lo if not is_inhib else None,
        "ec50_ci_upper": xc50_hi if not is_inhib else None,
        "log10_xc50_se": finite_or_none(se_log_xc50),
        "hill_slope": to_python_float(hill_hat),
        "bottom": to_python_float(bottom_hat),
        "top": to_python_float(top_hat),
        "coefficients": coefficients,
        "fitted_curve": fitted_curve,
        "diagnostics": {
            "n_fit": n_fit,
            "df_resid": df_resid,
            "n_unique_doses": int(unique_x.size),
            "ss_res": to_python_float(ss_res),
            "ss_tot": to_python_float(ss_tot),
            "rmse": to_python_float(math.sqrt(ss_res / float(n_fit))),
            "xc50_se_delta": xc50_se_delta,
            "vehicle_baseline": vehicle_baseline,
            "span": to_python_float(span_hat),
            "span_se": finite_or_none(se_span),
            "resolved_response_type": resolved_type,
        },
    }
    return model_dict, fit_params, excluded_n, warns


def fit_dose_response(
    doses: Sequence[Any],
    responses: Sequence[Any],
    *,
    groups: Sequence[Any] | None = None,
    model: str = "4pl",
    response_type: str = "auto",
    vehicle_handling: str = "offset",
    vehicle_log10_offset_decades: float = 2.0,
    dose_unit: str | None = None,
    ci_level: float = 0.95,
    n_curve_points: int = 100,
    maxfev: int = 10000,
    strict_convergence: bool = False,
    analysis_id: str = "dose_response",
    domain_context: str | None = "experimental",
    experimental_unit: str | None = None,
) -> dict[str, Any]:
    """Fit 4PL or 3PL Hill dose-response curve(s) and return validated stats.json."""

    m_key = model.strip().casefold()
    if m_key not in {"4pl", "3pl"}:
        raise ValueError(f"Unsupported dose-response model {model!r}; expected '4pl' or '3pl'")
    rt_key = response_type.strip().casefold()
    if rt_key not in {"auto", "inhibition", "activation"}:
        raise ValueError(
            f"Unsupported response_type {response_type!r}; expected 'auto', 'inhibition', or 'activation'"
        )
    vh_key = vehicle_handling.strip().casefold()
    if vh_key not in {"offset", "exclude", "error"}:
        raise ValueError(
            f"Unsupported vehicle_handling {vehicle_handling!r}; expected 'offset', 'exclude', or 'error'"
        )
    offset_dec = to_python_float(vehicle_log10_offset_decades, name="vehicle_log10_offset_decades")
    if offset_dec <= 0.0:
        raise ValueError(f"vehicle_log10_offset_decades must be > 0, got {offset_dec}")
    level = validate_ci_level(ci_level)
    maxfev_int = to_python_int(maxfev, name="maxfev")
    if maxfev_int < 1:
        raise ValueError(f"maxfev must be >= 1, got {maxfev_int}")
    domain_ctx = validate_domain_context(domain_context)
    unit_clean = dose_unit.strip() if isinstance(dose_unit, str) else dose_unit
    if unit_clean == "":
        unit_clean = None

    scipy_mod = require_stats_dep("scipy")
    st = get_scipy_stats()

    d_list = list(doses)
    r_list = list(responses)
    if len(d_list) != len(r_list) or len(d_list) == 0:
        raise ValueError("doses and responses must be non-empty sequences of equal length")
    if groups is not None:
        g_list: list[Any] | None = list(groups)
        if len(g_list) != len(d_list):
            raise ValueError("groups length must match doses and responses length")
    else:
        g_list = None

    def _parse_val(v: Any) -> float | None:
        if _is_missing_scalar(v):
            return None
        if isinstance(v, (bool, np.bool_)):
            raise TypeError("Dose and response values cannot be bool")
        if isinstance(v, str):
            fv = float(v.strip())
            if math.isnan(fv):
                return None
            if not math.isfinite(fv):
                raise ValueError(f"Non-finite value {v!r} is not allowed in dose-response inputs")
            return fv
        fv = float(v)
        if math.isnan(fv):
            return None
        if not math.isfinite(fv):
            raise ValueError(f"Non-finite value {v!r} is not allowed in dose-response inputs")
        return fv

    total_n = len(d_list)
    missing_n = 0
    clean_d: list[float] = []
    clean_r: list[float] = []
    clean_g: list[str] = []

    for idx in range(total_n):
        pd = _parse_val(d_list[idx])
        pr = _parse_val(r_list[idx])
        if g_list is not None:
            raw_g = g_list[idx]
            if isinstance(raw_g, (float, np.floating)):
                fg = float(raw_g)
                if math.isnan(fg):
                    pg: str | None = None
                elif not math.isfinite(fg):
                    raise ValueError(
                        f"Non-finite group label {raw_g!r} is not allowed in dose-response groups"
                    )
                else:
                    pg = validate_group_name(str(raw_g))
            elif _is_missing_scalar(raw_g) or _is_missing_label(raw_g):
                pg = None
            elif hasattr(raw_g, "is_infinite") and callable(raw_g.is_infinite) and raw_g.is_infinite():
                raise ValueError(
                    f"Non-finite group label {raw_g!r} is not allowed in dose-response groups"
                )
            else:
                pg = validate_group_name(str(raw_g))
        else:
            pg = "all"
        if pd is None or pr is None or pg is None:
            missing_n += 1
            continue
        clean_d.append(pd)
        clean_r.append(pr)
        clean_g.append(pg)

    if not clean_d:
        raise ValueError("No complete finite (dose, response) pairs remain")

    evaluable_n = len(clean_d)
    warnings_list: list[str] = []
    if missing_n > 0:
        warnings_list.append(
            f"Excluded {missing_n} incomplete/non-finite (dose, response) observation(s)."
        )

    # Group partitioning preserving first-seen order
    group_order: list[str] = []
    for g in clean_g:
        if g not in group_order:
            group_order.append(g)

    d_arr = np.asarray(clean_d, dtype=np.float64)
    r_arr = np.asarray(clean_r, dtype=np.float64)

    if len(group_order) == 1:
        model_dict, fit_params, excl_n, fit_warns = _fit_single_dose_response(
            d_arr,
            r_arr,
            model=m_key,
            response_type=rt_key,
            vehicle_handling=vh_key,
            vehicle_log10_offset_decades=offset_dec,
            dose_unit=dose_unit,
            ci_level=level,
            n_curve_points=n_curve_points,
            maxfev=maxfev_int,
            strict_convergence=strict_convergence,
        )
        warnings_list.extend(fit_warns)
        evaluable_fit = evaluable_n - excl_n
        return build_stats_result(
            analysis_id=analysis_id,
            method=f"dose_response_{m_key}",
            engine=engine_info("scipy", scipy_mod),
            design={
                "experimental_unit": experimental_unit,
                "paired": False,
                "replicate_structure": "independent",
                "groups": group_order if g_list is not None else None,
                "control_group": None,
                "domain_context": domain_ctx,
            },
            sample_sizes={
                "total_n": total_n,
                "evaluable_n": evaluable_fit,
                "missing_n": missing_n,
                "excluded_n": excl_n,
                "n_per_group": {group_order[0]: evaluable_fit} if g_list is not None else None,
            },
            parameters={"ci_level": level, "maxfev": maxfev_int, **fit_params},
            model=model_dict,
            warnings=warnings_list,
            generated_by="scifig.stats.pharmacology.fit_dose_response",
        )

    # Multi-group dose-response
    group_models: dict[str, dict[str, Any]] = {}
    n_per_group: dict[str, int] = {}
    total_excl = 0
    for gname in group_order:
        mask = np.array([g == gname for g in clean_g], dtype=bool)
        gm, _, g_excl, g_warns = _fit_single_dose_response(
            d_arr[mask],
            r_arr[mask],
            model=m_key,
            response_type=rt_key,
            vehicle_handling=vh_key,
            vehicle_log10_offset_decades=offset_dec,
            dose_unit=dose_unit,
            ci_level=level,
            n_curve_points=n_curve_points,
            maxfev=maxfev_int,
            strict_convergence=strict_convergence,
        )
        n_per_group[gname] = int(np.sum(mask)) - g_excl
        group_models[gname] = gm
        total_excl += g_excl
        for w in g_warns:
            warnings_list.append(f"[{gname}] {w}")

    # Pairwise Wald comparison of log10(IC50/EC50) across converged groups with finite SE
    comparisons: list[dict[str, Any]] = []
    raw_pvals: list[float | None] = []
    alpha_cmp = round(1.0 - level, 12)
    z_crit = float(st.norm.ppf(1.0 - alpha_cmp / 2.0))
    for i in range(len(group_order)):
        for j in range(i + 1, len(group_order)):
            g1, g2 = group_order[i], group_order[j]
            m1, m2 = group_models[g1], group_models[g2]
            lx1 = m1.get("log10_ic50") if m1.get("log10_ic50") is not None else m1.get("log10_ec50")
            lx2 = m2.get("log10_ic50") if m2.get("log10_ic50") is not None else m2.get("log10_ec50")
            se1 = m1.get("log10_xc50_se")
            se2 = m2.get("log10_xc50_se")
            if m1["converged"] and m2["converged"] and lx1 is not None and lx2 is not None and se1 is not None and se2 is not None:
                rt1 = (m1.get("diagnostics") or {}).get("resolved_response_type")
                rt2 = (m2.get("diagnostics") or {}).get("resolved_response_type")
                if rt1 and rt2 and rt1 != rt2:
                    warnings_list.append(
                        f"Pairwise potency comparison ({g1} vs {g2}) compares opposite response directions "
                        f"({rt1} vs {rt2}, i.e., IC50 vs EC50); interpret with caution."
                    )
                diff = float(lx1 - lx2)
                se_diff = math.sqrt(se1 ** 2 + se2 ** 2)
                if se_diff > 0.0:
                    z_val = diff / se_diff
                    p_raw = clamp_p(2.0 * float(st.norm.sf(abs(z_val))))
                    lo, hi = clamp_bounds(diff - z_crit * se_diff, diff + z_crit * se_diff)
                else:
                    z_val = None
                    p_raw = 1.0 if diff == 0.0 else 0.0
                    lo, hi = diff, diff
                raw_pvals.append(p_raw)
                comparisons.append(
                    {
                        "group1": g1,
                        "group2": g2,
                        "method": "wald_log10_potency",
                        "statistic": finite_or_none(z_val),
                        "p_raw": p_raw,
                        "p_adjusted": None,
                        "adjustment_method": "holm",
                        "significant": None,
                        "alpha": alpha_cmp,
                        "effect_size": to_python_float(diff),
                        "effect_size_name": "delta_log10_potency",
                        "ci_lower": lo,
                        "ci_upper": hi,
                        "ci_level": level if lo is not None else None,
                        "alternative": "two-sided",
                        "n1": n_per_group[g1],
                        "n2": n_per_group[g2],
                    }
                )
            else:
                raw_pvals.append(None)
                comparisons.append(
                    {
                        "group1": g1,
                        "group2": g2,
                        "method": "wald_log10_potency",
                        "statistic": None,
                        "p_raw": None,
                        "p_adjusted": None,
                        "adjustment_method": "holm",
                        "significant": None,
                        "alpha": alpha_cmp,
                        "effect_size": None,
                        "effect_size_name": "delta_log10_potency",
                        "ci_lower": None,
                        "ci_upper": None,
                        "ci_level": None,
                        "alternative": "two-sided",
                        "n1": n_per_group[g1],
                        "n2": n_per_group[g2],
                    }
                )

    if comparisons:
        adj = adjust_pvalues(raw_pvals, method="holm", alpha=alpha_cmp)
        for idx, comp in enumerate(comparisons):
            comp["p_adjusted"] = clamp_p(adj["p_adjusted"][idx])
            comp["significant"] = adj["significant"][idx]

    all_converged = all(bool(gm["converged"]) for gm in group_models.values())
    evaluable_fit_total = evaluable_n - total_excl
    return build_stats_result(
        analysis_id=analysis_id,
        method=f"dose_response_{m_key}",
        engine=engine_info("scipy", scipy_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": False,
            "replicate_structure": "independent",
            "groups": group_order,
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": total_n,
            "evaluable_n": evaluable_fit_total,
            "missing_n": missing_n,
            "excluded_n": total_excl,
            "n_per_group": n_per_group,
        },
        parameters={
            "model_type": f"hill_{m_key}",
            "response_type": rt_key,
            "vehicle_handling": vh_key,
            "vehicle_log10_offset_decades": offset_dec,
            "dose_unit": unit_clean,
            "ci_level": level,
            "maxfev": maxfev_int,
            "correction": "holm" if comparisons else None,
        },
        comparisons=comparisons or None,
        model={
            "model_type": f"hill_{m_key}",
            "formula": "grouped_hill_curve",
            "converged": all_converged,
            "r_squared": None,
            "adj_r_squared": None,
            "pseudo_r_squared": None,
            "concordance": None,
            "ic50": None,
            "ec50": None,
            "log10_ic50": None,
            "pic50": None,
            "hill_slope": None,
            "bottom": None,
            "top": None,
            "coefficients": None,
            "fitted_curve": None,
            "groups": group_models,
            "diagnostics": {"n_groups": len(group_order), "all_converged": all_converged},
        },
        warnings=warnings_list,
        generated_by="scifig.stats.pharmacology.fit_dose_response",
    )


def fit_4pl(doses: Sequence[Any], responses: Sequence[Any], **kwargs: Any) -> dict[str, Any]:
    """Convenience wrapper for 4-parameter logistic (4PL) Hill curve fitting."""

    return fit_dose_response(doses, responses, model="4pl", **kwargs)


def fit_3pl(doses: Sequence[Any], responses: Sequence[Any], **kwargs: Any) -> dict[str, Any]:
    """Convenience wrapper for 3-parameter logistic (3PL, Hill slope = 1) curve fitting."""

    return fit_dose_response(doses, responses, model="3pl", **kwargs)
