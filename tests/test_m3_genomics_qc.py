"""Unit, numerical, Fignimble-safety, and rendered-QC tests for Milestone M3.

Covers:
- Features #41-#46: `scifig.plots.genomics` (volcano, MA, Manhattan, QQ, PCA,
  scree, SBS96 mutational spectrum, enrichment dot plot)
- Feature #47: `scifig.qc.audit_statistics_contract` (all 7 statistical
  integrity invariants + backward compatibility)
"""

from __future__ import annotations

import ast
import json
import math
import re
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
import pytest
from matplotlib.collections import PathCollection
from matplotlib.figure import Figure
from matplotlib.patches import Ellipse, Rectangle

matplotlib.use("Agg")

from scifig.contract import new_contract
from scifig.plots.genomics import (
    SBS96_CHANNELS,
    SBS96_CLASSES,
    _compute_lambda_gc,
    _normal_quantile_acklam,
    make_enrichment_dotplot,
    make_ma_plot,
    make_manhattan_plot,
    make_mutational_spectrum,
    make_pca_plot,
    make_qq_plot,
    make_scree_plot,
    make_volcano_plot,
)
from scifig.qc import audit_pdf, audit_statistics_contract, audit_svg, sha256_file
from scifig.stats.schema import canonical_stats_sha256, write_stats_result
from scifig.style import FigureStyle, apply_publication_style


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _new_figure(figsize: tuple[float, float] = (6.0, 4.2)) -> Figure:
    """Create a headless Matplotlib Figure without touching pyplot state."""
    return Figure(figsize=figsize)


def _axes_texts(ax: Any) -> list[str]:
    texts = [t.get_text().strip() for t in ax.texts if t.get_text().strip()]
    for getter in (ax.get_title, ax.get_xlabel, ax.get_ylabel):
        val = getter().strip()
        if val:
            texts.append(val)
    for tick in list(ax.get_xticklabels()) + list(ax.get_yticklabels()):
        val = tick.get_text().strip()
        if val:
            texts.append(val)
    leg = ax.get_legend()
    if leg is not None:
        if leg.get_title() is not None and leg.get_title().get_text().strip():
            texts.append(leg.get_title().get_text().strip())
        texts.extend(t.get_text().strip() for t in leg.get_texts() if t.get_text().strip())
    return texts


def _save_and_audit(fig: Figure, tmp_path: Path, stem: str) -> tuple[dict[str, Any], dict[str, Any]]:
    pdf_path = tmp_path / f"{stem}.pdf"
    svg_path = tmp_path / f"{stem}.svg"
    fig.savefig(pdf_path, bbox_inches="tight")
    fig.savefig(svg_path, bbox_inches="tight")
    pdf_rep = audit_pdf(pdf_path)
    svg_rep = audit_svg(svg_path)
    assert not [f for f in pdf_rep["findings"] if f["severity"] == "error"], pdf_rep
    assert not [f for f in svg_rep["findings"] if f["severity"] == "error"], svg_rep
    assert pdf_rep["extractable_text_chars"] > 0
    return pdf_rep, svg_rep


def _sample_stats_payload() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "analysis_id": "m3_qc_stats_001",
        "method": "linear_mixed_model",
        "engine": {"name": "R", "version": "4.4.1"},
        "design": {
            "experimental_unit": "patient",
            "paired": True,
            "replicate_structure": "clustered",
            "groups": ["Placebo", "LowDose", "HighDose"],
            "control_group": "Placebo",
            "domain_context": "clinical",
        },
        "sample_sizes": {
            "total_n": 90,
            "evaluable_n": 87,
            "missing_n": 3,
            "excluded_n": 3,
            "n_per_group": {"Placebo": 29, "LowDose": 29, "HighDose": 29},
        },
        "parameters": {"correction": "holm", "ci_level": 0.95, "alpha": 0.05},
        "comparisons": [
            {
                "group1": "LowDose",
                "group2": "Placebo",
                "method": "lmm_contrast",
                "statistic": 2.41,
                "p_raw": 0.0182,
                "p_adjusted": 0.0364,
                "adjustment_method": "holm",
                "significant": True,
                "alpha": 0.05,
                "n1": 29,
                "n2": 29,
            },
            {
                "group1": "HighDose",
                "group2": "Placebo",
                "method": "lmm_contrast",
                "statistic": 4.82,
                "p_raw": 0.000012,
                "p_adjusted": 0.000024,
                "adjustment_method": "holm",
                "significant": True,
                "alpha": 0.05,
                "n1": 29,
                "n2": 29,
            },
        ],
    }


# ---------------------------------------------------------------------------
# Static Fignimble-safety check (ZERO matplotlib.pyplot import)
# ---------------------------------------------------------------------------


def test_genomics_module_never_imports_pyplot() -> None:
    """`src/scifig/plots/genomics.py` must never import matplotlib.pyplot or call plt.figure/subplots."""
    genomics_path = Path(__file__).resolve().parents[1] / "src" / "scifig" / "plots" / "genomics.py"
    tree = ast.parse(genomics_path.read_text(encoding="utf-8"), filename=str(genomics_path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "pyplot" not in alias.name, f"Forbidden pyplot import: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert "pyplot" not in mod, f"Forbidden pyplot from-import: {mod}"
            for alias in node.names:
                assert alias.name != "pyplot", "Forbidden `from matplotlib import pyplot`"


# ---------------------------------------------------------------------------
# Feature #41: Volcano & MA plots
# ---------------------------------------------------------------------------


def test_volcano_deseq2_na_exclusion_and_zero_padj_cap(tmp_path: Path) -> None:
    """Volcano plot excludes NA rows explicitly, caps padj==0 with distinct '^' marker, and renders clean PDF/SVG."""
    apply_publication_style(FigureStyle(font_size=8.5))
    rows = [
        {"gene": "TP53", "log2FoldChange": 3.4, "padj": 0.0, "baseMean": 1200.0},
        {"gene": "CDKN2A", "log2FoldChange": -3.1, "padj": 0.0, "baseMean": 980.0},
        {"gene": "MYC", "log2FoldChange": 2.1, "padj": 1e-6, "baseMean": 950.0},
        {"gene": "BRCA1", "log2FoldChange": -2.6, "padj": 2e-5, "baseMean": 810.0},
        {"gene": "GAPDH", "log2FoldChange": 0.1, "padj": 0.72, "baseMean": 5000.0},
        {"gene": "ACTB", "log2FoldChange": -0.2, "padj": 0.65, "baseMean": 4800.0},
        {"gene": "NA_1", "log2FoldChange": 0.4, "padj": None, "baseMean": 12.0},
        {"gene": "NA_2", "log2FoldChange": -0.5, "padj": float("nan"), "baseMean": 8.0},
        {"gene": "NA_3", "log2FoldChange": "NA", "padj": 0.01, "baseMean": 10.0},
    ]

    fig = _new_figure()
    ax = fig.add_subplot(111)
    meta = make_volcano_plot(ax, rows, preset="deseq2", top_n=4, highlight_genes=["GAPDH"])

    assert meta["preset"] == "deseq2"
    assert meta["total_n"] == 9
    assert meta["evaluable_n"] == 6
    assert meta["na_excluded_n"] == 3
    assert meta["excluded_na_n"] == 3
    assert meta["zero_padj_capped_n"] == 2
    assert meta["p_zero_count"] == 2
    assert meta["p_zero_cap"] is not None and 0.0 < meta["p_zero_cap"] < 1e-6
    assert meta["up_n"] == 2
    assert meta["down_n"] == 2
    assert meta["ns_n"] == 2
    assert "TP53" in meta["labeled_genes"] and "GAPDH" in meta["labeled_genes"]

    colls = [c for c in ax.collections if isinstance(c, PathCollection) and len(c.get_offsets()) > 0]
    offs = np.vstack([c.get_offsets() for c in colls])
    assert len(offs) == 6
    assert np.all(np.isfinite(offs))
    unique_shapes = {
        tuple(np.round(p.vertices.flatten(), 3).tolist())
        for c in colls
        for p in c.get_paths()
    }
    assert len(unique_shapes) >= 2

    _save_and_audit(fig, tmp_path, "volcano_deseq2")


def test_volcano_and_ma_edger_limma_and_columnar_input(tmp_path: Path) -> None:
    """Volcano and MA support edgeR, limma, auto-detection, and columnar dict inputs."""
    edger_cols = {
        "gene": ["G1", "G2", "G3", "G4", "G5"],
        "logFC": [2.4, -1.9, 0.2, -0.1, 0.5],
        "FDR": [1e-5, 2e-4, 0.5, 0.8, None],
        "logCPM": [7.5, 6.2, 8.1, 5.4, 2.0],
    }
    limma_rows = [
        {"gene": "L1", "logFC": 2.0, "adj.P.Val": 1e-4, "AveExpr": 9.1},
        {"gene": "L2", "logFC": -2.2, "adj.P.Val": 5e-4, "AveExpr": 7.8},
        {"gene": "L3", "logFC": 0.1, "adj.P.Val": 0.9, "AveExpr": 6.4},
    ]

    fig1 = _new_figure()
    ax1 = fig1.add_subplot(111)
    m_v = make_volcano_plot(ax1, edger_cols)  # auto-detect edgeR
    assert m_v["preset"] == "edger"
    assert m_v["evaluable_n"] == 4 and m_v["na_excluded_n"] == 1

    fig2 = _new_figure()
    ax2 = fig2.add_subplot(111)
    m_ma = make_ma_plot(ax2, limma_rows, preset="limma")
    assert m_ma["preset"] == "limma"
    assert m_ma["evaluable_n"] == 3 and m_ma["log_expr"] is False
    h_ys = [
        float(ln.get_ydata()[0])
        for ln in ax2.lines
        if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
    ]
    assert any(abs(y - 0.0) < 1e-6 for y in h_ys)
    _save_and_audit(fig2, tmp_path, "ma_limma")


def test_volcano_and_ma_validation_errors() -> None:
    """Invalid p-values, negative log10 expression, and unknown presets raise ValueError."""
    fig = _new_figure()
    ax = fig.add_subplot(111)
    with pytest.raises(ValueError):
        make_volcano_plot(ax, [{"log2FoldChange": 1.0, "padj": -0.01}])
    with pytest.raises(ValueError):
        make_volcano_plot(ax, [{"log2FoldChange": 1.0, "padj": 1.2}])
    with pytest.raises(ValueError):
        make_volcano_plot(ax, [{"log2FoldChange": 1.0, "padj": 0.05}], preset="unknown_tool")
    with pytest.raises(ValueError):
        make_ma_plot(ax, [{"baseMean": -5.0, "log2FoldChange": 1.0, "padj": 0.01}], preset="deseq2")


# ---------------------------------------------------------------------------
# Feature #42: Manhattan & QQ plots
# ---------------------------------------------------------------------------


def test_manhattan_canonical_chr_order_and_dense_rasterization(tmp_path: Path) -> None:
    """Manhattan orders chr1..22, X, Y, MT canonically, rasterizes >5000 background pts, and keeps vector axes."""
    rng = np.random.default_rng(123)
    chrs = ["chrMT", "chrY", "chrX", "chr10", "chr2", "chr1"]
    rows: list[dict[str, Any]] = []
    for idx in range(5200):
        ch = chrs[idx % len(chrs)]
        rows.append(
            {
                "snp": f"rs{idx}",
                "chromosome": ch,
                "position": (idx // len(chrs) + 1) * 25_000,
                "pvalue": float(rng.uniform(1e-4, 1.0)),
            }
        )
    rows.append({"snp": "rs_hit", "chromosome": "chr2", "position": 5_000_000, "pvalue": 1e-10})
    rows.append({"snp": "rs_zero", "chromosome": "chr1", "position": 3_000_000, "pvalue": 0.0})
    rows.append({"snp": "rs_na", "chromosome": "chr10", "position": 1_000_000, "pvalue": None})

    fig = _new_figure(figsize=(8.0, 3.6))
    ax = fig.add_subplot(111)
    meta = make_manhattan_plot(ax, rows, top_n=2)

    assert meta["chromosomes"] == ["1", "2", "10", "X", "Y", "MT"]
    assert meta["evaluable_n"] == 5202
    assert meta["na_excluded_n"] == 1
    assert meta["zero_p_capped_n"] == 1
    assert meta["genome_wide_hits_n"] == 2
    assert meta["rasterized"] is True

    # Background cloud rasterized, top hits & axes/lines/text stay vector
    rasterized_pts = sum(len(c.get_offsets()) for c in ax.collections if c.get_rasterized() is True)
    assert rasterized_pts >= 5000
    for spine in ax.spines.values():
        assert spine.get_rasterized() is False
    for line in ax.lines:
        assert line.get_rasterized() is False
    for txt in ax.texts:
        assert txt.get_rasterized() is False

    # Threshold lines at 5e-8 and 1e-5
    h_ys = [
        float(ln.get_ydata()[0])
        for ln in ax.lines
        if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
    ]
    assert any(abs(y - (-math.log10(5e-8))) < 1e-4 for y in h_ys)
    assert any(abs(y - (-math.log10(1e-5))) < 1e-4 for y in h_ys)

    _save_and_audit(fig, tmp_path, "manhattan_dense")


def test_qq_plot_exact_lambda_gc_ci_and_rasterization(tmp_path: Path) -> None:
    """QQ plot matches exact analytical lambda_GC for uniform (1.0) and inflated (1.5) p-values."""
    from scipy.stats import chi2

    n = 1000
    uniform_p = [(i - 0.5) / n for i in range(1, n + 1)]
    scale = math.sqrt(1.5)
    inflated_p = [
        max(math.erfc(abs(scale * _normal_quantile_acklam(p)) / math.sqrt(2.0)), 1e-300)
        for p in uniform_p
    ]

    fig1 = _new_figure(figsize=(4.6, 4.6))
    ax1 = fig1.add_subplot(111)
    m1 = make_qq_plot(ax1, uniform_p)
    assert m1["lambda_gc"] == pytest.approx(1.0, abs=0.015)
    assert m1["rasterized"] is False
    assert any("λ" in t or "lambda" in t.lower() for t in _axes_texts(ax1))
    _save_and_audit(fig1, tmp_path, "qq_uniform")

    fig2 = _new_figure(figsize=(4.6, 4.6))
    ax2 = fig2.add_subplot(111)
    m2 = make_qq_plot(ax2, inflated_p)
    expected_inf = float(np.median(chi2.isf(np.asarray(inflated_p), df=1)) / chi2.ppf(0.5, df=1))
    assert m2["lambda_gc"] == pytest.approx(expected_inf, abs=1e-9)
    assert m2["lambda_gc"] == pytest.approx(1.5, abs=0.02)

    # Dense (>5000) with NA and p==0 -> rasterized scatter cloud + vector axes
    rng = np.random.default_rng(77)
    dense_p: list[Any] = rng.uniform(1e-5, 1.0, size=6000).tolist() + [None, None, 0.0]
    fig3 = _new_figure(figsize=(4.6, 4.6))
    ax3 = fig3.add_subplot(111)
    m3 = make_qq_plot(ax3, dense_p)
    assert m3["evaluable_n"] == 6001
    assert m3["na_excluded_n"] == 2
    assert m3["zero_p_capped_n"] == 1
    assert m3["rasterized"] is True
    rasterized_pts = sum(len(c.get_offsets()) for c in ax3.collections if c.get_rasterized() is True)
    assert rasterized_pts >= 5000
    assert _compute_lambda_gc(np.asarray(uniform_p)) == pytest.approx(1.0, abs=0.015)
    _save_and_audit(fig3, tmp_path, "qq_dense")


# ---------------------------------------------------------------------------
# Feature #43: PCA & Scree plots (Fignimble-safe multi-axes)
# ---------------------------------------------------------------------------


def test_pca_svd_oracle_ellipses_and_fignimble_subdivision(tmp_path: Path) -> None:
    """PCA computes exact centered SVD variance explained and composes cleanly across Ax, SubFigure, and tuple."""
    X = np.array(
        [
            [10.0, 2.0, 1.0, 0.5],
            [11.0, 2.5, 1.2, 0.4],
            [12.0, 1.8, 0.9, 0.6],
            [10.6, 2.9, 1.1, 0.5],
            [1.0, 10.0, 2.0, 0.5],
            [1.5, 11.2, 2.1, 0.7],
            [0.8, 9.6, 1.9, 0.3],
            [1.3, 10.5, 2.3, 0.6],
        ],
        dtype=float,
    )
    groups = ["Ctrl", "Ctrl", "Ctrl", "Ctrl", "Tx", "Tx", "Tx", "Tx"]
    Xc = X - X.mean(axis=0, keepdims=True)
    s = np.linalg.svd(Xc, compute_uv=False)
    evr = (s ** 2) / float(np.sum(s ** 2))

    # Mode 1: Single placeholder Axes -> subdivided via subgridspec
    fig_a = _new_figure(figsize=(7.5, 3.6))
    ph = fig_a.add_subplot(111)
    meta_a = make_pca_plot(ph, X, groups=groups, show_scree=True, show_ellipses=True)
    assert len(fig_a.axes) == 2
    ax_pca, ax_scree = meta_a["axes"]
    m1 = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", ax_pca.get_xlabel())
    m2 = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", ax_pca.get_ylabel())
    assert m1 is not None and float(m1.group(1)) == pytest.approx(evr[0] * 100.0, abs=0.1)
    assert m2 is not None and float(m2.group(1)) == pytest.approx(evr[1] * 100.0, abs=0.1)
    assert meta_a["centered"] is True and meta_a["scaled"] is False
    assert any(isinstance(p, Ellipse) for p in ax_pca.patches)
    assert len(ax_scree.patches) == len(evr)
    _save_and_audit(fig_a, tmp_path, "pca_subdivide")

    # Mode 2: SubFigure container
    fig_b = _new_figure(figsize=(7.5, 3.6))
    subfig = fig_b.subfigures(1, 1)
    meta_b = make_pca_plot(subfig, X, groups=groups, show_scree=True)
    assert len(subfig.axes) == 2
    assert meta_b["variance_explained_ratio"][0] == pytest.approx(evr[0], abs=1e-9)

    # Mode 3: Explicit (ax_pca, ax_scree) tuple + precomputed PCs
    fig_c = _new_figure(figsize=(7.5, 3.6))
    ax_c1 = fig_c.add_subplot(121)
    ax_c2 = fig_c.add_subplot(122)
    precomp = {
        "PC1": [-2.0, -1.8, -2.2, 2.1, 1.9, 2.0],
        "PC2": [0.4, -0.3, 0.1, -0.5, 0.3, 0.2],
        "group": ["A", "A", "A", "B", "B", "B"],
    }
    meta_c = make_pca_plot((ax_c1, ax_c2), precomp, variance_explained=[0.72, 0.18, 0.10], show_scree=True)
    assert meta_c["precomputed"] is True
    assert "72.0%" in ax_c1.get_xlabel()
    assert "18.0%" in ax_c1.get_ylabel()

    # Standalone scree plot accepts percentage scale too
    fig_s = _new_figure(figsize=(4.0, 3.2))
    ax_s = fig_s.add_subplot(111)
    scree_res = make_scree_plot(ax_s, [60.0, 25.0, 15.0])
    assert scree_res["cumulative_pct"][-1] == pytest.approx(100.0)


# ---------------------------------------------------------------------------
# Feature #44: Mutational Spectrum (SBS96)
# ---------------------------------------------------------------------------


def test_mutational_spectrum_sbs96_canonical_order_and_missing_guard(tmp_path: Path) -> None:
    """SBS96 sorts into canonical 6-class order, supports counts/frequency, and distinguishes missing vs zero."""
    counts = [0 if i == 0 else (20 if "[C>T]G" in ch else 5) for i, ch in enumerate(SBS96_CHANNELS)]
    reversed_map = dict(reversed(list(zip(SBS96_CHANNELS, counts))))

    # Counts mode
    fig_c = _new_figure(figsize=(10.0, 3.2))
    ax_c = fig_c.add_subplot(111)
    meta_c = make_mutational_spectrum(ax_c, reversed_map, mode="counts")
    assert meta_c["missing_channels"] == []
    assert meta_c["zero_channels"] == [SBS96_CHANNELS[0]]
    assert meta_c["total_count"] == pytest.approx(sum(counts))

    bars_c = sorted(
        [p for p in ax_c.patches if isinstance(p, Rectangle) and p.get_height() >= 0 and p.get_width() < 2.0],
        key=lambda p: float(p.get_x()),
    )
    assert len(bars_c) == 96
    assert [float(p.get_height()) for p in bars_c] == pytest.approx(counts)
    joined_txt = " | ".join(_axes_texts(ax_c))
    for cls in SBS96_CLASSES:
        assert cls in joined_txt
    _save_and_audit(fig_c, tmp_path, "sbs96_counts")

    # Frequency mode
    fig_f = _new_figure(figsize=(10.0, 3.2))
    ax_f = fig_f.add_subplot(111)
    meta_f = make_mutational_spectrum(ax_f, reversed_map, mode="frequency")
    assert sum(meta_f["values"]) == pytest.approx(1.0, abs=1e-9)
    assert ax_f.get_ylabel().lower() != ax_c.get_ylabel().lower()
    _save_and_audit(fig_f, tmp_path, "sbs96_freq")

    # Missing channel guard: raises by default, reports explicitly when allow_missing=True
    partial_map = {ch: cnt for ch, cnt in zip(SBS96_CHANNELS[:-1], counts[:-1])}
    fig_m = _new_figure(figsize=(10.0, 3.2))
    ax_m = fig_m.add_subplot(111)
    with pytest.raises(ValueError, match=re.escape(SBS96_CHANNELS[-1])):
        make_mutational_spectrum(ax_m, partial_map)

    meta_allow = make_mutational_spectrum(ax_m, partial_map, allow_missing=True)
    assert meta_allow["missing_channels"] == [SBS96_CHANNELS[-1]]
    assert meta_allow["missing_n"] == 1
    assert meta_allow["warnings"]


# ---------------------------------------------------------------------------
# Feature #46: Enrichment Dot Plot
# ---------------------------------------------------------------------------


def test_enrichment_dotplot_zero_padj_and_validation(tmp_path: Path) -> None:
    """Enrichment dotplot handles padj==0.0 finitely, attaches colorbar + size legend, and rejects invalid inputs."""
    rows = [
        {"term": "Cell cycle checkpoint regulation in mammalian proliferating cells", "ratio": 0.34, "count": 65, "padj": 0.0},
        {"term": "DNA replication", "ratio": 0.30, "count": 50, "padj": 1e-12},
        {"term": "TP53 signaling", "ratio": 0.25, "count": 35, "padj": 4e-8},
        {"term": "Homologous recombination", "ratio": 0.21, "count": 24, "padj": 2e-5},
        {"term": "Apoptosis", "ratio": 0.15, "count": 12, "padj": 3e-3},
        {"term": "Glycolysis", "ratio": 0.09, "count": 6, "padj": 2e-2},
    ]

    fig = _new_figure(figsize=(6.8, 5.0))
    ax = fig.add_subplot(111)
    meta = make_enrichment_dotplot(ax, rows, top_n=6, max_label_chars=36)

    assert meta["plotted_n"] == 6
    assert meta["zero_padj_capped_n"] == 1
    assert any(term.endswith("...") for term in meta["terms"])
    assert len(fig.axes) == 2  # main + colorbar
    assert ax.get_legend() is not None

    sc = ax.collections[0]
    offs = np.asarray(sc.get_offsets(), dtype=float)
    sizes = np.asarray(sc.get_sizes(), dtype=float)
    colors = np.asarray(sc.get_array(), dtype=float)
    assert len(offs) == 6 and np.all(np.isfinite(offs))
    assert np.all(np.isfinite(sizes)) and np.max(sizes) > np.min(sizes)
    assert np.all(np.isfinite(colors))
    cbar_ax = fig.axes[1]
    assert np.all(np.isfinite(cbar_ax.get_ylim())) and np.all(np.isfinite(cbar_ax.get_xlim()))
    _save_and_audit(fig, tmp_path, "enrichment_dotplot")

    # Invalid count / padj guards
    for bad in (
        [{"term": "P1", "ratio": 0.2, "count": 0, "padj": 0.01}],
        [{"term": "P1", "ratio": 0.2, "count": -4, "padj": 0.01}],
        [{"term": "P1", "ratio": 0.2, "count": 10, "padj": -0.01}],
        [{"term": "P1", "ratio": 0.2, "count": 10, "padj": 1.1}],
    ):
        fig_bad = _new_figure()
        with pytest.raises(ValueError):
            make_enrichment_dotplot(fig_bad.add_subplot(111), bad)


# ---------------------------------------------------------------------------
# Feature #47: audit_statistics_contract() in src/scifig/qc.py
# ---------------------------------------------------------------------------


def test_audit_statistics_contract_backward_compatible_empty() -> None:
    """Legacy contracts with empty or absent `statistics` produce zero findings."""
    legacy = new_contract("fig_legacy", purpose="manuscript", claim="Legacy figure.")
    assert legacy["statistics"] == {}
    rep = audit_statistics_contract(legacy)
    assert rep["findings"] == []

    no_key = dict(legacy)
    no_key.pop("statistics")
    assert audit_statistics_contract(no_key)["findings"] == []


def test_audit_statistics_contract_clean_and_all_seven_invariants(tmp_path: Path) -> None:
    """Verify clean pass plus all 7 statistical integrity invariants in audit_statistics_contract()."""
    payload = _sample_stats_payload()
    stats_path = write_stats_result(payload, tmp_path / "stats_r_lmm.json")
    raw_sha = sha256_file(stats_path)
    canon_sha = canonical_stats_sha256(payload)

    clean = new_contract("fig_clean", purpose="manuscript", claim="Clean stats contract.")
    clean["statistics"] = {
        "stats_file": stats_path.name,
        "stats_sha256": raw_sha,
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
    assert audit_statistics_contract(clean, project_root=tmp_path)["findings"] == []

    # Canonical SHA-256 is also accepted without drift
    clean_canon = json.loads(json.dumps(clean))
    clean_canon["statistics"]["stats_sha256"] = canon_sha
    assert audit_statistics_contract(clean_canon, project_root=tmp_path)["findings"] == []

    # Invariant 1: Missing error_bar_type -> warning
    c1 = json.loads(json.dumps(clean))
    c1["statistics"].pop("error_bar_type")
    f1 = audit_statistics_contract(c1, project_root=tmp_path)["findings"]
    assert any(f["severity"] == "warning" and f["code"] == "missing_error_bar_type" for f in f1)

    # Invariant 2: normality_gate_used=True -> warning
    c2 = json.loads(json.dumps(clean))
    c2["statistics"]["normality_gate_used"] = True
    f2 = audit_statistics_contract(c2, project_root=tmp_path)["findings"]
    assert any(f["severity"] == "warning" and f["code"] == "normality_gate_used" for f in f2)

    # Invariant 3: stars in survival / oncology -> error; allowed in experimental
    for ctx in ("survival", "oncology"):
        c3 = json.loads(json.dumps(clean))
        c3["statistics"]["domain_context"] = ctx
        c3["statistics"]["annotation_style"] = "stars"
        f3 = audit_statistics_contract(c3, project_root=tmp_path)["findings"]
        assert any(
            f["severity"] == "error" and f["code"] == "stars_forbidden_in_clinical_context"
            for f in f3
        )
    c3_exp = json.loads(json.dumps(clean))
    c3_exp["statistics"]["domain_context"] = "experimental"
    c3_exp["statistics"]["annotation_style"] = "stars"
    f3_exp = audit_statistics_contract(c3_exp, project_root=tmp_path)["findings"]
    assert not any(f["code"] == "stars_forbidden_in_clinical_context" for f in f3_exp)

    # Invariant 4: Multiple comparisons without correction & missing p_adjusted -> warnings
    c4a = json.loads(json.dumps(clean))
    c4a["statistics"]["multiple_testing_correction"] = None
    f4a = audit_statistics_contract(c4a, project_root=tmp_path)["findings"]
    assert any(
        f["severity"] == "warning" and f["code"] == "missing_multiple_testing_correction"
        for f in f4a
    )

    unadj_payload = json.loads(json.dumps(payload))
    for comp in unadj_payload["comparisons"]:
        comp.pop("p_adjusted", None)
    unadj_path = write_stats_result(unadj_payload, tmp_path / "stats_unadj.json")
    c4b = json.loads(json.dumps(clean))
    c4b["statistics"]["stats_file"] = unadj_path.name
    c4b["statistics"]["stats_sha256"] = sha256_file(unadj_path)
    f4b = audit_statistics_contract(c4b, project_root=tmp_path)["findings"]
    assert any(
        f["severity"] == "warning" and f["code"] == "missing_adjusted_pvalues"
        for f in f4b
    )

    # Invariant 5: Pseudoreplication in biological_and_technical designs -> warning
    c5 = json.loads(json.dumps(clean))
    c5["statistics"]["replicate_structure"] = "biological_and_technical"
    c5["statistics"]["experimental_unit"] = "cell"
    f5 = audit_statistics_contract(c5, project_root=tmp_path)["findings"]
    assert any(f["severity"] == "warning" and f["code"] == "possible_pseudoreplication" for f in f5)

    # Clean biological-level unit in biological_and_technical -> no pseudoreplication warning
    c5_ok = json.loads(json.dumps(clean))
    c5_ok["statistics"]["replicate_structure"] = "biological_and_technical"
    c5_ok["statistics"]["experimental_unit"] = "mouse"
    f5_ok = audit_statistics_contract(c5_ok, project_root=tmp_path)["findings"]
    assert not any(f["code"] == "possible_pseudoreplication" for f in f5_ok)

    # Invariant 6: Missing file, malformed JSON, and SHA drift -> error
    c6_miss = json.loads(json.dumps(clean))
    c6_miss["statistics"]["stats_file"] = "does_not_exist.json"
    f6_miss = audit_statistics_contract(c6_miss, project_root=tmp_path)["findings"]
    assert any(f["severity"] == "error" and f["code"] == "missing_stats_file" for f in f6_miss)

    bad_file = tmp_path / "corrupt.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    c6_bad = json.loads(json.dumps(clean))
    c6_bad["statistics"]["stats_file"] = bad_file.name
    c6_bad["statistics"]["stats_sha256"] = sha256_file(bad_file)
    f6_bad = audit_statistics_contract(c6_bad, project_root=tmp_path)["findings"]
    assert any(f["severity"] == "error" and f["code"] == "invalid_stats_file" for f in f6_bad)

    c6_drift = json.loads(json.dumps(clean))
    c6_drift["statistics"]["stats_sha256"] = "0" * 64
    f6_drift = audit_statistics_contract(c6_drift, project_root=tmp_path)["findings"]
    assert any(f["severity"] == "error" and f["code"] == "stats_sha256_drift" for f in f6_drift)

    # Invariant 7: Unmapped group, fabricated p-value, and undocumented missing_n in genomics
    bad_comp_payload = json.loads(json.dumps(payload))
    bad_comp_payload["comparisons"][0]["group2"] = "GhostGroup"
    bad_comp_payload["comparisons"][0]["p_raw"] = 1.5  # invalid probability
    c7_bad = new_contract("fig_c7_bad", purpose="manuscript", claim="Bad payload test.")
    c7_bad["statistics"] = {
        "error_bar_type": "CI95",
        "multiple_testing_correction": "holm",
        "domain_context": "genomics",
    }
    f7_bad = audit_statistics_contract(c7_bad, project_root=tmp_path, stats_payload=bad_comp_payload)["findings"]
    codes_7 = {f["code"] for f in f7_bad}
    assert "invalid_or_fabricated_pvalue" in codes_7
    assert "unmapped_comparison_group" in codes_7
    assert "missing_denominator_or_missingness_note" in codes_7

    # Providing missing_data_handling resolves the missingness warning
    c7_bad["statistics"]["missing_data_handling"] = "Excluded 3 NA rows explicitly."
    f7_resolved = audit_statistics_contract(c7_bad, project_root=tmp_path, stats_payload=bad_comp_payload)["findings"]
    assert not any(f["code"] == "missing_denominator_or_missingness_note" for f in f7_resolved)

    # Pseudoreplication detected mathematically via n1 > biological_replicates_per_group
    pseudo_payload = _sample_stats_payload()
    pseudo_payload["design"]["replicate_structure"] = "biological_and_technical"
    pseudo_payload["design"]["experimental_unit"] = "mouse"
    pseudo_payload["sample_sizes"]["biological_replicates_per_group"] = {
        "Placebo": 4,
        "LowDose": 4,
        "HighDose": 4,
    }
    # comparisons have n1=29, n2=29 > 4 biological replicates!
    c5_math = new_contract("fig_c5_math", purpose="manuscript", claim="Pseudoreplication math test.")
    c5_math["statistics"] = {
        "error_bar_type": "SD",
        "replicate_structure": "biological_and_technical",
        "experimental_unit": "mouse",
        "multiple_testing_correction": "holm",
    }
    f5_math = audit_statistics_contract(c5_math, project_root=tmp_path, stats_payload=pseudo_payload)["findings"]
    assert any(
        f["severity"] == "warning"
        and f["code"] == "possible_pseudoreplication"
        and f.get("exceeds_biological_n") is True
        for f in f5_math
    )


def test_pca_tidy_rows_scaling_and_sbs96_tidy_rows() -> None:
    """PCA handles tidy feature rows with scale=True; SBS96 handles tidy row records and rejects invalid inputs."""
    tidy_pca = [
        {"sample": "S1", "group": "A", "F1": 10.0, "F2": 2.0, "F3": 1.0},
        {"sample": "S2", "group": "A", "F1": 11.0, "F2": 2.4, "F3": 1.2},
        {"sample": "S3", "group": "B", "F1": 1.0, "F2": 9.5, "F3": 4.0},
        {"sample": "S4", "group": "B", "F1": 1.5, "F2": 10.2, "F3": 4.3},
    ]
    fig = _new_figure()
    ax = fig.add_subplot(111)
    meta = make_pca_plot(ax, tidy_pca, scale=True)
    assert meta["centered"] is True and meta["scaled"] is True
    assert meta["groups"] == ["A", "B"]

    tidy_sbs = [{"channel": ch, "count": 2} for ch in SBS96_CHANNELS]
    fig2 = _new_figure(figsize=(10.0, 3.2))
    ax2 = fig2.add_subplot(111)
    sbs_meta = make_mutational_spectrum(ax2, tidy_sbs, mode="counts")
    assert sbs_meta["total_count"] == pytest.approx(192.0)

    with pytest.raises(ValueError):
        make_mutational_spectrum(ax2, {"INVALID": 5})
    with pytest.raises(ValueError):
        make_mutational_spectrum(ax2, {ch: 0 for ch in SBS96_CHANNELS}, mode="frequency")

