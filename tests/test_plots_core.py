from __future__ import annotations

import ast
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib.figure import Figure
from matplotlib.gridspec import GridSpec

import scifig
from scifig import plots as plots_pkg
from scifig import template_plots
from scifig.adapters import execute_adapter_plan, plan_adapter
from scifig.plots import (
    annotations,
    clinical,
    core,
    experimental,
    genomics,
    make_forest_plot,
    make_grouped_bar,
    make_heatmap,
    make_scatter,
    make_trend,
    subdivide_axes,
)


def test_plots_package_reexports_and_scaffolding() -> None:
    assert Path(plots_pkg.__file__).name == "__init__.py"
    assert Path(plots_pkg.__file__).parent.name == "plots"

    for name in (
        "make_grouped_bar",
        "make_trend",
        "make_heatmap",
        "make_scatter",
        "make_forest_plot",
        "subdivide_axes",
    ):
        assert getattr(scifig, name) is getattr(plots_pkg, name)
        assert getattr(plots_pkg, name) is getattr(core, name)

    for module in (annotations, experimental, clinical, genomics):
        assert isinstance(module.__all__, list) and len(module.__all__) > 0


def test_plots_core_never_imports_pyplot() -> None:
    source = Path(core.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "matplotlib.pyplot"
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            assert module != "matplotlib.pyplot"
            assert not (module == "matplotlib" and any(a.name == "pyplot" for a in node.names))


def test_make_grouped_bar_bugfix_unequal_lengths() -> None:
    fig = Figure(figsize=(5, 4))
    ax = fig.add_subplot(111)
    categories = ["WT", "KO", "Rescue"]
    series = [[1.2, 2.4, 1.8], [1.5, 3.1, 2.2]]
    labels = ["Ctrl", "Drug"]

    containers = make_grouped_bar(
        ax,
        categories,
        series,
        labels,
        ylabel="Expression",
        annotate=True,
    )
    assert len(containers) == 2
    assert [tick.get_text() for tick in ax.get_xticklabels()] == categories
    _, legend_labels = ax.get_legend_handles_labels()
    assert legend_labels == labels
    assert ax.get_ylabel() == "Expression"


def test_make_grouped_bar_bugfix_equal_lengths_uses_categories_not_series_labels() -> None:
    fig = Figure(figsize=(5, 4))
    ax = fig.add_subplot(111)
    categories = ["Day 1", "Day 7"]
    series = [[10.0, 20.0], [12.0, 25.0]]
    labels = ["Vehicle", "Treated"]

    make_grouped_bar(ax, categories, series, labels)
    assert [tick.get_text() for tick in ax.get_xticklabels()] == ["Day 1", "Day 7"]
    _, legend_labels = ax.get_legend_handles_labels()
    assert legend_labels == ["Vehicle", "Treated"]


def test_make_grouped_bar_validation_errors() -> None:
    fig = Figure(figsize=(4, 3))
    ax = fig.add_subplot(111)
    with pytest.raises(ValueError, match="categories must not be empty"):
        make_grouped_bar(ax, [], [[]], ["A"])
    with pytest.raises(ValueError, match="series must not be empty"):
        make_grouped_bar(ax, ["Cat1"], [], [])
    with pytest.raises(ValueError, match="same length"):
        make_grouped_bar(ax, ["Cat1"], [[1.0]], ["A", "B"])
    with pytest.raises(ValueError, match="number of categories"):
        make_grouped_bar(ax, ["Cat1", "Cat2"], [[1.0]], ["A"])
    with pytest.raises(TypeError, match="categories"):
        make_grouped_bar(ax, "AB", [[1.0, 2.0]], ["S1"])
    with pytest.raises(TypeError, match="labels"):
        make_grouped_bar(ax, ["A", "B"], [[1.0, 2.0]], "S")
    with pytest.raises(TypeError, match="colors"):
        make_grouped_bar(ax, ["A", "B"], [[1.0, 2.0]], ["S1"], colors="red")
    with pytest.raises(TypeError, match="series"):
        make_grouped_bar(ax, ["A", "B"], "AB", ["S1", "S2"])

    # Generators (including empty colors generator) work cleanly without ZeroDivisionError
    containers = make_grouped_bar(
        ax,
        (c for c in ["X", "Y"]),
        (s for s in [[1.0, 2.0], [3.0, 4.0]]),
        (lbl for lbl in ["S1", "S2"]),
        colors=(c for c in []),
    )
    assert len(containers) == 2
    assert [tick.get_text() for tick in ax.get_xticklabels()] == ["X", "Y"]


def test_legacy_core_plot_helpers_generators_and_bare_str_rejection() -> None:
    fig = Figure(figsize=(8, 4))
    ax1, ax2, ax3 = fig.subplots(1, 3)

    # make_trend: empty colors generator & generator y_series/labels/bands work cleanly
    lines = make_trend(
        ax1,
        [0, 1, 2],
        (s for s in [[1.0, 2.0, 3.0], [2.0, 3.0, 4.0]]),
        (lbl for lbl in ["A", "B"]),
        colors=(c for c in []),
        bands=(b for b in [([0.5, 1.5, 2.5], [1.5, 2.5, 3.5]), None]),
    )
    assert len(lines) == 2
    _, legend_labels = ax1.get_legend_handles_labels()
    assert legend_labels == ["A", "B"]

    # make_trend rejects bare str/bytes for labels, y_series, colors, bands
    with pytest.raises(TypeError, match="labels"):
        make_trend(ax1, [0, 1, 2], [[1, 2, 3], [2, 3, 4]], "AB")
    with pytest.raises(TypeError, match="y_series"):
        make_trend(ax1, [0, 1, 2], "AB", ["A", "B"])
    with pytest.raises(TypeError, match="colors"):
        make_trend(ax1, [0, 1, 2], [[1, 2, 3]], ["A"], colors="red")
    with pytest.raises(TypeError, match="bands"):
        make_trend(ax1, [0, 1, 2], [[1, 2, 3]], ["A"], bands="X")

    # make_heatmap rejects bare str/bytes labels and accepts generators
    with pytest.raises(TypeError, match="x_labels"):
        make_heatmap(ax2, [[1, 2], [3, 4]], x_labels="AB")
    with pytest.raises(TypeError, match="y_labels"):
        make_heatmap(ax2, [[1, 2], [3, 4]], y_labels=b"CD")  # type: ignore[arg-type]
    img = make_heatmap(
        ax2,
        [[1, 2], [3, 4]],
        x_labels=(lbl for lbl in ["C1", "C2"]),
        y_labels=(lbl for lbl in ["R1", "R2"]),
    )
    assert img is not None
    assert [t.get_text() for t in ax2.get_xticklabels()] == ["C1", "C2"]
    assert [t.get_text() for t in ax2.get_yticklabels()] == ["R1", "R2"]

    # make_forest_plot rejects bare str/bytes labels and accepts generators
    with pytest.raises(TypeError, match="labels"):
        make_forest_plot(ax3, "AB", [1.0, 2.0], [0.5, 1.5], [1.5, 2.5])
    returned_ax = make_forest_plot(
        ax3,
        (lbl for lbl in ["Gene 1", "Gene 2"]),
        [1.0, 2.0],
        [0.5, 1.5],
        [1.5, 2.5],
    )
    assert returned_ax is ax3
    assert [t.get_text() for t in ax3.get_yticklabels()] == ["Gene 1", "Gene 2"]


def test_legacy_core_plot_helpers_smoke() -> None:
    fig = Figure(figsize=(10, 3))
    ax1, ax2, ax3, ax4 = fig.subplots(1, 4)

    lines = make_trend(
        ax1,
        [0, 1, 2],
        [[1.0, 2.0, 3.0]],
        ["Model A"],
        bands=[([0.8, 1.7, 2.6], [1.2, 2.3, 3.4])],
        xlabel="Epoch",
        ylabel="Score",
    )
    assert len(lines) == 1
    assert ax1.get_xlabel() == "Epoch"
    assert ax1.get_ylabel() == "Score"

    img = make_heatmap(
        ax2,
        [[0.1, 0.9], [0.5, 0.2]],
        x_labels=["C1", "C2"],
        y_labels=["R1", "R2"],
        annotate=True,
    )
    assert img is not None
    assert len(ax2.texts) == 4

    pts = make_scatter(ax3, [1, 2, 3], [4, 5, 6], label="Cohort")
    assert pts is not None

    returned_ax = make_forest_plot(
        ax4,
        ["Gene A", "Gene B"],
        [1.5, 0.8],
        [1.1, 0.6],
        [2.0, 1.1],
        xlabel="Hazard ratio",
        log_scale=True,
    )
    assert returned_ax is ax4
    assert ax4.get_xscale() == "log"


def test_subdivide_axes_from_subplotspec_axes_and_subfigure() -> None:
    fig = Figure(figsize=(6, 4))
    placeholder = fig.add_subplot(111)
    ax_top, ax_bottom = subdivide_axes(
        placeholder,
        2,
        1,
        height_ratios=(3.5, 1.0),
        hspace=0.05,
        sharex=True,
    )
    assert len(fig.axes) == 2
    assert placeholder not in fig.axes
    assert ax_top.get_shared_x_axes().joined(ax_top, ax_bottom)
    assert ax_top.get_position().height > ax_bottom.get_position().height

    fig2 = Figure(figsize=(8, 4))
    subfigs = fig2.subfigures(1, 2)
    left_ax = subfigs[0].add_subplot(111)
    right_ax = subfigs[1].add_subplot(111)
    sub_a, sub_b = subdivide_axes(left_ax, 2, 1)
    assert len(subfigs[0].axes) == 2
    assert right_ax in subfigs[1].axes
    assert sub_a.figure is subfigs[0]
    assert sub_b.figure is subfigs[0]


def test_subdivide_axes_free_add_axes_respects_bounding_box() -> None:
    fig = Figure(figsize=(6, 5))
    free_ax = fig.add_axes([0.1, 0.15, 0.75, 0.7])
    ax_top, ax_bottom = subdivide_axes(
        free_ax,
        2,
        1,
        height_ratios=(3.0, 1.0),
        hspace=0.1,
        sharex=True,
    )
    assert free_ax not in fig.axes
    assert len(fig.axes) == 2
    top_box = ax_top.get_position()
    bot_box = ax_bottom.get_position()
    assert top_box.x0 == pytest.approx(0.1)
    assert bot_box.x0 == pytest.approx(0.1)
    assert top_box.x1 == pytest.approx(0.85)
    assert bot_box.y0 == pytest.approx(0.15)
    assert top_box.y1 == pytest.approx(0.85)
    assert top_box.y0 > bot_box.y1
    assert top_box.height > bot_box.height


def test_subdivide_axes_figure_subfigure_gridspec_subplotspec_and_containers() -> None:
    fig = Figure(figsize=(6, 4))
    a1, a2 = subdivide_axes(fig, 1, 2, width_ratios=(2.0, 1.0))
    assert len(fig.axes) == 2
    assert a1.get_position().width > a2.get_position().width

    fig_sub = Figure(figsize=(6, 4))
    sf = fig_sub.subfigures(1, 1)
    s1, s2 = subdivide_axes(sf, 2, 1)
    assert len(sf.axes) == 2
    assert s1.figure is sf and s2.figure is sf

    fig_gs = Figure(figsize=(6, 4))
    gs_match = fig_gs.add_gridspec(2, 1, height_ratios=(4.0, 1.0))
    g1, g2 = subdivide_axes(gs_match, 2, 1)
    assert g1.get_position().height > g2.get_position().height

    # Matching-shape GridSpec with explicit height_ratios/hspace must NOT drop gs_kwargs
    fig_gs_override = Figure(figsize=(6, 4))
    gs_equal = fig_gs_override.add_gridspec(2, 1)
    go1, go2 = subdivide_axes(gs_equal, 2, 1, height_ratios=(3.0, 1.0), hspace=0.05)
    assert go1.get_position().height > 2.0 * go2.get_position().height

    fig_gs2 = Figure(figsize=(6, 4))
    gs_single = fig_gs2.add_gridspec(1, 1)
    gs_a, gs_b = subdivide_axes(gs_single, 1, 2)
    assert len(fig_gs2.axes) == 2
    assert gs_a is not gs_b

    fig_ss = Figure(figsize=(6, 4))
    outer = fig_ss.add_gridspec(1, 2)
    ss_a, ss_b = subdivide_axes(outer[0, 1], 2, 1)
    assert len(fig_ss.axes) == 2
    assert ss_a is not ss_b

    fig_arr, arr_axes = plt.subplots(2, 1)
    try:
        assert isinstance(arr_axes, np.ndarray)
        out_arr = subdivide_axes(arr_axes, 2, 1)
        assert out_arr == (arr_axes[0], arr_axes[1])
        out_list = subdivide_axes([arr_axes[0], arr_axes[1]], 2, 1)
        assert out_list == (arr_axes[0], arr_axes[1])
        out_tuple = subdivide_axes((arr_axes[0], arr_axes[1]), 2, 1)
        assert out_tuple == (arr_axes[0], arr_axes[1])
    finally:
        plt.close(fig_arr)


def test_subdivide_axes_validation_errors() -> None:
    fig = Figure(figsize=(4, 4))
    ax = fig.add_subplot(111)

    with pytest.raises(ValueError, match="positive integers"):
        subdivide_axes(fig, 0, 1)
    with pytest.raises(ValueError, match="positive integers"):
        subdivide_axes(fig, True, 1)
    with pytest.raises(ValueError, match="height_ratios"):
        subdivide_axes(fig, 2, 1, height_ratios=(1.0,))
    with pytest.raises(ValueError, match="finite positive"):
        subdivide_axes(fig, 2, 1, height_ratios=(1.0, 0.0))
    with pytest.raises(ValueError, match="expected 2 Axes"):
        subdivide_axes((ax,), 2, 1)
    with pytest.raises(TypeError, match="Axes instances"):
        subdivide_axes([ax, "not-an-axes"], 2, 1)  # type: ignore[list-item]
    with pytest.raises(TypeError, match="target must be"):
        subdivide_axes("bad-target", 2, 1)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="attached to a Figure"):
        subdivide_axes(GridSpec(2, 1), 2, 1)
    with pytest.raises(ValueError, match="attached to a Figure"):
        subdivide_axes(GridSpec(2, 1)[0, 0], 2, 1)
    with pytest.raises(TypeError, match="not bool"):
        subdivide_axes(fig, 2, 1, height_ratios=[True, True])
    with pytest.raises(TypeError, match="not bool"):
        subdivide_axes(fig, 2, 1, hspace=True)
    with pytest.raises(TypeError, match="not bool"):
        subdivide_axes(fig, 1, 2, wspace=False)

    # Free add_axes: large equal ratios normalize cleanly without overflow
    fig_large = Figure(figsize=(6, 5))
    free_large = fig_large.add_axes([0.1, 0.1, 0.8, 0.8])
    fl_top, fl_bot = subdivide_axes(free_large, 2, 1, height_ratios=[1e308, 1e308])
    assert np.isfinite(fl_top.get_position().bounds).all()
    assert np.isfinite(fl_bot.get_position().bounds).all()
    assert fl_top.get_position().height == pytest.approx(fl_bot.get_position().height)
    assert fl_top.get_position().height > 0

    # Free add_axes: overflow hspace and zero-area bbox raise BEFORE removing target
    fig_bad_space = Figure(figsize=(6, 5))
    free_bad_space = fig_bad_space.add_axes([0.1, 0.1, 0.8, 0.8])
    with pytest.raises(ValueError, match="non-finite"):
        subdivide_axes(free_bad_space, 3, 1, hspace=1e308)
    assert free_bad_space in fig_bad_space.axes

    fig_zero = Figure(figsize=(6, 5))
    free_zero = fig_zero.add_axes([0.1, 0.1, 0.8, 0.0])
    with pytest.raises(ValueError, match="finite positive bounding box"):
        subdivide_axes(free_zero, 2, 1)
    assert free_zero in fig_zero.axes

    # Extreme equal finite ratios [1e308, 1e308] normalize cleanly on Figure, GridSpec, SubplotSpec, and Axes
    for make_target in (
        lambda f: f,
        lambda f: f.add_gridspec(1, 1),
        lambda f: f.add_gridspec(1, 1)[0, 0],
        lambda f: f.add_subplot(111),
    ):
        fig_ext = Figure(figsize=(6, 4))
        a0, a1 = subdivide_axes(make_target(fig_ext), 2, 1, height_ratios=[1e308, 1e308])
        assert np.isfinite(a0.get_position().bounds).all()
        assert np.isfinite(a1.get_position().bounds).all()
        assert a0.get_position().height > 0
        assert a0.get_position().height == pytest.approx(a1.get_position().height)

    # Extreme spacing & ULP-collapsing ratios reject cleanly WITHOUT removing target or adding stray axes
    fig_sp_h = Figure(figsize=(6, 4))
    ax_sp_h = fig_sp_h.add_subplot(111)
    with pytest.raises(ValueError, match="degenerate zero-area"):
        subdivide_axes(ax_sp_h, 2, 1, hspace=1e308)
    assert fig_sp_h.axes == [ax_sp_h]

    fig_sp_w = Figure(figsize=(6, 4))
    ax_sp_w = fig_sp_w.add_subplot(111)
    with pytest.raises(ValueError, match="degenerate zero-area"):
        subdivide_axes(ax_sp_w, 1, 2, wspace=1e308)
    assert fig_sp_w.axes == [ax_sp_w]

    fig_direct_ss = Figure(figsize=(6, 4))
    outer_ss = fig_direct_ss.add_gridspec(1, 1)[0, 0]
    with pytest.raises(ValueError, match="degenerate zero-area"):
        subdivide_axes(outer_ss, 2, 1, hspace=1e308)
    assert fig_direct_ss.axes == []

    fig_free_h = Figure(figsize=(6, 4))
    free_h = fig_free_h.add_axes([0.1, 0.1, 0.8, 0.8])
    with pytest.raises(ValueError, match="degenerate or non-finite"):
        subdivide_axes(free_h, 2, 1, hspace=1e308)
    assert fig_free_h.axes == [free_h]

    fig_free_w = Figure(figsize=(6, 4))
    free_w = fig_free_w.add_axes([0.1, 0.1, 0.8, 0.8])
    with pytest.raises(ValueError, match="degenerate or non-finite"):
        subdivide_axes(free_w, 1, 2, wspace=1e308)
    assert fig_free_w.axes == [free_w]

    fig_free_ulp = Figure(figsize=(6, 4))
    free_ulp = fig_free_ulp.add_axes([0.1, 0.1, 0.8, 0.8])
    with pytest.raises(ValueError, match="underflow or produce degenerate"):
        subdivide_axes(free_ulp, 2, 1, height_ratios=[1.0, 1e-20], hspace=0.0)
    assert fig_free_ulp.axes == [free_ulp]

    # Origin-anchored free add_axes and GridSpec ULP-collapse reproducers
    fig_origin_default = Figure(figsize=(6, 4))
    ax_origin_default = fig_origin_default.add_axes([0.0, 0.0, 1.0, 1.0])
    with pytest.raises(ValueError, match="underflow or produce degenerate"):
        subdivide_axes(ax_origin_default, 2, 1, height_ratios=[1.0, 1e-20])
    assert fig_origin_default.axes == [ax_origin_default]

    fig_origin_h0 = Figure(figsize=(6, 4))
    ax_origin_h0 = fig_origin_h0.add_axes([0.0, 0.0, 1.0, 1.0])
    with pytest.raises(ValueError, match="underflow or produce degenerate"):
        subdivide_axes(ax_origin_h0, 2, 1, height_ratios=[1.0, 1e-20], hspace=0.0)
    assert fig_origin_h0.axes == [ax_origin_h0]

    fig_origin_w0 = Figure(figsize=(6, 4))
    ax_origin_w0 = fig_origin_w0.add_axes([0.0, 0.0, 0.5, 0.5])
    with pytest.raises(ValueError, match="underflow or produce degenerate"):
        subdivide_axes(ax_origin_w0, 1, 2, width_ratios=[1e-20, 1.0], wspace=0.0)
    assert fig_origin_w0.axes == [ax_origin_w0]

    # Moderate ratios + extreme wspace on origin-anchored free add_axes must still hit scale-relative ULP check
    fig_origin_scale = Figure(figsize=(6, 4))
    ax_origin_scale = fig_origin_scale.add_axes([0.0, 0.0, 0.5, 0.5])
    with pytest.raises(ValueError, match="degenerate or non-finite"):
        subdivide_axes(ax_origin_scale, 1, 2, width_ratios=[1e-10, 1.0], wspace=1e8)
    assert fig_origin_scale.axes == [ax_origin_scale]

    # Pre-existing origin-anchored GridSpec with sub-ULP width_ratios rejected before populating axes
    fig_gs_origin = Figure(figsize=(6, 4))
    gs_origin = fig_gs_origin.add_gridspec(
        1, 2, left=0.0, right=0.5, width_ratios=[1e-20, 1.0], wspace=0.0
    )
    with pytest.raises(ValueError, match="degenerate zero-area"):
        subdivide_axes(gs_origin, 1, 2)
    assert fig_gs_origin.axes == []

    # Valid origin-anchored full-bleed multi-row split stays cleanly inside [0.0, 1.0] x [0.0, 1.0]
    fig_origin_ok = Figure(figsize=(6, 4))
    ax_origin_ok = fig_origin_ok.add_axes([0.0, 0.0, 1.0, 1.0])
    ok_axes = subdivide_axes(ax_origin_ok, 9, 1, hspace=0.0)
    assert len(ok_axes) == 9
    assert ax_origin_ok not in fig_origin_ok.axes
    for sub_ax in ok_axes:
        pos = sub_ax.get_position()
        assert pos.x0 >= 0.0 and pos.y0 >= 0.0
        assert pos.x1 <= 1.0 and pos.y1 <= 1.0
        assert pos.width > 0 and pos.height > 0

    fig_underflow = Figure(figsize=(6, 4))
    ax_underflow = fig_underflow.add_subplot(111)
    with pytest.raises(ValueError, match="underflow"):
        subdivide_axes(ax_underflow, 2, 1, height_ratios=[1e308, 1e-308])
    assert fig_underflow.axes == [ax_underflow]


def test_template_plots_facade_monkeypatch_and_legacy_contracts(tmp_path: Path) -> None:
    roc_tsv = tmp_path / "roc.tsv"
    roc_tsv.write_text(
        "y_true\tscore\n0\t0.1\n0\t0.3\n1\t0.7\n1\t0.9\n",
        encoding="utf-8",
    )

    recorded: dict[str, object] = {}
    orig_apply = template_plots.apply_publication_style
    orig_save = template_plots._save

    def fake_legacy_apply(style=None):
        recorded["apply_called"] = True
        return orig_apply(style)

    def fake_save(fig, output, dpi):
        recorded["size"] = tuple(round(v, 3) for v in fig.get_size_inches())
        return orig_save(fig, output, dpi)

    template_plots.apply_publication_style = fake_legacy_apply
    template_plots._save = fake_save
    try:
        out_pdf = tmp_path / "roc.pdf"
        paths = template_plots.render_template(
            "roc",
            roc_tsv,
            out_pdf,
            options={"domain_profile": "biomedical", "stats": {"schema_version": 1}},
        )
        assert out_pdf.is_file()
        assert paths
        assert recorded["apply_called"] is True
        assert recorded["size"] == (5.2, 4.6)
    finally:
        template_plots.apply_publication_style = orig_apply
        template_plots._save = orig_save

    violin_bad = tmp_path / "violin_bad.tsv"
    violin_bad.write_text("group\tvalue\nA\t1.0\nB\t2.0\nB\t3.0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="at least two observations per group"):
        template_plots.render_template("distribution-violin", violin_bad, tmp_path / "v.pdf")

    km_tsv = tmp_path / "km.tsv"
    km_tsv.write_text(
        "duration\tevent\tgroup\n2\t1\tA\n5\t0\tA\n8\t1\tA\n3\t1\tB\n6\t1\tB\n9\t0\tB\n",
        encoding="utf-8",
    )
    km_out = tmp_path / "km.pdf"
    template_plots.render_template("kaplan-meier", km_tsv, km_out)
    assert km_out.is_file()


def test_matplotlib_template_adapter_executes_with_domain_and_stats(tmp_path: Path) -> None:
    roc_tsv = tmp_path / "roc.tsv"
    roc_tsv.write_text(
        "y_true\tscore\n0\t0.1\n0\t0.3\n1\t0.7\n1\t0.9\n",
        encoding="utf-8",
    )
    out_png = tmp_path / "roc.png"
    spec = {
        "schema_version": 1,
        "figure_type": "roc_pr_calibration",
        "renderer_id": "matplotlib",
        "inputs": {"data": str(roc_tsv)},
        "output": {"path": str(out_png), "dpi": 150, "width_in": 6.0, "height_in": 4.5},
        "options": {
            "template_id": "roc",
            "domain_profile": "biomedical",
            "stats": {"schema_version": 1},
            "font_size": 20,
        },
    }
    plan = plan_adapter(spec, tmp_path / "plan")
    script_path = Path(plan["generated_files"][0])
    script_text = script_path.read_text(encoding="utf-8")
    compile(script_text, str(script_path), "exec")
    assert "_domain_profile = 'biomedical'" in script_text
    assert "_font_size = 20.0" in script_text

    result = execute_adapter_plan(plan)
    assert result["returncode"] == 0
    assert out_png.is_file()

    # Path stats and whitespace-padded domain_profile normalize cleanly for execution
    stats_path = tmp_path / "stats.json"
    stats_path.write_text('{"schema_version": 1}\n', encoding="utf-8")
    out_png2 = tmp_path / "roc_path_stats.png"
    spec_path = {
        "schema_version": 1,
        "figure_type": "roc_pr_calibration",
        "renderer_id": "matplotlib",
        "inputs": {"data": roc_tsv, "stats": stats_path},
        "output": {"path": out_png2, "dpi": 150},
        "options": {"template_id": "roc", "domain_profile": " biomedical "},
    }
    plan2 = plan_adapter(spec_path, tmp_path / "plan_path")
    script_text2 = Path(plan2["generated_files"][0]).read_text(encoding="utf-8")
    assert "PosixPath" not in script_text2
    assert "_domain_profile = 'biomedical'" in script_text2
    assert plan2["analysis"] == {"domain_profile": "biomedical"}
    result2 = execute_adapter_plan(plan2)
    assert result2["returncode"] == 0
    assert out_png2.is_file()

    # Non-string dict domain_profile rejected eagerly at plan time
    bad_spec = {
        "schema_version": 1,
        "figure_type": "roc_pr_calibration",
        "renderer_id": "matplotlib",
        "inputs": {"data": str(roc_tsv)},
        "output": {"path": str(tmp_path / "bad.png")},
        "options": {
            "template_id": "roc",
            "domain_profile": {"rc_defaults": {"xtick.direction": "out"}},
        },
    }
    with pytest.raises(ValueError, match="non-empty string"):
        plan_adapter(bad_spec, tmp_path / "plan_bad")
