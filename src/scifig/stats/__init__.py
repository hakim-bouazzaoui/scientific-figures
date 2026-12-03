"""Renderer-independent biostatistics engine and validated stats.json I/O.

Optional analytical backends (``scipy``, ``statsmodels``, ``lifelines``) and
``numpy``-dependent analytical submodules are loaded lazily via PEP 562
``__getattr__`` so importing :mod:`scifig.stats` or :mod:`scifig.stats_cli`
remains lightweight and strictly isolated from optional dependencies.
"""

from __future__ import annotations

import importlib
from typing import Any

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    # agreement
    "VALID_ICC_MODELS": (".agreement", "VALID_ICC_MODELS"),
    "VALID_KAPPA_WEIGHTS": (".agreement", "VALID_KAPPA_WEIGHTS"),
    "bland_altman": (".agreement", "bland_altman"),
    "cohen_kappa": (".agreement", "cohen_kappa"),
    "cohens_kappa": (".agreement", "cohens_kappa"),
    "compute_icc": (".agreement", "compute_icc"),
    "compute_kappa": (".agreement", "compute_kappa"),
    "icc": (".agreement", "icc"),
    "kappa": (".agreement", "kappa"),
    # categorical
    "chi2_test": (".categorical", "chi2_test"),
    "chi_square": (".categorical", "chi_square"),
    "fisher_exact": (".categorical", "fisher_exact"),
    "fisher_exact_test": (".categorical", "fisher_exact_test"),
    "mcnemar": (".categorical", "mcnemar"),
    "mcnemar_test": (".categorical", "mcnemar_test"),
    # compare
    "adjust_pvalues": (".compare", "adjust_pvalues"),
    "apply_pvalue_adjustment": (".compare", "apply_pvalue_adjustment"),
    "compare_independent": (".compare", "compare_independent"),
    "compare_multi": (".compare", "compare_multi"),
    "compare_omnibus": (".compare", "compare_omnibus"),
    "compare_paired": (".compare", "compare_paired"),
    "compare_posthoc": (".compare", "compare_posthoc"),
    # correlation
    "correlate": (".correlation", "correlate"),
    "pearson_correlation": (".correlation", "pearson_correlation"),
    "spearman_correlation": (".correlation", "spearman_correlation"),
    # descriptive
    "describe": (".descriptive", "describe"),
    "describe_proportions": (".descriptive", "describe_proportions"),
    "proportion_ci": (".descriptive", "proportion_ci"),
    # effects
    "bootstrap_ci": (".effects", "bootstrap_ci"),
    "cliffs_delta": (".effects", "cliffs_delta"),
    "cohens_d": (".effects", "cohens_d"),
    "epsilon_squared": (".effects", "epsilon_squared"),
    "estimate_effect": (".effects", "estimate_effect"),
    "eta_squared": (".effects", "eta_squared"),
    "glass_delta": (".effects", "glass_delta"),
    "hedges_g": (".effects", "hedges_g"),
    "hedges_j": (".effects", "hedges_j"),
    "hodges_lehmann": (".effects", "hodges_lehmann"),
    "kendalls_w": (".effects", "kendalls_w"),
    "mean_difference": (".effects", "mean_difference"),
    "odds_ratio": (".effects", "odds_ratio"),
    "omega_squared": (".effects", "omega_squared"),
    "rank_biserial": (".effects", "rank_biserial"),
    "risk_difference": (".effects", "risk_difference"),
    "risk_ratio": (".effects", "risk_ratio"),
    # pharmacology
    "fit_3pl": (".pharmacology", "fit_3pl"),
    "fit_4pl": (".pharmacology", "fit_4pl"),
    "fit_dose_response": (".pharmacology", "fit_dose_response"),
    # regression
    "MixedModelImportRequiredError": (".regression", "MixedModelImportRequiredError"),
    "linear_regression": (".regression", "linear_regression"),
    "logistic_regression": (".regression", "logistic_regression"),
    "reject_mixed_model": (".regression", "reject_mixed_model"),
    "run_regression": (".regression", "run_regression"),
    # schema
    "StatsValidationError": (".schema", "StatsValidationError"),
    "canonical_stats_sha256": (".schema", "canonical_stats_sha256"),
    "import_external_stats": (".schema", "import_external_stats"),
    "load_stats_result": (".schema", "load_stats_result"),
    "require_stats_dep": (".schema", "require_stats_dep"),
    "require_survival_dep": (".schema", "require_survival_dep"),
    "stats_validation_errors": (".schema", "stats_validation_errors"),
    "validate_stats_result": (".schema", "validate_stats_result"),
    "write_stats_result": (".schema", "write_stats_result"),
    # survival
    "VALID_LOGRANK_WEIGHTS": (".survival", "VALID_LOGRANK_WEIGHTS"),
    "cox_ph": (".survival", "cox_ph"),
    "kaplan_meier": (".survival", "kaplan_meier"),
    "logrank_test": (".survival", "logrank_test"),
}

__all__ = [
    "MixedModelImportRequiredError",
    "StatsValidationError",
    "VALID_ICC_MODELS",
    "VALID_KAPPA_WEIGHTS",
    "VALID_LOGRANK_WEIGHTS",
    "adjust_pvalues",
    "apply_pvalue_adjustment",
    "bland_altman",
    "bootstrap_ci",
    "canonical_stats_sha256",
    "chi2_test",
    "chi_square",
    "cliffs_delta",
    "cohen_kappa",
    "cohens_d",
    "cohens_kappa",
    "compare_independent",
    "compare_multi",
    "compare_omnibus",
    "compare_paired",
    "compare_posthoc",
    "compute_icc",
    "compute_kappa",
    "correlate",
    "cox_ph",
    "describe",
    "describe_proportions",
    "epsilon_squared",
    "estimate_effect",
    "eta_squared",
    "fisher_exact",
    "fisher_exact_test",
    "fit_3pl",
    "fit_4pl",
    "fit_dose_response",
    "glass_delta",
    "hedges_g",
    "hedges_j",
    "hodges_lehmann",
    "icc",
    "import_external_stats",
    "kaplan_meier",
    "kappa",
    "kendalls_w",
    "linear_regression",
    "load_stats_result",
    "logistic_regression",
    "logrank_test",
    "mcnemar",
    "mcnemar_test",
    "mean_difference",
    "odds_ratio",
    "omega_squared",
    "pearson_correlation",
    "proportion_ci",
    "rank_biserial",
    "reject_mixed_model",
    "require_stats_dep",
    "require_survival_dep",
    "risk_difference",
    "risk_ratio",
    "run_regression",
    "spearman_correlation",
    "stats_validation_errors",
    "validate_stats_result",
    "write_stats_result",
]


def __getattr__(name: str) -> Any:
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    submod_name, attr_name = target
    mod = importlib.import_module(submod_name, __name__)
    val = getattr(mod, attr_name)
    globals()[name] = val
    return val


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
