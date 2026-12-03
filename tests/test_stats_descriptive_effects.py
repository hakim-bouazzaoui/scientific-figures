"""TDD unit, numerical-oracle, edge-case, and lazy-import tests for descriptive & effects."""

from __future__ import annotations

import math
import subprocess
import sys
import warnings
from pathlib import Path

import numpy as np
import pytest

from scifig.stats import (
    canonical_stats_sha256,
    load_stats_result,
    validate_stats_result,
    write_stats_result,
)
from scifig.stats.descriptive import describe, describe_proportions, proportion_ci
from scifig.stats.effects import (
    cliffs_delta,
    cohens_d,
    epsilon_squared,
    estimate_effect,
    eta_squared,
    glass_delta,
    hedges_g,
    hedges_j,
    hodges_lehmann,
    kendalls_w,
    mean_difference,
    odds_ratio,
    omega_squared,
    rank_biserial,
    risk_difference,
    risk_ratio,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Lazy-import isolation
# ---------------------------------------------------------------------------


def test_lazy_import_isolation_descriptive_and_effects() -> None:
    code = (
        "import sys, scifig, scifig.stats, scifig.stats.descriptive, scifig.stats.effects; "
        "bad = [m for m in ('scipy', 'statsmodels', 'lifelines') if m in sys.modules]; "
        "assert not bad, f'Eagerly imported: {bad}'; "
        "print('OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == "OK"


# ---------------------------------------------------------------------------
# Descriptive statistics: continuous (Feature #10)
# ---------------------------------------------------------------------------


def test_describe_continuous_numerical_oracle_and_missing_accounting(tmp_path: Path) -> None:
    import scipy.stats as st

    raw = [10.0, 12.0, None, 11.5, 13.0, float("nan"), 9.5, 14.0]
    clean = np.array([10.0, 12.0, 11.5, 13.0, 9.5, 14.0], dtype=float)

    res = describe(raw, group_name="treated")
    validate_stats_result(res)

    assert res["schema_version"] == 1
    assert res["engine"]["name"] == "scipy"
    assert res["sample_sizes"]["total_n"] == 8
    assert res["sample_sizes"]["evaluable_n"] == 6
    assert res["sample_sizes"]["missing_n"] == 2
    assert res["sample_sizes"]["n_per_group"] == {"treated": 6}

    item = res["descriptives"][0]
    assert item["group"] == "treated"
    assert item["n"] == 6
    assert item["missing_n"] == 2
    assert item["mean"] == pytest.approx(float(np.mean(clean)), rel=1e-12)
    assert item["median"] == pytest.approx(float(np.median(clean)), rel=1e-12)
    assert item["sd"] == pytest.approx(float(np.std(clean, ddof=1)), rel=1e-12)
    assert item["sem"] == pytest.approx(float(np.std(clean, ddof=1) / math.sqrt(6)), rel=1e-12)
    assert item["q1"] == pytest.approx(10.375, rel=1e-12)
    assert item["q3"] == pytest.approx(12.75, rel=1e-12)
    assert item["iqr"] == pytest.approx(2.375, rel=1e-12)
    assert item["min"] == pytest.approx(9.5, rel=1e-12)
    assert item["max"] == pytest.approx(14.0, rel=1e-12)

    t_crit = float(st.t.ppf(0.975, df=5))
    half = t_crit * float(np.std(clean, ddof=1) / math.sqrt(6))
    assert item["ci_lower"] == pytest.approx(float(np.mean(clean)) - half, rel=1e-12)
    assert item["ci_upper"] == pytest.approx(float(np.mean(clean)) + half, rel=1e-12)
    assert item["ci_method"] == "t_interval"

    out = write_stats_result(res, tmp_path / "desc.json")
    loaded = load_stats_result(out)
    assert canonical_stats_sha256(loaded) == canonical_stats_sha256(res)


def test_describe_grouped_dict_and_rows_and_bootstrap_determinism() -> None:
    grouped = {
        "Control": [5.0, 6.0, 7.0, 8.0, 9.0],
        "Drug": [10.0, 12.0, 11.0, 13.0, 14.0],
    }
    res1 = describe(grouped, ci_method="bootstrap", seed=42, n_resamples=500)
    res2 = describe(grouped, ci_method="bootstrap", seed=42, n_resamples=500)
    validate_stats_result(res1)
    assert [d["group"] for d in res1["descriptives"]] == ["Control", "Drug"]
    assert res1["descriptives"][0]["ci_lower"] == res2["descriptives"][0]["ci_lower"]
    assert res1["descriptives"][0]["ci_upper"] == res2["descriptives"][0]["ci_upper"]
    assert res1["descriptives"][0]["ci_method"] == "bootstrap_percentile"
    assert res1["parameters"]["seed"] == 42

    # Tabular rows with explicit group order and median bootstrap
    rows = [
        {"group": "B", "val": "20"},
        {"group": "A", "val": "1"},
        {"group": "A", "val": "2"},
        {"group": "A", "val": "3"},
        {"group": "B", "val": "22"},
        {"group": "B", "val": "NA"},
    ]
    res_rows = describe(
        rows,
        value_col="val",
        group_col="group",
        groups=["A", "B"],
        ci_method="bootstrap",
        bootstrap_stat="median",
        seed=7,
        n_resamples=400,
    )
    validate_stats_result(res_rows)
    assert [d["group"] for d in res_rows["descriptives"]] == ["A", "B"]
    assert res_rows["descriptives"][1]["missing_n"] == 1
    assert res_rows["descriptives"][0]["ci_method"] == "bootstrap_percentile_median"


def test_describe_n1_and_zero_variance_edge_cases() -> None:
    res_n1 = describe([42.0])
    validate_stats_result(res_n1)
    item = res_n1["descriptives"][0]
    assert item["n"] == 1
    assert item["mean"] == 42.0
    assert item["median"] == 42.0
    assert item["iqr"] == 0.0
    assert item["sd"] is None
    assert item["sem"] is None
    assert item["ci_lower"] is None
    assert item["ci_upper"] is None
    assert any("n=1" in w for w in res_n1["warnings"])

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        res_const_t = describe([5.0, 5.0, 5.0], ci_method="t_interval")
        res_const_b = describe([5.0, 5.0, 5.0], ci_method="bootstrap", seed=0, n_resamples=300)
    runtime_warns = [w for w in caught if issubclass(w.category, RuntimeWarning)]
    assert runtime_warns == []

    for res in (res_const_t, res_const_b):
        validate_stats_result(res)
        d = res["descriptives"][0]
        assert d["sd"] == 0.0
        assert d["sem"] == 0.0
        assert d["ci_lower"] == 5.0
        assert d["ci_upper"] == 5.0
        assert any("zero variance" in w.lower() for w in res["warnings"])


def test_describe_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError):
        describe([])
    with pytest.raises(ValueError):
        describe([None, float("nan"), "NA"])
    with pytest.raises(ValueError):
        describe({"A": [1.0, 2.0], "B": [None, "NA"]})
    with pytest.raises(ValueError):
        describe([1.0, float("inf"), 2.0])
    with pytest.raises(TypeError):
        describe([True, False, True])
    with pytest.raises((TypeError, ValueError)):
        describe({0: [1.0, 2.0, 3.0]})
    with pytest.raises(ValueError):
        describe({"   ": [1.0, 2.0, 3.0]})
    with pytest.raises(ValueError):
        describe([1.0, 2.0, 3.0], ci_level=1.5)
    with pytest.raises(ValueError):
        describe([1.0, 2.0, 3.0], ci_method="invalid")


# ---------------------------------------------------------------------------
# Descriptive statistics: proportions (Feature #10)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("method,sm_method", [("wilson", "wilson"), ("clopper_pearson", "beta")])
@pytest.mark.parametrize("events,total", [(3, 10), (0, 10), (10, 10), (0, 1), (1, 1)])
def test_proportion_ci_matches_statsmodels_oracle(
    method: str, sm_method: str, events: int, total: int
) -> None:
    from statsmodels.stats.proportion import proportion_confint

    lo, hi = proportion_ci(events, total, ci_level=0.95, method=method)
    ref_lo, ref_hi = proportion_confint(events, total, alpha=0.05, method=sm_method)
    assert lo == pytest.approx(float(ref_lo), abs=1e-12)
    assert hi == pytest.approx(float(ref_hi), abs=1e-12)
    assert 0.0 <= lo <= events / total <= hi <= 1.0


def test_describe_proportions_all_input_forms_and_validation() -> None:
    # Scalar events/total
    r1 = describe_proportions(events=3, total=10, ci_method="clopper_pearson", group_name="CohortA")
    validate_stats_result(r1)
    assert r1["engine"]["name"] == "statsmodels"
    d1 = r1["descriptives"][0]
    assert d1["events"] == 3
    assert d1["total"] == 10
    assert d1["proportion"] == pytest.approx(0.3)
    assert d1["ci_method"] == "clopper_pearson"

    # Dict of counts
    r2 = describe_proportions({"Ctrl": (0, 10), "Trt": {"events": 10, "total": 10}}, ci_method="wilson")
    validate_stats_result(r2)
    assert r2["descriptives"][0]["ci_lower"] == 0.0
    assert r2["descriptives"][1]["ci_upper"] == 1.0

    # Binary array with missing tokens
    r3 = describe_proportions(
        {"ArmA": [1, 0, "yes", "no", None, "NA"], "ArmB": [True, True, False, "event"]},
        ci_method="wilson",
    )
    validate_stats_result(r3)
    assert r3["descriptives"][0]["events"] == 2
    assert r3["descriptives"][0]["total"] == 4
    assert r3["descriptives"][0]["missing_n"] == 2
    assert r3["descriptives"][1]["events"] == 3
    assert r3["descriptives"][1]["total"] == 4

    # Pre-aggregated tabular rows
    rows = [
        {"arm": "Placebo", "responders": "6", "n_total": "30"},
        {"arm": "Active", "responders": "12", "n_total": "30"},
    ]
    r4 = describe_proportions(rows, group_col="arm", events_col="responders", total_col="n_total")
    validate_stats_result(r4)
    assert [d["proportion"] for d in r4["descriptives"]] == [pytest.approx(0.2), pytest.approx(0.4)]

    # Invalid inputs
    with pytest.raises(ValueError):
        proportion_ci(-1, 10)
    with pytest.raises(ValueError):
        proportion_ci(11, 10)
    with pytest.raises(ValueError):
        proportion_ci(0, 0)
    with pytest.raises(TypeError):
        proportion_ci(True, 10)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Effect sizes & CIs (Feature #20)
# ---------------------------------------------------------------------------


def test_standardized_mean_differences_oracles() -> None:
    a = [10.0, 12.0, 11.5, 13.0, 9.5, 14.0]
    b = [7.0, 8.5, 6.5, 9.0, 8.0, 7.5]

    # Exact closed-form proof for Hedges J(2) = 1 / sqrt(pi)
    assert hedges_j(2) == pytest.approx(1.0 / math.sqrt(math.pi), rel=1e-12)
    with pytest.raises(ValueError):
        hedges_j(1)

    d_res = cohens_d(a, b)
    assert d_res["effect_size_name"] == "cohens_d"
    sp_ref = math.sqrt((5 * np.var(a, ddof=1) + 5 * np.var(b, ddof=1)) / 10.0)
    assert d_res["effect_size"] == pytest.approx((np.mean(a) - np.mean(b)) / sp_ref, rel=1e-12)
    assert d_res["ci_lower"] < d_res["effect_size"] < d_res["ci_upper"]

    g_res = hedges_g(a, b)
    assert g_res["effect_size_name"] == "hedges_g"
    assert g_res["parameters"]["correction_factor_j"] == pytest.approx(hedges_j(10), rel=1e-12)
    assert g_res["effect_size"] == pytest.approx(d_res["effect_size"] * hedges_j(10), rel=1e-12)
    assert g_res["ci_lower"] < g_res["effect_size"] < g_res["ci_upper"]

    gl_res = glass_delta(a, b, control="y")
    assert gl_res["effect_size_name"] == "glass_delta"
    s_b = float(np.std(b, ddof=1))
    assert gl_res["effect_size"] == pytest.approx((np.mean(a) - np.mean(b)) / s_b, rel=1e-12)

    # Paired Cohen's dz & Hedges' gz
    dz = cohens_d([10, 12, 11.5, 13, 9.5], [8, 9.5, 9, 10, 8.5], paired=True)
    assert dz["effect_size_name"] == "cohens_dz"
    gz = hedges_g([10, 12, 11.5, 13, 9.5], [8, 9.5, 9, 10, 8.5], paired=True)
    assert gz["effect_size_name"] == "hedges_gz"
    assert gz["effect_size"] == pytest.approx(dz["effect_size"] * hedges_j(4), rel=1e-12)

    # Paired Hedges' g with n=2 -> df=1 must raise ValueError
    with pytest.raises(ValueError):
        hedges_g([1.0, 2.0], [3.0, 4.0], paired=True)


def test_mean_difference_oracles_and_zero_variance() -> None:
    import scipy.stats as st

    x = [10.0, 12.0, 11.5, 13.0, 9.5]
    y = [7.0, 8.5, 6.5, 9.0, 8.0, 7.5]

    for method, eq in [("welch", False), ("student", True)]:
        res = mean_difference(x, y, method=method)
        ci_ref = st.ttest_ind(x, y, equal_var=eq).confidence_interval(0.95)
        assert res["effect_size"] == pytest.approx(3.45, rel=1e-12)
        assert res["ci_lower"] == pytest.approx(float(ci_ref.low), rel=1e-12)
        assert res["ci_upper"] == pytest.approx(float(ci_ref.high), rel=1e-12)

    # Paired
    a = [10.0, 12.0, 11.5, 13.0, 9.5]
    b = [8.0, 9.5, 9.0, 10.0, 8.5]
    res_p = mean_difference(a, b, paired=True, method="paired")
    ci_ref_p = st.ttest_rel(a, b).confidence_interval(0.95)
    assert res_p["effect_size"] == pytest.approx(2.2, rel=1e-12)
    assert res_p["ci_lower"] == pytest.approx(float(ci_ref_p.low), rel=1e-12)
    assert res_p["ci_upper"] == pytest.approx(float(ci_ref_p.high), rel=1e-12)

    with pytest.raises(ValueError):
        mean_difference(a, b, paired=True, method="welch")

    # Zero variance without RuntimeWarning
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        md_same = mean_difference([5.0, 5.0, 5.0], [5.0, 5.0, 5.0])
        md_diff = mean_difference([10.0, 10.0, 10.0], [5.0, 5.0, 5.0])
        d_same = cohens_d([5.0, 5.0, 5.0], [5.0, 5.0, 5.0])
        d_diff = cohens_d([10.0, 10.0, 10.0], [5.0, 5.0, 5.0])
    assert [w for w in caught if issubclass(w.category, RuntimeWarning)] == []
    assert md_same["effect_size"] == 0.0 and md_same["ci_lower"] == 0.0 and md_same["ci_upper"] == 0.0
    assert md_diff["effect_size"] == 5.0 and md_diff["ci_lower"] == 5.0 and md_diff["ci_upper"] == 5.0
    assert d_same["effect_size"] == 0.0 and d_same["ci_lower"] == 0.0
    assert d_diff["effect_size"] is None and d_diff["ci_lower"] is None and d_diff["warnings"]


def test_nonparametric_effects_oracles_and_ties() -> None:
    x2 = [10, 12, 14, 16, 18, 20]
    y2 = [5, 6, 8, 9, 11, 13]
    hl = hodges_lehmann(x2, y2, ci_method="exact")
    assert hl["effect_size"] == pytest.approx(6.5, rel=1e-12)
    assert hl["ci_lower"] == pytest.approx(1.0, rel=1e-12)
    assert hl["ci_upper"] == pytest.approx(11.0, rel=1e-12)

    # Small n Hodges-Lehmann exact CI -> None + warning
    hl_small = hodges_lehmann([1.0, 2.0], [3.0, 4.0], ci_method="exact")
    assert hl_small["ci_lower"] is None and hl_small["ci_upper"] is None
    assert hl_small["warnings"]

    # Paired Hodges-Lehmann (Walsh averages)
    hl_p = hodges_lehmann([10, 12, 14, 16, 18, 20], [8, 9, 11, 12, 15, 16], paired=True, ci_method="exact")
    assert hl_p["effect_size_name"] == "hodges_lehmann_pseudomedian"
    assert hl_p["ci_lower"] is not None and hl_p["ci_lower"] <= hl_p["effect_size"] <= hl_p["ci_upper"]

    # Ties: rank_biserial == cliffs_delta == 0.0
    xt = [1, 2, 2, 5, 7]
    yt = [2, 2, 3, 4]
    rb_t = rank_biserial(xt, yt, ci_method="bootstrap", seed=0, n_resamples=400)
    cd_t = cliffs_delta(xt, yt, ci_method="bootstrap", seed=0, n_resamples=400)
    assert rb_t["effect_size"] == pytest.approx(0.0, abs=1e-12)
    assert cd_t["effect_size"] == pytest.approx(0.0, abs=1e-12)

    # Strict separation
    assert rank_biserial([10, 11, 12], [1, 2, 3], ci_method=None)["effect_size"] == pytest.approx(1.0)
    assert cliffs_delta([1, 2, 3], [10, 11, 12], ci_method="analytic")["effect_size"] == pytest.approx(-1.0)

    # Paired rank-biserial all-zero diffs
    rb_zero = rank_biserial([5.0, 6.0, 7.0], [5.0, 6.0, 7.0], paired=True)
    assert rb_zero["effect_size"] == 0.0
    assert rb_zero["warnings"]


def test_omnibus_effects_oracles_and_constant_guards() -> None:
    import scipy.stats as st

    g1 = [10.0, 11.0, 12.0, 13.0]
    g2 = [14.0, 15.0, 16.0, 17.0]
    g3 = [20.0, 21.0, 22.0, 23.0]

    e2 = eta_squared([g1, g2, g3])
    o2 = omega_squared([g1, g2, g3])
    ep2 = epsilon_squared([g1, g2, g3])
    assert e2["effect_size"] == pytest.approx(0.9310872894333844, rel=1e-12)
    assert o2["effect_size"] == pytest.approx(0.9088145896656535, rel=1e-12)
    assert ep2["effect_size"] == pytest.approx(9.846153846153847 / 11.0, rel=1e-12)

    # Kendall's W with ties matches Friedman / (n*(k-1))
    blocks = [[1, 2, 3], [1, 2, 3], [1, 2, 2], [2, 2, 3], [1, 3, 3]]
    kw = kendalls_w(blocks)
    cols = np.asarray(blocks, dtype=float).T
    q_ref = float(st.friedmanchisquare(*cols).statistic)
    assert kw["effect_size"] == pytest.approx(q_ref / (5 * 2), rel=1e-12)

    # Kendall's W supports k=2 conditions
    kw2 = kendalls_w([[1.0, 2.0], [1.0, 2.0], [1.0, 2.0]])
    assert kw2["effect_size"] == pytest.approx(1.0, rel=1e-12)

    # Constant arrays: zero RuntimeWarning, 0.0 + warning
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        e_const = eta_squared([[5.0, 5.0], [5.0, 5.0]])
        o_const = omega_squared([[5.0, 5.0], [5.0, 5.0]])
        ep_const = epsilon_squared([[5.0, 5.0], [5.0, 5.0]])
        kw_const = kendalls_w([[1.0, 1.0, 1.0], [2.0, 2.0, 2.0]])
    assert [w for w in caught if issubclass(w.category, RuntimeWarning)] == []
    for item in (e_const, o_const, ep_const, kw_const):
        assert item["effect_size"] == 0.0
        assert item["warnings"]


def test_binary_2x2_effects_oracles_and_haldane_zero_cells() -> None:
    or_res = odds_ratio([[12, 18], [6, 24]])
    rr_res = risk_ratio(12, 30, 6, 30)
    rd_res = risk_difference(12, 30, 6, 30)

    assert or_res["effect_size"] == pytest.approx(2.6666666666666665, rel=1e-12)
    assert or_res["ci_lower"] == pytest.approx(0.8402207696930695, rel=1e-10)
    assert or_res["ci_upper"] == pytest.approx(8.4633841099986, rel=1e-10)

    assert rr_res["effect_size"] == pytest.approx(2.0, rel=1e-12)
    assert rr_res["ci_lower"] == pytest.approx(0.8641064944161723, rel=1e-10)
    assert rr_res["ci_upper"] == pytest.approx(4.629059063724054, rel=1e-10)

    assert rd_res["effect_size"] == pytest.approx(0.2, rel=1e-12)
    assert rd_res["ci_lower"] == pytest.approx(-0.03171876708172561, rel=1e-10)
    assert rd_res["ci_upper"] == pytest.approx(0.4055997171526441, rel=1e-10)

    # Zero-cell Haldane-Anscombe (+0.5 to ALL 4 cells!)
    or_zero_adj = odds_ratio([[0, 10], [5, 15]], haldane_correction=True)
    expected_haldane_or = (0.5 * 15.5) / (10.5 * 5.5)
    assert or_zero_adj["effect_size"] == pytest.approx(expected_haldane_or, rel=1e-12)
    assert or_zero_adj["ci_lower"] is not None and or_zero_adj["ci_upper"] is not None
    assert any("haldane" in w.lower() for w in or_zero_adj["warnings"])

    # Unadjusted zero-cell sanitizes non-finite cleanly
    or_zero_raw = odds_ratio([[10, 0], [5, 15]], haldane_correction=False)
    assert or_zero_raw["effect_size"] is None
    assert or_zero_raw["ci_lower"] is None and or_zero_raw["ci_upper"] is None

    # Risk difference works cleanly even with zero cells
    rd_zero = risk_difference(0, 10, 5, 20)
    assert -1.0 <= rd_zero["ci_lower"] <= rd_zero["effect_size"] <= rd_zero["ci_upper"] <= 1.0

    # Zero row sum must fail
    with pytest.raises(ValueError):
        odds_ratio([[0, 0], [5, 5]])


def test_estimate_effect_schema_validated_roundtrip(tmp_path: Path) -> None:
    res_pair = estimate_effect(
        "hedges_g",
        [10.0, 12.0, 11.5, 13.0],
        [7.0, 8.5, 6.5, 9.0],
        group1="Treated",
        group2="Vehicle",
    )
    validate_stats_result(res_pair)
    assert res_pair["comparisons"][0]["effect_size_name"] == "hedges_g"
    assert res_pair["comparisons"][0]["group1"] == "Treated"

    res_omni = estimate_effect(
        "eta_squared",
        {"A": [1.0, 2.0, 3.0], "B": [4.0, 5.0, 6.0], "C": [7.0, 8.0, 9.0]},
    )
    validate_stats_result(res_omni)
    assert res_omni["omnibus"]["effect_size_name"] == "eta_squared"

    res_or = estimate_effect("odds_ratio", [[12, 18], [6, 24]], group1="Exposed", group2="Unexposed")
    validate_stats_result(res_or)
    out = write_stats_result(res_or, tmp_path / "or.json")
    assert load_stats_result(out)["comparisons"][0]["effect_size"] == pytest.approx(8 / 3)


def test_iter2_descriptive_and_effects_regressions() -> None:
    # 1. describe_proportions per-row count validation BEFORE summing
    with pytest.raises(ValueError, match="events"):
        describe_proportions(
            [{"group": "G1", "events": 12, "total": 10}, {"group": "G1", "events": 0, "total": 10}],
            events_col="events",
            total_col="total",
            group_col="group",
        )
    with pytest.raises(ValueError, match="events"):
        describe_proportions(
            [{"group": "G1", "events": -3, "total": 10}, {"group": "G1", "events": 8, "total": 10}],
            events_col="events",
            total_col="total",
            group_col="group",
        )
    with pytest.raises(ValueError, match="total"):
        describe_proportions(
            [{"group": "G1", "events": 0, "total": -2}, {"group": "G1", "events": 2, "total": 10}],
            events_col="events",
            total_col="total",
            group_col="group",
        )

    # 2. estimate_effect("glass_delta", ..., control="x" vs "y") design.control_group
    gd_x = estimate_effect(
        "glass_delta", [10.0, 12.0, 14.0], [1.0, 2.0, 3.0], control="x", group1="ControlX", group2="TreatedY"
    )
    validate_stats_result(gd_x)
    assert gd_x["design"]["control_group"] == "ControlX"
    assert gd_x["parameters"]["control"] == "x"

    gd_y = estimate_effect(
        "glass_delta", [10.0, 12.0, 14.0], [1.0, 2.0, 3.0], control="y", group1="TreatedX", group2="ControlY"
    )
    validate_stats_result(gd_y)
    assert gd_y["design"]["control_group"] == "ControlY"
    assert gd_y["parameters"]["control"] == "y"

    # 3. Paired hodges_lehmann bootstrap enforces n_resamples >= 100
    with pytest.raises(ValueError, match="n_resamples"):
        hodges_lehmann([1, 2, 3, 4, 5], [2, 3, 5, 6, 8], paired=True, ci_method="bootstrap", n_resamples=10)

    # 4. risk_ratio(haldane_correction=False) accurate warning on finite Katz bounds vs null bounds
    rr_fin1 = risk_ratio(10, 10, 5, 10, haldane_correction=False)
    assert rr_fin1["effect_size"] == pytest.approx(2.0)
    assert rr_fin1["ci_lower"] is not None and rr_fin1["ci_upper"] is not None
    assert all("recorded as null" not in w for w in rr_fin1["warnings"])
    assert any("non-event" in w.lower() for w in rr_fin1["warnings"])

    rr_fin2 = risk_ratio(5, 5, 5, 5, haldane_correction=False)
    assert rr_fin2["effect_size"] == pytest.approx(1.0)
    assert rr_fin2["ci_lower"] == pytest.approx(1.0) and rr_fin2["ci_upper"] == pytest.approx(1.0)
    assert all("recorded as null" not in w for w in rr_fin2["warnings"])

    rr_null = risk_ratio(0, 10, 5, 10, haldane_correction=False)
    assert rr_null["ci_lower"] is None and rr_null["ci_upper"] is None
    assert any("recorded as null" in w for w in rr_null["warnings"])

    # 5. hedges_g accepts single-use generators cleanly and rejects str/bytes
    g_list = hedges_g([10.0, 12.0, 14.0, 16.0], [5.0, 6.0, 7.0, 8.0])
    g_gen = hedges_g((v for v in [10.0, 12.0, 14.0, 16.0]), (v for v in [5.0, 6.0, 7.0, 8.0]))
    assert g_gen["effect_size"] == pytest.approx(g_list["effect_size"], rel=1e-12)
    gp_list = hedges_g([10.0, 12.0, 14.0, 16.0], [8.0, 9.0, 11.0, 12.0], paired=True)
    gp_gen = hedges_g((v for v in [10.0, 12.0, 14.0, 16.0]), (v for v in [8.0, 9.0, 11.0, 12.0]), paired=True)
    assert gp_gen["effect_size"] == pytest.approx(gp_list["effect_size"], rel=1e-12)
    with pytest.raises(TypeError):
        hedges_g("1234", [1.0, 2.0, 3.0])

    # 6. cliffs_delta complete separation warns on boundary collapse
    cd_sep_an = cliffs_delta([10, 11, 12, 13], [1, 2, 3, 4], ci_method="analytic")
    assert cd_sep_an["effect_size"] == pytest.approx(1.0)
    assert any("complete separation" in w.lower() for w in cd_sep_an["warnings"])
    cd_sep_bt = cliffs_delta([1, 2, 3, 4], [10, 11, 12, 13], ci_method="bootstrap", seed=0, n_resamples=200)
    assert cd_sep_bt["effect_size"] == pytest.approx(-1.0)
    assert any("complete separation" in w.lower() for w in cd_sep_bt["warnings"])

    # 7. Duplicate whitespace-stripped keys & str/bytes rejection in multigroup & kendalls_w
    with pytest.raises(ValueError, match="Duplicate"):
        eta_squared({"A": [1.0, 2.0], " A ": [3.0, 4.0], "B": [5.0, 6.0]})
    with pytest.raises(ValueError, match="Duplicate"):
        kendalls_w({"T1": [1, 2, 3], " T1 ": [2, 3, 4], "T2": [3, 4, 5]})
    with pytest.raises(TypeError):
        kendalls_w({"T1": "123", "T2": [2, 3, 4]})


def test_m1a_iter3_remediations_descriptive_and_effects() -> None:
    """Regression coverage for Iteration 3 remediations (N1, N2, N4, pharmacology polish)."""

    pd = pytest.importorskip("pandas")

    # N1: Reject float('nan') / np.nan / float('inf') / pd.NA in group labels (describe & describe_proportions)
    df_desc = pd.DataFrame({"group": ["A", "A", np.nan, "B", "B"], "value": [1.0, 2.0, 3.0, 4.0, 5.0]})
    with pytest.raises(ValueError, match="group label"):
        describe(df_desc, value_col="value", group_col="group")

    df_desc_na = pd.DataFrame(
        {"group": pd.Series(["A", "A", pd.NA, "B", "B"], dtype="string"), "value": [1.0, 2.0, 3.0, 4.0, 5.0]}
    )
    with pytest.raises(ValueError, match="group label"):
        describe(df_desc_na, value_col="value", group_col="group")

    with pytest.raises(ValueError, match="group label"):
        describe([{"group": "A", "value": 1.0}, {"group": float("inf"), "value": 2.0}], value_col="value", group_col="group")

    df_prop_counts = pd.DataFrame({"group": ["A", np.nan], "events": [3, 4], "total": [10, 10]})
    with pytest.raises(ValueError, match="group label"):
        describe_proportions(df_prop_counts, events_col="events", total_col="total", group_col="group")

    df_prop_counts_na = pd.DataFrame(
        {"group": pd.Series(["A", pd.NA], dtype="string"), "events": [3, 4], "total": [10, 10]}
    )
    with pytest.raises(ValueError, match="group label"):
        describe_proportions(df_prop_counts_na, events_col="events", total_col="total", group_col="group")

    df_prop_bin = pd.DataFrame({"group": ["A", "A", np.nan, "B", "B"], "event": [1, 0, 1, 1, 1]})
    with pytest.raises(ValueError, match="group label"):
        describe_proportions(df_prop_bin, event_col="event", group_col="group")

    # N1/N5: Nullable pandas numeric values with pd.NA are cleanly counted as missing
    df_na_val = pd.DataFrame({"group": ["A", "A", "A", "A"], "value": [1.0, pd.NA, 3.0, 4.0]})
    r_na_val = describe(df_na_val, value_col="value", group_col="group")
    validate_stats_result(r_na_val)
    assert r_na_val["sample_sizes"]["evaluable_n"] == 3
    assert r_na_val["sample_sizes"]["missing_n"] == 1

    # N2: Reject identical whitespace-stripped group1/group2 in estimate_effect
    with pytest.raises(ValueError, match="distinct"):
        estimate_effect("cohens_d", [1.0, 2.0, 3.0], [4.0, 5.0, 6.0], group1="A", group2=" A ")

    # N4: Zero RuntimeWarning leaks in mean_difference (single zero-var & near-constant paired)
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        md_w = mean_difference([5.0, 5.0, 5.0], [1.0, 2.0, 3.0, 4.0], method="welch")
        md_s = mean_difference([5.0, 5.0, 5.0], [1.0, 2.0, 3.0, 4.0], method="student")
        md_p = mean_difference([0.1, 0.2, 0.3, 0.4], [0.2, 0.3, 0.4, 0.5], paired=True, method="paired")
    assert md_w["effect_size"] == pytest.approx(2.5)
    assert md_s["effect_size"] == pytest.approx(2.5)
    assert md_p["effect_size"] == pytest.approx(-0.1)

    # Polish: Multi-group fit_dose_response stores stripped dose_unit matching single-group mode
    from scifig.stats.pharmacology import fit_dose_response

    doses = [0.001, 0.01, 0.1, 1.0, 10.0, 100.0]
    r_g1 = [98.0, 92.0, 75.0, 45.0, 15.0, 5.0]
    r_g2 = [99.0, 96.0, 88.0, 68.0, 30.0, 10.0]
    dr = fit_dose_response(
        doses + doses,
        r_g1 + r_g2,
        groups=["DrugA"] * len(doses) + ["DrugB"] * len(doses),
        dose_unit="  uM  ",
    )
    validate_stats_result(dr)
    assert dr["parameters"]["dose_unit"] == "uM"


def test_m1a_iter4_duplicate_groups_and_read_table_rows(tmp_path: Path) -> None:
    """Regression coverage for Iteration 4 defects I3-1 (descriptive) and C2-1 (_common.read_table_rows)."""

    from scifig.stats._common import read_table_rows

    # I3-1: Reject duplicate stripped group names in describe & describe_proportions
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        describe({"A": [1.0, 2.0, 3.0], "B": [4.0, 5.0, 6.0]}, groups=["A", " A "])
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        describe(
            [{"group": "A", "value": 1.0}, {"group": "B", "value": 2.0}],
            value_col="value",
            group_col="group",
            groups=["A", " A "],
        )
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        describe_proportions({"A": (3, 10), "B": (5, 10)}, groups=["A", " A "])
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        describe_proportions(
            [{"group": "A", "events": 3, "total": 10}, {"group": "B", "events": 5, "total": 10}],
            events_col="events",
            total_col="total",
            group_col="group",
            groups=["A", " A "],
        )
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        describe_proportions(
            [{"group": "A", "event": 1}, {"group": "B", "event": 0}],
            event_col="event",
            group_col="group",
            groups=["A", " A "],
        )

    # C2-1: _common.read_table_rows rejects truncated rows, extra columns, duplicate & blank headers
    short_csv = tmp_path / "short.csv"
    short_csv.write_text("a,b\n1,2\n3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="row 2"):
        read_table_rows(short_csv)

    extra_csv = tmp_path / "extra.csv"
    extra_csv.write_text("a,b\n1,2\n3,4,5\n", encoding="utf-8")
    with pytest.raises(ValueError, match="row 2"):
        read_table_rows(extra_csv)

    dup_hdr = tmp_path / "dup_hdr.csv"
    dup_hdr.write_text("a,b,b\n1,2,3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        read_table_rows(dup_hdr)

    dup_hdr_ws = tmp_path / "dup_hdr_ws.csv"
    dup_hdr_ws.write_text("a,b, b \n1,2,3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        read_table_rows(dup_hdr_ws)

    blank_hdr = tmp_path / "blank_hdr.csv"
    blank_hdr.write_text("a,,b\n1,2,3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="blank"):
        read_table_rows(blank_hdr)

    # Well-formed empty cell ("1,") has 2 columns and MUST succeed
    valid_empty = tmp_path / "valid_empty.csv"
    valid_empty.write_text("a,b\n1,\n2,3\n", encoding="utf-8")
    rows, cols, digest = read_table_rows(valid_empty)
    assert cols == ["a", "b"]
    assert rows == [{"a": "1", "b": ""}, {"a": "2", "b": "3"}]
    assert len(digest) == 64


def test_effects_4arg_2x2_and_bootstrap_ci() -> None:
    from scifig.stats.effects import bootstrap_ci

    # 4-arg (a, b, c, d) form matches 2x2 table [[12, 3], [4, 11]]
    or_4 = odds_ratio(12, 3, 4, 11)
    or_tbl = odds_ratio([[12, 3], [4, 11]])
    assert or_4["effect_size"] == pytest.approx(11.0, rel=1e-12)
    assert or_4["ci_lower"] == pytest.approx(or_tbl["ci_lower"], rel=1e-12)
    assert or_4["ci_upper"] == pytest.approx(or_tbl["ci_upper"], rel=1e-12)

    rr_4 = risk_ratio(12, 3, 4, 11)
    rr_tbl = risk_ratio([[12, 3], [4, 11]])
    assert rr_4["effect_size"] == pytest.approx(3.0, rel=1e-12)
    assert rr_4["ci_lower"] == pytest.approx(rr_tbl["ci_lower"], rel=1e-12)

    rd_4 = risk_difference(12, 3, 4, 11)
    rd_tbl = risk_difference([[12, 3], [4, 11]])
    assert rd_4["effect_size"] == pytest.approx(8.0 / 15.0, rel=1e-12)
    assert rd_4["ci_lower"] == pytest.approx(rd_tbl["ci_lower"], rel=1e-12)

    # Deterministic bootstrap_ci (1-sample, 2-sample independent, paired, custom stat_fn)
    a = [2.0, 4.0, 6.0, 8.0, 10.0]
    b = [10.0, 12.0, 14.0, 16.0, 18.0, 20.0]
    b1 = bootstrap_ci(a, b, seed=42, n_resamples=500)
    b2 = bootstrap_ci(a, b, seed=42, n_resamples=500)
    assert b1 == b2
    assert b1["effect_size"] == pytest.approx(-9.0, abs=1e-12)
    assert b1["ci_lower"] < b1["effect_size"] < b1["ci_upper"]

    b_1s = bootstrap_ci(a, seed=7, n_resamples=400)
    assert b_1s["effect_size"] == pytest.approx(6.0, abs=1e-12)
    assert b_1s["ci_lower"] < 6.0 < b_1s["ci_upper"]

    b_paired = bootstrap_ci(
        [10.0, 12.0, 14.0, 16.0],
        [13.0, 16.0, 17.0, 21.0],
        paired=True,
        seed=11,
        n_resamples=400,
    )
    assert b_paired["effect_size"] == pytest.approx(-3.75, abs=1e-12)
    assert b_paired["ci_lower"] < b_paired["effect_size"] < b_paired["ci_upper"]

    b_custom = bootstrap_ci(
        a,
        b,
        stat_fn=lambda xa, yb: float(np.median(xa) - np.median(yb)),
        seed=42,
        n_resamples=300,
    )
    assert b_custom["effect_size"] == pytest.approx(-9.0, abs=1e-12)



