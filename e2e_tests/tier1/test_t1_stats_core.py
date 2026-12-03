"""Tier 1 E2E Feature Coverage — Core Biostatistical Engine (Features #10–#20).

Every assertion compares against pre-verified independent closed-form analytical oracles
(ORACLE_O1 through ORACLE_O9) in `e2e_tests/fixtures_data.py` and validates every output
against `schemas/stats-result.schema.json`.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import pytest

from e2e_tests.fixtures_data import (
    ORACLE_O1_DESCRIPTIVE,
    ORACLE_O2_INDEPENDENT,
    ORACLE_O3_PAIRED,
    ORACLE_O4_OMNIBUS_POSTHOC,
    ORACLE_O5_MULTITEST,
    ORACLE_O6_CATEGORICAL,
    ORACLE_O7_CORRELATION,
    ORACLE_O8_REGRESSION,
    ORACLE_O9_PHARMACOLOGY,
    build_external_r_lmm_stats,
    write_tsv,
)
from e2e_tests.helpers import (
    call_with_supported_kwargs,
    find_comparison,
    find_descriptive,
    first_not_none,
    get_cli_help,
    resolve_cli_flag,
    resolve_optional_cli_flag,
    resolve_stats_method,
    run_scifig_cli,
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier1]


# ---------------------------------------------------------------------------
# Feature #10: Descriptive statistics & proportions CI (Oracle O1)
# ---------------------------------------------------------------------------


def test_f10_descriptive_stats_and_proportions_ci(repo_root: Path, tmp_path: Path) -> None:
    """Feature #10: Continuous descriptives (with NA) + Wilson & Clopper-Pearson proportion CIs."""
    o1 = ORACLE_O1_DESCRIPTIVE

    # Continuous dataset with 1 NA
    cont_rows = [("Cohort", v) for v in o1["values"]] + [("Cohort", None)]
    cont_tsv = write_tsv(tmp_path / "o1_cont.tsv", ["group", "value"], cont_rows)
    out_cont = tmp_path / "o1_cont_stats.json"

    val_flag = resolve_cli_flag(["stats", "describe"], ["--value", "--value-col", "--column", "--col"], cwd=tmp_path)
    grp_flag = resolve_optional_cli_flag(["stats", "describe"], ["--group", "--group-col"], cwd=tmp_path)
    cmd = ["stats", "describe", str(cont_tsv), val_flag, "value", "--out", str(out_cont)]
    if grp_flag:
        cmd.extend([grp_flag, "group"])

    payload = run_scifig_cli(cmd, cwd=tmp_path).assert_ok()
    validate_stats_json_payload(payload, repo_root=repo_root)

    desc = find_descriptive(payload, "Cohort" if grp_flag else None)
    assert desc["n"] == o1["n"]
    assert first_not_none(desc.get("missing_n"), (payload.get("sample_sizes") or {}).get("missing_n")) == o1["missing_n"]
    assert desc["mean"] == pytest.approx(o1["mean"], abs=1e-6)
    assert desc["median"] == pytest.approx(o1["median"], abs=1e-6)
    assert desc["sd"] == pytest.approx(o1["sd"], abs=1e-5)
    assert desc["sem"] == pytest.approx(o1["sem"], abs=1e-5)
    assert desc["iqr"] == pytest.approx(o1["iqr"], abs=1e-6)
    assert desc["min"] == pytest.approx(o1["min"], abs=1e-6)
    assert desc["max"] == pytest.approx(o1["max"], abs=1e-6)
    assert desc["ci_lower"] == pytest.approx(o1["ci95"][0], abs=1e-4)
    assert desc["ci_upper"] == pytest.approx(o1["ci95"][1], abs=1e-4)

    # Proportions CI: Wilson & Clopper-Pearson exact on 15/20
    from scifig.stats import descriptive as stats_desc

    prop_o1 = o1["proportion"]
    prop_fn = getattr(stats_desc, "proportion_ci", None) or getattr(stats_desc, "describe_proportion", None)
    assert callable(prop_fn), "scifig.stats.descriptive must expose proportion_ci or describe_proportion"

    w_res = prop_fn(prop_o1["events"], prop_o1["total"], method="wilson")
    w_lo, w_hi = _extract_ci_bounds(w_res)
    assert w_lo == pytest.approx(prop_o1["wilson_ci95"][0], abs=1e-4)
    assert w_hi == pytest.approx(prop_o1["wilson_ci95"][1], abs=1e-4)

    cp_res = prop_fn(prop_o1["events"], prop_o1["total"], method="clopper_pearson")
    cp_lo, cp_hi = _extract_ci_bounds(cp_res)
    assert cp_lo == pytest.approx(prop_o1["clopper_pearson_ci95"][0], abs=1e-4)
    assert cp_hi == pytest.approx(prop_o1["clopper_pearson_ci95"][1], abs=1e-4)

    # Boundary proportions: 0/10 and 10/10
    z_lo, z_hi = _extract_ci_bounds(prop_fn(0, 10, method="wilson"))
    assert z_lo == pytest.approx(0.0, abs=1e-9) and z_hi > 0.0
    one_lo, one_hi = _extract_ci_bounds(prop_fn(10, 10, method="wilson"))
    assert one_hi == pytest.approx(1.0, abs=1e-9) and one_lo < 1.0


def _extract_ci_bounds(res: Any) -> tuple[float, float]:
    if isinstance(res, dict):
        if res.get("ci_lower") is not None and res.get("ci_upper") is not None:
            return float(res["ci_lower"]), float(res["ci_upper"])
        if "descriptives" in res and res["descriptives"]:
            d0 = res["descriptives"][0]
            if d0.get("ci_lower") is not None and d0.get("ci_upper") is not None:
                return float(d0["ci_lower"]), float(d0["ci_upper"])
    if isinstance(res, (tuple, list)):
        if len(res) == 3:
            # (proportion, ci_lower, ci_upper)
            return float(res[1]), float(res[2])
        if len(res) == 2:
            # (ci_lower, ci_upper)
            return float(res[0]), float(res[1])
    raise AssertionError(f"Could not extract (ci_lower, ci_upper) from {res!r}")


# ---------------------------------------------------------------------------
# Feature #11: Independent 2-group comparisons (Oracle O2)
# ---------------------------------------------------------------------------


def test_f11_independent_two_group_comparisons(repo_root: Path, tmp_path: Path) -> None:
    """Feature #11: Student t, Welch t, and Mann-Whitney U match Oracle O2 without auto-switching."""
    o2 = ORACLE_O2_INDEPENDENT
    rows = [("A", v) for v in o2["group_a"]] + [("B", v) for v in o2["group_b"]]
    tsv = write_tsv(tmp_path / "o2_indep.tsv", ["group", "value"], rows)

    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)

    # Student t-test
    m_student = resolve_stats_method("compare", ["student", "student_t", "ttest", "ttest_ind", "t-test"], cwd=tmp_path)
    res_s = run_scifig_cli(
        ["stats", "compare", str(tsv), grp_flag, "group", val_flag, "value", meth_flag, m_student],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_s, repo_root=repo_root)
    c_s = find_comparison(res_s, "A", "B")
    assert {c_s["n1"], c_s["n2"]} == {o2["n1"], o2["n2"]}
    assert abs(c_s["statistic"]) == pytest.approx(o2["student_t_abs"], abs=1e-4)
    assert c_s["p_raw"] == pytest.approx(o2["student_p"], abs=1e-4)
    assert c_s.get("effect_size") is not None
    assert c_s.get("ci_lower") is not None and c_s.get("ci_upper") is not None
    assert c_s["ci_lower"] <= c_s["effect_size"] <= c_s["ci_upper"]

    # Welch t-test
    m_welch = resolve_stats_method("compare", ["welch", "welch_t", "welch-t"], cwd=tmp_path)
    res_w = run_scifig_cli(
        ["stats", "compare", str(tsv), grp_flag, "group", val_flag, "value", meth_flag, m_welch],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_w, repo_root=repo_root)
    c_w = find_comparison(res_w, "A", "B")
    assert abs(c_w["statistic"]) == pytest.approx(o2["welch_t_abs"], abs=1e-4)
    assert c_w["p_raw"] == pytest.approx(o2["welch_p"], abs=1e-4)
    assert "welch" in str(first_not_none(c_w.get("method"), res_w.get("method"), "")).lower()

    # Mann-Whitney U
    m_mwu = resolve_stats_method("compare", ["mann-whitney", "mann_whitney", "mannwhitneyu", "mwu"], cwd=tmp_path)
    res_m = run_scifig_cli(
        ["stats", "compare", str(tsv), grp_flag, "group", val_flag, "value", meth_flag, m_mwu],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_m, repo_root=repo_root)
    c_m = find_comparison(res_m, "A", "B")
    assert any(abs(c_m["statistic"] - u) < 1e-4 for u in o2["mwu_u_pair"]), (
        f"Expected MWU statistic in {o2['mwu_u_pair']}, got {c_m['statistic']}"
    )
    assert c_m["p_raw"] < 0.015


# ---------------------------------------------------------------------------
# Feature #12: Paired 2-group comparisons (Oracle O3)
# ---------------------------------------------------------------------------


def test_f12_paired_two_group_comparisons(repo_root: Path, tmp_path: Path) -> None:
    """Feature #12: Paired t-test & exact tie-free Wilcoxon match Oracle O3 with subject alignment."""
    o3 = ORACLE_O3_PAIRED
    rows = []
    for subj, v_pre, v_post in zip(o3["subjects"], o3["pre"], o3["post"]):
        rows.append((subj, "pre", v_pre))
        rows.append((subj, "post", v_post))
    tsv = write_tsv(tmp_path / "o3_paired.tsv", ["subject", "state", "value"], rows)

    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    subj_flag = resolve_cli_flag(["stats", "compare"], ["--subject", "--subject-col", "--pair-col", "--id-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    paired_flag = resolve_optional_cli_flag(["stats", "compare"], ["--paired"], cwd=tmp_path)

    m_pt = resolve_stats_method("compare", ["paired-t", "paired_t", "ttest_rel", "paired_ttest"], cwd=tmp_path)
    cmd_pt = [
        "stats", "compare", str(tsv),
        grp_flag, "state", val_flag, "value", subj_flag, "subject", meth_flag, m_pt,
    ]
    if paired_flag:
        cmd_pt.append(paired_flag)
    res_pt = run_scifig_cli(cmd_pt, cwd=tmp_path).assert_ok()
    validate_stats_json_payload(res_pt, repo_root=repo_root)

    assert (res_pt.get("design") or {}).get("paired") is True
    assert (res_pt.get("sample_sizes") or {}).get("n_pairs") == o3["n_pairs"]
    c_pt = find_comparison(res_pt, "pre", "post")
    assert abs(c_pt["statistic"]) == pytest.approx(o3["paired_t_abs"], abs=1e-4)
    assert c_pt["p_raw"] == pytest.approx(o3["paired_p"], abs=1e-4)
    assert c_pt.get("effect_size") is not None, (
        f"Paired t-test comparison must report a non-null effect_size: {c_pt!r}"
    )
    es_abs = abs(float(c_pt["effect_size"]))
    es_name = str(c_pt.get("effect_size_name") or "").lower()
    if "mean" in es_name or "diff" in es_name:
        assert es_abs == pytest.approx(o3["mean_diff_abs"], abs=1e-3)
    elif "d" in es_name or "cohen" in es_name or "hedges" in es_name:
        assert es_abs == pytest.approx(o3["cohen_dz_abs"], abs=1e-3)
    else:
        assert (
            es_abs == pytest.approx(o3["cohen_dz_abs"], abs=1e-3)
            or es_abs == pytest.approx(o3["mean_diff_abs"], abs=1e-3)
        ), (
            f"Unexpected paired t-test effect_size={c_pt['effect_size']!r} "
            f"(name={c_pt.get('effect_size_name')!r})"
        )

    # Tie-free Wilcoxon signed-rank (diffs = [1, 2, 3, 4, 5, 6] -> exact p = 0.03125)
    tf_rows = []
    for subj, v_pre, v_post in zip(o3["tiefree_subjects"], o3["tiefree_pre"], o3["tiefree_post"]):
        tf_rows.append((subj, "pre", v_pre))
        tf_rows.append((subj, "post", v_post))
    tf_tsv = write_tsv(tmp_path / "o3_wilcoxon.tsv", ["subject", "state", "value"], tf_rows)

    m_wx = resolve_stats_method("compare", ["wilcoxon", "wilcoxon_signed_rank"], cwd=tmp_path)
    cmd_wx = [
        "stats", "compare", str(tf_tsv),
        grp_flag, "state", val_flag, "value", subj_flag, "subject", meth_flag, m_wx,
    ]
    if paired_flag:
        cmd_wx.append(paired_flag)
    res_wx = run_scifig_cli(cmd_wx, cwd=tmp_path).assert_ok()
    validate_stats_json_payload(res_wx, repo_root=repo_root)
    c_wx = find_comparison(res_wx, "pre", "post")
    assert c_wx["p_raw"] == pytest.approx(o3["wilcoxon_exact_p"], abs=1e-5)


# ---------------------------------------------------------------------------
# Feature #13: Multi-group omnibus comparisons (Oracle O4)
# ---------------------------------------------------------------------------


def test_f13_multigroup_omnibus_comparisons(repo_root: Path, tmp_path: Path) -> None:
    """Feature #13: One-way ANOVA, Welch ANOVA, Kruskal-Wallis, and Friedman match Oracle O4."""
    o4 = ORACLE_O4_OMNIBUS_POSTHOC
    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    subj_flag = resolve_cli_flag(["stats", "compare"], ["--subject", "--subject-col", "--pair-col", "--id-col"], cwd=tmp_path)

    # One-way ANOVA
    anova_rows = [(g, v) for g, vals in o4["anova"]["groups"].items() for v in vals]
    anova_tsv = write_tsv(tmp_path / "o4_anova.tsv", ["group", "value"], anova_rows)
    m_anova = resolve_stats_method("compare", ["anova", "oneway_anova", "one-way-anova"], cwd=tmp_path)
    res_a = run_scifig_cli(
        ["stats", "compare", str(anova_tsv), grp_flag, "group", val_flag, "value", meth_flag, m_anova],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_a, repo_root=repo_root)
    omni_a = res_a["omnibus"]
    assert omni_a["statistic"] == pytest.approx(o4["anova"]["f_stat"], abs=1e-4)
    assert omni_a["df"] == pytest.approx(o4["anova"]["df1"], abs=1e-6)
    assert omni_a["df_denom"] == pytest.approx(o4["anova"]["df2"], abs=1e-6)
    assert omni_a["p_raw"] == pytest.approx(o4["anova"]["p_raw"], abs=1e-4)
    assert omni_a["effect_size"] == pytest.approx(o4["anova"]["eta_squared"], abs=1e-3) or (
        omni_a["effect_size"] == pytest.approx(o4["anova"]["omega_squared"], abs=1e-3)
    )

    # Welch ANOVA
    wa_rows = [(g, v) for g, vals in o4["welch_anova"]["groups"].items() for v in vals]
    wa_tsv = write_tsv(tmp_path / "o4_welch_anova.tsv", ["group", "value"], wa_rows)
    m_wa = resolve_stats_method("compare", ["welch-anova", "welch_anova", "anova_welch"], cwd=tmp_path)
    res_wa = run_scifig_cli(
        ["stats", "compare", str(wa_tsv), grp_flag, "group", val_flag, "value", meth_flag, m_wa],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_wa, repo_root=repo_root)
    omni_wa = res_wa["omnibus"]
    assert omni_wa["statistic"] == pytest.approx(o4["welch_anova"]["f_stat"], abs=1e-3)
    assert omni_wa["df_denom"] == pytest.approx(o4["welch_anova"]["df2"], abs=2e-2)
    assert omni_wa["p_raw"] < 0.001

    # Kruskal-Wallis
    m_kw = resolve_stats_method("compare", ["kruskal", "kruskal-wallis", "kruskal_wallis"], cwd=tmp_path)
    res_kw = run_scifig_cli(
        ["stats", "compare", str(anova_tsv), grp_flag, "group", val_flag, "value", meth_flag, m_kw],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_kw, repo_root=repo_root)
    kw_omni = res_kw["omnibus"]
    kw_ref = o4["kruskal"]
    assert kw_omni["statistic"] == pytest.approx(kw_ref["h_stat"], abs=1e-4)
    assert kw_omni["p_raw"] == pytest.approx(kw_ref["p_raw"], abs=1e-4)
    assert kw_omni.get("effect_size") is not None
    kw_es = float(kw_omni["effect_size"])
    assert (
        kw_es == pytest.approx(kw_ref["epsilon_squared"], abs=1e-3)
        or kw_es == pytest.approx(kw_ref["epsilon_squared_king"], abs=1e-3)
    ), (
        f"Kruskal-Wallis effect_size={kw_es} matched neither "
        f"eta2_H ({kw_ref['epsilon_squared']}) nor epsilon2 ({kw_ref['epsilon_squared_king']})"
    )

    # Friedman repeated measures
    fr_rows = []
    for cond, vals in o4["friedman"]["conditions"].items():
        for subj, v in zip(o4["friedman"]["subjects"], vals):
            fr_rows.append((subj, cond, v))
    fr_tsv = write_tsv(tmp_path / "o4_friedman.tsv", ["subject", "condition", "value"], fr_rows)
    m_fr = resolve_stats_method("compare", ["friedman", "friedman_test"], cwd=tmp_path)
    res_fr = run_scifig_cli(
        [
            "stats", "compare", str(fr_tsv),
            grp_flag, "condition", val_flag, "value", subj_flag, "subject", meth_flag, m_fr,
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_fr, repo_root=repo_root)
    assert res_fr["omnibus"]["statistic"] == pytest.approx(o4["friedman"]["chi2"], abs=1e-5)
    assert res_fr["omnibus"]["effect_size"] == pytest.approx(o4["friedman"]["kendalls_w"], abs=1e-5)
    assert res_fr["omnibus"]["p_raw"] < 0.005


# ---------------------------------------------------------------------------
# Feature #14: Post-hoc pairwise comparisons (Oracle O4 + tie-corrected Dunn)
# ---------------------------------------------------------------------------


def test_f14_posthoc_pairwise_comparisons(repo_root: Path, tmp_path: Path) -> None:
    """Feature #14: Tukey HSD, Dunnett (explicit control), tie-corrected Dunn + Holm, and Friedman paired post-hoc."""
    o4 = ORACLE_O4_OMNIBUS_POSTHOC
    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    subj_flag = resolve_cli_flag(["stats", "compare"], ["--subject", "--subject-col", "--pair-col", "--id-col"], cwd=tmp_path)
    ph_flag = resolve_cli_flag(["stats", "compare"], ["--posthoc", "--post-hoc"], cwd=tmp_path)
    ctrl_flag = resolve_cli_flag(["stats", "compare"], ["--control", "--control-group"], cwd=tmp_path)
    corr_flag = resolve_cli_flag(["stats", "compare"], ["--correction", "--adjust", "--p-adjust"], cwd=tmp_path)

    anova_rows = [(g, v) for g, vals in o4["anova"]["groups"].items() for v in vals]
    anova_tsv = write_tsv(tmp_path / "o4_ph_anova.tsv", ["group", "value"], anova_rows)

    # 1. Tukey HSD (3 pairs) — resolved via resolve_stats_method (not hardcoded "tukey")
    m_anova = resolve_stats_method("compare", ["anova", "oneway_anova"], cwd=tmp_path)
    m_tukey = resolve_stats_method("compare", ["tukey", "tukey_hsd", "tukey-hsd"], cwd=tmp_path)
    cmd_tukey = [
        "stats", "compare", str(anova_tsv),
        grp_flag, "group", val_flag, "value",
        meth_flag, m_anova, ph_flag, m_tukey,
    ]
    res_tk = run_scifig_cli(cmd_tukey, cwd=tmp_path).assert_ok()
    validate_stats_json_payload(res_tk, repo_root=repo_root)
    assert len(res_tk["comparisons"]) == 3
    hc = find_comparison(res_tk, "High", "Ctrl")
    hl = find_comparison(res_tk, "High", "Low")
    lc = find_comparison(res_tk, "Low", "Ctrl")
    assert hc["p_adjusted"] < 0.001
    assert hl["p_adjusted"] < 0.02
    assert lc["p_adjusted"] > 0.05

    # 2. Dunnett against explicit control="Ctrl" -> strictly k-1 == 2 comparisons
    m_dunnett = resolve_stats_method("compare", ["dunnett", "dunnett_test"], cwd=tmp_path)
    res_dn = run_scifig_cli(
        [
            "stats", "compare", str(anova_tsv),
            grp_flag, "group", val_flag, "value",
            meth_flag, m_anova, ph_flag, m_dunnett, ctrl_flag, "Ctrl",
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_dn, repo_root=repo_root)
    assert len(res_dn["comparisons"]) == 2
    for comp in res_dn["comparisons"]:
        assert "Ctrl" in {comp["group1"], comp["group2"]}, f"Dunnett must compare strictly vs Ctrl: {comp!r}"
    assert find_comparison(res_dn, "High", "Ctrl")["p_adjusted"] < 0.001

    # 3. Tie-corrected Dunn + Holm on Oracle O4 tied dataset (corr_flag guaranteed non-None)
    dunn_rows = [(g, v) for g, vals in o4["dunn_tied"]["groups"].items() for v in vals]
    dunn_tsv = write_tsv(tmp_path / "o4_dunn.tsv", ["group", "value"], dunn_rows)
    m_kw = resolve_stats_method("compare", ["kruskal", "kruskal-wallis", "kruskal_wallis"], cwd=tmp_path)
    m_dunn = resolve_stats_method("compare", ["dunn", "dunn_test"], cwd=tmp_path)
    cmd_dunn = [
        "stats", "compare", str(dunn_tsv),
        grp_flag, "group", val_flag, "value",
        meth_flag, m_kw, ph_flag, m_dunn, corr_flag, "holm",
    ]
    res_dunn = run_scifig_cli(cmd_dunn, cwd=tmp_path).assert_ok()
    validate_stats_json_payload(res_dunn, repo_root=repo_root)
    assert len(res_dunn["comparisons"]) == 3
    for (g1, g2), expected in o4["dunn_tied"]["pairs"].items():
        comp = find_comparison(res_dunn, g1, g2)
        assert abs(comp["statistic"]) == pytest.approx(expected["z_abs"], abs=1e-4)
        assert comp["p_raw"] == pytest.approx(expected["p_raw"], abs=1e-4)
        assert comp["p_adjusted"] == pytest.approx(expected["p_holm"], abs=1e-4)

    # 4. Paired post-hoc after Friedman (Feature #14): 8-subject tie-free, non-degenerate (W=0.7656 < 1.0)
    fr_ph_subjects = [f"S{i}" for i in range(1, 9)]
    fr_ph_conds = {
        "T1": [1.0, 2.0, 1.5, 2.5, 1.2, 2.2, 1.8, 3.0],
        "T2": [1.6, 1.3, 2.3, 2.0, 2.4, 3.1, 2.9, 2.6],
        "T3": [10.0, 12.1, 13.8, 15.2, 16.9, 18.4, 20.1, 22.7],
    }
    fr_ph_rows = [
        (subj, cond, val)
        for cond, vals in fr_ph_conds.items()
        for subj, val in zip(fr_ph_subjects, vals)
    ]
    fr_ph_tsv = write_tsv(tmp_path / "o4_friedman_posthoc.tsv", ["subject", "condition", "value"], fr_ph_rows)
    m_fr = resolve_stats_method("compare", ["friedman", "friedman_test"], cwd=tmp_path)

    # Resolve posthoc token from --posthoc's own choices first (avoiding collision with --method wilcoxon)
    fr_ph_candidates = (
        "nemenyi",
        "conover",
        "paired-wilcoxon",
        "paired_wilcoxon",
        "wilcoxon-paired",
        "wilcoxon_paired",
        "wilcoxon",
        "dunn",
    )
    help_text = get_cli_help(["stats", "compare"], cwd=tmp_path)
    ph_choices_match = re.search(re.escape(ph_flag) + r"[^\n]*?\{([^{}]+)\}", help_text)
    if ph_choices_match:
        ph_choices = {item.strip() for item in ph_choices_match.group(1).split(",")}
        m_fr_ph = next((c for c in fr_ph_candidates if c in ph_choices), None)
    else:
        m_fr_ph = None
    if m_fr_ph is None:
        m_fr_ph = resolve_stats_method("compare", fr_ph_candidates, cwd=tmp_path)

    res_fr_ph = run_scifig_cli(
        [
            "stats", "compare", str(fr_ph_tsv),
            grp_flag, "condition", val_flag, "value", subj_flag, "subject",
            meth_flag, m_fr, ph_flag, m_fr_ph, corr_flag, "holm",
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_fr_ph, repo_root=repo_root)
    assert (res_fr_ph.get("design") or {}).get("paired") is True
    assert len(res_fr_ph["comparisons"]) == 3
    c_13 = find_comparison(res_fr_ph, "T1", "T3")
    c_23 = find_comparison(res_fr_ph, "T2", "T3")
    c_12 = find_comparison(res_fr_ph, "T1", "T2")
    for comp in (c_13, c_23, c_12):
        assert comp.get("p_raw") is not None and comp.get("p_adjusted") is not None
        assert 0.0 <= float(comp["p_raw"]) <= float(comp["p_adjusted"]) + 1e-12 <= 1.0 + 1e-12
    assert c_13["p_adjusted"] < 0.05
    assert c_23["p_adjusted"] < 0.05
    assert c_12["p_adjusted"] > 0.05


# ---------------------------------------------------------------------------
# Feature #15: Multiple-testing p-value corrections (Oracle O5)
# ---------------------------------------------------------------------------


def test_f15_multiple_testing_corrections() -> None:
    """Feature #15: Bonferroni, Holm, and BH match Oracle O5 and preserve NaN with evaluable denominator."""
    from scifig.stats import compare as stats_compare

    adjust_fn = (
        getattr(stats_compare, "adjust_pvalues", None)
        or getattr(stats_compare, "correct_pvalues", None)
        or getattr(stats_compare, "multipletests", None)
    )
    assert callable(adjust_fn), "scifig.stats.compare must expose adjust_pvalues (or equivalent)"

    def _unwrap_p_adjusted(res: Any) -> list[Any]:
        if isinstance(res, dict):
            for key in ("p_adjusted", "adjusted", "pvals_corrected", "values"):
                if key in res and res[key] is not None:
                    return list(res[key])
            raise AssertionError(f"Could not unwrap adjusted p-values from dict {res!r}")
        return list(res)

    o5 = ORACLE_O5_MULTITEST
    for method, expected in (
        ("bonferroni", o5["bonferroni"]),
        ("holm", o5["holm"]),
        ("fdr_bh", o5["fdr_bh"]),
    ):
        adj = _unwrap_p_adjusted(adjust_fn(o5["p_raw"], method=method))
        assert len(adj) == len(expected)
        for p_raw, p_adj, exp in zip(o5["p_raw"], adj, expected):
            assert p_adj == pytest.approx(exp, abs=1e-6)
            assert p_raw - 1e-12 <= p_adj <= 1.0 + 1e-12

    # NaN preservation with evaluable denominator m=2 (NOT m=3)
    for method, expected in (
        ("bonferroni", o5["bonferroni_nan"]),
        ("holm", o5["holm_nan"]),
        ("fdr_bh", o5["fdr_bh_nan"]),
    ):
        adj_nan = _unwrap_p_adjusted(adjust_fn(o5["p_raw_nan"], method=method))
        assert adj_nan[0] == pytest.approx(expected[0], abs=1e-6)
        assert adj_nan[1] is None or (isinstance(adj_nan[1], float) and math.isnan(adj_nan[1]))
        assert adj_nan[2] == pytest.approx(expected[2], abs=1e-6)


# ---------------------------------------------------------------------------
# Feature #16: Categorical tests — Fisher, Chi2, McNemar (Oracle O6)
# ---------------------------------------------------------------------------


def test_f16_categorical_tests_fisher_chi2_mcnemar(repo_root: Path, tmp_path: Path) -> None:
    """Feature #16: Fisher exact, Chi-square + Cramer's V, and McNemar match Oracle O6."""
    o6 = ORACLE_O6_CATEGORICAL

    # Expand 2x2 table [[12, 3], [4, 11]] to row-level TSV for CLI
    rows_2x2 = (
        [("Exposed", "Yes")] * 12
        + [("Exposed", "No")] * 3
        + [("Control", "Yes")] * 4
        + [("Control", "No")] * 11
    )
    tsv_2x2 = write_tsv(tmp_path / "o6_2x2.tsv", ["exposure", "outcome"], rows_2x2)

    row_flag = resolve_cli_flag(["stats", "categorical"], ["--row", "--row-col", "--col1", "--x", "--group"], cwd=tmp_path)
    col_flag = resolve_cli_flag(["stats", "categorical"], ["--col", "--col-col", "--col2", "--y", "--outcome"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "categorical"], ["--method", "--test"], cwd=tmp_path)

    # Fisher's exact
    m_fisher = resolve_stats_method("categorical", ["fisher", "fisher_exact", "fisher-exact"], cwd=tmp_path)
    res_f = run_scifig_cli(
        ["stats", "categorical", str(tsv_2x2), row_flag, "exposure", col_flag, "outcome", meth_flag, m_fisher],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_f, repo_root=repo_root)
    f_stat = res_f.get("omnibus") or (res_f.get("comparisons") or [{}])[0]
    assert f_stat["p_raw"] == pytest.approx(o6["fisher_p"], abs=1e-5)
    # Odds ratio may be 11.0 or 1/11 depending on row/column ordering
    or_val = first_not_none(f_stat.get("effect_size"), f_stat.get("statistic"))
    assert or_val is not None
    assert or_val == pytest.approx(o6["odds_ratio"], abs=1e-4) or or_val == pytest.approx(
        1.0 / o6["odds_ratio"], abs=1e-4
    )

    # Chi-square + Cramer's V
    m_chi2 = resolve_stats_method("categorical", ["chi2", "chisq", "chi-square", "chi_square"], cwd=tmp_path)
    res_c = run_scifig_cli(
        ["stats", "categorical", str(tsv_2x2), row_flag, "exposure", col_flag, "outcome", meth_flag, m_chi2],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_c, repo_root=repo_root)
    c_stat = res_c.get("omnibus") or (res_c.get("comparisons") or [{}])[0]
    assert (
        c_stat["statistic"] == pytest.approx(o6["chi2_uncorrected"], abs=1e-4)
        or c_stat["statistic"] == pytest.approx(o6["chi2_yates"], abs=1e-4)
    )
    assert c_stat["effect_size"] == pytest.approx(o6["cramers_v"], abs=1e-4)

    # McNemar on [[20, 14], [2, 24]]
    mc_rows = (
        [("Pos", "Pos")] * 20
        + [("Pos", "Neg")] * 14
        + [("Neg", "Pos")] * 2
        + [("Neg", "Neg")] * 24
    )
    tsv_mc = write_tsv(tmp_path / "o6_mcnemar.tsv", ["before", "after"], mc_rows)
    m_mc = resolve_stats_method("categorical", ["mcnemar", "mcnemar_exact"], cwd=tmp_path)
    res_mc = run_scifig_cli(
        ["stats", "categorical", str(tsv_mc), row_flag, "before", col_flag, "after", meth_flag, m_mc],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_mc, repo_root=repo_root)
    mc_stat = res_mc.get("omnibus") or (res_mc.get("comparisons") or [{}])[0]
    assert (
        mc_stat["p_raw"] == pytest.approx(o6["mcnemar_exact_p"], abs=1e-4)
        or mc_stat.get("statistic") == pytest.approx(o6["mcnemar_chi2_cc"], abs=1e-4)
    )


# ---------------------------------------------------------------------------
# Feature #17: Correlations — Pearson & Spearman (Oracle O7)
# ---------------------------------------------------------------------------


def test_f17_correlations_pearson_and_spearman(repo_root: Path, tmp_path: Path) -> None:
    """Feature #17: Pearson r (+ Fisher-z CI) and Spearman rho match Oracle O7."""
    o7 = ORACLE_O7_CORRELATION
    x_flag = resolve_cli_flag(["stats", "correlate"], ["--x", "--x-col", "--col1"], cwd=tmp_path)
    y_flag = resolve_cli_flag(["stats", "correlate"], ["--y", "--y-col", "--col2"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "correlate"], ["--method", "--test"], cwd=tmp_path)

    lin_tsv = write_tsv(tmp_path / "o7_lin.tsv", ["x", "y"], list(zip(o7["linear_x"], o7["linear_y"])))
    res_p = run_scifig_cli(
        ["stats", "correlate", str(lin_tsv), x_flag, "x", y_flag, "y", meth_flag, "pearson"],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_p, repo_root=repo_root)

    entry_p = res_p.get("omnibus") or (res_p.get("comparisons") or [{}])[0]
    r_val = first_not_none(entry_p.get("effect_size"), entry_p.get("statistic"))
    assert r_val is not None
    assert r_val == pytest.approx(o7["pearson_r"], abs=1e-5)
    assert entry_p["ci_lower"] == pytest.approx(o7["fisher_z_ci95"][0], abs=1e-4)
    assert entry_p["ci_upper"] == pytest.approx(o7["fisher_z_ci95"][1], abs=1e-4)
    assert entry_p["p_raw"] < 1e-8
    assert first_not_none(res_p["sample_sizes"].get("n_pairs"), res_p["sample_sizes"].get("evaluable_n")) == o7["n_pairs"]

    # Monotone cubic y = x^3: Spearman rho == 1.0 vs Pearson r ≈ 0.93183
    cub_tsv = write_tsv(tmp_path / "o7_cubic.tsv", ["x", "y"], list(zip(o7["cubic_x"], o7["cubic_y"])))
    res_sp = run_scifig_cli(
        ["stats", "correlate", str(cub_tsv), x_flag, "x", y_flag, "y", meth_flag, "spearman"],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_sp, repo_root=repo_root)
    entry_sp = res_sp.get("omnibus") or (res_sp.get("comparisons") or [{}])[0]
    rho_val = first_not_none(entry_sp.get("effect_size"), entry_sp.get("statistic"))
    assert rho_val is not None
    assert rho_val == pytest.approx(o7["cubic_spearman_rho"], abs=1e-6)

    res_cp = run_scifig_cli(
        ["stats", "correlate", str(cub_tsv), x_flag, "x", y_flag, "y", meth_flag, "pearson"],
        cwd=tmp_path,
    ).assert_ok()
    entry_cp = res_cp.get("omnibus") or (res_cp.get("comparisons") or [{}])[0]
    r_cub = first_not_none(entry_cp.get("effect_size"), entry_cp.get("statistic"))
    assert r_cub is not None
    assert r_cub == pytest.approx(o7["cubic_pearson_r"], abs=1e-4)
    assert r_cub < 0.95


# ---------------------------------------------------------------------------
# Feature #18: Regressions (OLS, Logistic) & LMM/GLMM stats.json import (Oracle O8)
# ---------------------------------------------------------------------------


def test_f18_regressions_ols_logistic_and_lmm_import(repo_root: Path, tmp_path: Path) -> None:
    """Feature #18: OLS & Logistic match Oracle O8; external R lme4 LMM stats.json validates cleanly."""
    o8 = ORACLE_O8_REGRESSION
    x_flag = resolve_cli_flag(["stats", "regress"], ["--x", "--x-col", "--predictors", "--features"], cwd=tmp_path)
    y_flag = resolve_cli_flag(["stats", "regress"], ["--y", "--y-col", "--outcome", "--response"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "regress"], ["--method", "--model", "--kind"], cwd=tmp_path)

    # OLS linear regression
    ols_tsv = write_tsv(tmp_path / "o8_ols.tsv", ["x", "y"], list(zip(o8["ols_x"], o8["ols_y"])))
    m_ols = resolve_stats_method("regress", ["ols", "linear", "linear_regression"], cwd=tmp_path)
    res_ols = run_scifig_cli(
        ["stats", "regress", str(ols_tsv), x_flag, "x", y_flag, "y", meth_flag, m_ols],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_ols, repo_root=repo_root)

    model_ols = res_ols["model"]
    assert model_ols["r_squared"] == pytest.approx(o8["r_squared"], abs=1e-4)
    assert model_ols["adj_r_squared"] == pytest.approx(o8["adj_r_squared"], abs=1e-4)
    coefs = {c["term"].lower(): c for c in model_ols["coefficients"]}
    slope_coef = next(c for k, c in coefs.items() if "x" in k and "intercept" not in k and "const" not in k)
    inter_coef = next(c for k, c in coefs.items() if "intercept" in k or "const" in k)
    assert inter_coef["estimate"] == pytest.approx(o8["intercept"], abs=1e-4)
    assert slope_coef["estimate"] == pytest.approx(o8["slope"], abs=1e-4)
    assert slope_coef["std_error"] == pytest.approx(o8["se_slope"], abs=1e-4)

    # Logistic regression (symmetric non-separable)
    log_tsv = write_tsv(tmp_path / "o8_logit.tsv", ["x", "y"], list(zip(o8["logistic_x"], o8["logistic_y"])))
    m_logit = resolve_stats_method("regress", ["logistic", "logit", "logistic_regression"], cwd=tmp_path)
    res_log = run_scifig_cli(
        ["stats", "regress", str(log_tsv), x_flag, "x", y_flag, "y", meth_flag, m_logit],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_log, repo_root=repo_root)
    model_log = res_log["model"]
    assert model_log["converged"] is True
    assert 0.0 < model_log["pseudo_r_squared"] < 1.0
    log_slope = next(
        c for c in model_log["coefficients"] if "x" in c["term"].lower() and "intercept" not in c["term"].lower() and "const" not in c["term"].lower()
    )
    assert log_slope["estimate"] > 0.7
    assert log_slope["odds_ratio"] == pytest.approx(math.exp(log_slope["estimate"]), abs=1e-4)
    assert log_slope["ci_lower"] < log_slope["odds_ratio"] < log_slope["ci_upper"] or (
        log_slope["ci_lower"] < log_slope["estimate"] < log_slope["ci_upper"]
    )
    assert log_slope["p_raw"] < 0.01

    # LMM/GLMM external R stats.json import validation (User Decision #1)
    r_lmm = build_external_r_lmm_stats(tmp_path)
    res_val = run_scifig_cli(["stats", "validate", str(r_lmm["path"])], cwd=tmp_path).assert_ok()
    assert res_val.get("valid") is True or res_val.get("ok") is True, (
        f"`scifig stats validate` must explicitly return valid=True or ok=True: {res_val!r}"
    )


# ---------------------------------------------------------------------------
# Feature #19: Dose-response 4PL/3PL & IC50/EC50 (Oracle O9)
# ---------------------------------------------------------------------------


def test_f19_dose_response_4pl_and_3pl_ic50(repo_root: Path, tmp_path: Path) -> None:
    """Feature #19: 4PL & 3PL Hill curves recover Oracle O9 IC50=10.0 and handle vehicle dose==0 explicitly."""
    o9 = ORACLE_O9_PHARMACOLOGY
    dr_tsv = write_tsv(tmp_path / "o9_dr.tsv", ["dose", "response"], list(zip(o9["doses"], o9["responses"])))

    dose_flag = resolve_cli_flag(["stats", "dose-response"], ["--dose", "--dose-col", "--x"], cwd=tmp_path)
    resp_flag = resolve_cli_flag(["stats", "dose-response"], ["--response", "--response-col", "--y"], cwd=tmp_path)
    model_flag = resolve_optional_cli_flag(
        ["stats", "dose-response"],
        ["--model", "--method", "--curve", "--model-type", "--kind"],
        cwd=tmp_path,
    )

    # 1. 4PL Hill fit
    cmd_4pl = ["stats", "dose-response", str(dr_tsv), dose_flag, "dose", resp_flag, "response"]
    m_4pl = None
    if model_flag is not None:
        m_4pl = resolve_stats_method("dose-response", ["4pl", "4PL", "hill_4pl"], cwd=tmp_path)
        cmd_4pl.extend([model_flag, m_4pl])
    res_4pl = run_scifig_cli(cmd_4pl, cwd=tmp_path).assert_ok()
    validate_stats_json_payload(res_4pl, repo_root=repo_root)

    m4 = res_4pl["model"]
    assert m4["converged"] is True
    ic50_raw = first_not_none(m4.get("ic50"), m4.get("ec50"))
    assert ic50_raw is not None
    ic50 = float(ic50_raw)
    assert ic50 == pytest.approx(o9["true_ic50"], rel=0.02)
    assert m4["log10_ic50"] == pytest.approx(math.log10(ic50), abs=1e-4)
    assert m4["log10_ic50"] == pytest.approx(o9["true_log10_ic50"], abs=0.02)
    assert abs(m4["hill_slope"]) == pytest.approx(o9["true_hill_slope"], abs=0.1)
    assert m4["bottom"] == pytest.approx(o9["true_bottom"], abs=1.0)
    assert m4["top"] == pytest.approx(o9["true_top"], abs=1.0)
    assert m4["r_squared"] > 0.995
    assert isinstance(m4.get("fitted_curve"), list) and len(m4["fitted_curve"]) >= 10
    assert all(math.isfinite(pt["x"]) and math.isfinite(pt["y"]) for pt in m4["fitted_curve"])

    # 2. 3PL Hill fit — UNCONDITIONAL (never silently skipped!)
    if model_flag is not None:
        m_3pl = resolve_stats_method("dose-response", ["3pl", "3PL", "hill_3pl"], cwd=tmp_path)
        res_3pl = run_scifig_cli(
            ["stats", "dose-response", str(dr_tsv), dose_flag, "dose", resp_flag, "response", model_flag, m_3pl],
            cwd=tmp_path,
        ).assert_ok()
    else:
        from scifig.stats import pharmacology as stats_pharm

        fit_3pl_fn = getattr(stats_pharm, "fit_3pl", None) or getattr(stats_pharm, "fit_dose_response", None)
        assert callable(fit_3pl_fn), (
            "CLI dose-response has no model flag AND scifig.stats.pharmacology "
            "exposes neither fit_3pl nor fit_dose_response"
        )
        if fit_3pl_fn is getattr(stats_pharm, "fit_3pl", None):
            res_3pl = fit_3pl_fn(o9["doses"], o9["responses"])
        else:
            res_3pl = call_with_supported_kwargs(
                fit_3pl_fn,
                o9["doses"],
                o9["responses"],
                required_alias_kwargs={("model", "model_type", "curve", "kind"): "3pl"},
            )
    validate_stats_json_payload(res_3pl, repo_root=repo_root)
    m3 = res_3pl["model"]
    assert m3["converged"] is True
    assert "3pl" in json.dumps(
        {
            "method": res_3pl.get("method"),
            "model_type": m3.get("model_type"),
            "parameters": res_3pl.get("parameters"),
        }
    ).lower(), f"3PL fit did not record 3pl model provenance: {res_3pl!r}"
    ic50_3_raw = first_not_none(m3.get("ic50"), m3.get("ec50"))
    assert ic50_3_raw is not None
    ic50_3 = float(ic50_3_raw)
    assert math.isfinite(ic50_3) and ic50_3 == pytest.approx(o9["true_ic50"], rel=0.20)
    assert m3["r_squared"] > 0.98

    # 3. Explicit vehicle (dose == 0.0) handling (Feature #19)
    veh_rows = [(0.0, 100.2), (0.0, 99.8)] + list(zip(o9["doses"], o9["responses"]))
    veh_tsv = write_tsv(tmp_path / "o9_dr_vehicle.tsv", ["dose", "response"], veh_rows)
    cmd_veh = ["stats", "dose-response", str(veh_tsv), dose_flag, "dose", resp_flag, "response"]
    if model_flag is not None and m_4pl is not None:
        cmd_veh.extend([model_flag, m_4pl])
    res_veh = run_scifig_cli(cmd_veh, cwd=tmp_path).assert_ok()
    validate_stats_json_payload(res_veh, repo_root=repo_root)
    m_veh = res_veh["model"]
    assert m_veh["converged"] is True
    ic50_veh_raw = first_not_none(m_veh.get("ic50"), m_veh.get("ec50"))
    assert ic50_veh_raw is not None
    ic50_veh = float(ic50_veh_raw)
    assert math.isfinite(ic50_veh) and ic50_veh == pytest.approx(o9["true_ic50"], rel=0.05)
    assert isinstance(m_veh.get("fitted_curve"), list) and len(m_veh["fitted_curve"]) >= 10
    assert all(math.isfinite(pt["x"]) and math.isfinite(pt["y"]) for pt in m_veh["fitted_curve"])

    ss_veh = res_veh.get("sample_sizes") or {}
    n_reported = first_not_none(ss_veh.get("total_n"), ss_veh.get("evaluable_n"))
    assert n_reported is not None and int(n_reported) in (len(o9["doses"]), len(veh_rows))
    veh_meta_text = json.dumps(
        {
            "parameters": res_veh.get("parameters"),
            "diagnostics": m_veh.get("diagnostics"),
            "warnings": res_veh.get("warnings"),
            "sample_sizes": ss_veh,
        }
    ).lower()
    assert any(
        tok in veh_meta_text
        for tok in ("vehicle", "zero", "dose_0", "dose==0", "excluded", "pseudo", "offset", "n_vehicle")
    ), f"Dose-response payload must explicitly record vehicle (dose==0) handling: {veh_meta_text}"


# ---------------------------------------------------------------------------
# Feature #20: Effect sizes & deterministic bootstrap CI (Oracles O2 & O6)
# ---------------------------------------------------------------------------


def test_f20_effect_sizes_and_deterministic_ci() -> None:
    """Feature #20: Cohen d, Hedges g, Glass Delta, HL, Cliff delta, OR/RR/RD + deterministic seed CI."""
    from scifig.stats import effects

    o2 = ORACLE_O2_INDEPENDENT
    o6 = ORACLE_O6_CATEGORICAL
    a, b = o2["group_a"], o2["group_b"]

    def _val(res: Any) -> float:
        if isinstance(res, dict):
            for k in ("effect_size", "estimate", "value", "d", "g", "delta", "hl", "odds_ratio", "risk_ratio", "risk_difference"):
                if k in res and res[k] is not None:
                    return float(res[k])
        return float(res)

    assert abs(_val(effects.cohens_d(a, b))) == pytest.approx(o2["cohen_d_abs"], abs=1e-4)
    assert abs(_val(effects.hedges_g(a, b))) == pytest.approx(o2["hedges_g_abs"], abs=2e-2)
    glass = abs(_val(effects.glass_delta(a, b)))
    assert glass == pytest.approx(o2["glass_delta_a_abs"], abs=1e-4) or glass == pytest.approx(
        o2["glass_delta_b_abs"], abs=1e-4
    )
    assert abs(_val(effects.hodges_lehmann(a, b))) == pytest.approx(o2["hodges_lehmann_abs"], abs=1e-5)
    assert abs(_val(effects.cliffs_delta(a, b))) == pytest.approx(o2["cliffs_delta_abs"], abs=1e-5)

    # Categorical effect sizes: OR=11.0, RR=3.0, RD=0.533333
    or_res = effects.odds_ratio(12, 3, 4, 11)
    assert _val(or_res) == pytest.approx(o6["odds_ratio"], abs=1e-4)
    rr_res = effects.risk_ratio(12, 3, 4, 11)
    assert _val(rr_res) == pytest.approx(o6["risk_ratio"], abs=1e-4)
    rd_res = effects.risk_difference(12, 3, 4, 11)
    assert _val(rd_res) == pytest.approx(o6["risk_difference"], abs=1e-4)

    # Deterministic bootstrap CI with explicit seed=42
    boot_fn = getattr(effects, "bootstrap_ci", None) or getattr(effects, "mean_diff_ci", None)
    assert callable(boot_fn), "scifig.stats.effects must expose deterministic bootstrap_ci or mean_diff_ci"
    b1 = boot_fn(a, b, seed=42)
    b2 = boot_fn(a, b, seed=42)
    assert b1 == b2, f"Bootstrap CI with identical seed=42 must be bit-for-bit deterministic: {b1!r} != {b2!r}"
