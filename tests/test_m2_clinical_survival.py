"""Milestone M2 unit, numerical oracle, Fignimble safety, and rendered QC tests.

Covers:
- Feature #32: ``scifig.stats.survival`` (KM, 2- & k-group log-rank, Cox PH; lazy lifelines)
- Feature #33: ``scifig.stats.agreement`` (Bland–Altman, Kappa, Shrout & Fleiss 1979 ICC)
- Features #34–#40: ``scifig.plots.clinical`` (KM + risk table, unified Forest, Bland–Altman,
  Waterfall, Swimmer, Spider, Proportions with Wilson/Clopper-Pearson CI; zero plt.figure()).
"""

from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

import matplotlib
import numpy as np
import pytest

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import PathCollection, PolyCollection
from matplotlib.patches import Polygon, Rectangle

from scifig.plots.clinical import (
    make_bland_altman,
    make_forest_plot,
    make_forest_plot_clinical,
    make_kaplan_meier,
    make_proportions_plot,
    make_spider_plot,
    make_swimmer_plot,
    make_waterfall_plot,
)
from scifig.qc import audit_pdf
from scifig.stats.agreement import (
    VALID_ICC_MODELS,
    bland_altman,
    cohen_kappa,
    cohens_kappa,
    compute_icc,
    icc,
    kappa,
)
from scifig.stats.schema import validate_stats_result
from scifig.stats.survival import cox_ph, kaplan_meier, logrank_test


# ---------------------------------------------------------------------------
# Analytical Oracles (O1, O10, O11)
# ---------------------------------------------------------------------------

O10_GROUP_A = [(2.0, 1), (3.0, 0), (5.0, 1), (6.0, 1), (8.0, 0), (10.0, 1)]
O10_GROUP_B = [(6.0, 1), (9.0, 0), (12.0, 1), (14.0, 0), (16.0, 1), (20.0, 0)]
O10_GROUP_C = [(1.0, 1), (2.0, 1), (3.0, 1), (4.0, 1), (5.0, 1), (7.0, 0)]

O10_COX_ROWS = [
    {"duration": 2.0, "event": 1, "arm_B": 0, "age": 70.0},
    {"duration": 3.0, "event": 1, "arm_B": 0, "age": 68.0},
    {"duration": 4.0, "event": 1, "arm_B": 0, "age": 65.0},
    {"duration": 5.0, "event": 1, "arm_B": 0, "age": 64.0},
    {"duration": 6.0, "event": 0, "arm_B": 0, "age": 60.0},
    {"duration": 7.0, "event": 1, "arm_B": 0, "age": 62.0},
    {"duration": 8.0, "event": 1, "arm_B": 0, "age": 59.0},
    {"duration": 9.0, "event": 1, "arm_B": 0, "age": 58.0},
    {"duration": 11.0, "event": 1, "arm_B": 0, "age": 55.0},
    {"duration": 13.0, "event": 0, "arm_B": 0, "age": 54.0},
    {"duration": 7.0, "event": 1, "arm_B": 1, "age": 69.0},
    {"duration": 10.0, "event": 1, "arm_B": 1, "age": 66.0},
    {"duration": 12.0, "event": 0, "arm_B": 1, "age": 63.0},
    {"duration": 14.0, "event": 1, "arm_B": 1, "age": 61.0},
    {"duration": 16.0, "event": 0, "arm_B": 1, "age": 60.0},
    {"duration": 18.0, "event": 1, "arm_B": 1, "age": 58.0},
    {"duration": 20.0, "event": 0, "arm_B": 1, "age": 56.0},
    {"duration": 22.0, "event": 1, "arm_B": 1, "age": 55.0},
    {"duration": 24.0, "event": 0, "arm_B": 1, "age": 53.0},
    {"duration": 26.0, "event": 0, "arm_B": 1, "age": 51.0},
]

O11_BA_M1 = [10.0, 12.0, 14.0, 16.0, 18.0, 20.0, 22.0, 24.0]
O11_BA_M2 = [9.0, 11.5, 13.0, 15.5, 16.5, 19.5, 20.5, 23.0]

O11_KAPPA_MATRIX = [[10, 2, 0], [1, 12, 2], [0, 1, 12]]

SHROUT_FLEISS_1979_MATRIX = [
    [9.0, 2.0, 5.0, 8.0],
    [6.0, 1.0, 3.0, 2.0],
    [8.0, 4.0, 6.0, 8.0],
    [7.0, 1.0, 2.0, 6.0],
    [10.0, 5.0, 6.0, 9.0],
    [6.0, 2.0, 4.0, 7.0],
]
SHROUT_FLEISS_MODELS = {
    "ICC(1,1)": 0.1657417684,
    "ICC(2,1)": 0.2897637795,
    "ICC(3,1)": 0.7148407148,
    "ICC(1,k)": 0.4427971337,
    "ICC(2,k)": 0.6200505476,
    "ICC(3,k)": 0.9093155424,
}


def _run_with_blocked_imports(code: str, blocked: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    blocker = (
        "import sys\n"
        f"BLOCKED = {blocked!r}\n"
        "class _Blocker:\n"
        "    def find_spec(self, fullname, path, target=None):\n"
        "        root = fullname.split('.')[0]\n"
        "        if root in BLOCKED:\n"
        "            raise ImportError(f'Blocked module: {fullname}')\n"
        "        return None\n"
        "sys.meta_path.insert(0, _Blocker())\n"
    )
    return subprocess.run(
        [sys.executable, "-c", blocker + code],
        capture_output=True,
        text=True,
        check=False,
    )


# ---------------------------------------------------------------------------
# Lazy dependency & zero-pyplot invariants
# ---------------------------------------------------------------------------


def test_lazy_imports_and_zero_pyplot() -> None:
    """Importing M2 modules must NOT eagerly import lifelines/scipy/statsmodels/pyplot."""
    proc = _run_with_blocked_imports(
        "import sys\n"
        "import scifig.stats.survival as s_surv\n"
        "import scifig.stats.agreement as s_ag\n"
        "import scifig.plots.clinical as p_clin\n"
        "for mod in ('lifelines', 'scipy', 'statsmodels', 'pandas', 'matplotlib.pyplot'):\n"
        "    assert mod not in sys.modules, f'Eagerly imported {mod}'\n"
        "try:\n"
        "    s_surv.kaplan_meier([1, 2, 3], [1, 0, 1])\n"
        "except ImportError as exc:\n"
        "    assert '.[survival]' in str(exc)\n"
        "else:\n"
        "    raise AssertionError('Expected ImportError when lifelines blocked')\n"
        "try:\n"
        "    s_ag.bland_altman([1, 2, 3], [1.1, 1.9, 3.2])\n"
        "except ImportError as exc:\n"
        "    assert '.[stats]' in str(exc)\n"
        "else:\n"
        "    raise AssertionError('Expected ImportError when scipy blocked')\n"
        "print('LAZY_OK')\n",
        blocked=("lifelines", "scipy", "statsmodels", "pandas"),
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "LAZY_OK" in proc.stdout


def test_descriptive_km_and_wilson_work_without_optional_deps() -> None:
    """Descriptive make_kaplan_meier and Wilson make_proportions_plot run with lifelines/scipy/statsmodels blocked."""
    proc = _run_with_blocked_imports(
        "from matplotlib.figure import Figure\n"
        "from matplotlib.backends.backend_agg import FigureCanvasAgg\n"
        "from scifig.plots.clinical import make_kaplan_meier, make_proportions_plot, make_bland_altman\n"
        "fig = Figure(figsize=(6, 4))\n"
        "FigureCanvasAgg(fig)\n"
        "ax = fig.add_subplot(111)\n"
        "res = make_kaplan_meier(ax, [2, 4, 6, 9, 5, 8, 12], [1, 0, 1, 1, 1, 0, 1], groups=['A','A','A','A','B','B','B'], show_risk_table=True)\n"
        "assert res['p_value'] is None and res['p_text'] is None\n"
        "assert len(fig.axes) == 2\n"
        "fig2 = Figure(figsize=(5, 4))\n"
        "FigureCanvasAgg(fig2)\n"
        "ax2 = fig2.add_subplot(111)\n"
        "p_res = make_proportions_plot(ax2, [{'group': 'Tx', 'events': 15, 'total': 20}], ci_method='wilson')\n"
        "assert abs(p_res['proportions'][0]['ci_lower'] - 0.5312991224) < 1e-6\n"
        "fig3 = Figure(figsize=(5, 4))\n"
        "FigureCanvasAgg(fig3)\n"
        "ax3 = fig3.add_subplot(111)\n"
        "ba_res = make_bland_altman(ax3, [10, 12, 14, 16], [9, 11.5, 13, 15.5])\n"
        "assert abs(ba_res['bias'] - 0.75) < 1e-6\n"
        "print('NO_OPT_DEPS_OK')\n",
        blocked=("lifelines", "scipy", "statsmodels", "pandas"),
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "NO_OPT_DEPS_OK" in proc.stdout


# ---------------------------------------------------------------------------
# Feature #32: Survival statistics (Oracle O10)
# ---------------------------------------------------------------------------


def test_o10_kaplan_meier_and_logrank_2group_and_3group() -> None:
    durs_ab = [t for t, _ in O10_GROUP_A] + [t for t, _ in O10_GROUP_B]
    evts_ab = [e for _, e in O10_GROUP_A] + [e for _, e in O10_GROUP_B]
    grps_ab = ["A"] * len(O10_GROUP_A) + ["B"] * len(O10_GROUP_B)

    res = kaplan_meier(durs_ab, evts_ab, groups=grps_ab)
    validate_stats_result(res)
    assert res["method"] == "kaplan_meier_logrank"
    assert res["engine"]["name"] == "lifelines"
    assert res["design"]["domain_context"] == "survival"
    assert res["sample_sizes"]["evaluable_n"] == 12
    assert res["sample_sizes"]["n_per_group"] == {"A": 6, "B": 6}

    grp_a = next(g for g in res["survival"]["groups"] if g["group"] == "A")
    assert grp_a["n"] == 6
    assert grp_a["events"] == 4
    assert grp_a["median_survival"] == pytest.approx(6.0, abs=1e-6)
    assert grp_a["censored_times"] == [3.0, 8.0]

    tl = grp_a["timeline"]
    sf = grp_a["survival_function"]
    lo = grp_a["ci_lower"]
    hi = grp_a["ci_upper"]
    for t_chk, s_exp in {2.0: 5 / 6, 5.0: 5 / 8, 6.0: 5 / 12, 10.0: 0.0}.items():
        idx = max(i for i, tv in enumerate(tl) if tv <= t_chk + 1e-9)
        assert sf[idx] == pytest.approx(s_exp, abs=1e-6)
    for t_chk, (exp_lo, exp_hi) in {
        2.0: (0.2731228499, 0.9747124267),
        5.0: (0.1418533899, 0.8930506045),
        6.0: (0.0559918649, 0.7665222196),
    }.items():
        idx = max(i for i, tv in enumerate(tl) if tv <= t_chk + 1e-9)
        assert lo[idx] == pytest.approx(exp_lo, abs=1e-4)
        assert hi[idx] == pytest.approx(exp_hi, abs=1e-4)

    at_risk_map = {r["time"]: r["at_risk"] for r in grp_a["at_risk_table"]}
    assert at_risk_map[0.0] == 6
    for t_ar, n_ar in {0.0: 6, 2.0: 6, 5.0: 4, 6.0: 3, 10.0: 1}.items():
        assert at_risk_map[t_ar] == n_ar

    lr = res["survival"]["logrank"]
    assert lr["statistic"] == pytest.approx(4.8010695187, abs=1e-5)
    assert lr["df"] == 1
    assert lr["p_raw"] == pytest.approx(0.0284420753, abs=1e-5)
    assert res["comparisons"][0]["p_raw"] == pytest.approx(0.0284420753, abs=1e-5)

    # Custom timeline_grid
    res_grid = kaplan_meier(
        [t for t, _ in O10_GROUP_A],
        [e for _, e in O10_GROUP_A],
        timeline_grid=[0.0, 4.0, 8.0, 12.0],
    )
    validate_stats_result(res_grid)
    grid_ar = {r["time"]: r["at_risk"] for r in res_grid["survival"]["groups"][0]["at_risk_table"]}
    assert grid_ar == {0.0: 6, 4.0: 4, 8.0: 2, 12.0: 0}

    # Standalone 2-group and 3-group logrank_test
    lr2 = logrank_test(durs_ab, evts_ab, grps_ab)
    validate_stats_result(lr2)
    assert lr2["survival"]["logrank"]["statistic"] == pytest.approx(4.8010695187, abs=1e-5)
    assert lr2["omnibus"]["df"] == 1.0

    lr2_w = logrank_test(durs_ab, evts_ab, grps_ab, weights="wilcoxon")
    validate_stats_result(lr2_w)
    assert lr2_w["survival"]["logrank"]["method"] == "logrank_wilcoxon"

    durs_abc = durs_ab + [t for t, _ in O10_GROUP_C]
    evts_abc = evts_ab + [e for _, e in O10_GROUP_C]
    grps_abc = grps_ab + ["C"] * len(O10_GROUP_C)
    lr3 = logrank_test(durs_abc, evts_abc, grps_abc)
    validate_stats_result(lr3)
    assert lr3["survival"]["logrank"]["df"] == 2
    assert lr3["survival"]["logrank"]["p_raw"] < 0.01


def test_o10_cox_ph_and_validation_guards() -> None:
    durations = [r["duration"] for r in O10_COX_ROWS]
    events = [r["event"] for r in O10_COX_ROWS]
    covariates = {
        "arm_B": [r["arm_B"] for r in O10_COX_ROWS],
        "age": [r["age"] for r in O10_COX_ROWS],
    }
    res = cox_ph(durations, events, covariates)
    validate_stats_result(res)
    assert res["method"] == "cox_ph"
    assert 0.5 < res["model"]["concordance"] <= 1.0
    assert res["survival"]["cox"]["concordance"] == pytest.approx(res["model"]["concordance"])

    arm_coef = next(c for c in res["model"]["coefficients"] if c["term"] == "arm_B")
    assert arm_coef["hazard_ratio"] < 1.0
    assert arm_coef["hazard_ratio"] == pytest.approx(math.exp(arm_coef["estimate"]), abs=1e-6)
    assert arm_coef["ci_lower"] < arm_coef["hazard_ratio"] < arm_coef["ci_upper"]

    # Also test 2D array input + missing row tracking
    cov_2d = [[r["arm_B"], r["age"]] for r in O10_COX_ROWS] + [[1, None]]
    res2 = cox_ph(durations + [10.0], events + [1], cov_2d, covariate_names=["arm_B", "age"])
    validate_stats_result(res2)
    assert res2["sample_sizes"]["total_n"] == 21
    assert res2["sample_sizes"]["evaluable_n"] == 20
    assert res2["sample_sizes"]["missing_n"] == 1

    # Negative validation guards
    with pytest.raises(ValueError, match="non-negative"):
        kaplan_meier([-1.0, 2.0, 3.0], [1, 1, 0])
    with pytest.raises(ValueError, match="binary"):
        kaplan_meier([1.0, 2.0, 3.0], [2, 1, 0])
    with pytest.raises(ValueError, match="at least one observed event"):
        kaplan_meier([1.0, 2.0, 3.0], [0, 0, 0])
    with pytest.raises(ValueError, match="zero variance"):
        cox_ph([1.0, 2.0, 3.0, 4.0], [1, 1, 0, 1], {"const": [5.0, 5.0, 5.0, 5.0]})


# ---------------------------------------------------------------------------
# Feature #33: Agreement statistics (Oracle O11)
# ---------------------------------------------------------------------------


def test_o11_bland_altman() -> None:
    res = bland_altman(O11_BA_M1, O11_BA_M2)
    validate_stats_result(res)
    ag = res["agreement"]
    assert ag["bias"] == pytest.approx(0.9375, abs=1e-6)
    assert ag["sd_diff"] == pytest.approx(0.4172614802, abs=1e-6)
    assert ag["loa_lower"] == pytest.approx(0.1196674988, abs=1e-5)
    assert ag["loa_upper"] == pytest.approx(1.7553325012, abs=1e-5)
    assert ag["bias_ci"][0] < ag["bias"] < ag["bias_ci"][1]
    assert ag["loa_lower_ci"][0] < ag["loa_lower"] < ag["loa_lower_ci"][1]
    assert ag["loa_upper_ci"][0] < ag["loa_upper"] < ag["loa_upper_ci"][1]
    assert ag["proportional_bias_slope"] is not None
    assert 0.0 <= ag["proportional_bias_p"] <= 1.0

    # Percent difference mode & missing pair tracking
    res_pct = bland_altman(O11_BA_M1 + [float("nan")], O11_BA_M2 + [10.0], percent_diff=True)
    validate_stats_result(res_pct)
    assert res_pct["sample_sizes"]["evaluable_n"] == 8
    assert res_pct["sample_sizes"]["excluded_incomplete_pairs"] == 1
    assert res_pct["agreement"]["percent_diff"] is True

    with pytest.raises(ValueError, match="equal zero"):
        bland_altman([-1.0, 2.0], [1.0, 3.0], percent_diff=True)
    with pytest.raises(ValueError, match="at least 2"):
        bland_altman([1.0], [1.5])


def test_o11_cohens_kappa_all_weightings() -> None:
    assert cohen_kappa is cohens_kappa and kappa is cohens_kappa
    r1: list[int] = []
    r2: list[int] = []
    for i in range(3):
        for j in range(3):
            for _ in range(O11_KAPPA_MATRIX[i][j]):
                r1.append(i)
                r2.append(j)

    expected = {
        None: ("unweighted", 0.7737983035),
        "linear": ("linear", 0.8250728863),
        "quadratic": ("quadratic", 0.8796389168),
    }
    for wt_arg, (canon, exp_val) in expected.items():
        res = cohens_kappa(r1, r2, weights=wt_arg)
        validate_stats_result(res)
        ag = res["agreement"]
        assert ag["weighting"] == canon
        assert ag["kappa"] == pytest.approx(exp_val, abs=1e-6)
        assert -1.0 <= ag["ci_lower"] < ag["kappa"] < ag["ci_upper"] <= 1.0
        assert ag["confusion_matrix"] == O11_KAPPA_MATRIX

        # Direct confusion matrix input agrees identically
        res_mat = cohens_kappa(O11_KAPPA_MATRIX, weights=wt_arg)
        assert res_mat["agreement"]["kappa"] == pytest.approx(exp_val, abs=1e-6)

    with pytest.raises(ValueError, match="Unsupported kappa weighting"):
        cohens_kappa(r1, r2, weights="cubic")


def test_o11_shrout_fleiss_1979_all_six_icc_models() -> None:
    assert compute_icc is icc
    computed: dict[str, float] = {}
    for model_name, exp_icc in SHROUT_FLEISS_MODELS.items():
        res = icc(SHROUT_FLEISS_1979_MATRIX, model=model_name)
        validate_stats_result(res)
        ag = res["agreement"]
        assert ag["icc_model"] == model_name
        assert ag["icc"] == pytest.approx(exp_icc, abs=1e-6)
        assert ag["bms"] == pytest.approx(11.2416666667, abs=1e-6)
        assert ag["jms"] == pytest.approx(32.4861111111, abs=1e-6)
        assert ag["ems"] == pytest.approx(1.0194444444, abs=1e-6)
        assert ag["wms"] == pytest.approx(6.2638888889, abs=1e-6)
        exp_f = 1.7946784922 if model_name.startswith("ICC(1,") else 11.0272479564
        assert ag["f_statistic"] == pytest.approx(exp_f, abs=1e-6)
        assert ag["ci_lower"] < ag["icc"] < ag["ci_upper"]
        assert 0.0 <= ag["p_raw"] <= 1.0
        computed[model_name] = ag["icc"]

    assert computed["ICC(1,1)"] < computed["ICC(2,1)"] < computed["ICC(3,1)"]
    assert computed["ICC(1,1)"] < computed["ICC(1,k)"]
    assert computed["ICC(2,1)"] < computed["ICC(2,k)"]
    assert computed["ICC(3,1)"] < computed["ICC(3,k)"]

    # Strict model enforcement (never silently default!)
    with pytest.raises(ValueError) as exc_omit:
        icc(SHROUT_FLEISS_1979_MATRIX)
    for tok in VALID_ICC_MODELS:
        assert tok in str(exc_omit.value)

    with pytest.raises(ValueError) as exc_bad:
        icc(SHROUT_FLEISS_1979_MATRIX, model="invalid_icc")
    for tok in VALID_ICC_MODELS:
        assert tok in str(exc_bad.value)

    with pytest.raises(ValueError):
        icc([[9.0, 2.0, 5.0, 8.0]], model="ICC(2,1)")
    with pytest.raises(ValueError):
        icc([[9.0], [6.0], [8.0]], model="ICC(2,1)")
    with pytest.raises(ValueError, match="zero total variance"):
        icc([[5.0, 5.0], [5.0, 5.0], [5.0, 5.0]], model="ICC(2,1)")


# ---------------------------------------------------------------------------
# Features #34–#40: Clinical & Oncology Plots + Fignimble Safety
# ---------------------------------------------------------------------------


def _count_open_figures() -> int:
    return len(plt.get_fignums())


def _assert_pdf_qc_clean(pdf_path: Path) -> None:
    report = audit_pdf(pdf_path)
    errors = [f for f in report["findings"] if f.get("severity") == "error"]
    assert errors == [], f"PDF QC errors for {pdf_path.name}: {errors!r}"


def test_f34_kaplan_meier_fignimble_modes_and_policy(tmp_path: Path) -> None:
    durs_ab = [t for t, _ in O10_GROUP_A] + [t for t, _ in O10_GROUP_B]
    evts_ab = [e for _, e in O10_GROUP_A] + [e for _, e in O10_GROUP_B]
    grps_ab = ["A"] * len(O10_GROUP_A) + ["B"] * len(O10_GROUP_B)
    km_stats = kaplan_meier(durs_ab, evts_ab, groups=grps_ab)

    # Mode A: single placeholder Axes subdivided via SubGridSpec (zero stray figures)
    fig_a, ax_ph = plt.subplots(figsize=(6.0, 5.0))
    n_before = _count_open_figures()
    try:
        out_a = make_kaplan_meier(ax_ph, km_stats, show_ci=True, show_risk_table=True, show_censoring=True)
        assert _count_open_figures() == n_before
        assert len(fig_a.axes) == 2
        assert out_a["ax_km"] in fig_a.axes and out_a["ax_risk"] in fig_a.axes
        assert any(isinstance(c, PolyCollection) for c in out_a["ax_km"].collections)
        assert any(ln.get_marker() == "+" for ln in out_a["ax_km"].lines)
        assert "0.028" in (out_a["p_text"] or "")
        assert "*" not in (out_a["p_text"] or "")
        risk_texts = [t.get_text() for t in out_a["ax_risk"].texts]
        assert "6" in risk_texts
        pdf_path = tmp_path / "km_mode_a.pdf"
        fig_a.savefig(pdf_path, bbox_inches="tight")
        _assert_pdf_qc_clean(pdf_path)
    finally:
        plt.close(fig_a)

    # Mode B: SubFigure container
    fig_b = plt.figure(figsize=(8.0, 4.8))
    sf_left, _ = fig_b.subfigures(1, 2)
    n_before = _count_open_figures()
    try:
        make_kaplan_meier(sf_left, km_stats, show_risk_table=True)
        assert _count_open_figures() == n_before
        assert len(sf_left.axes) == 2
    finally:
        plt.close(fig_b)

    # Mode C: Explicit (ax_km, ax_risk) tuple
    fig_c, (ax_km, ax_risk) = plt.subplots(2, 1, figsize=(6.0, 5.0), gridspec_kw={"height_ratios": [3.5, 1.0]})
    n_before = _count_open_figures()
    try:
        make_kaplan_meier((ax_km, ax_risk), km_stats, show_risk_table=True)
        assert _count_open_figures() == n_before
        assert len(ax_km.lines) >= 2
        assert len(ax_risk.texts) >= 4
    finally:
        plt.close(fig_c)

    # Reject star-only notation in survival domain
    fig_s, ax_s = plt.subplots()
    try:
        with pytest.raises(ValueError, match="Explicit p-values"):
            make_kaplan_meier(ax_s, km_stats, p_style="stars")
    finally:
        plt.close(fig_s)

    # Row-dict descriptive input without stats fabricates zero p-value
    rows = [{"duration": t, "event": e, "group": g} for t, e, g in zip(durs_ab, evts_ab, grps_ab)]
    fig_d, ax_d = plt.subplots()
    try:
        out_d = make_kaplan_meier(ax_d, rows, show_risk_table=False)
        assert out_d["p_value"] is None
        all_txt = " ".join(t.get_text() for t in ax_d.texts).lower()
        assert "p =" not in all_txt and "log-rank" not in all_txt
    finally:
        plt.close(fig_d)


def test_f35_forest_plot_clinical_log_linear_and_guards(tmp_path: Path) -> None:
    assert make_forest_plot is make_forest_plot_clinical
    labels = ["Demographics", "Age > 65", "Stage III/IV", "Treatment Arm", "Overall"]
    estimates = [None, 1.45, 1.82, 0.58, 0.72]
    lower = [None, 1.05, 1.25, 0.39, 0.55]
    upper = [None, 2.01, 2.65, 0.86, 0.94]
    p_values = [None, 0.024, 0.002, 0.007, 0.016]
    ns = [None, 120, 120, 120, 120]

    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    n_before = _count_open_figures()
    try:
        make_forest_plot_clinical(
            ax,
            labels,
            estimates,
            lower,
            upper,
            null_value=1.0,
            log_scale=True,
            measure="HR",
            p_values=p_values,
            n_values=ns,
            summary_rows=[4],
            subgroup_headers=[0],
        )
        assert _count_open_figures() == n_before
        assert ax.get_xscale() == "log"
        assert any(isinstance(p, Polygon) for p in ax.patches)
        txt = " | ".join(t.get_text() for t in ax.texts)
        assert "1.45 (1.05, 2.01)" in txt and "0.024" in txt and "120" in txt
        pdf_path = tmp_path / "forest_clinical.pdf"
        fig.savefig(pdf_path, bbox_inches="tight")
        _assert_pdf_qc_clean(pdf_path)
    finally:
        plt.close(fig)

    # Linear scale (mean difference, null=0.0)
    fig_lin, ax_lin = plt.subplots(figsize=(6.5, 3.8))
    try:
        make_forest_plot_clinical(
            ax_lin,
            ["Cohort A", "Cohort B"],
            [-1.2, 2.4],
            [-2.5, 0.8],
            [0.1, 4.0],
            null_value=0.0,
            log_scale=False,
        )
        assert ax_lin.get_xscale() == "linear"
    finally:
        plt.close(fig_lin)

    # Strict log_scale=True guards (EC-14)
    for bad_est, bad_lo, bad_hi in [
        ([1.2], [0.0], [2.0]),
        ([1.2], [-0.2], [2.0]),
        ([0.0], [0.1], [2.0]),
        ([1.2], [1.5], [2.0]),
        ([1.2], [0.8], [1.0]),
    ]:
        fig_e, ax_e = plt.subplots()
        try:
            with pytest.raises(ValueError):
                make_forest_plot_clinical(ax_e, ["Arm"], bad_est, bad_lo, bad_hi, log_scale=True)
        finally:
            plt.close(fig_e)


def test_f36_to_f40_oncology_and_clinical_primitives(tmp_path: Path) -> None:
    # Feature #36: Bland-Altman
    fig_ba, ax_ba = plt.subplots(figsize=(6.0, 4.5))
    n_before = _count_open_figures()
    try:
        ba_res = make_bland_altman(ax_ba, O11_BA_M1, O11_BA_M2)
        assert _count_open_figures() == n_before
        assert ba_res["bias"] == pytest.approx(0.9375, abs=1e-6)
        offs = np.vstack([c.get_offsets() for c in ax_ba.collections if isinstance(c, PathCollection)])
        assert len(offs) == len(O11_BA_M1)
        h_ys = [
            float(ln.get_ydata()[0])
            for ln in ax_ba.lines
            if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
        ]
        assert any(abs(y - 0.9375) < 1e-4 for y in h_ys)
        assert any(abs(y - 1.7553325) < 1e-3 for y in h_ys)
        assert any(abs(y - 0.1196675) < 1e-3 for y in h_ys)
        pdf_ba = tmp_path / "bland_altman.pdf"
        fig_ba.savefig(pdf_ba, bbox_inches="tight")
        _assert_pdf_qc_clean(pdf_ba)
    finally:
        plt.close(fig_ba)

    # Feature #37: Waterfall
    unsorted = [-60.0, 35.0, -32.0, 10.0, -80.0, 22.0]
    fig_wf, ax_wf = plt.subplots()
    try:
        make_waterfall_plot(
            ax_wf,
            unsorted,
            labels=[f"P{i + 1}" for i in range(6)],
            groups=["PR", "PD", "PR", "SD", "CR", "PD"],
        )
        bar_heights = [float(p.get_height()) for p in ax_wf.patches if isinstance(p, Rectangle)]
        assert bar_heights == pytest.approx(sorted(unsorted, reverse=True))
        h_ys = [
            float(ln.get_ydata()[0])
            for ln in ax_wf.lines
            if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
        ]
        assert any(abs(y - 20.0) < 1e-5 for y in h_ys)
        assert any(abs(y + 30.0) < 1e-5 for y in h_ys)
        pdf_wf = tmp_path / "waterfall.pdf"
        fig_wf.savefig(pdf_wf, bbox_inches="tight")
        _assert_pdf_qc_clean(pdf_wf)
    finally:
        plt.close(fig_wf)

    # Feature #38: Swimmer
    swim_rows = [
        {"patient": "P1", "duration": 6.0, "group": "Ctrl", "ongoing": 0, "event_time": 3.0, "event_label": "PD"},
        {"patient": "P2", "duration": 18.0, "group": "Tx", "ongoing": 1, "event_time": 6.0, "event_label": "PR"},
        {"patient": "P3", "duration": 12.0, "group": "Tx", "ongoing": 0, "event_time": 4.0, "event_label": "PR"},
        {"patient": "P4", "duration": 22.0, "group": "Tx", "ongoing": 1, "event_time": 8.0, "event_label": "CR"},
    ]
    fig_sw, ax_sw = plt.subplots()
    try:
        make_swimmer_plot(ax_sw, swim_rows)
        widths = [float(p.get_width()) for p in ax_sw.patches if isinstance(p, Rectangle)]
        assert widths == [22.0, 18.0, 12.0, 6.0]
        assert len(ax_sw.collections) >= 2  # ongoing arrows + milestone markers
        pdf_sw = tmp_path / "swimmer.pdf"
        fig_sw.savefig(pdf_sw, bbox_inches="tight")
        _assert_pdf_qc_clean(pdf_sw)
    finally:
        plt.close(fig_sw)

    # Feature #39: Spider
    spider_rows = [
        {"patient": "P1", "time": 0, "change": 0.0, "group": "Tx"},
        {"patient": "P1", "time": 4, "change": -20.0, "group": "Tx"},
        {"patient": "P1", "time": 8, "change": -42.0, "group": "Tx"},
        {"patient": "P2", "time": 0, "change": 0.0, "group": "Tx"},
        {"patient": "P2", "time": 8, "change": -35.0, "group": "Tx"},
        {"patient": "P3", "time": 0, "change": 0.0, "group": "Ctrl"},
        {"patient": "P3", "time": 4, "change": 15.0, "group": "Ctrl"},
        {"patient": "P3", "time": 8, "change": 28.0, "group": "Ctrl"},
    ]
    fig_sp, ax_sp = plt.subplots()
    try:
        make_spider_plot(ax_sp, spider_rows)
        p2_lines = [ln for ln in ax_sp.lines if list(ln.get_xdata()) == [0.0, 8.0]]
        assert len(p2_lines) == 1  # no fabricated week 4!
        pdf_sp = tmp_path / "spider.pdf"
        fig_sp.savefig(pdf_sp, bbox_inches="tight")
        _assert_pdf_qc_clean(pdf_sp)
    finally:
        plt.close(fig_sp)

    # Feature #40: Proportions (Wilson + Clopper-Pearson + explicit-p bracket)
    prop_rows = [
        {"group": "Treatment", "events": 15, "total": 20},
        {"group": "Control", "events": 4, "total": 20},
    ]
    fisher_stats = {
        "schema_version": 1,
        "analysis_id": "m2_prop_001",
        "method": "fisher_exact",
        "engine": {"name": "scipy", "version": "1.18.0"},
        "comparisons": [
            {
                "group1": "Treatment",
                "group2": "Control",
                "method": "fisher_exact",
                "statistic": 12.0,
                "p_raw": 0.0012,
                "p_adjusted": 0.0012,
                "adjustment_method": "none",
                "significant": True,
                "alpha": 0.05,
                "n1": 20,
                "n2": 20,
            }
        ],
    }
    fig_pr, ax_pr = plt.subplots(figsize=(5.5, 4.5))
    try:
        ret_pr = make_proportions_plot(ax_pr, prop_rows, ci_method="wilson", stats=fisher_stats)
        tx = next(p for p in ret_pr["proportions"] if p["group"] == "Treatment")
        assert tx["ci_lower"] == pytest.approx(0.5312991224, abs=1e-6)
        assert tx["ci_upper"] == pytest.approx(0.8881382986, abs=1e-6)
        all_txt = " | ".join(t.get_text() for t in ax_pr.texts)
        assert "15/20" in all_txt and "4/20" in all_txt and "p = 0.001" in all_txt
        pdf_pr = tmp_path / "proportions_ci.pdf"
        fig_pr.savefig(pdf_pr, bbox_inches="tight")
        _assert_pdf_qc_clean(pdf_pr)
    finally:
        plt.close(fig_pr)

    # Clopper-Pearson exact CI matches Oracle O1
    fig_cp, ax_cp = plt.subplots()
    try:
        ret_cp = make_proportions_plot(ax_cp, prop_rows, ci_method="clopper_pearson")
        tx_cp = next(p for p in ret_cp["proportions"] if p["group"] == "Treatment")
        assert tx_cp["ci_lower"] == pytest.approx(0.5089541283, abs=1e-6)
        assert tx_cp["ci_upper"] == pytest.approx(0.9134285309, abs=1e-6)
    finally:
        plt.close(fig_cp)
