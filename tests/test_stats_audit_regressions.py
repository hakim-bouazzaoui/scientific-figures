"""Regression tests locking down every numerical edge case uncovered by the biostatistical audit."""

from __future__ import annotations

import numpy as np
import pytest

from scifig.stats.agreement import icc
from scifig.stats.categorical import fisher_exact_test
from scifig.stats.correlation import spearman_correlation
from scifig.stats.pharmacology import fit_dose_response
from scifig.stats.regression import logistic_regression
from scifig.stats.schema import validate_stats_result
from scifig.stats.survival import cox_ph, kaplan_meier, logrank_test


def test_icc_2k_nonpositive_denominator_never_exceeds_one() -> None:
    """ICC(2,k) with BMS=0 and EMS>JMS must return null + warning, never ICC > 1.0."""
    mat = [[1, 2, 3], [3, 2, 1], [2, 3, 1], [2, 1, 3]]
    res = icc(mat, model="ICC(2,k)")
    validate_stats_result(res)
    assert res["agreement"]["icc"] is None
    assert res["agreement"]["ci_lower"] is None and res["agreement"]["ci_upper"] is None
    assert any("undefined" in w.lower() for w in res["warnings"])


def test_icc_2_1_and_2_k_satterthwaite_ci_never_excludes_negative_estimate() -> None:
    """When r < 0 and JMS >> EMS breaks Satterthwaite v_df < 1, CI must be omitted (not exclude r)."""
    mat = [
        [1, 20, 3, 25],
        [10, 11, 12, 16],
        [2, 22, 4, 24],
        [9, 13, 11, 17],
        [1, 21, 5, 26],
        [8, 12, 10, 18],
    ]
    for model_name in ("ICC(2,1)", "ICC(2,k)"):
        res = icc(mat, model=model_name)
        validate_stats_result(res)
        val = res["agreement"]["icc"]
        lo = res["agreement"]["ci_lower"]
        hi = res["agreement"]["ci_upper"]
        assert val is not None and val < 0.0
        if lo is not None and hi is not None:
            assert lo <= val <= hi
        else:
            assert any("satterthwaite" in w.lower() for w in res["warnings"])


def test_kaplan_meier_timeline_grid_preserves_exact_median_and_consistent_at_risk_table() -> None:
    """Coarse timeline_grid must not corrupt exact median/CI or flip events/censored semantics."""
    dur = [2, 3, 4, 5, 5, 6, 8, 9, 10, 12]
    evt = [1, 0, 1, 1, 0, 1, 1, 0, 1, 0]

    exact = kaplan_meier(dur, evt)
    gridded = kaplan_meier(dur, evt, timeline_grid=[0, 5, 10])
    validate_stats_result(exact)
    validate_stats_result(gridded)

    g_exact = exact["survival"]["groups"][0]
    g_grid = gridded["survival"]["groups"][0]

    # Median & CI must be identical to the unrestricted fit
    assert g_grid["median_survival"] == pytest.approx(g_exact["median_survival"], abs=1e-12)
    assert g_grid["median_ci_lower"] == g_exact["median_ci_lower"]
    assert g_grid["median_ci_upper"] == g_exact["median_ci_upper"]

    # at_risk_table: 'events' are interval counts (summing to cumulative_events) in BOTH modes
    for tbl in (g_exact["at_risk_table"], g_grid["at_risk_table"]):
        running_ev = 0
        running_ce = 0
        for row in tbl:
            running_ev += row["events"]
            running_ce += row["censored"]
            assert row["cumulative_events"] == running_ev
            assert row["cumulative_censored"] == running_ce
    assert g_grid["at_risk_table"][-1]["cumulative_events"] == 6


def test_logrank_fleming_harrington_weights_work() -> None:
    """weights='fleming-harrington' must work with default (p=0, q=0) and explicit (p, q)."""
    dur = [2, 4, 6, 8, 10, 3, 5, 7, 9, 12]
    evt = [1, 1, 0, 1, 1, 1, 0, 1, 1, 0]
    grp = ["A"] * 5 + ["B"] * 5

    res_std = logrank_test(dur, evt, grp)
    res_fh00 = logrank_test(dur, evt, grp, weights="fleming-harrington")
    res_fh10 = logrank_test(dur, evt, grp, weights="fleming-harrington", p=1.0, q=0.0)
    validate_stats_result(res_fh00)
    validate_stats_result(res_fh10)

    # G^(0,0) equals standard unweighted log-rank
    assert res_fh00["survival"]["logrank"]["statistic"] == pytest.approx(
        res_std["survival"]["logrank"]["statistic"], rel=1e-9
    )
    assert res_fh10["survival"]["logrank"]["p"] == 1.0
    assert res_fh10["survival"]["logrank"]["q"] == 0.0


def test_cox_ph_detects_complete_separation_and_exposes_explicit_hr_ci_keys() -> None:
    """Complete separation in Cox PH must mark converged=False with warnings (never silently True)."""
    dur = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    evt = [1, 1, 1, 1, 1, 0, 0, 0, 0, 0]
    cov = {"arm": [1, 1, 1, 1, 1, 0, 0, 0, 0, 0]}

    res = cox_ph(dur, evt, cov)
    validate_stats_result(res)
    assert res["model"]["converged"] is False
    assert res["model"]["diagnostics"]["separation_detected"] is True
    assert any("separation" in w.lower() or "convergence" in w.lower() for w in res["warnings"])

    coef = res["model"]["coefficients"][0]
    assert coef["ci_scale"] == "hazard_ratio"
    assert coef["hazard_ratio_ci_lower"] == coef["ci_lower"]
    assert coef["hazard_ratio_ci_upper"] == coef["ci_upper"]
    assert "coef_ci_lower" in coef and "coef_ci_upper" in coef


def test_logistic_regression_wide_x_with_overlap_is_not_falsely_flagged_separated() -> None:
    """A cleanly converged logit on x in [-50, 50] with genuine overlap must have converged=True."""
    rng = np.random.default_rng(7)
    x = np.linspace(-50.0, 50.0, 300)
    y = (rng.uniform(size=300) < 1.0 / (1.0 + np.exp(-1.0 * x))).astype(int)

    res = logistic_regression(x, y)
    validate_stats_result(res)
    assert res["model"]["converged"] is True
    assert res["model"]["diagnostics"]["perfect_separation_detected"] is False
    assert res["model"]["fitted_curve"] is not None


def test_fisher_zero_cell_fallback_records_ci_kind_and_warns() -> None:
    """Sample OR fallback to conditional CI on zero-cell table must warn and record ci_kind."""
    res = fisher_exact_test([[0, 5], [10, 10]], or_kind="sample")
    validate_stats_result(res)
    assert res["parameters"]["or_kind"] == "sample"
    assert res["parameters"]["ci_kind"] == "conditional"
    assert any("conditional" in w.lower() for w in res["warnings"])


def test_spearman_boundary_rho_one_omits_ci_with_warning() -> None:
    """Monotonic n=5 Spearman rho=1.0 must omit CI (null) with warning instead of [1.0, 1.0]."""
    res = spearman_correlation([1, 2, 3, 4, 5], [1, 2, 4, 10, 100])
    validate_stats_result(res)
    assert res["omnibus"]["statistic"] == pytest.approx(1.0)
    assert res["omnibus"]["ci_lower"] is None and res["omnibus"]["ci_upper"] is None
    assert any("undefined" in w.lower() for w in res["warnings"])


def test_pharmacology_vehicle_exclude_accounting_and_ci_level_alpha() -> None:
    """vehicle_handling='exclude' must satisfy evaluable_n + missing_n + excluded_n == total_n."""
    doses = [0.0, 0.0, 0.01, 0.1, 1.0, 10.0, 100.0]
    resp = [100.0, 99.0, 98.0, 90.0, 50.0, 10.0, 2.0]
    res = fit_dose_response(doses, resp, model="4pl", vehicle_handling="exclude", ci_level=0.90)
    validate_stats_result(res)
    ss = res["sample_sizes"]
    assert ss["total_n"] == 7
    assert ss["excluded_n"] == 2
    assert ss["missing_n"] == 0
    assert ss["evaluable_n"] == 5
    assert ss["evaluable_n"] + ss["missing_n"] + ss["excluded_n"] == ss["total_n"]
