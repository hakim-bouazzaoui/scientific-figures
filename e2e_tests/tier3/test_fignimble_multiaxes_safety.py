"""Tier 3 E2E Pairwise Matrix — Fignimble Single-Axes & Multi-Axes Safety (Zero Stray Figures)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import Any

import pytest

from e2e_tests.fixtures_data import (
    ORACLE_O2_INDEPENDENT,
    ORACLE_O10_SURVIVAL,
    ORACLE_O11_AGREEMENT,
    ORACLE_O12_GENOMICS,
    write_tsv,
)
from e2e_tests.helpers import (
    assert_no_plt_figure_calls,
    assert_no_stray_figures,
    assert_qc_clean,
    assert_valid_pdf,
    assert_valid_svg,
    call_with_supported_kwargs,
    extract_pdf_text,
    resolve_cli_flag,
    resolve_stats_method,
    run_scifig_cli,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier3]


def _build_km_stats_via_cli(tmp_path: Path) -> tuple[Path, dict[str, Any]]:
    """Run real `scifig stats survival` on Oracle O10 and return (stats_json_path, payload)."""
    o10 = ORACLE_O10_SURVIVAL
    km_rows = [("ArmA", t, e) for t, e in o10["group_a"]] + [("ArmB", t, e) for t, e in o10["group_b"]]
    km_tsv = write_tsv(tmp_path / "km_o10.tsv", ["group", "duration", "event"], km_rows)

    dur_flag = resolve_cli_flag(["stats", "survival"], ["--duration", "--time", "--duration-col"], cwd=tmp_path)
    evt_flag = resolve_cli_flag(["stats", "survival"], ["--event", "--status", "--event-col"], cwd=tmp_path)
    grp_flag = resolve_cli_flag(["stats", "survival"], ["--group", "--group-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "survival"], ["--method", "--test"], cwd=tmp_path)
    m_km = resolve_stats_method("survival", ["km-logrank", "km_logrank", "km", "kaplan-meier"], cwd=tmp_path)

    stats_path = tmp_path / "km_o10_stats.json"
    payload = run_scifig_cli(
        [
            "stats",
            "survival",
            str(km_tsv),
            dur_flag,
            "duration",
            evt_flag,
            "event",
            grp_flag,
            "group",
            meth_flag,
            m_km,
            "--out",
            str(stats_path),
        ],
        cwd=tmp_path,
    ).assert_ok()
    return stats_path, payload


def _axes_has_content(ax: Any) -> bool:
    return bool(ax.collections or ax.patches or ax.lines or ax.texts or getattr(ax, "tables", ()))


def test_single_axes_primitives_zero_stray_figures(
    sbs96_spectrum_data: dict[str, Any], tmp_path: Path
) -> None:
    """6 single-axes primitives across experimental/clinical/genomics draw on 2x3 axes with zero stray figures."""
    import matplotlib.pyplot as plt

    from scifig.plots import (
        make_bland_altman,
        make_column_scatter,
        make_mutational_spectrum,
        make_superplot,
        make_volcano_plot,
        make_waterfall_plot,
    )
    from scifig.style import apply_publication_style

    o2 = ORACLE_O2_INDEPENDENT
    ba = ORACLE_O11_AGREEMENT["bland_altman"]

    superplot_rows = [
        {"group": grp, "replicate": f"R{rep}", "value": round(base + off, 4)}
        for grp, bases in (("Ctrl", [10.0, 11.5, 13.0]), ("Tx", [16.0, 17.5, 19.0]))
        for rep, base in enumerate(bases, start=1)
        for off in (-0.4, -0.2, 0.0, 0.2, 0.4)
    ]
    volcano_rows = [
        {"gene": "TP53", "log2FoldChange": 3.2, "padj": 0.0, "baseMean": 1000.0},
        {"gene": "MYC", "log2FoldChange": 2.1, "padj": 1e-5, "baseMean": 800.0},
        {"gene": "BRCA1", "log2FoldChange": -2.4, "padj": 2e-4, "baseMean": 600.0},
        {"gene": "GAPDH", "log2FoldChange": 0.1, "padj": 0.72, "baseMean": 4000.0},
        {"gene": "NA_GENE", "log2FoldChange": 0.3, "padj": None, "baseMean": 20.0},
    ]
    sbs_map = dict(zip(sbs96_spectrum_data["channels"], sbs96_spectrum_data["counts"]))

    apply_publication_style()
    fig, axes = plt.subplots(2, 3, figsize=(13.5, 7.2))
    flat_axes = list(axes.flat)

    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_column_scatter,
            flat_axes[0],
            {"Ctrl": o2["group_a"], "Tx": o2["group_b"]},
            seed=42,
        )
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_superplot,
            flat_axes[1],
            superplot_rows,
            alias_kwargs={("error", "error_bar", "error_bar_type", "uncertainty", "error_type", "summary_error"): "sd"},
            seed=42,
        )
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_bland_altman,
            flat_axes[2],
            ba["m1"],
            ba["m2"],
        )
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_waterfall_plot,
            flat_axes[3],
            [-65.0, -35.0, -10.0, 12.0, 28.0, 45.0],
            labels=["P1", "P2", "P3", "P4", "P5", "P6"],
            groups=["PR", "PR", "SD", "SD", "PD", "PD"],
        )
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_volcano_plot,
            flat_axes[4],
            volcano_rows,
            preset="deseq2",
            top_n=2,
        )
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_mutational_spectrum,
            flat_axes[5],
            sbs_map,
        )

    populated = sum(1 for ax in flat_axes if _axes_has_content(ax))
    assert populated == 6, f"Expected all 6 single-axes panels populated, got {populated}"

    fig.tight_layout()
    out_pdf = tmp_path / "single_axes_6panel.pdf"
    out_svg = tmp_path / "single_axes_6panel.svg"
    fig.savefig(out_pdf, bbox_inches="tight")
    fig.savefig(out_svg, bbox_inches="tight")
    assert_valid_pdf(out_pdf)
    assert_valid_svg(out_svg)
    assert_qc_clean(out_pdf, allow_warnings=True)
    assert_qc_clean(out_svg, allow_warnings=True)


def test_multiaxes_primitives_subgridspec_and_tuple_zero_stray_figures(tmp_path: Path) -> None:
    """All 3 multi-axes primitives (KM+risk, Estimation, PCA+scree) pass Mode A (ax), B (SubFigure), C (tuple)."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.plots import make_estimation_plot, make_kaplan_meier, make_pca_plot

    _, km_stats = _build_km_stats_via_cli(tmp_path)
    o2 = ORACLE_O2_INDEPENDENT
    est_data = {"Control": o2["group_a"], "Treated": o2["group_b"]}
    o12 = ORACLE_O12_GENOMICS
    pca_X = np.asarray(o12["pca_matrix_6x4"], dtype=float)
    pca_groups = o12["pca_groups_6"]

    # ---- Mode A: Single placeholder Axes -> subdivided via ax.get_subplotspec().subgridspec(...) ----
    fig_a = plt.figure(figsize=(14.0, 4.8))
    gs_a = fig_a.add_gridspec(1, 3, wspace=0.35)
    ph_km = fig_a.add_subplot(gs_a[0])
    ph_est = fig_a.add_subplot(gs_a[1])
    ph_pca = fig_a.add_subplot(gs_a[2])

    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_kaplan_meier,
            ph_km,
            km_stats,
            show_ci=True,
            show_risk_table=True,
            show_censoring=True,
        )
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_estimation_plot,
            ph_est,
            est_data,
            seed=42,
        )
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_pca_plot,
            ph_pca,
            pca_X,
            groups=pca_groups,
            show_scree=True,
        )

    assert len(fig_a.axes) >= 6, (
        f"Mode A single-ax subdivision must produce >= 6 axes (2 per composite primitive), got {len(fig_a.axes)}"
    )
    pdf_a = tmp_path / "multiaxes_mode_a.pdf"
    fig_a.savefig(pdf_a, bbox_inches="tight")
    assert_valid_pdf(pdf_a)
    assert_qc_clean(pdf_a, allow_warnings=True)
    txt_a = extract_pdf_text(pdf_a)
    assert ("p =" in txt_a.lower() or "0.028" in txt_a) and "6" in txt_a and "%" in txt_a, (
        f"Mode A combined PDF missing expected KM p-value/risk count/PCA % text: {txt_a!r}"
    )

    # ---- Mode B: SubFigure containers ----
    fig_b = plt.figure(figsize=(14.0, 4.8))
    subfigs = fig_b.subfigures(1, 3, wspace=0.08)

    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_kaplan_meier,
            subfigs[0],
            km_stats,
            show_ci=True,
            show_risk_table=True,
            show_censoring=True,
        )
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_estimation_plot,
            subfigs[1],
            est_data,
            seed=42,
        )
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_pca_plot,
            subfigs[2],
            pca_X,
            groups=pca_groups,
            show_scree=True,
        )

    for idx, sf in enumerate(subfigs):
        assert len(sf.axes) >= 2, f"Mode B SubFigure[{idx}] expected >= 2 axes, got {len(sf.axes)}"
    pdf_b = tmp_path / "multiaxes_mode_b.pdf"
    fig_b.savefig(pdf_b, bbox_inches="tight")
    assert_valid_pdf(pdf_b)
    assert_qc_clean(pdf_b, allow_warnings=True)

    # ---- Mode C: Explicit pre-created (ax_main, ax_sub) tuples ----
    fig_c = plt.figure(figsize=(14.0, 4.8))
    outer_c = fig_c.add_gridspec(1, 3, wspace=0.35)
    gs_km = outer_c[0].subgridspec(2, 1, height_ratios=[3.2, 1.0], hspace=0.25)
    ax_km, ax_risk = fig_c.add_subplot(gs_km[0]), fig_c.add_subplot(gs_km[1])
    gs_est = outer_c[1].subgridspec(1, 2, width_ratios=[1.5, 1.0], wspace=0.3)
    ax_raw, ax_eff = fig_c.add_subplot(gs_est[0]), fig_c.add_subplot(gs_est[1])
    gs_pca = outer_c[2].subgridspec(1, 2, width_ratios=[1.6, 1.0], wspace=0.35)
    ax_pca, ax_scree = fig_c.add_subplot(gs_pca[0]), fig_c.add_subplot(gs_pca[1])

    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_kaplan_meier,
            (ax_km, ax_risk),
            km_stats,
            show_ci=True,
            show_risk_table=True,
            show_censoring=True,
        )
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_estimation_plot,
            (ax_raw, ax_eff),
            est_data,
            seed=42,
        )
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_pca_plot,
            (ax_pca, ax_scree),
            pca_X,
            groups=pca_groups,
            show_scree=True,
        )

    tuple_axes = [ax_km, ax_risk, ax_raw, ax_eff, ax_pca, ax_scree]
    populated_c = sum(1 for ax in tuple_axes if _axes_has_content(ax))
    assert populated_c == 6, f"Mode C expected all 6 explicit tuple axes populated, got {populated_c}"

    pdf_c = tmp_path / "multiaxes_mode_c.pdf"
    fig_c.savefig(pdf_c, bbox_inches="tight")
    assert_valid_pdf(pdf_c)
    assert_qc_clean(pdf_c, allow_warnings=True)
    txt_c = extract_pdf_text(pdf_c)
    assert ("p =" in txt_c.lower() or "0.028" in txt_c) and "6" in txt_c and "%" in txt_c, (
        f"Mode C combined PDF missing expected KM p-value/risk count/PCA % text: {txt_c!r}"
    )


def _write_draw_fig_panels(tmp_path: Path, km_stats_path: Path) -> tuple[Path, Path]:
    """Write standalone Fignimble-compatible `def draw(fig):` panel modules for KM+risk and Estimation."""
    o2 = ORACLE_O2_INDEPENDENT
    panel_km = tmp_path / "panel_km.py"
    panel_km.write_text(
        "import json\n"
        "from pathlib import Path\n"
        "from scifig.plots import make_kaplan_meier\n\n"
        "def draw(fig):\n"
        f"    stats = json.loads(Path({str(km_stats_path)!r}).read_text(encoding='utf-8'))\n"
        "    ax = fig.add_subplot(111)\n"
        "    make_kaplan_meier(ax, stats, show_ci=True, show_risk_table=True, show_censoring=True)\n",
        encoding="utf-8",
    )

    panel_est = tmp_path / "panel_est.py"
    panel_est.write_text(
        "from scifig.plots import make_estimation_plot\n\n"
        "def draw(fig):\n"
        f"    data = {{'Control': {o2['group_a']!r}, 'Treated': {o2['group_b']!r}}}\n"
        "    ax = fig.add_subplot(111)\n"
        "    make_estimation_plot(ax, data, seed=42)\n",
        encoding="utf-8",
    )
    return panel_km, panel_est


def _load_module_from_path(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_fignimble_draw_fig_panel_script_simulation(tmp_path: Path) -> None:
    """Unconditional simulation of Fignimble's `def draw(fig):` harness for KM+risk and Estimation panels."""
    import matplotlib.pyplot as plt

    km_stats_path, _ = _build_km_stats_via_cli(tmp_path)
    panel_km_path, panel_est_path = _write_draw_fig_panels(tmp_path, km_stats_path)

    executed_panels = 0
    for mod_name, panel_path in (
        ("sim_panel_km", panel_km_path),
        ("sim_panel_est", panel_est_path),
    ):
        mod = _load_module_from_path(mod_name, panel_path)
        fig = plt.figure(figsize=(4.8, 3.8))
        with assert_no_plt_figure_calls():
            assert_no_stray_figures(mod.draw, fig)
        assert len(fig.axes) >= 2, (
            f"Panel {panel_path.name} draw(fig) must subdivide into >= 2 axes, got {len(fig.axes)}"
        )
        out_pdf = tmp_path / f"{mod_name}.pdf"
        fig.savefig(out_pdf, bbox_inches="tight")
        assert_valid_pdf(out_pdf)
        assert_qc_clean(out_pdf, allow_warnings=True)
        extracted = extract_pdf_text(out_pdf)
        if mod_name == "sim_panel_km":
            assert "0.028" in extracted and re.search(r"\bp\s*(?:=|<|≤)", extracted, re.IGNORECASE), (
                f"Expected explicit log-rank p ~ 0.028 in {panel_path.name} PDF text: {extracted!r}"
            )
        else:
            assert "Control" in extracted, (
                f"Expected 'Control' group label in {panel_path.name} PDF text: {extracted!r}"
            )
        plt.close(fig)
        executed_panels += 1
    assert executed_panels == 2


@pytest.mark.requires_fignimble
def test_fignimble_draw_fig_panel_script_native_execution(tmp_path: Path) -> None:
    """Native Fignimble 170x80 mm composition of KM+risk and Estimation `def draw(fig):` panels."""
    pytest.importorskip("fignimble")

    from scifig.qc import audit_pdf
    from scifig.render_spec import save_render_spec

    km_stats_path, _ = _build_km_stats_via_cli(tmp_path)
    panel_km_path, panel_est_path = _write_draw_fig_panels(tmp_path, km_stats_path)

    fig_src = tmp_path / "native_multipanel.py"
    fig_src.write_text(
        "from fignimble import Figure, Style\n"
        "fig = Figure(width=170, height=80, style=Style(font='DejaVu Sans', size=8))\n"
        f"fig.panel({str(panel_km_path)!r}, x=6, y=6, w=76, h=68)\n"
        f"fig.panel({str(panel_est_path)!r}, x=88, y=6, w=76, h=68)\n",
        encoding="utf-8",
    )

    out_pdf = tmp_path / "fignimble_native_multipanel.pdf"
    spec_path = save_render_spec(
        {
            "schema_version": 1,
            "renderer_id": "fignimble",
            "figure_type": "multipanel",
            "inputs": {"figure": str(fig_src)},
            "output": {
                "path": str(out_pdf),
                "width_in": round(170.0 / 25.4, 6),
                "height_in": round(80.0 / 25.4, 6),
                "dpi": 300,
            },
            "options": {},
        },
        tmp_path / "render_fignimble.yaml",
    )

    plan_dir = tmp_path / "fignimble_exec_plan"
    run_scifig_cli(
        [
            "render",
            str(spec_path),
            "--out-dir",
            str(plan_dir),
            "--execute",
            "--cwd",
            str(tmp_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    assert_valid_pdf(out_pdf)
    assert_qc_clean(out_pdf, allow_warnings=True)
    pdf_report = audit_pdf(out_pdf)
    assert float(pdf_report["width_mm"]) == pytest.approx(170.0, abs=1.5)
    assert float(pdf_report["height_mm"]) == pytest.approx(80.0, abs=1.5)

    geom_path = plan_dir / "fignimble-geometry.json"
    assert geom_path.is_file(), "Fignimble native render did not emit fignimble-geometry.json"
    run_scifig_cli(
        ["audit", str(out_pdf), "--geometry", str(geom_path)],
        cwd=tmp_path,
    ).assert_ok()
