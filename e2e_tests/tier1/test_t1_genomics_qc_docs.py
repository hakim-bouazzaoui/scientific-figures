"""Tier 1 E2E Feature Coverage — Genetics/Genomics Plots, Statistical QC, Catalog, Docs & Env (Features #41–#50)."""

from __future__ import annotations

import importlib
import json
import math
import re
from pathlib import Path

import pytest

from e2e_tests.fixtures_data import (
    ORACLE_O12_GENOMICS,
    build_external_r_lmm_stats,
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
    run_scifig_cli,
    sha256_file,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier1]


# ---------------------------------------------------------------------------
# Feature #41: Volcano & MA plots (DESeq2, edgeR, limma)
# ---------------------------------------------------------------------------


def test_f41_volcano_and_ma_plots_deseq2_edger_limma(tmp_path: Path) -> None:
    """Feature #41: Volcano & MA report exact na_excluded_n & zero_padj_capped_n, finite y, top labels."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.plots import make_ma_plot, make_volcano_plot
    from scifig.template_plots import render_template

    deseq_rows = [
        {"gene": "TP53", "log2FoldChange": 3.4, "padj": 0.0, "baseMean": 1200.0},
        {"gene": "MYC", "log2FoldChange": 2.1, "padj": 1e-6, "baseMean": 950.0},
        {"gene": "BRCA1", "log2FoldChange": -2.6, "padj": 2e-5, "baseMean": 810.0},
        {"gene": "GAPDH", "log2FoldChange": 0.1, "padj": 0.72, "baseMean": 5000.0},
        {"gene": "ACTB", "log2FoldChange": -0.2, "padj": 0.65, "baseMean": 4800.0},
        {"gene": "NA_GENE1", "log2FoldChange": 0.4, "padj": None, "baseMean": 12.0},
        {"gene": "NA_GENE2", "log2FoldChange": -0.5, "padj": None, "baseMean": 8.0},
    ]
    deseq_tsv = write_tsv(tmp_path / "deseq2.tsv", ["gene", "log2FoldChange", "padj", "baseMean"], deseq_rows)

    fig_v, ax_v = plt.subplots()
    with assert_no_plt_figure_calls():
        meta_v = assert_no_stray_figures(
            call_with_supported_kwargs,
            make_volcano_plot,
            ax_v,
            deseq_rows,
            preset="deseq2",
            top_n=3,
        )

    assert isinstance(meta_v, dict)
    assert meta_v["na_excluded_n"] == 2
    assert meta_v["zero_padj_capped_n"] == 1
    assert meta_v["evaluable_n"] == 5

    # All plotted coordinates must be strictly finite (zero inf/nan despite padj==0.0)
    all_offs = np.vstack([c.get_offsets() for c in ax_v.collections if len(c.get_offsets()) > 0])
    assert np.all(np.isfinite(all_offs)), "Volcano plot produced non-finite coordinates!"
    # Top gene label present
    v_texts = " | ".join(extract_axes_texts(ax_v))
    assert "TP53" in v_texts or "BRCA1" in v_texts
    # Threshold lines present
    assert len(ax_v.lines) >= 2

    # MA plot — unconditional scatter count (5 evaluable, 2 NA excluded), finiteness, and y=0 reference line
    fig_m, ax_m = plt.subplots()
    with assert_no_plt_figure_calls():
        meta_m = assert_no_stray_figures(
            call_with_supported_kwargs, make_ma_plot, ax_m, deseq_rows, preset="deseq2"
        )
    ma_colls = [c for c in ax_m.collections if hasattr(c, "get_offsets") and len(c.get_offsets()) > 0]
    assert ma_colls, "MA plot must render scatter PathCollection(s)"
    all_offs_m = np.vstack([c.get_offsets() for c in ma_colls])
    assert len(all_offs_m) == 5, (
        f"MA plot must plot exactly 5 evaluable genes (excluding 2 NA padj rows), got {len(all_offs_m)}"
    )
    assert np.all(np.isfinite(all_offs_m)), "MA plot produced non-finite coordinates!"
    h_ys_m = [
        float(ln.get_ydata()[0])
        for ln in ax_m.lines
        if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
    ]
    assert any(abs(y - 0.0) < 1e-6 for y in h_ys_m), (
        f"MA plot must render a horizontal y=0.0 reference line; found horizontal lines at {h_ys_m!r}"
    )
    if isinstance(meta_m, dict):
        if "na_excluded_n" in meta_m:
            assert meta_m["na_excluded_n"] == 2
        if "evaluable_n" in meta_m:
            assert meta_m["evaluable_n"] == 5

    # Templates + edgeR & limma column presets
    edger_tsv = write_tsv(
        tmp_path / "edger.tsv",
        ["gene", "logFC", "FDR", "logCPM"],
        [(r["gene"], r["log2FoldChange"], r["padj"], math.log2(r["baseMean"])) for r in deseq_rows],
    )
    limma_tsv = write_tsv(
        tmp_path / "limma.tsv",
        ["gene", "logFC", "adj.P.Val", "AveExpr"],
        [(r["gene"], r["log2FoldChange"], r["padj"], math.log2(r["baseMean"])) for r in deseq_rows],
    )

    for tid, data_p, opts in (
        ("volcano", deseq_tsv, {"preset": "deseq2"}),
        ("volcano", edger_tsv, {"preset": "edger"}),
        ("volcano", limma_tsv, {"preset": "limma"}),
        ("ma-plot", deseq_tsv, {"preset": "deseq2"}),
    ):
        out_pdf = tmp_path / f"{tid}_{data_p.stem}.pdf"
        render_template(tid, data_p, out_pdf, options=opts)
        assert_valid_pdf(out_pdf)
        assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #42: Manhattan & QQ plots with lambda_GC (Oracle O12)
# ---------------------------------------------------------------------------


def test_f42_manhattan_and_qq_plots_lambda_gc(tmp_path: Path) -> None:
    """Feature #42: Manhattan alternating chr + 5e-8/1e-5 lines; QQ matches Oracle O12 lambda_GC=1.0 & 1.5."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.plots import make_manhattan_plot, make_qq_plot
    from scifig.template_plots import render_template

    o12 = ORACLE_O12_GENOMICS

    # Manhattan across 4 chromosomes + 1 NA SNP + 1 p==0.0 SNP (102 total -> 101 evaluable)
    man_rows = []
    for ch_i in range(1, 5):
        for k in range(1, 26):
            p = 1e-9 if (ch_i == 2 and k == 12) else (k / 30.0)
            man_rows.append({"snp": f"rs_{ch_i}_{k}", "chr": f"chr{ch_i}", "pos": k * 100000, "p": p})
    man_rows.append({"snp": "rs_na_1", "chr": "chr1", "pos": 2600000, "p": None})
    man_rows.append({"snp": "rs_zero_1", "chr": "chr3", "pos": 2600000, "p": 0.0})
    man_tsv = write_tsv(tmp_path / "man.tsv", ["snp", "chr", "pos", "p"], man_rows)

    fig_m, ax_m = plt.subplots()
    with assert_no_plt_figure_calls():
        meta_man = assert_no_stray_figures(call_with_supported_kwargs, make_manhattan_plot, ax_m, man_rows)

    man_colls = [c for c in ax_m.collections if hasattr(c, "get_offsets") and len(c.get_offsets()) > 0]
    assert man_colls, "Manhattan plot must render scatter points"
    man_offs = np.vstack([c.get_offsets() for c in man_colls])
    assert len(man_offs) == 101, (
        f"Expected 101 evaluable SNPs plotted (102 total minus 1 NA), got {len(man_offs)}"
    )
    assert np.all(np.isfinite(man_offs)), (
        "Manhattan plot produced non-finite coordinates (check NA exclusion and p==0.0 capping)!"
    )
    if isinstance(meta_man, dict):
        if "na_excluded_n" in meta_man:
            assert meta_man["na_excluded_n"] == 1
        if "zero_p_capped_n" in meta_man:
            assert meta_man["zero_p_capped_n"] == 1

    fig_m.canvas.draw()
    xtick_labels = [t.get_text().strip() for t in ax_m.get_xticklabels() if t.get_text().strip()]
    xtick_joined = " | ".join(xtick_labels).lower()
    for ch_num in ("1", "2", "3", "4"):
        assert ch_num in xtick_joined, (
            f"Missing chromosome {ch_num} tick label on Manhattan x-axis: {xtick_labels!r}"
        )

    h_ys = [
        float(ln.get_ydata()[0])
        for ln in ax_m.lines
        if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
    ]
    assert any(abs(y - (-math.log10(5e-8))) < 0.05 for y in h_ys), f"Missing 5e-8 threshold line in {h_ys}"
    assert any(abs(y - (-math.log10(1e-5))) < 0.05 for y in h_ys), f"Missing 1e-5 threshold line in {h_ys}"

    # QQ plot: Oracle O12 uniform (lambda_GC ≈ 1.00) & inflated (lambda_GC ≈ 1.50)
    fig_q1, ax_q1 = plt.subplots()
    with assert_no_plt_figure_calls():
        meta_q1 = assert_no_stray_figures(
            call_with_supported_kwargs, make_qq_plot, ax_q1, o12["qq_uniform_p"]
        )
    assert meta_q1["lambda_gc"] == pytest.approx(o12["qq_uniform_lambda_gc"], abs=0.02)
    q1_text = " | ".join(extract_axes_texts(ax_q1)).lower()
    assert "lambda" in q1_text or "λ" in q1_text
    assert len(ax_q1.collections) >= 1, "QQ plot should render scatter points / 95% CI band"

    fig_q2, ax_q2 = plt.subplots()
    with assert_no_plt_figure_calls():
        meta_q2 = assert_no_stray_figures(
            call_with_supported_kwargs, make_qq_plot, ax_q2, o12["qq_inflated_p"]
        )
    assert meta_q2["lambda_gc"] == pytest.approx(o12["qq_inflated_lambda_gc"], abs=0.03)

    qq_tsv = write_tsv(tmp_path / "qq.tsv", ["p"], [(p,) for p in o12["qq_uniform_p"]])
    man_pdf = tmp_path / "manhattan.pdf"
    qq_pdf = tmp_path / "qq.pdf"
    render_template("manhattan", man_tsv, man_pdf)
    render_template("qq-plot", qq_tsv, qq_pdf)
    assert_valid_pdf(man_pdf)
    assert_valid_pdf(qq_pdf)
    assert_qc_clean(qq_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #43: PCA & scree explained variance (Oracle O12)
# ---------------------------------------------------------------------------


def test_f43_pca_and_scree_variance_explained(tmp_path: Path) -> None:
    """Feature #43: PCA axis labels display exact SVD % variance explained; scree is Fignimble-safe."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.plots import make_pca_plot, make_scree_plot
    from scifig.template_plots import render_template

    o12 = ORACLE_O12_GENOMICS
    X = np.asarray(o12["pca_matrix_6x4"], dtype=float)
    Xc = X - X.mean(axis=0, keepdims=True)
    s = np.linalg.svd(Xc, compute_uv=False)
    evr = (s ** 2) / float(np.sum(s ** 2))
    pc1_pct, pc2_pct = evr[0] * 100.0, evr[1] * 100.0

    # Raw matrix + Fignimble-safe scree panel on explicit tuple (ax_pca, ax_scree)
    fig, (ax_pca, ax_scree) = plt.subplots(1, 2, figsize=(7.0, 3.6))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_pca_plot,
            (ax_pca, ax_scree),
            X,
            groups=o12["pca_groups_6"],
            show_scree=True,
        )

    xlabel = ax_pca.get_xlabel()
    ylabel = ax_pca.get_ylabel()
    m1 = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", xlabel)
    m2 = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", ylabel)
    assert m1 is not None, f"PC1 xlabel missing '% variance explained': {xlabel!r}"
    assert m2 is not None, f"PC2 ylabel missing '% variance explained': {ylabel!r}"
    assert float(m1.group(1)) == pytest.approx(pc1_pct, abs=0.25)
    assert float(m2.group(1)) == pytest.approx(pc2_pct, abs=0.25)

    # Standalone scree primitive
    fig_s, ax_s = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(call_with_supported_kwargs, make_scree_plot, ax_s, evr.tolist())
    assert len(ax_s.patches) == len(evr) or len(ax_s.lines) >= 1

    # Template render
    raw_rows = [
        {"sample": f"S{i + 1}", "group": o12["pca_groups_6"][i], "F1": X[i, 0], "F2": X[i, 1], "F3": X[i, 2], "F4": X[i, 3]}
        for i in range(len(X))
    ]
    pca_tsv = write_tsv(tmp_path / "pca.tsv", ["sample", "group", "F1", "F2", "F3", "F4"], raw_rows)
    out_pdf = tmp_path / "pca.pdf"
    out_png = tmp_path / "pca.png"
    render_template("pca-variance", pca_tsv, out_pdf)
    render_template("pca-variance", pca_tsv, out_png)
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #44: Mutational spectrum — SBS96 (Oracle O12)
# ---------------------------------------------------------------------------


def test_f44_mutational_spectrum_sbs96(sbs96_spectrum_data: dict, tmp_path: Path) -> None:
    """Feature #44: SBS96 renders 96 bars in canonical 6-class order with exact count & frequency sums."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    from scifig.plots import make_mutational_spectrum
    from scifig.template_plots import render_template

    channels = sbs96_spectrum_data["channels"]
    counts = sbs96_spectrum_data["counts"]
    # Pass deliberately reversed (non-canonical) input order to prove canonical 96-channel sorting
    reversed_channel_map = dict(reversed(list(zip(channels, counts))))

    # Counts mode
    fig_c, ax_c = plt.subplots(figsize=(10.0, 3.2))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_mutational_spectrum,
            ax_c,
            reversed_channel_map,
            alias_kwargs={("mode", "y_mode"): "counts", ("normalize",): False},
        )
    bars_c = sorted(
        [
            p for p in ax_c.patches
            if isinstance(p, Rectangle) and p.get_height() >= 0 and p.get_width() < 2.0
        ],
        key=lambda p: float(p.get_x()),
    )
    bar_heights_c = [float(p.get_height()) for p in bars_c]
    assert len(bar_heights_c) == 96, f"Expected 96 SBS bars, got {len(bar_heights_c)}"
    assert sum(bar_heights_c) == pytest.approx(sbs96_spectrum_data["total_count"], abs=1e-6)
    assert bar_heights_c == pytest.approx(counts, abs=1e-6), (
        "SBS96 counts bars are not ordered in canonical 6-class pyrimidine 96-channel order!"
    )
    texts_c = " | ".join(extract_axes_texts(ax_c))
    for sub_cls in ("C>A", "C>G", "C>T", "T>A", "T>C", "T>G"):
        assert sub_cls in texts_c, f"Missing canonical SBS class label {sub_cls!r}"

    # Frequency mode
    fig_f, ax_f = plt.subplots(figsize=(10.0, 3.2))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_mutational_spectrum,
            ax_f,
            reversed_channel_map,
            alias_kwargs={("mode", "y_mode"): "frequency", ("normalize",): True},
        )
    bars_f = sorted(
        [
            p for p in ax_f.patches
            if isinstance(p, Rectangle) and p.get_height() >= 0 and p.get_width() < 2.0
        ],
        key=lambda p: float(p.get_x()),
    )
    bar_heights_f = [float(p.get_height()) for p in bars_f]
    assert len(bar_heights_f) == 96
    assert sum(bar_heights_f) == pytest.approx(1.0, abs=1e-5)
    expected_freqs = [c / float(sbs96_spectrum_data["total_count"]) for c in counts]
    assert bar_heights_f == pytest.approx(expected_freqs, abs=1e-5), (
        "SBS96 frequency bars are not ordered in canonical 6-class pyrimidine 96-channel order!"
    )
    assert ax_f.get_ylabel().lower() != ax_c.get_ylabel().lower() or any(
        tok in ax_f.get_ylabel().lower() for tok in ("freq", "prop", "%", "rel", "fraction")
    )

    out_pdf = tmp_path / "sbs96.pdf"
    out_png = tmp_path / "sbs96.png"
    render_template("mutational-spectrum", sbs96_spectrum_data["full_tsv"], out_pdf)
    render_template("mutational-spectrum", sbs96_spectrum_data["full_tsv"], out_png)
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #45: VAF & coverage distributions (generic reuse)
# ---------------------------------------------------------------------------


def test_f45_vaf_and_coverage_reuse_generic(vaf_coverage_data: dict, tmp_path: Path) -> None:
    """Feature #45: VAF [0,1] & sequencing depth reuse generic distribution templates cleanly."""
    from scifig.template_plots import render_template

    for tid, data_path in (
        ("distribution-histogram", vaf_coverage_data["vaf_tsv"]),
        ("distribution-box", vaf_coverage_data["vaf_tsv"]),
        ("distribution-violin", vaf_coverage_data["coverage_tsv"]),
        ("column-scatter", vaf_coverage_data["coverage_tsv"]),
    ):
        out_pdf = tmp_path / f"{tid}_{data_path.stem}.pdf"
        out_png = tmp_path / f"{tid}_{data_path.stem}.png"
        render_template(tid, data_path, out_pdf)
        render_template(tid, data_path, out_png)
        assert_valid_pdf(out_pdf)
        assert_valid_png(out_png)
        assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #46: Enrichment dot plot
# ---------------------------------------------------------------------------


def test_f46_enrichment_dotplot(enrichment_table: dict, tmp_path: Path) -> None:
    """Feature #46: Enrichment dot plot scales size monotonically with count, adds colorbar, handles padj==0."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.plots import make_enrichment_dotplot
    from scifig.template_plots import render_template

    n_pathways = len(enrichment_table["rows"])
    fig, ax = plt.subplots(figsize=(6.5, 5.5))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_enrichment_dotplot,
            ax,
            enrichment_table["rows"],
            alias_kwargs={("top_n", "max_terms", "n_top"): n_pathways},
        )

    assert len(fig.axes) >= 2, "Expected colorbar axes alongside enrichment dot plot"
    scatter_colls = [c for c in ax.collections if hasattr(c, "get_sizes") and len(c.get_sizes()) >= 5]
    assert scatter_colls, "Expected scatter PathCollection with pathway dots"
    sc = scatter_colls[0]
    offsets = np.asarray(sc.get_offsets(), dtype=float)
    assert len(offsets) == n_pathways, (
        f"Expected all {n_pathways} enrichment pathways plotted (including padj==0.0), got {len(offsets)}"
    )
    assert np.all(np.isfinite(offsets)), "Enrichment dot plot scatter offsets contain non-finite values!"
    sizes = np.asarray(sc.get_sizes(), dtype=float)
    assert len(sizes) == n_pathways
    assert np.all(np.isfinite(sizes)) and np.max(sizes) > np.min(sizes)

    color_arr = sc.get_array()
    if color_arr is not None and len(color_arr) > 0:
        color_vals = np.asarray(color_arr, dtype=float)
        assert len(color_vals) == n_pathways
        assert np.all(np.isfinite(color_vals)), (
            f"Enrichment dot plot color array has non-finite values (uncapped padj==0.0!): {color_vals!r}"
        )
    else:
        facecolors = np.asarray(sc.get_facecolors(), dtype=float)
        assert len(facecolors) == n_pathways and np.all(np.isfinite(facecolors))

    cbar_ax = fig.axes[1]
    assert np.all(np.isfinite(cbar_ax.get_ylim())) and np.all(np.isfinite(cbar_ax.get_xlim())), (
        "Enrichment colorbar axes have non-finite limits (check padj==0.0 capping)"
    )

    out_pdf = tmp_path / "enrichment.pdf"
    out_png = tmp_path / "enrichment.png"
    render_template("enrichment-dotplot", enrichment_table["tsv"], out_pdf)
    render_template("enrichment-dotplot", enrichment_table["tsv"], out_png)
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #47: audit_statistics_contract() in qc.py
# ---------------------------------------------------------------------------


def test_f47_audit_statistics_contract_qc(tmp_path: Path) -> None:
    """Feature #47: audit_statistics_contract() validates clean, SHA drift (error), and integrity warnings."""
    from scifig.contract import new_contract, save_contract
    from scifig.qc import audit_statistics_contract

    r_lmm = build_external_r_lmm_stats(tmp_path)
    stats_path = r_lmm["path"]
    stats_hash = sha256_file(stats_path)

    # Clean contract + matching stats.json -> 0 errors, 0 warnings
    clean = new_contract("fig_qc_clean", purpose="manuscript", claim="Clean stats contract.")
    clean["statistics"] = {
        "stats_file": stats_path.name,
        "stats_sha256": stats_hash,
        "experimental_unit": "patient",
        "paired": True,
        "replicate_structure": "clustered",
        "error_bar_type": "CI95",
        "tests_declared": ["linear_mixed_model"],
        "multiple_testing_correction": "holm",
        "annotation_style": "explicit_p",
        "domain_context": "clinical",
        "normality_gate_used": False,
    }
    res_clean = audit_statistics_contract(clean, project_root=tmp_path)
    assert isinstance(res_clean, dict) and "findings" in res_clean
    assert not [f for f in res_clean["findings"] if f["severity"] in ("error", "warning")]

    clean_path = save_contract(clean, tmp_path / "clean_contract.yaml")
    cli_clean = run_scifig_cli(["audit", "--contract", str(clean_path), "--strict"], cwd=tmp_path)
    cli_clean.assert_ok()

    # Drifted stats_sha256 -> error finding & exit 2 even without --strict
    drifted = json.loads(json.dumps(clean))
    drifted["statistics"]["stats_sha256"] = "0" * 64
    res_drift = audit_statistics_contract(drifted, project_root=tmp_path)
    assert any(f["severity"] == "error" for f in res_drift["findings"])
    drift_path = save_contract(drifted, tmp_path / "drift_contract.yaml")
    cli_drift = run_scifig_cli(["audit", "--contract", str(drift_path)], cwd=tmp_path)
    assert cli_drift.returncode == 2

    # normality_gate_used: true -> warning finding (exit 0 default, exit 2 under --strict)
    norm_gate = json.loads(json.dumps(clean))
    norm_gate["statistics"]["normality_gate_used"] = True
    res_ng = audit_statistics_contract(norm_gate, project_root=tmp_path)
    assert any(f["severity"] == "warning" for f in res_ng["findings"])
    ng_path = save_contract(norm_gate, tmp_path / "norm_gate_contract.yaml")
    assert run_scifig_cli(["audit", "--contract", str(ng_path)], cwd=tmp_path).returncode == 0
    assert run_scifig_cli(["audit", "--contract", str(ng_path), "--strict"], cwd=tmp_path).returncode == 2


# ---------------------------------------------------------------------------
# Feature #48: Catalog & Registry updates (+ mirrors)
# ---------------------------------------------------------------------------


def test_f48_catalog_and_registry_complete_sync(repo_root: Path, tmp_path: Path) -> None:
    """Feature #48: All 20 new templates registered ready/matplotlib; legacy templates & 11 renderers intact."""
    catalog = json.loads((repo_root / "templates" / "catalog.json").read_text(encoding="utf-8"))
    registry = json.loads((repo_root / "assets" / "render_registry.json").read_text(encoding="utf-8"))

    templates_by_id = {t["id"]: t for t in catalog["templates"]}
    new_template_ids = (
        "column-scatter",
        "summary-errorbar",
        "bar-points",
        "grouped-scatter",
        "superplot",
        "estimation-plot",
        "xy-kinetics",
        "dose-response",
        "bland-altman",
        "waterfall",
        "swimmer",
        "spider-trajectory",
        "proportions-ci",
        "volcano",
        "ma-plot",
        "manhattan",
        "qq-plot",
        "pca-variance",
        "mutational-spectrum",
        "enrichment-dotplot",
    )
    for tid in new_template_ids:
        assert tid in templates_by_id, f"Missing new template {tid!r} in templates/catalog.json"
        entry = templates_by_id[tid]
        assert entry["status"] == "ready", f"Template {tid!r} must have status='ready', got {entry['status']!r}"
        assert entry["renderer_id"] == "matplotlib"

        # Deterministic routing via CLI
        routed = run_scifig_cli(["route", entry["figure_type"]], cwd=tmp_path).assert_ok()
        selected_id = (
            routed["selected"]["id"]
            if isinstance(routed["selected"], dict)
            else routed["selected"]
        )
        assert selected_id == "matplotlib", (
            f"Figure type {entry['figure_type']!r} (template {tid!r}) routed to {routed['selected']!r}"
        )

    # All 11 existing renderers remain registered
    renderer_ids = {r["id"] for r in registry["renderers"]}
    for expected_renderer in (
        "matplotlib",
        "complexheatmap",
        "maftools",
        "complexupset",
        "forestplot-r",
        "pygenometracks",
        "pycirclize",
        "fignimble",
        "manimble",
        "drawio-vector",
        "blender-biomedical",
    ):
        assert expected_renderer in renderer_ids, f"Specialized renderer {expected_renderer!r} missing!"


# ---------------------------------------------------------------------------
# Feature #49: Docs, Skills & Clean-Room Attribution
# ---------------------------------------------------------------------------


def test_f49_docs_skills_and_clean_room_attribution(repo_root: Path) -> None:
    """Feature #49: Biomedical stats guide, CLI/SKILL docs, and clean-room attributions are present."""
    bio_guide = repo_root / "references" / "biomedical-stats.md"
    assert bio_guide.exists() and len(bio_guide.read_text(encoding="utf-8").strip()) > 200

    cli_doc = (repo_root / "docs" / "CLI.md").read_text(encoding="utf-8").lower()
    skill_doc = (repo_root / "skills" / "scientific-figures" / "SKILL.md").read_text(encoding="utf-8").lower()
    agents_doc = (repo_root / "AGENTS.md").read_text(encoding="utf-8").lower()

    for doc_name, txt in (("docs/CLI.md", cli_doc), ("SKILL.md", skill_doc)):
        assert "scifig stats" in txt, f"{doc_name} must document `scifig stats` CLI"
        assert "stats.json" in txt, f"{doc_name} must document `stats.json` / LMM import"

    assert any(tok in agents_doc + skill_doc for tok in ("nature", "nejm", "explicit p"))

    templates_doc = (repo_root / "docs" / "TEMPLATES.md").read_text(encoding="utf-8").lower()
    for sample_tpl in ("superplot", "volcano", "mutational-spectrum", "bland-altman"):
        assert sample_tpl in templates_doc, (
            f"docs/TEMPLATES.md must document new biomedical/genomics template {sample_tpl!r}"
        )

    qc_doc = (repo_root / "docs" / "QC.md").read_text(encoding="utf-8").lower()
    assert (
        "audit_statistics_contract" in qc_doc
        or "stats.json" in qc_doc
        or "statistical integrity" in qc_doc
    ), "docs/QC.md must document statistical contract auditing (`audit_statistics_contract` / `stats.json`)"

    ref_sources = (repo_root / "docs" / "REFERENCE_SOURCES.md").read_text(encoding="utf-8").lower()
    licenses_doc = (repo_root / "docs" / "LICENSES_AND_ASSETS.md").read_text(encoding="utf-8").lower()
    combined_attr = ref_sources + "\n" + licenses_doc
    for upstream in ("prism-plot", "ggprism", "ggpubr", "tidyplots", "statannotations"):
        assert upstream in combined_attr, f"Missing clean-room attribution for {upstream!r}"
    assert "gpl" in combined_attr, "Clean-room GPL boundary notice missing in attribution docs"


# ---------------------------------------------------------------------------
# Feature #50: VM test env & installed packages health + end-to-end QC
# ---------------------------------------------------------------------------


def test_f50_vm_env_and_installed_packages_health(tmp_path: Path) -> None:
    """Feature #50: Optional scientific/QC packages import in .venv and `scifig audit` audits real PDF+PNG."""
    for mod_name in ("scipy", "statsmodels", "lifelines", "pytest", "pymupdf", "PIL"):
        mod = importlib.import_module(mod_name)
        assert mod is not None

    from scifig.template_plots import render_template

    tsv = write_tsv(
        tmp_path / "env_smoke.tsv",
        ["group", "value"],
        [("Ctrl", 1.2), ("Ctrl", 1.8), ("Ctrl", 2.1), ("Tx", 4.5), ("Tx", 5.1), ("Tx", 5.6)],
    )
    out_pdf = tmp_path / "env_smoke.pdf"
    out_png = tmp_path / "env_smoke.png"
    render_template("column-scatter", tsv, out_pdf)
    render_template("column-scatter", tsv, out_png, dpi=300)

    audit_payload = run_scifig_cli(
        ["audit", str(out_pdf), str(out_png), "--min-dpi", "250"],
        cwd=tmp_path,
    ).assert_ok()
    assert audit_payload["summary"]["error"] == 0
    assert audit_payload["unsupported"] == []
    kinds = {rep["kind"] for rep in audit_payload["reports"]}
    assert kinds == {"pdf", "raster"}
    pdf_rep = next(r for r in audit_payload["reports"] if r["kind"] == "pdf")
    assert pdf_rep["extractable_text_chars"] > 0
