"""Tests for M1B: statistical annotations & experimental biology plot primitives (#22-#31)."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pytest

from scifig.plots import (
    add_stat_brackets,
    format_pvalue,
    make_bar_with_points,
    make_box_plot,
    make_column_scatter,
    make_dose_response,
    make_estimation_plot,
    make_grouped_scatter,
    make_paired_plot,
    make_summary_errorbar,
    make_superplot,
    make_violin_plot,
    make_xy_kinetics,
)
from scifig.qc import audit_pdf, audit_raster
from scifig.stats import compare_independent, compare_multi, fit_dose_response
from scifig.template_plots import render_template


# ---------------------------------------------------------------------------
# Feature #22: format_pvalue & add_stat_brackets
# ---------------------------------------------------------------------------


def test_format_pvalue_nature_nejm_and_domain_policy() -> None:
    assert format_pvalue(0.00001) == "p < 0.001"
    assert format_pvalue(0.00001, min_threshold=1e-4) == "p < 0.0001"
    assert format_pvalue(0.0005) == "p < 0.001"
    assert format_pvalue(0.0042) == "p = 0.004"
    assert format_pvalue(0.0314) == "p = 0.031"
    assert format_pvalue(0.423) == "p = 0.42"

    # Experimental biology allows stars
    assert format_pvalue(0.00005, style="stars", domain_context="experimental") == "****"
    assert format_pvalue(0.0005, style="stars", domain_context="experimental") == "***"
    assert format_pvalue(0.005, style="stars", domain_context="experimental") == "**"
    assert format_pvalue(0.03, style="stars", domain_context="experimental") == "*"
    assert format_pvalue(0.25, style="stars", domain_context="experimental") == "ns"
    assert "(*)" in format_pvalue(0.03, style="both", domain_context="experimental")

    # Survival and oncology MUST reject star notation
    for ctx in ("survival", "oncology"):
        assert format_pvalue(0.012, style="explicit_p", domain_context=ctx) == "p = 0.012"
        with pytest.raises(ValueError, match="Explicit p-values are mandatory"):
            format_pvalue(0.012, style="stars", domain_context=ctx)
        with pytest.raises(ValueError, match="Explicit p-values are mandatory"):
            format_pvalue(0.012, style="both", domain_context=ctx)

    # Invalid p-values rejected
    for bad in (-0.1, 1.1, float("nan"), float("inf"), "0.05", None, True):
        with pytest.raises(ValueError):
            format_pvalue(bad)  # type: ignore[arg-type]


def test_add_stat_brackets_anti_collision_and_integrity() -> None:
    groups = {
        "Ctrl": [10.0, 11.2, 9.8, 10.5, 11.0, 10.1],
        "Low": [13.5, 14.1, 12.9, 13.8, 14.5, 13.2],
        "High": [18.0, 19.2, 17.6, 18.8, 19.5, 18.1],
    }
    stats_res = compare_multi(groups, omnibus_method="one_way_anova", posthoc_method="tukey_hsd")

    fig, ax = plt.subplots(figsize=(5.5, 4.5))
    make_column_scatter(ax, groups)
    y_before = ax.get_ylim()[1]
    drawn = add_stat_brackets(ax, stats_res, style="explicit_p")
    y_after = ax.get_ylim()[1]

    assert len(drawn) == 3
    # Headroom expanded so no bracket clips outside axis
    assert y_after > y_before
    for item in drawn:
        assert item["level"] < y_after
        assert item["label"].startswith("p")
    # Overlapping brackets must be on distinct tiers
    tiers = [item["tier"] for item in drawn]
    assert len(set(tiers)) >= 2
    plt.close(fig)

    # Survival/oncology domain_context inside stats_result blocks stars
    fig2, ax2 = plt.subplots()
    make_column_scatter(ax2, {"Ctrl": [1, 2, 3], "Drug": [4, 5, 6]})
    onc_stats = compare_independent(
        [1, 2, 3], [4, 5, 6], group_names=("Ctrl", "Drug"), domain_context="oncology"
    )
    with pytest.raises(ValueError, match="Explicit p-values are mandatory"):
        add_stat_brackets(ax2, onc_stats, style="stars")
    # Explicit p succeeds
    drawn_onc = add_stat_brackets(ax2, onc_stats, style="explicit_p")
    assert len(drawn_onc) == 1 and drawn_onc[0]["label"].startswith("p")
    plt.close(fig2)

    # Fabricated bare strings or missing p-value rejected
    fig3, ax3 = plt.subplots()
    make_column_scatter(ax3, {"A": [1, 2], "B": [3, 4]})
    with pytest.raises(ValueError):
        add_stat_brackets(ax3, ["***"])  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        add_stat_brackets(ax3, [{"group1": "A", "group2": "B", "p_raw": None}])
    plt.close(fig3)


# ---------------------------------------------------------------------------
# Features #23-#31: Experimental primitives + Fignimble safety + templates
# ---------------------------------------------------------------------------


def test_experimental_primitives_fignimble_safe_and_scientific_integrity() -> None:
    before_figs = set(plt.get_fignums())

    # 1. Column scatter (#23) — deterministic beeswarm
    fig = plt.figure(figsize=(12, 10))
    gs = fig.add_gridspec(3, 3)

    ax1 = fig.add_subplot(gs[0, 0])
    res_col = make_column_scatter(
        ax1, {"Ctrl": [1.0, 1.2, 1.1, 1.3, 1.2], "Drug": [2.5, 2.7, 2.6, 2.8, 2.5]}, layout="beeswarm", summary="mean_sd"
    )
    assert res_col["summary_label"] == "Mean ± SD"

    # 2. Summary errorbar (#24) — explicit uncertainty label required
    ax2 = fig.add_subplot(gs[0, 1])
    res_err = make_summary_errorbar(ax2, {"Ctrl": [1, 2, 3, 4], "Drug": [5, 6, 7, 8]}, error_type="sem")
    assert res_err["summary_label"] == "Mean ± SEM"
    with pytest.raises(ValueError):
        make_summary_errorbar(ax2, {"Ctrl": [1, 2]}, error_type="")

    # 3. Bar with points (#25) — zero baseline enforced by default
    ax3 = fig.add_subplot(gs[0, 2])
    res_bar = make_bar_with_points(ax3, {"Ctrl": [10, 11, 12], "Drug": [15, 16, 17]}, error_type="ci95")
    assert res_bar["summary_label"] == "Mean ± 95% CI"
    assert ax3.get_ylim()[0] <= 0.0

    # 4. Box & Violin (#26) — violin rejects n < 2
    ax4 = fig.add_subplot(gs[1, 0])
    make_box_plot(ax4, {"A": [1, 2, 3, 4], "B": [3, 4, 5, 6]})
    ax5 = fig.add_subplot(gs[1, 1])
    make_violin_plot(ax5, {"A": [1, 2, 3, 4], "B": [3, 4, 5, 6]}, show_points=True)
    with pytest.raises(ValueError, match="at least two observations"):
        make_violin_plot(ax5, {"A": [1.0], "B": [2.0, 3.0]})

    # 5. Paired plot (#27) — honest incomplete subject tracking
    ax6 = fig.add_subplot(gs[1, 2])
    res_pair = make_paired_plot(
        ax6,
        subjects=["S1", "S1", "S2", "S2", "S3"],
        states=["Pre", "Post", "Pre", "Post", "Pre"],
        values=[10.0, 14.0, 12.0, 16.0, 11.0],
        highlight_direction=True,
        show_summary=True,
    )
    assert res_pair["complete_subjects"] == ["S1", "S2"]
    assert res_pair["incomplete_subjects"] == ["S3"]

    # 6. Grouped scatter (#28)
    ax7 = fig.add_subplot(gs[2, 0])
    res_grp = make_grouped_scatter(
        ax7,
        groups=["WT", "WT", "WT", "WT", "KO", "KO", "KO", "KO"],
        subgroups=["Veh", "Veh", "Drug", "Drug", "Veh", "Veh", "Drug", "Drug"],
        values=[1.0, 1.2, 2.5, 2.8, 0.9, 1.1, 1.2, 1.4],
    )
    assert len(res_grp["positions"]) == 4

    # 7. SuperPlot (#29) — grand summary strictly over biological replicate means (N=3), NOT pooled tech (n=9)
    ax8 = fig.add_subplot(gs[2, 1])
    sp_groups = ["Ctrl"] * 9 + ["Treated"] * 9
    sp_reps = (["Rep1"] * 3 + ["Rep2"] * 3 + ["Rep3"] * 3) * 2
    sp_vals = [10, 10, 10, 20, 20, 20, 30, 30, 30, 40, 40, 40, 50, 50, 50, 60, 60, 60]
    res_sp = make_superplot(ax8, sp_groups, sp_vals, sp_reps, summary="mean_sd")
    assert res_sp["n_bio_per_group"] == {"Ctrl": 3, "Treated": 3}
    assert res_sp["n_tech_per_group"] == {"Ctrl": 9, "Treated": 9}
    # Bio means for Ctrl are [10, 20, 30] -> mean=20, SD(ddof=1)=10.0 (pooled tech SD would be 8.66!)
    ctrl_grand = res_sp["grand_summaries"][0]
    assert ctrl_grand["center"] == pytest.approx(20.0, abs=1e-9)
    assert (ctrl_grand["upper"] - ctrl_grand["center"]) == pytest.approx(10.0, abs=1e-9)

    # 8. Estimation plot (#30) — Fignimble-safe SubGridSpec subdivision (zero extra figures!)
    ax9 = fig.add_subplot(gs[2, 2])
    res_est = make_estimation_plot(
        ax9, {"Ctrl": [10.0, 11.0, 12.0, 10.5, 11.5], "Drug": [15.0, 16.0, 17.0, 15.5, 16.5]}, seed=42
    )
    assert len(res_est["axes"]) == 2
    assert res_est["effects"][0]["estimate"] == pytest.approx(5.0, abs=1e-9)

    # Confirm ZERO stray figures were created by any primitive!
    after_figs = set(plt.get_fignums())
    assert after_figs == before_figs | {fig.number}
    plt.close(fig)


def test_xy_kinetics_and_dose_response_with_vehicle_and_fit() -> None:
    fig, (ax_xy, ax_dr) = plt.subplots(1, 2, figsize=(10, 4.5))
    res_xy = make_xy_kinetics(
        ax_xy,
        x=[0, 0, 1, 1, 2, 2, 0, 0, 1, 1, 2, 2],
        y=[1.0, 1.2, 2.0, 2.2, 3.0, 3.4, 1.0, 1.1, 1.3, 1.5, 1.6, 1.8],
        groups=["Drug"] * 6 + ["Ctrl"] * 6,
        summary="mean_sd",
        band=True,
    )
    assert res_xy["summary_label"] == "Mean ± SD"

    doses = [0.0, 0.0, 0.01, 0.01, 0.1, 0.1, 1.0, 1.0, 10.0, 10.0, 100.0, 100.0]
    resp = [100.0, 99.0, 98.0, 97.0, 88.0, 86.0, 50.0, 52.0, 12.0, 14.0, 2.0, 3.0]
    fit = fit_dose_response(doses, resp, model="4pl", vehicle_handling="exclude")
    res_dr = make_dose_response(ax_dr, doses, resp, fit_result=fit, show_ic50=True)
    assert res_dr["has_vehicle"] is True
    assert res_dr["vehicle_x"] is not None
    assert "Compound" in res_dr["ic50"]
    assert res_dr["ic50"]["Compound"]["ic50"] == pytest.approx(1.0, rel=0.15)
    plt.close(fig)


def test_experimental_templates_render_and_pass_qc(tmp_path: Path) -> None:
    # column-scatter
    tsv_col = tmp_path / "col.tsv"
    tsv_col.write_text("group\tvalue\nCtrl\t10\nCtrl\t11\nCtrl\t12\nDrug\t18\nDrug\t19\nDrug\t20\n", encoding="utf-8")
    for tid in ("column-scatter", "summary-errorbar", "bar-points", "distribution-box", "distribution-violin", "estimation-plot"):
        out_pdf = tmp_path / f"{tid}.pdf"
        out_png = tmp_path / f"{tid}.png"
        render_template(tid, tsv_col, out_pdf, options={"domain_profile": "biomedical"})
        render_template(tid, tsv_col, out_png, options={"domain_profile": "biomedical"})
        assert audit_pdf(out_pdf)["extractable_text_chars"] > 0
        assert not [f for f in audit_raster(out_png)["findings"] if f["severity"] == "error"]

    # superplot
    tsv_sp = tmp_path / "sp.tsv"
    tsv_sp.write_text(
        "group\treplicate\tvalue\n"
        "Ctrl\tR1\t10\nCtrl\tR1\t11\nCtrl\tR2\t12\nCtrl\tR2\t13\n"
        "Drug\tR1\t20\nDrug\tR1\t21\nDrug\tR2\t22\nDrug\tR2\t23\n",
        encoding="utf-8",
    )
    out_sp = tmp_path / "superplot.png"
    render_template("superplot", tsv_sp, out_sp, options={"domain_profile": "biomedical"})
    assert not [f for f in audit_raster(out_sp)["findings"] if f["severity"] == "error"]

    # grouped-scatter
    tsv_gs = tmp_path / "gs.tsv"
    tsv_gs.write_text(
        "group\tsubgroup\tvalue\nWT\tVeh\t1\nWT\tVeh\t2\nWT\tDrug\t5\nWT\tDrug\t6\nKO\tVeh\t1\nKO\tDrug\t2\n",
        encoding="utf-8",
    )
    out_gs = tmp_path / "grouped.png"
    render_template("grouped-scatter", tsv_gs, out_gs)
    assert not [f for f in audit_raster(out_gs)["findings"] if f["severity"] == "error"]

    # xy-kinetics & dose-response
    tsv_xy = tmp_path / "xy.tsv"
    tsv_xy.write_text("x\ty\tgroup\n0\t1\tA\n0\t1.2\tA\n1\t2\tA\n1\t2.3\tA\n0\t1\tB\n1\t1.2\tB\n", encoding="utf-8")
    out_xy = tmp_path / "xy.png"
    render_template("xy-kinetics", tsv_xy, out_xy)
    assert not [f for f in audit_raster(out_xy)["findings"] if f["severity"] == "error"]

    tsv_dr = tmp_path / "dr.tsv"
    tsv_dr.write_text(
        "dose\tresponse\n0\t100\n0.01\t98\n0.1\t85\n1\t50\n10\t15\n100\t3\n",
        encoding="utf-8",
    )
    out_dr = tmp_path / "dr.png"
    render_template("dose-response", tsv_dr, out_dr)
    assert not [f for f in audit_raster(out_dr)["findings"] if f["severity"] == "error"]


def test_experimental_tidy_rows_aliases_and_log_dose_response() -> None:
    rng = np.random.default_rng(7)
    tidy_grp = [
        {"group": g, "value": float(v)}
        for g, mu in (("Ctrl", 10.0), ("Tx", 15.0))
        for v in rng.normal(mu, 1.2, size=6)
    ]

    fig, axes = plt.subplots(2, 3, figsize=(12, 7))
    make_column_scatter(axes[0, 0], tidy_grp, error="sd", seed=42)
    assert sum(len(c.get_offsets()) for c in axes[0, 0].collections) == 12

    make_summary_errorbar(axes[0, 1], tidy_grp, error="ci95")
    make_bar_with_points(axes[0, 2], tidy_grp, error="sd", seed=42)
    assert sum(len(c.get_offsets()) for c in axes[0, 2].collections) == 12

    make_box_plot(axes[1, 0], tidy_grp, seed=42)
    make_violin_plot(axes[1, 1], tidy_grp, seed=42)
    assert sum(len(c.get_offsets()) for c in axes[1, 1].collections) == 12

    make_paired_plot(axes[1, 2], [1.0, 2.0, 3.0], [2.5, 3.5, 5.0], labels=("Pre", "Post"))
    assert len([ln for ln in axes[1, 2].lines if len(ln.get_xdata()) == 2]) >= 3
    plt.close(fig)

    # Tidy rows for grouped_scatter, superplot, xy_kinetics, and log-scale dose_response
    fig2, axes2 = plt.subplots(2, 2, figsize=(10, 7))
    gs_rows = [
        {"group": g, "subgroup": sg, "value": float(i + j)}
        for i, g in enumerate(("WT", "KO"))
        for j, sg in enumerate(("Veh", "Drug"))
        for _ in range(3)
    ]
    make_grouped_scatter(axes2[0, 0], gs_rows, seed=42)
    assert sum(len(c.get_offsets()) for c in axes2[0, 0].collections) == 12

    sp_rows = [
        {"group": g, "replicate": f"R{r}", "value": float(base + r + off)}
        for g, base in (("Ctrl", 10.0), ("Tx", 20.0))
        for r in (1, 2, 3)
        for off in (-0.2, 0.0, 0.2)
    ]
    res_sp = make_superplot(axes2[0, 1], sp_rows, error="sd", seed=42)
    assert res_sp["summary"]["Ctrl"]["n_bio"] == 3
    assert res_sp["summary"]["Ctrl"]["mean"] == pytest.approx(12.0, abs=1e-6)
    assert res_sp["summary"]["Ctrl"]["sd"] == pytest.approx(1.0, abs=1e-6)

    kin_rows = [
        {"group": g, "time": t, "value": float(m * t + off)}
        for g, m in (("Ctrl", 1.0), ("Tx", 2.0))
        for t in (0.0, 2.0, 4.0)
        for off in (-0.3, 0.3)
    ]
    res_kin = make_xy_kinetics(axes2[1, 0], kin_rows, error="sd")
    assert res_kin["summary_label"] == "Mean ± SD"

    dr_rows = [{"dose": d, "response": r} for d, r in ((0.01, 98.0), (0.1, 90.0), (1.0, 50.0), (10.0, 10.0), (100.0, 2.0))]
    fit = fit_dose_response([r["dose"] for r in dr_rows], [r["response"] for r in dr_rows], model="4pl")
    make_dose_response(axes2[1, 1], dr_rows, stats=fit)
    assert axes2[1, 1].get_xscale() == "log"
    plt.close(fig2)

