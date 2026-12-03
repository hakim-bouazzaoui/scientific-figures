"""TDD unit, numerical-oracle, edge-case, and AST/lazy-import tests for compare, categorical, correlation."""

from __future__ import annotations

import ast
import math
import subprocess
import sys
import warnings
from pathlib import Path

import numpy as np
import pytest

from scifig.stats import load_stats_result, validate_stats_result, write_stats_result
from scifig.stats.categorical import chi2_test, fisher_exact_test, mcnemar_test
from scifig.stats.compare import (
    adjust_pvalues,
    apply_pvalue_adjustment,
    compare_independent,
    compare_multi,
    compare_omnibus,
    compare_paired,
    compare_posthoc,
)
from scifig.stats.correlation import correlate, pearson_correlation, spearman_correlation

REPO_ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Lazy-import & zero normality-gate AST guards
# ---------------------------------------------------------------------------


def test_lazy_import_isolation_compare_categorical_correlation() -> None:
    code = (
        "import sys, scifig.stats.compare, scifig.stats.categorical, scifig.stats.correlation; "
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


def test_compare_module_has_zero_normality_gate_references() -> None:
    src = (REPO_ROOT / "src" / "scifig" / "stats" / "compare.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden = {"shapiro", "normaltest", "anderson", "kstest"}
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in forbidden:
            found.add(node.id)
        elif isinstance(node, ast.Attribute) and node.attr in forbidden:
            found.add(node.attr)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in forbidden:
                    found.add(alias.name)
    assert found == set(), f"Forbidden normality test references in compare.py: {found}"


# ---------------------------------------------------------------------------
# Multiple-testing adjustment (Feature #15)
# ---------------------------------------------------------------------------


def test_adjust_pvalues_nan_denominator_is_evaluable_m_not_total_m() -> None:
    pvals = [0.01, float("nan"), 0.04]

    holm = adjust_pvalues(pvals, method="holm", alpha=0.05)
    assert holm["total_m"] == 3
    assert holm["evaluable_m"] == 2
    assert holm["missing_m"] == 1
    assert holm["p_adjusted"][0] == pytest.approx(0.02, rel=1e-12)
    assert math.isnan(holm["p_adjusted"][1])
    assert holm["p_adjusted"][2] == pytest.approx(0.04, rel=1e-12)
    assert holm["significant"] == [True, None, True]

    bonf = adjust_pvalues([0.01, None, 0.04], method="bonferroni", alpha=0.05)
    assert bonf["p_adjusted"][0] == pytest.approx(0.02, rel=1e-12)
    assert math.isnan(bonf["p_adjusted"][1])
    assert bonf["p_adjusted"][2] == pytest.approx(0.08, rel=1e-12)
    assert bonf["significant"] == [True, None, False]

    bh = adjust_pvalues(pvals, method="fdr_bh", alpha=0.05)
    assert bh["p_adjusted"][0] == pytest.approx(0.02, rel=1e-12)
    assert math.isnan(bh["p_adjusted"][1])
    assert bh["p_adjusted"][2] == pytest.approx(0.04, rel=1e-12)

    with pytest.raises(ValueError):
        adjust_pvalues([-0.1, 0.2], method="holm")
    with pytest.raises(ValueError):
        adjust_pvalues([0.1, 1.2], method="holm")
    with pytest.raises(ValueError):
        adjust_pvalues([0.1, 0.2], method="unknown")


def test_apply_pvalue_adjustment_serializes_nan_as_null_in_stats_json(tmp_path: Path) -> None:
    base = compare_independent([1.0, 2.0, 3.0], [4.0, 5.0, 6.0], method="welch_t")
    # Inject a second comparison with missing p_raw to test stats.json null handling
    base["comparisons"].append(
        {
            "group1": "group1",
            "group2": "group3",
            "method": "welch_t_test",
            "statistic": None,
            "p_raw": None,
            "p_adjusted": None,
            "adjustment_method": None,
            "significant": None,
            "alpha": 0.05,
            "effect_size": None,
            "effect_size_name": "mean_difference",
            "ci_lower": None,
            "ci_upper": None,
            "ci_level": None,
            "alternative": "two-sided",
            "n1": 3,
            "n2": 3,
        }
    )
    updated = apply_pvalue_adjustment(base, method="holm", alpha=0.05)
    validate_stats_result(updated)
    assert updated["comparisons"][0]["p_adjusted"] == pytest.approx(
        updated["comparisons"][0]["p_raw"], rel=1e-12
    )
    assert updated["comparisons"][1]["p_adjusted"] is None
    assert updated["comparisons"][1]["significant"] is None
    assert updated["parameters"]["evaluable_m"] == 1
    assert updated["parameters"]["total_m"] == 2
    assert any("evaluable_m=1" in w for w in updated["warnings"])
    out = write_stats_result(updated, tmp_path / "adj.json")
    assert load_stats_result(out)["comparisons"][1]["p_adjusted"] is None


# ---------------------------------------------------------------------------
# Independent 2-group comparisons (Feature #11)
# ---------------------------------------------------------------------------


def test_compare_independent_oracles_and_edge_cases() -> None:
    import scipy.stats as st

    a = [1.2, 2.3, 2.9, 3.1, 4.0]
    b = [3.5, 4.1, 4.8, 5.2, 6.0]

    # Welch t-test (parametric default)
    w = compare_independent(a, b, group_names=("Ctrl", "Drug"), method="welch_t")
    validate_stats_result(w)
    ref_w = st.ttest_ind(a, b, equal_var=False)
    ref_w_ci = ref_w.confidence_interval(0.95)
    comp = w["comparisons"][0]
    assert w["parameters"]["normality_gate_used"] is False
    assert comp["statistic"] == pytest.approx(float(ref_w.statistic), rel=1e-12)
    assert comp["df"] == pytest.approx(float(ref_w.df), rel=1e-12)
    assert comp["p_raw"] == pytest.approx(float(ref_w.pvalue), rel=1e-12)
    assert comp["ci_lower"] == pytest.approx(float(ref_w_ci.low), rel=1e-12)
    assert comp["ci_upper"] == pytest.approx(float(ref_w_ci.high), rel=1e-12)
    assert comp["standardized_effect_size_name"] == "hedges_g"

    # Student t-test
    s = compare_independent(a, b, method="student_t")
    validate_stats_result(s)
    ref_s = st.ttest_ind(a, b, equal_var=True)
    assert s["comparisons"][0]["statistic"] == pytest.approx(float(ref_s.statistic), rel=1e-12)
    assert s["comparisons"][0]["p_raw"] == pytest.approx(float(ref_s.pvalue), rel=1e-12)

    # Mann-Whitney U
    mw = compare_independent(a, b, method="mann_whitney")
    validate_stats_result(mw)
    ref_mw = st.mannwhitneyu(a, b, alternative="two-sided", method="auto")
    assert mw["comparisons"][0]["statistic"] == pytest.approx(float(ref_mw.statistic), rel=1e-12)
    assert mw["comparisons"][0]["p_raw"] == pytest.approx(float(ref_mw.pvalue), rel=1e-12)
    assert mw["comparisons"][0]["effect_size_name"] == "rank_biserial_r"
    assert mw["comparisons"][0]["effect_size"] == pytest.approx(-0.92, rel=1e-12)

    # Reject normality-gate auto method
    with pytest.raises(ValueError):
        compare_independent(a, b, method="auto")

    # Zero-variance independent groups: zero RuntimeWarning, schema-valid
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        z_same = compare_independent([5.0, 5.0, 5.0], [5.0, 5.0, 5.0], method="welch_t")
        z_diff = compare_independent([10.0, 10.0, 10.0], [5.0, 5.0, 5.0], method="welch_t")
        mw_same = compare_independent([5.0, 5.0, 5.0], [5.0, 5.0, 5.0], method="mann_whitney")
    assert [x for x in caught if issubclass(x.category, RuntimeWarning)] == []
    validate_stats_result(z_same)
    validate_stats_result(z_diff)
    validate_stats_result(mw_same)
    assert z_same["comparisons"][0]["statistic"] is None and z_same["comparisons"][0]["p_raw"] is None
    assert z_diff["comparisons"][0]["statistic"] is None and z_diff["comparisons"][0]["p_raw"] == 0.0
    assert mw_same["comparisons"][0]["p_raw"] == 1.0


# ---------------------------------------------------------------------------
# Paired 2-group comparisons (Feature #12)
# ---------------------------------------------------------------------------


def test_compare_paired_oracles_alignment_duplicates_and_all_zero_diffs(tmp_path: Path) -> None:
    import scipy.stats as st

    a = [1.2, 2.3, 2.9, 3.1, 4.0]
    b = [3.5, 4.1, 4.8, 5.2, 6.0]

    # Paired t-test oracle
    pt = compare_paired(a, b, group_names=("Pre", "Post"), method="paired_t")
    validate_stats_result(pt)
    ref_pt = st.ttest_rel(a, b)
    ref_ci = ref_pt.confidence_interval(0.95)
    assert pt["comparisons"][0]["statistic"] == pytest.approx(float(ref_pt.statistic), rel=1e-12)
    assert pt["comparisons"][0]["p_raw"] == pytest.approx(float(ref_pt.pvalue), rel=1e-12)
    assert pt["comparisons"][0]["ci_lower"] == pytest.approx(float(ref_ci.low), rel=1e-12)
    assert pt["comparisons"][0]["ci_upper"] == pytest.approx(float(ref_ci.high), rel=1e-12)

    # Wilcoxon oracle
    wx = compare_paired(a, b, method="wilcoxon")
    validate_stats_result(wx)
    ref_wx = st.wilcoxon(a, b)
    assert wx["comparisons"][0]["statistic"] == pytest.approx(float(ref_wx.statistic), rel=1e-12)
    assert wx["comparisons"][0]["p_raw"] == pytest.approx(float(ref_wx.pvalue), rel=1e-12)

    # Long-form explicit subject alignment with incomplete subject
    subjects = ["S1", "S2", "S3", "S4", "S5", "S1", "S2", "S3", "S4", "S6"]
    groups = ["Pre"] * 5 + ["Post"] * 5
    values = [1.2, 2.3, 2.9, 3.1, 4.0, 3.5, 4.1, 4.8, 5.2, 9.0]
    aligned = compare_paired(
        subjects=subjects, groups=groups, values=values, group_names=("Pre", "Post"), method="paired_t"
    )
    validate_stats_result(aligned)
    assert aligned["sample_sizes"]["n_pairs"] == 4
    assert aligned["sample_sizes"]["excluded_incomplete_pairs"] == 2
    assert any("incomplete" in w.lower() for w in aligned["warnings"])

    # Duplicate (subject, state) MUST raise ValueError (even with NaN!)
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        compare_paired(
            subjects=["S1", "S1", "S2", "S1", "S2"],
            groups=["Pre", "Pre", "Pre", "Post", "Post"],
            values=[1.0, float("nan"), 2.0, 3.0, 4.0],
            method="paired_t",
        )

    # All-zero paired differences: zero RuntimeWarning, schema-valid JSON roundtrip
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        wx_zero = compare_paired([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], method="wilcoxon")
        pt_zero = compare_paired([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], method="paired_t")
    assert [x for x in caught if issubclass(x.category, RuntimeWarning)] == []
    validate_stats_result(wx_zero)
    validate_stats_result(pt_zero)
    assert wx_zero["comparisons"][0]["statistic"] == 0.0
    assert wx_zero["comparisons"][0]["p_raw"] == 1.0
    assert wx_zero["comparisons"][0]["significant"] is False
    assert pt_zero["comparisons"][0]["statistic"] is None
    assert pt_zero["comparisons"][0]["p_raw"] is None
    write_stats_result(wx_zero, tmp_path / "wx_zero.json")
    write_stats_result(pt_zero, tmp_path / "pt_zero.json")


# ---------------------------------------------------------------------------
# Omnibus & Post-hoc comparisons (Features #13 & #14)
# ---------------------------------------------------------------------------


def test_compare_omnibus_oracles_and_degenerate_guards() -> None:
    data = {
        "G1": [10.0, 12.0, 11.0, 13.0, 14.0],
        "G2": [15.0, 17.0, 16.0, 18.0, 19.0],
        "G3": [22.0, 24.0, 23.0, 25.0, 26.0],
    }
    aov = compare_omnibus(data, method="one_way_anova")
    validate_stats_result(aov)
    assert aov["omnibus"]["statistic"] == pytest.approx(72.66666666666667, rel=1e-10)
    assert aov["omnibus"]["df"] == 2
    assert aov["omnibus"]["df_denom"] == 12
    assert aov["omnibus"]["p_raw"] == pytest.approx(1.968625076125e-07, rel=1e-9)
    assert aov["omnibus"]["effect_size_name"] == "omega_squared"
    assert aov["omnibus"]["effect_size"] == pytest.approx(0.9052631578947369, rel=1e-10)
    assert aov["omnibus"]["eta_squared"] == pytest.approx(0.923728813559322, rel=1e-10)

    waov = compare_omnibus(data, method="welch_anova")
    validate_stats_result(waov)
    assert waov["engine"]["name"] == "statsmodels"
    assert waov["omnibus"]["statistic"] == pytest.approx(67.07692307692308, rel=1e-10)
    assert waov["omnibus"]["df"] == pytest.approx(2.0, rel=1e-12)
    assert waov["omnibus"]["df_denom"] == pytest.approx(8.0, rel=1e-10)
    assert waov["omnibus"]["p_raw"] == pytest.approx(1.003056714984e-05, rel=1e-9)

    kw = compare_omnibus(data, method="kruskal_wallis")
    validate_stats_result(kw)
    assert kw["omnibus"]["statistic"] == pytest.approx(12.5, rel=1e-12)
    assert kw["omnibus"]["p_raw"] == pytest.approx(1.930454136228e-03, rel=1e-9)
    assert kw["omnibus"]["effect_size_name"] == "epsilon_squared"
    assert kw["omnibus"]["effect_size"] == pytest.approx(12.5 / 14.0, rel=1e-12)

    fr = compare_omnibus(data, method="friedman")
    validate_stats_result(fr)
    assert fr["omnibus"]["statistic"] == pytest.approx(10.0, rel=1e-12)
    assert fr["omnibus"]["p_raw"] == pytest.approx(6.737946999085e-03, rel=1e-9)
    assert fr["omnibus"]["effect_size_name"] == "kendalls_w"
    assert fr["omnibus"]["effect_size"] == pytest.approx(1.0, rel=1e-12)

    # Reject k=1 and Friedman k=2
    with pytest.raises(ValueError):
        compare_omnibus({"OnlyOne": [1.0, 2.0, 3.0]}, method="one_way_anova")
    with pytest.raises(ValueError):
        compare_omnibus({"A": [1.0, 2.0, 3.0], "B": [4.0, 5.0, 6.0]}, method="friedman")

    # Constant / zero-variance guards: zero RuntimeWarning, schema-valid
    with pytest.raises(ValueError, match="identical"):
        compare_omnibus({"A": [5.0, 5.0], "B": [5.0, 5.0]}, method="kruskal_wallis")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        fr_c = compare_omnibus({"A": [1.0, 2.0], "B": [1.0, 2.0], "C": [1.0, 2.0]}, method="friedman")
        wa_c = compare_omnibus({"A": [5.0, 5.0, 5.0], "B": [1.0, 2.0, 3.0]}, method="welch_anova")
    assert [x for x in caught if issubclass(x.category, RuntimeWarning)] == []
    validate_stats_result(fr_c)
    validate_stats_result(wa_c)
    assert fr_c["omnibus"]["p_raw"] == 1.0
    assert wa_c["omnibus"]["p_raw"] is None and wa_c["warnings"]


def test_compare_posthoc_tukey_dunnett_dunn_friedman_and_multi() -> None:
    # Tukey HSD
    tk = compare_posthoc({"A": [1, 2, 3], "B": [4, 5, 6], "C": [10, 11, 12]}, method="tukey_hsd")
    validate_stats_result(tk)
    ab = tk["comparisons"][0]
    assert (ab["group1"], ab["group2"]) == ("A", "B")
    assert ab["effect_size"] == pytest.approx(-3.0, rel=1e-12)
    assert ab["ci_lower"] == pytest.approx(-5.505235676435, rel=1e-9)
    assert ab["ci_upper"] == pytest.approx(-0.494764323565, rel=1e-9)
    assert ab["p_raw"] is not None and ab["p_adjusted"] is not None

    # Dunnett: strict control validation & deterministic seed
    dn_data = {"Ctrl": [1, 2, 3, 4], "TrtB": [4, 5, 6, 7], "TrtC": [8, 9, 10, 11]}
    with pytest.raises(ValueError):
        compare_posthoc(dn_data, method="dunnett")
    with pytest.raises(ValueError):
        compare_posthoc(dn_data, method="dunnett", control="Missing")

    dn1 = compare_posthoc(dn_data, method="dunnett", control="Ctrl", seed=42)
    dn2 = compare_posthoc(dn_data, method="dunnett", control="Ctrl", seed=42)
    validate_stats_result(dn1)
    assert dn1["comparisons"][0]["statistic"] == pytest.approx(3.286335345031, rel=1e-10)
    assert dn1["comparisons"][1]["statistic"] == pytest.approx(7.668115805072, rel=1e-10)
    assert dn1["comparisons"][0]["p_adjusted"] == dn2["comparisons"][0]["p_adjusted"]
    assert dn1["comparisons"][0]["p_adjusted"] == pytest.approx(0.01721947, abs=5e-4)

    # Dunn with exact tie correction (2x3, 4x2, 5x2, 6x2, 7x2 -> sum(t^3-t) = 24+6+6+6+6 = 48)
    import scipy.stats as st

    dunn_data = {"T1": [1, 2, 2, 3, 4], "T2": [2, 4, 5, 5, 6], "T3": [6, 7, 7, 8, 9]}
    dn_res = compare_posthoc(dunn_data, method="dunn", correction="holm")
    validate_stats_result(dn_res)
    expected_c = 1.0 - 48.0 / (15**3 - 15)
    assert dn_res["parameters"]["tie_correction_factor"] == pytest.approx(expected_c, rel=1e-12)
    pooled = np.array([1, 2, 2, 3, 4, 2, 4, 5, 5, 6, 6, 7, 7, 8, 9], dtype=float)
    ranks = st.rankdata(pooled, method="average")
    mr = [float(np.mean(ranks[0:5])), float(np.mean(ranks[5:10])), float(np.mean(ranks[10:15]))]
    se_pair = math.sqrt((15 * 16 / 12.0) * expected_c * (1.0 / 5.0 + 1.0 / 5.0))
    z01 = (mr[0] - mr[1]) / se_pair
    z02 = (mr[0] - mr[2]) / se_pair
    p02_raw = float(2.0 * st.norm.sf(abs(z02)))
    assert dn_res["comparisons"][0]["statistic"] == pytest.approx(z01, rel=1e-12)
    assert dn_res["comparisons"][1]["p_raw"] == pytest.approx(p02_raw, rel=1e-12)
    assert dn_res["comparisons"][1]["p_adjusted"] == pytest.approx(min(1.0, 3.0 * p02_raw), rel=1e-12)

    # Dunn all-tied degenerate -> raises ValueError (zero rank variance)
    with pytest.raises(ValueError, match="identical"):
        compare_posthoc({"A": [5, 5], "B": [5, 5], "C": [5, 5]}, method="dunn")

    # Friedman posthoc + compare_multi
    fp = compare_posthoc(
        {"T0": [10, 12, 11, 13, 14], "T1": [15, 17, 16, 18, 19], "T2": [22, 24, 23, 25, 26]},
        method="friedman_posthoc",
        correction="holm",
    )
    validate_stats_result(fp)
    assert len(fp["comparisons"]) == 3
    assert all(c["p_raw"] is not None and c["p_adjusted"] is not None for c in fp["comparisons"])

    multi = compare_multi(
        {"G1": [10, 12, 11, 13, 14], "G2": [15, 17, 16, 18, 19], "G3": [22, 24, 23, 25, 26]},
        omnibus_method="one_way_anova",
        posthoc_method="tukey_hsd",
    )
    validate_stats_result(multi)
    assert multi["omnibus"] is not None and len(multi["comparisons"]) == 3


# ---------------------------------------------------------------------------
# Categorical tests (Feature #16)
# ---------------------------------------------------------------------------


def test_categorical_fisher_chi2_mcnemar_oracles_and_bugs() -> None:
    # Fisher 2x2 oracle: default sample OR matches scipy.stats.fisher_exact.statistic
    f_sample = fisher_exact_test([[18, 6], [7, 19]], row_labels=["Drug", "Placebo"])
    validate_stats_result(f_sample)
    assert f_sample["omnibus"]["p_raw"] == pytest.approx(0.001567161333, rel=1e-9)
    assert f_sample["omnibus"]["effect_size"] == pytest.approx((18 * 19) / (6 * 7), rel=1e-12)
    assert f_sample["comparisons"][0]["group1"] == "Drug"

    # Explicit conditional MLE OR oracle
    f_res = fisher_exact_test([[18, 6], [7, 19]], row_labels=["Drug", "Placebo"], or_kind="conditional")
    validate_stats_result(f_res)
    assert f_res["omnibus"]["p_raw"] == pytest.approx(0.001567161333, rel=1e-9)
    assert f_res["omnibus"]["effect_size"] == pytest.approx(7.745670996723, rel=1e-9)
    assert f_res["omnibus"]["ci_lower"] == pytest.approx(1.975344932803, rel=1e-9)
    assert f_res["omnibus"]["ci_upper"] == pytest.approx(35.272518573382, rel=1e-9)
    assert f_res["comparisons"][0]["group1"] == "Drug"

    # Lady Tasting Tea one-sided
    tea = fisher_exact_test([[4, 0], [0, 4]], alternative="greater")
    validate_stats_result(tea)
    assert tea["omnibus"]["p_raw"] == pytest.approx(1.0 / 70.0, rel=1e-12)

    # Zero off-diagonal cell -> infinite OR sanitized to None, finite lower CI kept
    f_inf = fisher_exact_test([[5, 0], [0, 5]])
    validate_stats_result(f_inf)
    assert f_inf["omnibus"]["p_raw"] == pytest.approx(0.0079365079365, rel=1e-9)
    assert f_inf["omnibus"]["effect_size"] is None
    assert f_inf["omnibus"]["ci_lower"] == pytest.approx(2.297048813214, rel=1e-9)
    assert f_inf["omnibus"]["ci_upper"] is None
    assert f_inf["warnings"]

    # Zero row total -> rejected (consistent with chi2_test)
    with pytest.raises(ValueError, match="zero row or column total"):
        fisher_exact_test([[0, 0], [5, 5]])

    # Non-2x2 rejected
    with pytest.raises(ValueError):
        fisher_exact_test([[1, 2, 3], [4, 5, 6]])

    # Chi-square 2x3 oracle + Cramer's V
    c2 = chi2_test([[20, 30, 50], [40, 35, 25]], correction=False)
    validate_stats_result(c2)
    assert c2["omnibus"]["statistic"] == pytest.approx(15.384615384615385, rel=1e-12)
    assert c2["omnibus"]["df"] == 2
    assert c2["omnibus"]["p_raw"] == pytest.approx(4.563239005810e-04, rel=1e-9)
    assert c2["omnibus"]["effect_size_name"] == "cramers_v"
    assert c2["omnibus"]["effect_size"] == pytest.approx(0.277350098113, rel=1e-9)

    # Expected count < 5 warning
    c2_small = chi2_test([[1, 2], [3, 10]])
    validate_stats_result(c2_small)
    assert c2_small["omnibus"]["cells_expected_lt_5"] > 0
    assert any("< 5" in w for w in c2_small["warnings"])

    with pytest.raises(ValueError):
        chi2_test([[0, 0], [5, 5]])

    # McNemar oracles (exact, continuity-corrected, uncorrected)
    mc_ex = mcnemar_test([[40, 18], [5, 37]], exact=True)
    mc_cc = mcnemar_test([[40, 18], [5, 37]], exact=False, correction=True)
    mc_uc = mcnemar_test([[40, 18], [5, 37]], exact=False, correction=False)
    validate_stats_result(mc_ex)
    validate_stats_result(mc_cc)
    validate_stats_result(mc_uc)
    assert mc_ex["omnibus"]["statistic"] == pytest.approx(5.0, rel=1e-12)
    assert mc_ex["omnibus"]["p_raw"] == pytest.approx(0.010622024536, rel=1e-9)
    assert mc_cc["omnibus"]["statistic"] == pytest.approx(6.260869565217, rel=1e-9)
    assert mc_cc["omnibus"]["p_raw"] == pytest.approx(0.012343360353, rel=1e-9)
    assert mc_uc["omnibus"]["statistic"] == pytest.approx(7.347826086957, rel=1e-9)
    assert mc_uc["omnibus"]["p_raw"] == pytest.approx(0.006714389786, rel=1e-9)

    # CRITICAL: McNemar b=0, c=0 short-circuit blocks statsmodels inf/0.0 bug!
    for exact_flag in (True, False):
        mc0 = mcnemar_test([[5, 0], [0, 5]], exact=exact_flag, correction=True)
        validate_stats_result(mc0)
        assert mc0["omnibus"]["statistic"] == 0.0
        assert mc0["omnibus"]["p_raw"] == 1.0
        assert mc0["comparisons"][0]["significant"] is False
        assert mc0["warnings"]

    # Invalid counts rejected
    with pytest.raises(ValueError):
        chi2_test([[-1, 5], [5, 5]])
    with pytest.raises(ValueError):
        chi2_test([[1.5, 5], [5, 5]])
    with pytest.raises(ValueError):
        fisher_exact_test([[0, 0], [0, 0]])


# ---------------------------------------------------------------------------
# Correlation tests (Feature #17)
# ---------------------------------------------------------------------------


def test_correlation_pearson_spearman_oracles_and_edge_cases() -> None:
    x = list(range(1, 11))
    y_lin = [2.1, 3.8, 5.5, 8.2, 9.7, 12.1, 13.5, 16.4, 17.8, 20.3]
    p_res = pearson_correlation(x, y_lin)
    validate_stats_result(p_res)
    assert p_res["omnibus"]["effect_size"] == pytest.approx(0.998705770881, rel=1e-9)
    assert p_res["omnibus"]["p_raw"] == pytest.approx(1.225598082491e-11, rel=1e-8)
    assert p_res["omnibus"]["ci_lower"] == pytest.approx(0.994317956093, rel=1e-9)
    assert p_res["omnibus"]["ci_upper"] == pytest.approx(0.999705706615, rel=1e-9)
    assert p_res["sample_sizes"]["n_pairs"] == 10
    assert p_res["sample_sizes"]["missing_n"] == 0

    y_rank = [2, 5, 4, 7, 6, 10, 9, 12, 11, 15]
    s_res = spearman_correlation(x, y_rank)
    validate_stats_result(s_res)
    assert s_res["omnibus"]["effect_size"] == pytest.approx(0.951515151515, rel=1e-9)
    assert s_res["omnibus"]["p_raw"] == pytest.approx(2.279854920642e-05, rel=1e-8)
    assert s_res["omnibus"]["ci_lower"] == pytest.approx(0.741899117473, rel=1e-9)
    assert s_res["omnibus"]["ci_upper"] == pytest.approx(0.991702900543, rel=1e-9)

    # n_pairs == 3 and |rho| == 1.0 boundary guards (zero RuntimeWarning, schema-valid)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        s_n3 = correlate([1, 2, 3], [2, 5, 4], method="spearman")
        s_perf = correlate([1, 2, 3, 4, 5], [2, 4, 6, 8, 10], method="spearman")
        p_n3 = correlate([1, 2, 3], [2, 5, 4], method="pearson")
    assert [w for w in caught if issubclass(w.category, RuntimeWarning)] == []
    validate_stats_result(s_n3)
    validate_stats_result(s_perf)
    validate_stats_result(p_n3)
    assert (s_n3["omnibus"]["ci_lower"], s_n3["omnibus"]["ci_upper"]) == (-1.0, 1.0)
    assert (s_perf["omnibus"]["ci_lower"], s_perf["omnibus"]["ci_upper"]) == (None, None)
    assert any("undefined" in w.lower() for w in s_perf["warnings"])

    # Missing pairs accounting + rejections (<3 pairs, constant arrays)
    p_miss = correlate([1, 2, None, 4, 5], [2, 4, 6, float("nan"), 10], method="pearson")
    validate_stats_result(p_miss)
    assert p_miss["sample_sizes"]["n_pairs"] == 3
    assert p_miss["sample_sizes"]["missing_n"] == 2

    with pytest.raises(ValueError):
        correlate([1.0, 2.0], [3.0, 4.0], method="pearson")
    with pytest.raises(ValueError):
        correlate([1.0, 2.0, None], [3.0, 4.0, 5.0], method="spearman")
    with pytest.raises(ValueError):
        correlate([5.0, 5.0, 5.0, 5.0], [1.0, 2.0, 3.0, 4.0], method="pearson")
    with pytest.raises(ValueError):
        correlate([1.0, 2.0, 3.0, 4.0], [5.0, 5.0, 5.0, 5.0], method="spearman")


def test_iter2_compare_and_categorical_regressions() -> None:
    import scipy.stats as st

    # 1. One-sided zero-variance sign correctness (independent, paired, Dunnett)
    r_ind_opp1 = compare_independent([5.0, 5.0, 5.0], [10.0, 10.0, 10.0], method="welch_t", alternative="greater")
    validate_stats_result(r_ind_opp1)
    assert r_ind_opp1["comparisons"][0]["p_raw"] == 1.0
    assert r_ind_opp1["comparisons"][0]["significant"] is False

    r_ind_opp2 = compare_independent([10.0, 10.0, 10.0], [5.0, 5.0, 5.0], method="student_t", alternative="less")
    validate_stats_result(r_ind_opp2)
    assert r_ind_opp2["comparisons"][0]["p_raw"] == 1.0
    assert r_ind_opp2["comparisons"][0]["significant"] is False

    r_ind_match = compare_independent([10.0, 10.0, 10.0], [5.0, 5.0, 5.0], method="welch_t", alternative="greater")
    validate_stats_result(r_ind_match)
    assert r_ind_match["comparisons"][0]["p_raw"] == 0.0
    assert r_ind_match["comparisons"][0]["significant"] is True

    r_pair_opp = compare_paired([1.0, 2.0, 3.0, 4.0], [3.0, 4.0, 5.0, 6.0], method="paired_t", alternative="greater")
    validate_stats_result(r_pair_opp)
    assert r_pair_opp["comparisons"][0]["p_raw"] == 1.0
    assert r_pair_opp["comparisons"][0]["significant"] is False

    r_pair_match = compare_paired([1.0, 2.0, 3.0, 4.0], [3.0, 4.0, 5.0, 6.0], method="paired_t", alternative="less")
    validate_stats_result(r_pair_match)
    assert r_pair_match["comparisons"][0]["p_raw"] == 0.0
    assert r_pair_match["comparisons"][0]["significant"] is True

    r_dun = compare_posthoc(
        {"Ctrl": [5.0, 5.0, 5.0], "Low": [1.0, 1.0, 1.0], "High": [9.0, 9.0, 9.0]},
        method="dunnett",
        control="Ctrl",
        alternative="greater",
    )
    validate_stats_result(r_dun)
    dun_by_g = {c["group1"]: c for c in r_dun["comparisons"]}
    assert dun_by_g["Low"]["p_raw"] == 1.0 and dun_by_g["Low"]["p_adjusted"] == 1.0
    assert dun_by_g["Low"]["significant"] is False
    assert dun_by_g["High"]["p_raw"] == 0.0 and dun_by_g["High"]["p_adjusted"] == 0.0
    assert dun_by_g["High"]["significant"] is True

    # Single zero-variance group in compare_independent: zero RuntimeWarning, matches SciPy
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        r_single_zv = compare_independent([5.0, 5.0, 5.0], [1.0, 2.0, 3.0, 4.0], method="welch_t")
    assert [w for w in caught if issubclass(w.category, RuntimeWarning)] == []
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message=r"Precision loss occurred in moment calculation.*",
            category=RuntimeWarning,
        )
        ref_zv = st.ttest_ind([5.0, 5.0, 5.0], [1.0, 2.0, 3.0, 4.0], equal_var=False)
    assert r_single_zv["comparisons"][0]["p_raw"] == pytest.approx(float(ref_zv.pvalue), rel=1e-12)

    # 2. Reject unsupported one-sided alternative for tukey_hsd and dunn
    data3 = {"A": [1.0, 2.0, 3.0], "B": [4.0, 5.0, 6.0], "C": [7.0, 8.0, 9.0]}
    for meth in ("tukey_hsd", "dunn"):
        for alt in ("greater", "less"):
            with pytest.raises(ValueError, match="two-sided"):
                compare_posthoc(data3, method=meth, alternative=alt)

    # 3. Reject paired/independent mismatch in compare_multi
    with pytest.raises(ValueError, match="mismatch"):
        compare_multi(data3, omnibus_method="friedman", posthoc_method="tukey_hsd")
    with pytest.raises(ValueError, match="mismatch"):
        compare_multi(data3, omnibus_method="friedman", posthoc_method="dunn")
    with pytest.raises(ValueError, match="mismatch"):
        compare_multi(data3, omnibus_method="one_way_anova", posthoc_method="friedman_posthoc")
    with pytest.raises(ValueError, match="mismatch"):
        compare_multi(data3, omnibus_method="kruskal_wallis", posthoc_method="wilcoxon")

    # 4. compare_paired vector mode: generator safety, None/blank subjects, accurate 1-sided missing_n
    r_gen = compare_paired(
        (v for v in [1.0, 2.0, 3.0, 4.0]),
        (v for v in [2.0, 3.5, 4.5, 6.0]),
        subjects=(s for s in ["S1", "S2", "S3", "S4"]),
        method="paired_t",
    )
    validate_stats_result(r_gen)
    assert r_gen["sample_sizes"]["n_pairs"] == 4

    with pytest.raises(TypeError):
        compare_paired("1234", [1.0, 2.0, 3.0, 4.0], method="paired_t")
    with pytest.raises(ValueError, match="subject"):
        compare_paired([1.0, 2.0, 3.0], [2.0, 3.0, 4.0], subjects=["S1", None, "S3"], method="paired_t")
    with pytest.raises(ValueError, match="subject"):
        compare_paired([1.0, 2.0, 3.0], [2.0, 3.0, 4.0], subjects=["S1", "   ", "S3"], method="paired_t")

    r_miss1 = compare_paired([1.0, 2.0, float("nan"), 4.0], [10.0, 20.0, 30.0, 40.0], method="paired_t")
    validate_stats_result(r_miss1)
    assert r_miss1["sample_sizes"]["total_n"] == 8
    assert r_miss1["sample_sizes"]["evaluable_n"] == 6
    assert r_miss1["sample_sizes"]["missing_n"] == 1
    assert r_miss1["sample_sizes"]["excluded_n"] == 2
    assert r_miss1["sample_sizes"]["excluded_incomplete_pairs"] == 1

    # 5. Duplicate stripped condition keys & str/bytes values in _parse_blocked_groups (Friedman)
    with pytest.raises(ValueError, match="Duplicate"):
        compare_omnibus(
            {"A": [1, 2, 3], " A ": [2, 3, 4], "B": [3, 4, 5], "C": [4, 5, 6]},
            method="friedman",
        )
    with pytest.raises(TypeError):
        compare_omnibus({"A": "123", "B": [2, 3, 4], "C": [3, 4, 5]}, method="friedman")

    # 6. McNemar b == c > 0 Edwards continuity correction fix + Fisher sample zero-cell warning guard
    for tbl in ([[10, 1], [1, 10]], [[20, 15], [15, 20]]):
        mc_eq = mcnemar_test(tbl, exact=False, correction=True)
        validate_stats_result(mc_eq)
        assert mc_eq["omnibus"]["statistic"] == 0.0
        assert mc_eq["omnibus"]["p_raw"] == 1.0
        assert mc_eq["comparisons"][0]["significant"] is False

    with warnings.catch_warnings(record=True) as caught_f:
        warnings.simplefilter("always")
        f_samp = fisher_exact_test([[0, 5], [5, 0]], or_kind="sample")
        f_samp2 = fisher_exact_test([[5, 0], [0, 5]], or_kind="sample")
    assert [w for w in caught_f if issubclass(w.category, RuntimeWarning)] == []
    validate_stats_result(f_samp)
    validate_stats_result(f_samp2)
    assert f_samp2["omnibus"]["effect_size"] is None
    assert f_samp2["warnings"]


def test_m1a_iter3_remediations_compare_and_categorical() -> None:
    """Regression coverage for Iteration 3 remediations (N1, N2, N3, N4, N5)."""

    pd = pytest.importorskip("pandas")

    # N1: Reject float('nan') / np.nan / float('inf') / pd.NA in long-form & vector subject/group labels
    with pytest.raises(ValueError, match="subject"):
        compare_paired(
            subjects=["S1", "S1", float("nan"), float("nan"), "S3", "S3"],
            groups=["Pre", "Post", "Pre", "Post", "Pre", "Post"],
            values=[1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            method="paired_t",
        )
    with pytest.raises(ValueError, match="subject"):
        compare_paired(
            subjects=["S1", "S1", pd.NA, pd.NA, "S3", "S3"],
            groups=["Pre", "Post", "Pre", "Post", "Pre", "Post"],
            values=[1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            method="paired_t",
        )
    with pytest.raises(ValueError, match="group"):
        compare_omnibus(
            subjects=["S1", "S1", "S1", "S2", "S2", "S2"],
            groups=["A", "B", float("nan"), "A", "B", float("nan")],
            values=[1.0, 2.0, 3.0, 2.0, 3.0, 4.0],
            method="friedman",
        )
    with pytest.raises(ValueError, match="subject"):
        compare_paired(
            [1.0, 2.0, 3.0],
            [2.0, 3.0, 4.0],
            subjects=["S1", float("inf"), "S3"],
            method="paired_t",
        )
    with pytest.raises(ValueError, match="subject"):
        compare_paired(
            [1.0, 2.0, 3.0],
            [2.0, 3.0, 4.0],
            subjects=["S1", pd.NA, "S3"],
            method="paired_t",
        )

    # N2: Reject duplicate whitespace-stripped row_labels / col_labels in categorical tests
    with pytest.raises(ValueError, match="Duplicate"):
        fisher_exact_test([[8, 2], [1, 9]], row_labels=["A", " A "])
    with pytest.raises(ValueError, match="Duplicate"):
        fisher_exact_test([[8, 2], [1, 9]], col_labels=["X", " X "])
    with pytest.raises(ValueError, match="Duplicate"):
        chi2_test([[10, 20], [30, 40]], row_labels=["A", " A "])
    with pytest.raises(ValueError, match="Duplicate"):
        chi2_test([[10, 20], [30, 40]], col_labels=["X", " X "])
    with pytest.raises(ValueError, match="Duplicate"):
        mcnemar_test([[10, 5], [2, 10]], row_labels=["Y", " Y "])

    # N3: compare_multi materializes single-use generators in both dict and long-form modes
    r_cm_dict = compare_multi(
        {
            "A": (v for v in [1.0, 2.0, 3.0]),
            "B": (v for v in [4.0, 5.0, 6.0]),
            "C": (v for v in [7.0, 8.0, 9.0]),
        },
        omnibus_method="one_way_anova",
        posthoc_method="tukey_hsd",
    )
    validate_stats_result(r_cm_dict)
    assert r_cm_dict["omnibus"]["method"] == "one_way_anova"
    assert len(r_cm_dict["comparisons"]) == 3

    r_cm_long = compare_multi(
        subjects=(s for s in ["S1", "S1", "S1", "S2", "S2", "S2", "S3", "S3", "S3"]),
        groups=(g for g in ["A", "B", "C", "A", "B", "C", "A", "B", "C"]),
        values=(v for v in [1.0, 2.0, 3.0, 2.0, 4.0, 6.0, 3.0, 5.0, 9.0]),
        omnibus_method="friedman",
        posthoc_method="friedman_posthoc",
        group_order=(g for g in ["A", "B", "C"]),
    )
    validate_stats_result(r_cm_long)
    assert r_cm_long["omnibus"]["method"] == "friedman"
    assert len(r_cm_long["comparisons"]) == 3

    # N4: Zero RuntimeWarning leaks in compare_paired (near-constant FP diffs) & Dunnett (single zero-var)
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        r_near = compare_paired([0.1, 0.2, 0.3, 0.4], [0.2, 0.3, 0.4, 0.5], method="paired_t")
        r_dun_zv = compare_posthoc(
            {"A": [5.0, 5.0, 5.0], "B": [1.0, 2.0, 3.0], "C": [4.0, 5.0, 6.0]},
            method="dunnett",
            control="A",
        )
    validate_stats_result(r_near)
    validate_stats_result(r_dun_zv)
    assert len(r_dun_zv["comparisons"]) == 2

    # N5: "+nan" / "-nan" tokens accurately counted in compare_paired missing_n
    for tok in ("+nan", "-nan", " +NaN "):
        r_tok = compare_paired([1.0, 2.0, tok, 4.0], [10.0, 20.0, 30.0, 40.0], method="paired_t")
        validate_stats_result(r_tok)
        assert r_tok["sample_sizes"]["total_n"] == 8
        assert r_tok["sample_sizes"]["evaluable_n"] == 6
        assert r_tok["sample_sizes"]["missing_n"] == 1
        assert r_tok["sample_sizes"]["excluded_n"] == 2
        assert r_tok["sample_sizes"]["excluded_incomplete_pairs"] == 1


def test_m1a_iter4_group_order_and_paired_group_names() -> None:
    """Regression coverage for Iteration 4 defects I3-1 (duplicate group_order) and I3-2 (compare_paired group_names)."""

    # I3-1: Reject duplicate whitespace-stripped group_order / group_names across compare entry points
    data2 = {"A": [1.0, 2.0, 3.0], "B": [4.0, 5.0, 6.0]}
    data3 = {"A": [1.0, 2.0, 3.0], "B": [4.0, 5.0, 6.0], "C": [7.0, 8.0, 9.0]}

    for omnibus in ("one_way_anova", "welch_anova", "kruskal_wallis"):
        with pytest.raises(ValueError, match="[Dd]uplicate"):
            compare_omnibus(data2, method=omnibus, group_order=["A", " A "])

    with pytest.raises(ValueError, match="[Dd]uplicate"):
        compare_omnibus(data3, method="friedman", group_order=["A", " A ", "B"])

    with pytest.raises(ValueError, match="[Dd]uplicate"):
        compare_omnibus(
            subjects=["S1", "S1", "S1", "S2", "S2", "S2"],
            groups=["A", "B", "C", "A", "B", "C"],
            values=[1.0, 2.0, 3.0, 2.0, 3.0, 4.0],
            method="friedman",
            group_order=["A", " A ", "B"],
        )

    with pytest.raises(ValueError, match="[Dd]uplicate"):
        compare_posthoc(data3, method="tukey_hsd", group_order=["A", " A ", "B"])
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        compare_posthoc(data3, method="dunnett", control="A", group_order=["A", "B", " B "])
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        compare_posthoc(data3, method="dunn", group_order=["A", " A ", "B"])
    with pytest.raises(ValueError, match="[Dd]uplicate"):
        compare_multi(data3, omnibus_method="one_way_anova", posthoc_method="tukey_hsd", group_order=["A", " A ", "B"])

    with pytest.raises(ValueError, match="[Dd]uplicate"):
        compare_paired(
            subjects=["S1", "S1", "S2", "S2"],
            groups=["Pre", "Post", "Pre", "Post"],
            values=[1.0, 2.0, 3.0, 4.0],
            group_names=("Pre", " Pre "),
        )

    # I3-2: Vector-mode compare_paired enforces len(group_names) == 2 and rejects str/bytes
    with pytest.raises(ValueError, match="2-tuple"):
        compare_paired([1.0, 2.0, 3.0], [4.0, 5.0, 6.0], group_names=("A", "B", "C"))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="2-tuple"):
        compare_paired([1.0, 2.0, 3.0], [4.0, 5.0, 6.0], group_names=("A",))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="2-tuple"):
        compare_paired([1.0, 2.0, 3.0], [4.0, 5.0, 6.0], group_names="AB")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="2-tuple"):
        compare_independent([1.0, 2.0, 3.0], [4.0, 5.0, 6.0], group_names="AB")  # type: ignore[arg-type]


