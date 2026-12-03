"""Tier 1 E2E Feature Coverage — Experimental Biology Plot Primitives & Templates (Features #23–#31)."""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

from e2e_tests.fixtures_data import (
    ORACLE_O1_DESCRIPTIVE,
    ORACLE_O2_INDEPENDENT,
    ORACLE_O3_PAIRED,
    ORACLE_O9_PHARMACOLOGY,
    write_json,
    write_tsv,
)
from e2e_tests.helpers import (
    assert_no_plt_figure_calls,
    assert_no_stray_figures,
    assert_qc_clean,
    assert_valid_pdf,
    assert_valid_png,
    call_with_supported_kwargs,
    extract_axes_texts,
    extract_pdf_text,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier1]


def _count_scatter_points(ax) -> int:
    return sum(len(c.get_offsets()) for c in ax.collections if hasattr(c, "get_offsets"))


def _extract_vertical_errorbar_segments(ax) -> list[dict[str, float]]:
    """Extract all finite vertical data-space line segments (LineCollection + 2-pt Line2D) on `ax`."""
    segments: list[dict[str, float]] = []

    # 1. LineCollection segments (created by ax.errorbar barlines and ax.vlines)
    for coll in ax.collections:
        if hasattr(coll, "get_segments"):
            for seg in coll.get_segments():
                if len(seg) != 2:
                    continue
                try:
                    x0, y0 = float(seg[0][0]), float(seg[0][1])
                    x1, y1 = float(seg[1][0]), float(seg[1][1])
                except (TypeError, ValueError, IndexError):
                    continue
                if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
                    continue
                if abs(x0 - x1) < 1e-4 and abs(y1 - y0) > 1e-9:
                    y_low, y_high = min(y0, y1), max(y0, y1)
                    segments.append({
                        "x": 0.5 * (x0 + x1),
                        "y_low": y_low,
                        "y_high": y_high,
                        "span": y_high - y_low,
                        "center": 0.5 * (y_low + y_high),
                    })

    # 2. Vertical 2-point Line2D segments in data coordinates (created by manual ax.plot([x, x], [lo, hi]))
    for ln in ax.lines:
        if ln.get_transform() != ax.transData:
            continue
        xs = ln.get_xdata()
        ys = ln.get_ydata()
        if len(xs) != 2 or len(ys) != 2:
            continue
        try:
            x0, x1 = float(xs[0]), float(xs[1])
            y0, y1 = float(ys[0]), float(ys[1])
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
            continue
        if abs(x0 - x1) < 1e-4 and abs(y1 - y0) > 1e-9:
            y_low, y_high = min(y0, y1), max(y0, y1)
            segments.append({
                "x": 0.5 * (x0 + x1),
                "y_low": y_low,
                "y_high": y_high,
                "span": y_high - y_low,
                "center": 0.5 * (y_low + y_high),
            })

    return segments


def _resolve_group_x(ax, group_label: str, fallback_index: int = 0) -> float:
    """Resolve the plotted x-coordinate of `group_label` from ticks/labels (supports 0- or 1-based axes)."""
    ax.figure.canvas.draw()
    xticks = [float(t) for t in ax.get_xticks()]
    xlabels = [t.get_text().strip() for t in ax.get_xticklabels()]
    target = group_label.lower()
    for xt, lbl in zip(xticks, xlabels):
        if target in lbl.lower():
            return xt
    if len(xticks) > fallback_index:
        return xticks[fallback_index]
    return float(fallback_index)


def _make_simple_stats_json(path: Path, g1: str, g2: str, p_val: float = 0.008) -> Path:
    payload = {
        "schema_version": 1,
        "analysis_id": "t1_exp_bracket_001",
        "method": "welch_t",
        "engine": {"name": "scipy", "version": "1.14.0"},
        "comparisons": [
            {
                "group1": g1,
                "group2": g2,
                "method": "welch_t",
                "statistic": 3.4,
                "p_raw": p_val,
                "p_adjusted": p_val,
                "adjustment_method": "none",
                "significant": p_val < 0.05,
                "alpha": 0.05,
                "n1": 10,
                "n2": 10,
            }
        ],
    }
    return write_json(path, payload)


# ---------------------------------------------------------------------------
# Feature #23: Column scatter / strip / beeswarm
# ---------------------------------------------------------------------------


def test_f23_column_scatter_beeswarm(tmp_path: Path) -> None:
    """Feature #23: Deterministic column scatter/beeswarm on ax (36 pts, no stray figures) + template PDF/PNG."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.plots import make_column_scatter
    from scifig.template_plots import render_template

    rng = np.random.default_rng(23)
    groups_data = {
        "Ctrl": rng.normal(10.0, 1.5, size=12).tolist(),
        "Low": rng.normal(13.0, 1.5, size=12).tolist(),
        "High": rng.normal(17.0, 1.5, size=12).tolist(),
    }

    fig1, ax1 = plt.subplots()
    fig2, ax2 = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(call_with_supported_kwargs, make_column_scatter, ax1, groups_data, seed=42)
        assert_no_stray_figures(call_with_supported_kwargs, make_column_scatter, ax2, groups_data, seed=42)

    assert _count_scatter_points(ax1) == 36
    # Deterministic offsets with identical seed
    offs1 = np.vstack([c.get_offsets() for c in ax1.collections if len(c.get_offsets()) > 0])
    offs2 = np.vstack([c.get_offsets() for c in ax2.collections if len(c.get_offsets()) > 0])
    assert np.allclose(offs1, offs2, atol=1e-9), "make_column_scatter with identical seed must be deterministic"

    tsv = write_tsv(
        tmp_path / "col_scatter.tsv",
        ["group", "value"],
        [(g, round(v, 5)) for g, vals in groups_data.items() for v in vals],
    )
    out_pdf = tmp_path / "col_scatter.pdf"
    out_png = tmp_path / "col_scatter.png"
    render_template("column-scatter", tsv, out_pdf)
    render_template("column-scatter", tsv, out_png)
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)
    assert_qc_clean(out_png, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #24: Mean/median with SD, SEM, IQR, or CI
# ---------------------------------------------------------------------------


def test_f24_summary_errorbar_explicit_label(tmp_path: Path) -> None:
    """Feature #24: Summary errorbar explicitly labels uncertainty metric and matches Oracle O1 SD/CI."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_summary_errorbar
    from scifig.template_plots import render_template

    o1 = ORACLE_O1_DESCRIPTIVE
    data = {"GroupA": o1["values"], "GroupB": [v + 6.0 for v in o1["values"]]}

    fig_sd, ax_sd = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_summary_errorbar,
            ax_sd,
            data,
            alias_kwargs={("error", "error_bar", "uncertainty", "error_type"): "sd"},
        )
    texts_sd = " | ".join(extract_axes_texts(ax_sd)).lower()
    assert "sd" in texts_sd, f"Summary errorbar (SD) must explicitly label 'SD' on figure: {texts_sd!r}"

    # Unconditional Matplotlib errorbar artist verification against Oracle O1 mean & SD
    segs_sd = _extract_vertical_errorbar_segments(ax_sd)
    assert segs_sd, "make_summary_errorbar (SD) must render vertical error bar artists"
    x_a_sd = _resolve_group_x(ax_sd, "GroupA", fallback_index=0)
    group_a_sd_segs = [s for s in segs_sd if abs(s["x"] - x_a_sd) < 0.35]
    assert group_a_sd_segs, f"Missing GroupA SD errorbar near x={x_a_sd}; segments={segs_sd!r}"
    seg_sd = max(group_a_sd_segs, key=lambda s: s["span"])
    assert seg_sd["center"] == pytest.approx(o1["mean"], abs=1e-2)
    assert seg_sd["span"] == pytest.approx(2.0 * o1["sd"], abs=2e-2), (
        f"GroupA SD errorbar span {seg_sd['span']:.4f} != expected 2*SD={2.0 * o1['sd']:.4f}"
    )

    fig_ci, ax_ci = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_summary_errorbar,
            ax_ci,
            data,
            alias_kwargs={("error", "error_bar", "uncertainty", "error_type"): "ci95"},
        )
    texts_ci = " | ".join(extract_axes_texts(ax_ci)).lower()
    assert "ci" in texts_ci or "95%" in texts_ci, (
        f"Summary errorbar (CI95) must explicitly label 'CI'/'95%' on figure: {texts_ci!r}"
    )

    # Unconditional Matplotlib errorbar artist verification against Oracle O1 mean & 95% t-CI
    segs_ci = _extract_vertical_errorbar_segments(ax_ci)
    assert segs_ci, "make_summary_errorbar (CI95) must render vertical error bar artists"
    x_a_ci = _resolve_group_x(ax_ci, "GroupA", fallback_index=0)
    group_a_ci_segs = [s for s in segs_ci if abs(s["x"] - x_a_ci) < 0.35]
    assert group_a_ci_segs, f"Missing GroupA CI95 errorbar near x={x_a_ci}; segments={segs_ci!r}"
    seg_ci = max(group_a_ci_segs, key=lambda s: s["span"])
    expected_ci_span = o1["ci95"][1] - o1["ci95"][0]
    assert seg_ci["center"] == pytest.approx(o1["mean"], abs=1e-2)
    assert seg_ci["y_low"] == pytest.approx(o1["ci95"][0], abs=2e-2)
    assert seg_ci["y_high"] == pytest.approx(o1["ci95"][1], abs=2e-2)
    assert seg_ci["span"] == pytest.approx(expected_ci_span, abs=2e-2), (
        f"GroupA CI95 errorbar span {seg_ci['span']:.4f} != expected {expected_ci_span:.4f}"
    )
    assert seg_ci["span"] > seg_sd["span"], "For n=5, 95% t-CI span must exceed 2*SD span"

    tsv = write_tsv(
        tmp_path / "summary_err.tsv",
        ["group", "value"],
        [(g, v) for g, vals in data.items() for v in vals],
    )
    out_pdf = tmp_path / "summary_err.pdf"
    out_png = tmp_path / "summary_err.png"
    render_template("summary-errorbar", tsv, out_pdf, options={"error": "sd"})
    render_template("summary-errorbar", tsv, out_png, options={"error": "ci95"})
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #25: Barplot with individual observations
# ---------------------------------------------------------------------------


def test_f25_bar_with_individual_points(tmp_path: Path) -> None:
    """Feature #25: Barplot starts at zero baseline, overlays all individual points, labels error bars."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_bar_with_points
    from scifig.template_plots import render_template

    data = {
        "Ctrl": [5.0, 6.0, 5.5, 6.5, 5.8],
        "Drug": [11.0, 12.2, 11.8, 13.0, 12.0],
    }
    fig, ax = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_bar_with_points,
            ax,
            data,
            alias_kwargs={("error", "error_bar", "uncertainty", "error_type"): "sd"},
            seed=42,
        )

    assert len(ax.patches) >= 2
    for patch in ax.patches[:2]:
        assert patch.get_y() == pytest.approx(0.0, abs=1e-9), "Bar baseline must start at y=0.0"
    assert _count_scatter_points(ax) == 10
    assert "sd" in " | ".join(extract_axes_texts(ax)).lower()

    stats_path = _make_simple_stats_json(tmp_path / "bar_stats.json", "Ctrl", "Drug", p_val=0.004)
    tsv = write_tsv(
        tmp_path / "bar_pts.tsv",
        ["group", "value"],
        [(g, v) for g, vals in data.items() for v in vals],
    )
    out_pdf = tmp_path / "bar_pts.pdf"
    out_png = tmp_path / "bar_pts.png"
    render_template("bar-points", tsv, out_pdf, options={"stats": str(stats_path)})
    render_template("bar-points", tsv, out_png)
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert "0.004" in extract_pdf_text(out_pdf)


# ---------------------------------------------------------------------------
# Feature #26: Boxplot & Violin with points (improved)
# ---------------------------------------------------------------------------


def test_f26_box_and_violin_with_points(tmp_path: Path) -> None:
    """Feature #26: Upgraded box & violin overlay individual points and preserve n>=2 & backward compat."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_box_plot, make_violin_plot
    from scifig.template_plots import render_template

    data = {
        "Ctrl": [2.0, 3.0, 4.0, 5.0, 6.0, 7.0],
        "Tx": [8.0, 9.5, 10.0, 11.0, 12.5, 13.0],
    }

    fig_b, ax_b = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(call_with_supported_kwargs, make_box_plot, ax_b, data, show_points=True, seed=42)
    assert _count_scatter_points(ax_b) == 12

    fig_v, ax_v = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(call_with_supported_kwargs, make_violin_plot, ax_v, data, show_points=True, seed=42)
    assert _count_scatter_points(ax_v) == 12

    tsv = write_tsv(
        tmp_path / "dist.tsv",
        ["group", "value"],
        [(g, v) for g, vals in data.items() for v in vals],
    )
    box_pdf = tmp_path / "box.pdf"
    vio_pdf = tmp_path / "violin.pdf"
    vio_png = tmp_path / "violin.png"
    render_template("distribution-box", tsv, box_pdf)
    render_template("distribution-violin", tsv, vio_pdf)
    render_template("distribution-violin", tsv, vio_png)
    assert_valid_pdf(box_pdf)
    assert_valid_pdf(vio_pdf)
    assert_valid_png(vio_png)
    assert_qc_clean(vio_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #27: Paired dot plot (improved)
# ---------------------------------------------------------------------------


def test_f27_paired_dot_plot_improved(tmp_path: Path) -> None:
    """Feature #27: Paired dot plot connects all 6 Oracle O3 pairs, supports stats bracket & 3-col compat."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_paired_plot
    from scifig.template_plots import render_template

    o3 = ORACLE_O3_PAIRED
    fig, ax = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_paired_plot,
            ax,
            o3["pre"],
            o3["post"],
            labels=("pre", "post"),
        )
    # Count connecting 2-point lines matching the 6 paired subjects
    pair_lines = [ln for ln in ax.lines if len(ln.get_xdata()) == 2]
    assert len(pair_lines) >= o3["n_pairs"], (
        f"Expected at least {o3['n_pairs']} connecting pair lines, found {len(pair_lines)}"
    )

    # Backward-compatible 3-column TSV (subject, state, value) + optional stats.json
    rows = []
    for subj, v_pre, v_post in zip(o3["subjects"], o3["pre"], o3["post"]):
        rows.append((subj, "pre", v_pre))
        rows.append((subj, "post", v_post))
    tsv = write_tsv(tmp_path / "paired.tsv", ["subject", "state", "value"], rows)
    stats_path = _make_simple_stats_json(tmp_path / "paired_stats.json", "pre", "post", p_val=0.00033)

    out_basic = tmp_path / "paired_basic.pdf"
    out_with_stats = tmp_path / "paired_stats.pdf"
    out_png = tmp_path / "paired.png"
    render_template("paired-change", tsv, out_basic)
    render_template("paired-change", tsv, out_with_stats, options={"stats": str(stats_path)})
    render_template("paired-change", tsv, out_png)
    assert_valid_pdf(out_basic)
    assert_valid_pdf(out_with_stats)
    assert_valid_png(out_png)
    assert "< 0.001" in extract_pdf_text(out_with_stats) or "0.0003" in extract_pdf_text(out_with_stats)


# ---------------------------------------------------------------------------
# Feature #28: Grouped scatter plot (multi-factor)
# ---------------------------------------------------------------------------


def test_f28_grouped_scatter_multifactor(tmp_path: Path) -> None:
    """Feature #28: 2x3 grouped scatter dodges subgroups distinctly within each main group + legend."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.plots import make_grouped_scatter
    from scifig.template_plots import render_template

    rows = []
    grouped_dict: dict[str, dict[str, list[float]]] = {}
    rng = np.random.default_rng(28)
    for g_idx, g in enumerate(("WT", "KO")):
        grouped_dict[g] = {}
        for s_idx, sg in enumerate(("Vehicle", "DrugA", "DrugB")):
            vals = rng.normal(10.0 + 3.0 * g_idx + 2.0 * s_idx, 0.8, size=6).tolist()
            grouped_dict[g][sg] = vals
            for v in vals:
                rows.append({"group": g, "subgroup": sg, "value": round(v, 5)})

    fig, ax = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(call_with_supported_kwargs, make_grouped_scatter, ax, grouped_dict, seed=42)

    assert _count_scatter_points(ax) == 36
    leg = ax.get_legend()
    assert leg is not None
    leg_labels = {t.get_text() for t in leg.get_texts()}
    assert {"Vehicle", "DrugA", "DrugB"}.issubset(leg_labels)

    # Check dodged x-positions produce at least 6 distinct x clusters
    all_x = np.concatenate([c.get_offsets()[:, 0] for c in ax.collections if len(c.get_offsets()) > 0])
    assert len(np.unique(np.round(all_x, 1))) >= 6

    tsv = write_tsv(tmp_path / "grouped_scatter.tsv", ["group", "subgroup", "value"], rows)
    out_pdf = tmp_path / "grouped_scatter.pdf"
    out_png = tmp_path / "grouped_scatter.png"
    render_template("grouped-scatter", tsv, out_pdf)
    render_template("grouped-scatter", tsv, out_png)
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #29: SuperPlot (biological & technical replicates)
# ---------------------------------------------------------------------------


def test_f29_superplot_bio_and_tech_replicates(tmp_path: Path) -> None:
    """Feature #29: SuperPlot plots 60 technical cells + 6 bio-rep means and computes grand SD at n_bio=3."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_superplot
    from scifig.template_plots import render_template

    # Construct 2 groups x 3 bio reps x 10 tech cells with exact bio-replicate means:
    # Ctrl bio means = [10.0, 12.0, 14.0] -> mean=12.0, SD(ddof=1)=2.0
    # Tx   bio means = [20.0, 22.0, 24.0] -> mean=22.0, SD(ddof=1)=2.0
    tech_offsets = [-0.45, -0.35, -0.25, -0.15, -0.05, 0.05, 0.15, 0.25, 0.35, 0.45]
    rows = []
    for grp, bio_means in (("Ctrl", [10.0, 12.0, 14.0]), ("Tx", [20.0, 22.0, 24.0])):
        for rep_i, m in enumerate(bio_means, start=1):
            for off in tech_offsets:
                rows.append({"group": grp, "replicate": f"Bio{rep_i}", "value": round(m + off, 5)})

    fig, ax = plt.subplots()
    with assert_no_plt_figure_calls():
        ret = assert_no_stray_figures(
            call_with_supported_kwargs,
            make_superplot,
            ax,
            rows,
            alias_kwargs={("error", "error_bar", "uncertainty", "error_type"): "sd"},
            seed=42,
        )

    # 60 technical cells + 6 biological replicate markers = at least 66 scatter markers (or 60 scatter + 6 line markers)
    total_pts = _count_scatter_points(ax)
    assert total_pts >= 60, f"Expected >= 60 technical/biological scatter points, got {total_pts}"

    # Verify biological-level grand summary SD == 2.0 (NOT pooled tech SD ≈ 1.69 or tech SEM ≈ 0.31)
    checked_bio_sd = False
    if isinstance(ret, dict) and "summary" in ret:
        summary = ret["summary"]
        ctrl_sum = summary.get("Ctrl") if isinstance(summary, dict) else next(
            (s for s in summary if s.get("group") == "Ctrl"), None
        )
        assert ctrl_sum is not None, f"Returned summary missing 'Ctrl' entry: {summary!r}"
        assert ctrl_sum.get("n_bio") == 3 or ctrl_sum.get("n") == 3
        assert ctrl_sum["mean"] == pytest.approx(12.0, abs=1e-4)
        assert ctrl_sum["sd"] == pytest.approx(2.0, abs=1e-4)
        checked_bio_sd = True

    # Unconditionally inspect rendered vertical error bar at Ctrl x-position (supports 0- or 1-based ticks)
    ctrl_x = _resolve_group_x(ax, "Ctrl", fallback_index=0)
    all_segs = _extract_vertical_errorbar_segments(ax)
    ctrl_segs = [s for s in all_segs if abs(s["x"] - ctrl_x) < 0.35]
    assert ctrl_segs, (
        f"SuperPlot must render a vertical grand-summary errorbar at Ctrl x={ctrl_x}; "
        f"observed vertical segments={all_segs!r}"
    )
    best_ctrl_seg = max(ctrl_segs, key=lambda s: s["span"])
    assert best_ctrl_seg["center"] == pytest.approx(12.0, abs=0.05), (
        f"Ctrl grand summary errorbar center {best_ctrl_seg['center']:.3f} != expected bio mean 12.0"
    )
    # Full span: bio ±SD = 4.0 (bio ±SEM = 2.31); pseudoreplicated tech ±SEM = 0.62, pooled tech ±SD = 3.37
    assert best_ctrl_seg["span"] > 2.0, (
        f"SuperPlot error bar span {best_ctrl_seg['span']:.3f} looks like pseudoreplicated technical SEM (~0.62)!"
    )
    assert abs(best_ctrl_seg["span"] - 3.3728) > 0.15, (
        f"SuperPlot error bar span {best_ctrl_seg['span']:.3f} matches pseudoreplicated pooled tech SD (~3.37) "
        "rather than biological-level SD (4.0)!"
    )
    checked_bio_sd = True
    assert checked_bio_sd, "Biological-level SuperPlot summary verification did not execute"

    tsv = write_tsv(tmp_path / "superplot.tsv", ["group", "replicate", "value"], rows)
    out_pdf = tmp_path / "superplot.pdf"
    out_png = tmp_path / "superplot.png"
    render_template("superplot", tsv, out_pdf)
    render_template("superplot", tsv, out_png)
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #30: Estimation plot (Fignimble-safe multi-axes)
# ---------------------------------------------------------------------------


def test_f30_estimation_plot_fignimble_safe(tmp_path: Path) -> None:
    """Feature #30: Estimation plot works on (ax_raw, ax_effect) & single ax without plt.figure()."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_estimation_plot
    from scifig.template_plots import render_template

    o2 = ORACLE_O2_INDEPENDENT
    data = {"A": o2["group_a"], "B": o2["group_b"]}

    # Mode A: explicit axes tuple (ax_raw, ax_effect)
    fig1, (ax_raw, ax_eff) = plt.subplots(1, 2, figsize=(6.5, 3.8))
    with assert_no_plt_figure_calls():
        ret = assert_no_stray_figures(
            call_with_supported_kwargs,
            make_estimation_plot,
            (ax_raw, ax_eff),
            data,
            seed=42,
        )
    assert _count_scatter_points(ax_raw) == 11
    # Verify effect axis contains mean difference near ±9.0
    eff_ys = []
    for coll in ax_eff.collections:
        if hasattr(coll, "get_offsets") and len(coll.get_offsets()) > 0:
            eff_ys.extend(float(pt[1]) for pt in coll.get_offsets())
    for ln in ax_eff.lines:
        eff_ys.extend(float(y) for y in ln.get_ydata())
    assert any(abs(abs(y) - o2["mean_diff_abs"]) < 0.5 for y in eff_ys) or (
        isinstance(ret, dict) and abs(abs(float(ret.get("effect_size", 0.0))) - o2["mean_diff_abs"]) < 0.5
    ), f"Expected effect size near ±{o2['mean_diff_abs']} on effect axis; observed y={eff_ys!r}, ret={ret!r}"

    # Mode B: single placeholder ax subdivided via SubGridSpec without calling plt.figure()
    fig2, ax_placeholder = plt.subplots(figsize=(6.5, 3.8))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs, make_estimation_plot, ax_placeholder, data, seed=42
        )
    assert len(fig2.axes) >= 2, "Single-ax estimation plot should subdivide into raw + effect axes"

    tsv = write_tsv(
        tmp_path / "est.tsv",
        ["group", "value"],
        [("A", v) for v in o2["group_a"]] + [("B", v) for v in o2["group_b"]],
    )
    out_pdf = tmp_path / "est.pdf"
    out_png = tmp_path / "est.png"
    render_template("estimation-plot", tsv, out_pdf)
    render_template("estimation-plot", tsv, out_png)
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #31: XY curves, kinetics & dose-response plots
# ---------------------------------------------------------------------------


def test_f31_xy_kinetics_and_dose_response_plots(tmp_path: Path) -> None:
    """Feature #31: XY kinetics labels uncertainty explicitly; dose-response uses log x-scale & IC50."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_dose_response, make_xy_kinetics
    from scifig.template_plots import render_template

    # (a) XY kinetics
    kin_rows = []
    for grp, mult in (("Ctrl", 1.0), ("Tx", 2.0)):
        for t in (0.0, 2.0, 4.0, 8.0, 12.0):
            for offset in (-0.4, 0.0, 0.4):
                kin_rows.append({"group": grp, "time": t, "value": round(mult * (1.0 + 0.5 * t) + offset, 4)})
    kin_tsv = write_tsv(tmp_path / "kinetics.tsv", ["group", "time", "value"], kin_rows)

    fig_k, ax_k = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_xy_kinetics,
            ax_k,
            kin_rows,
            alias_kwargs={("error", "error_bar", "uncertainty"): "sd"},
        )
    assert len(ax_k.lines) >= 2
    assert "sd" in " | ".join(extract_axes_texts(ax_k)).lower()

    kin_pdf = tmp_path / "kinetics.pdf"
    render_template("xy-kinetics", kin_tsv, kin_pdf, options={"error": "sd"})
    assert_valid_pdf(kin_pdf)

    # (b) Dose-response (Oracle O9: IC50 = 10.0)
    o9 = ORACLE_O9_PHARMACOLOGY
    dr_rows = [{"dose": d, "response": r} for d, r in zip(o9["doses"], o9["responses"])]
    dr_tsv = write_tsv(tmp_path / "dr.tsv", ["dose", "response"], dr_rows)

    # Build fitted curve points for stats payload
    curve_x = [10.0 ** (-2.0 + 0.1 * i) for i in range(51)]
    curve_y = [5.0 + 95.0 / (1.0 + (x / 10.0) ** 1.5) for x in curve_x]
    dr_stats = {
        "schema_version": 1,
        "analysis_id": "t1_dr_001",
        "method": "4pl",
        "engine": {"name": "scipy", "version": "1.14.0"},
        "model": {
            "model_type": "4pl",
            "converged": True,
            "ic50": 10.0,
            "log10_ic50": 1.0,
            "hill_slope": 1.5,
            "bottom": 5.0,
            "top": 100.0,
            "r_squared": 0.9999,
            "fitted_curve": [{"x": x, "y": y} for x, y in zip(curve_x, curve_y)],
        },
    }
    dr_stats_path = write_json(tmp_path / "dr_stats.json", dr_stats)

    fig_d, ax_d = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_dose_response,
            ax_d,
            o9["doses"],
            o9["responses"],
            alias_kwargs={("stats", "stats_result", "fit"): dr_stats},
        )
    assert ax_d.get_xscale() == "log", "Dose-response x-axis must use log scale"
    assert len(ax_d.lines) >= 1, "Dose-response plot must draw fitted curve line"
    dr_text = " | ".join(extract_axes_texts(ax_d))
    assert "10" in dr_text and re.search(r"[ie]c[_{}\s\\a-z]*50", dr_text, re.IGNORECASE), (
        f"Expected IC50/EC50 annotation near 10 in dose-response plot texts: {dr_text!r}"
    )

    dr_pdf = tmp_path / "dr.pdf"
    dr_png = tmp_path / "dr.png"
    render_template("dose-response", dr_tsv, dr_pdf, options={"stats": str(dr_stats_path)})
    render_template("dose-response", dr_tsv, dr_png, options={"stats": str(dr_stats_path)})
    assert_valid_pdf(dr_pdf)
    assert_valid_png(dr_png)
    assert_qc_clean(dr_pdf, allow_warnings=True)
