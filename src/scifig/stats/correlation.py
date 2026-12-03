"""Correlation analysis: Pearson r and Spearman rho with 95% confidence intervals (Feature #17).

All optional statistical dependencies (``scipy``) are loaded lazily inside function bodies.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np

from ._common import (
    build_stats_result,
    clamp_bounds,
    clamp_p,
    clean_paired_numeric_arrays,
    engine_info,
    get_scipy_stats,
    to_python_float,
    validate_alpha,
    validate_ci_level,
    validate_domain_context,
    validate_group_name,
)
from .schema import require_stats_dep

VALID_ALTERNATIVES: frozenset[str] = frozenset({"two-sided", "less", "greater"})


def correlate(
    x: Sequence[Any],
    y: Sequence[Any],
    *,
    method: str = "pearson",
    alternative: str = "two-sided",
    ci_level: float = 0.95,
    alpha: float = 0.05,
    x_name: str = "x",
    y_name: str = "y",
    analysis_id: str | None = None,
    experimental_unit: str | None = None,
    domain_context: str | None = "experimental",
) -> dict[str, Any]:
    """Compute Pearson r (Fisher-z CI) or Spearman rho (Bonett-Wright Fisher-z CI)."""

    m_key = method.strip().casefold()
    if m_key not in {"pearson", "spearman"}:
        raise ValueError(f"Unsupported correlation method {method!r}; expected 'pearson' or 'spearman'")
    alt = alternative.strip().casefold()
    if alt not in VALID_ALTERNATIVES:
        raise ValueError(f"Unsupported alternative {alternative!r}; expected {sorted(VALID_ALTERNATIVES)}")
    level = validate_ci_level(ci_level)
    alpha_f = validate_alpha(alpha)
    domain_ctx = validate_domain_context(domain_context)
    xn = validate_group_name(x_name)
    yn = validate_group_name(y_name)

    scipy_mod = require_stats_dep("scipy")
    st = get_scipy_stats()

    x_clean, y_clean, total_pairs, missing_pairs = clean_paired_numeric_arrays(x, y, name_x=xn, name_y=yn)
    n_pairs = int(x_clean.size)
    if n_pairs < 3:
        raise ValueError(f"Correlation requires at least 3 complete pairs, got {n_pairs}.")
    if bool(np.all(x_clean == x_clean[0])) or bool(np.all(y_clean == y_clean[0])):
        raise ValueError("Correlation is undefined for constant (zero-variance) input arrays.")

    warnings_list: list[str] = []
    if missing_pairs > 0:
        warnings_list.append(
            f"Excluded {missing_pairs} incomplete pair(s) with missing values (n_pairs={n_pairs}, total_n={total_pairs})."
        )

    if m_key == "pearson":
        res = st.pearsonr(x_clean, y_clean, alternative=alt)
        est = max(-1.0, min(1.0, to_python_float(res.statistic, name="pearson_r")))
        p_raw = clamp_p(res.pvalue)
        ci = res.confidence_interval(confidence_level=level)
        ci_lo, ci_hi = clamp_bounds(ci.low, ci.high, lower_limit=-1.0, upper_limit=1.0)
        ci_method = "fisher_z"
        df_val: int | None = n_pairs - 2
        eff_name = "pearson_r"
        if n_pairs == 3:
            warnings_list.append(
                "Fisher-z confidence interval spans [-1, 1] for n_pairs = 3 (requires n >= 4 for finite standard error)."
            )
    else:
        res = st.spearmanr(x_clean, y_clean, alternative=alt)
        est = max(-1.0, min(1.0, to_python_float(res.statistic, name="spearman_rho")))
        p_raw = clamp_p(res.pvalue)
        ci_method = "bonett_wright_fisher_z"
        df_val = None
        eff_name = "spearman_rho"

        if n_pairs == 3:
            ci_lo, ci_hi = -1.0, 1.0
            warnings_list.append(
                "Bonett-Wright Fisher-z confidence interval spans [-1, 1] for n_pairs = 3 (requires n >= 4)."
            )
        elif est >= 1.0 - 1e-15:
            ci_lo, ci_hi = None, None
            warnings_list.append(
                "Spearman rho equals +1.0 (boundary); Bonett-Wright Fisher-z CI is undefined at |rho| = 1 and omitted (null)."
            )
        elif est <= -1.0 + 1e-15:
            ci_lo, ci_hi = None, None
            warnings_list.append(
                "Spearman rho equals -1.0 (boundary); Bonett-Wright Fisher-z CI is undefined at |rho| = 1 and omitted (null)."
            )
        else:
            z_val = math.atanh(est)
            se_z = math.sqrt((1.0 + (est ** 2) / 2.0) / float(n_pairs - 3))
            if alt == "two-sided":
                crit = float(st.norm.ppf(1.0 - (1.0 - level) / 2.0))
                ci_lo, ci_hi = clamp_bounds(
                    math.tanh(z_val - crit * se_z),
                    math.tanh(z_val + crit * se_z),
                    lower_limit=-1.0,
                    upper_limit=1.0,
                )
            elif alt == "greater":
                crit = float(st.norm.ppf(level))
                ci_lo, ci_hi = clamp_bounds(
                    math.tanh(z_val - crit * se_z), 1.0, lower_limit=-1.0, upper_limit=1.0
                )
            else:
                crit = float(st.norm.ppf(level))
                ci_lo, ci_hi = clamp_bounds(
                    -1.0, math.tanh(z_val + crit * se_z), lower_limit=-1.0, upper_limit=1.0
                )

    sig = bool(p_raw < alpha_f) if p_raw is not None else None
    omnibus: dict[str, Any] = {
        "method": f"{m_key}_correlation",
        "statistic": est,
        "df": df_val,
        "df_denom": None,
        "p_raw": p_raw,
        "effect_size": est,
        "effect_size_name": eff_name,
        "ci_lower": ci_lo,
        "ci_upper": ci_hi,
    }
    if m_key == "pearson":
        omnibus["r_squared"] = to_python_float(est ** 2, name="r_squared")

    return build_stats_result(
        analysis_id=analysis_id or f"correlation_{m_key}",
        method=f"{m_key}_correlation",
        engine=engine_info("scipy", scipy_mod),
        design={
            "experimental_unit": experimental_unit,
            "paired": True,
            "replicate_structure": "independent",
            "groups": [xn, yn],
            "control_group": None,
            "domain_context": domain_ctx,
        },
        sample_sizes={
            "total_n": int(total_pairs),
            "evaluable_n": n_pairs,
            "missing_n": int(missing_pairs),
            "excluded_n": int(missing_pairs),
            "n_pairs": n_pairs,
        },
        parameters={
            "alternative": alt,
            "ci_level": level,
            "alpha": alpha_f,
            "ci_method": ci_method,
            "x_name": xn,
            "y_name": yn,
        },
        omnibus=omnibus,
        extra={
            "correlation": {
                "x_name": xn,
                "y_name": yn,
                "method": m_key,
                "estimate": est,
                "p_raw": p_raw,
                "significant": sig,
                "alpha": alpha_f,
                "ci_lower": ci_lo,
                "ci_upper": ci_hi,
                "ci_level": level,
                "ci_method": ci_method,
                "alternative": alt,
                "n_pairs": n_pairs,
                "missing_n": int(missing_pairs),
            }
        },
        warnings=warnings_list,
        generated_by="scifig.stats.correlation.correlate",
    )


def pearson_correlation(x: Sequence[Any], y: Sequence[Any], **kwargs: Any) -> dict[str, Any]:
    """Convenience wrapper for Pearson correlation."""

    return correlate(x, y, method="pearson", **kwargs)


def spearman_correlation(x: Sequence[Any], y: Sequence[Any], **kwargs: Any) -> dict[str, Any]:
    """Convenience wrapper for Spearman rank correlation."""

    return correlate(x, y, method="spearman", **kwargs)
