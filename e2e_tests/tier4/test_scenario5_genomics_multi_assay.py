"""Tier 4 Scenario 5 — Multi-Assay Genomics Workflow.

Real-world cancer genomics workflow exercising all 6 genomics fixtures:
1. DESeq2 / edgeR / limma `volcano` & `ma-plot`: exact `evaluable_n == 385`, `na_excluded_n == 15`,
   `zero_padj_capped_n == 3`, `up_n == 22`, `down_n == 18` (no `NA -> 1`, zero `inf`/`NaN`).
2. 10k-SNP GWAS `manhattan` & `qq-plot`: `assert_dense_scatter_rasterized_vector_axes(ax, min_points=5000)`
   on BOTH, exact `lambda_GC` in `[0.90, 1.12]` matching analytical `median(chi2_1)/chi2.ppf(0.5, 1)`
   to `1e-4`, clean vector text in PDF (`audit_pdf`).
3. `pca-variance` + scree: PC1/PC2 `% variance explained` on axis labels matching NumPy SVD oracle
   within `0.1%`, `assert_no_stray_figures`.
4. `mutational-spectrum` SBS96: both `counts` and `frequency` modes, 96 channels across 6 pyrimidine
   classes (`C>A..T>G`), explicit y-axis label difference, and 95-channel missingness detection
   (never silent zero-fill).
5. `enrichment-dotplot`: includes `padj == 0.0` pathway -> finite color scaling, size legend,
   colorbar, clean PDF/SVG audit.
6. VAF & coverage reuse: render through existing generic `distribution-histogram` and
   `distribution-violin` templates -> clean PDF/SVG QC.
"""

from __future__ import annotations

import csv
import math
import re
from pathlib import Path
from typing import Any

import pytest

from e2e_tests.helpers import (
    assert_dense_scatter_rasterized_vector_axes,
    assert_no_plt_figure_calls,
    assert_no_stray_figures,
    assert_qc_clean,
    assert_valid_pdf,
    assert_valid_svg,
    call_with_supported_kwargs,
    extract_axes_texts,
    extract_pdf_text,
    first_not_none,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier4]


def _read_tsv_rows(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        for raw in csv.DictReader(fh, delimiter="\t"):
            parsed: dict[str, Any] = {}
            for k, v in raw.items():
                if v in ("", "NA", "NaN", "nan", "None"):
                    parsed[k] = None
                else:
                    try:
                        parsed[k] = float(v)
                    except ValueError:
                        parsed[k] = v
            rows.append(parsed)
    return rows


def test_scenario5_deseq2_edger_limma_volcano_and_ma(
    genomics_de_tables: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Scenario 5A: DESeq2/edgeR/limma volcano & MA preserve exact NA exclusion and padj==0 capping."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.plots import make_ma_plot, make_volcano_plot
    from scifig.style import FigureStyle, apply_publication_style
    from scifig.template_plots import render_template

    apply_publication_style(FigureStyle(font_size=8.5), domain_profile="biomedical")
    deseq_rows = _read_tsv_rows(genomics_de_tables["deseq2_tsv"])
    assert len(deseq_rows) == genomics_de_tables["total_n"] == 400

    # 1. Volcano plot direct primitive check
    fig_v, ax_v = plt.subplots(figsize=(6.0, 4.6))
    with assert_no_plt_figure_calls():
        meta_v = assert_no_stray_figures(
            call_with_supported_kwargs,
            make_volcano_plot,
            ax_v,
            deseq_rows,
            preset="deseq2",
            top_n=6,
        )
    assert isinstance(meta_v, dict), f"make_volcano_plot must return metadata dict, got {type(meta_v)}"
    assert int(meta_v["evaluable_n"]) == genomics_de_tables["evaluable_n"] == 385
    assert int(meta_v["na_excluded_n"]) == genomics_de_tables["na_excluded_n"] == 15
    assert int(meta_v["zero_padj_capped_n"]) == genomics_de_tables["zero_padj_capped_n"] == 3
    up_n = first_not_none(meta_v.get("up_n"), meta_v.get("upregulated_n"))
    down_n = first_not_none(meta_v.get("down_n"), meta_v.get("downregulated_n"))
    assert int(up_n) == genomics_de_tables["up_n"] == 22, f"Expected up_n==22, got {meta_v!r}"
    assert int(down_n) == genomics_de_tables["down_n"] == 18, f"Expected down_n==18, got {meta_v!r}"

    v_colls = [c for c in ax_v.collections if hasattr(c, "get_offsets") and len(c.get_offsets()) > 0]
    assert v_colls, "Volcano plot missing scatter collections"
    v_offs = np.vstack([c.get_offsets() for c in v_colls])
    assert len(v_offs) == 385, f"Volcano must plot strictly 385 evaluable genes (15 NA excluded), got {len(v_offs)}"
    assert np.all(np.isfinite(v_offs)), "Volcano plot produced non-finite coordinates (uncapped padj==0.0!)"

    # 2. MA plot direct primitive check
    fig_m, ax_m = plt.subplots(figsize=(6.0, 4.4))
    with assert_no_plt_figure_calls():
        meta_m = assert_no_stray_figures(
            call_with_supported_kwargs,
            make_ma_plot,
            ax_m,
            deseq_rows,
            preset="deseq2",
        )
    m_colls = [c for c in ax_m.collections if hasattr(c, "get_offsets") and len(c.get_offsets()) > 0]
    assert m_colls, "MA plot missing scatter collections"
    m_offs = np.vstack([c.get_offsets() for c in m_colls])
    assert len(m_offs) == 385, f"MA plot must plot strictly 385 evaluable genes, got {len(m_offs)}"
    assert np.all(np.isfinite(m_offs)), "MA plot produced non-finite coordinates!"
    h_ys = [
        float(ln.get_ydata()[0])
        for ln in ax_m.lines
        if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
    ]
    assert any(abs(y - 0.0) < 1e-6 for y in h_ys), f"MA plot missing y=0 reference line: {h_ys}"
    assert isinstance(meta_m, dict), f"make_ma_plot must return metadata dict, got {type(meta_m)}"
    ma_na = first_not_none(meta_m.get("na_excluded_n"), meta_m.get("missing_n"), meta_m.get("excluded_n"))
    ma_eval = first_not_none(meta_m.get("evaluable_n"), meta_m.get("plotted_n"))
    assert ma_na is not None and int(ma_na) == genomics_de_tables["na_excluded_n"] == 15, (
        f"make_ma_plot metadata missing/wrong na_excluded_n==15: {meta_m!r}"
    )
    assert ma_eval is not None and int(ma_eval) == genomics_de_tables["evaluable_n"] == 385, (
        f"make_ma_plot metadata missing/wrong evaluable_n==385: {meta_m!r}"
    )

    # 3. Templates across DESeq2, edgeR, and limma presets (PDF + SVG + QC)
    for tid, tsv_path, preset in (
        ("volcano", genomics_de_tables["deseq2_tsv"], "deseq2"),
        ("volcano", genomics_de_tables["edger_tsv"], "edger"),
        ("volcano", genomics_de_tables["limma_tsv"], "limma"),
        ("ma-plot", genomics_de_tables["deseq2_tsv"], "deseq2"),
        ("ma-plot", genomics_de_tables["edger_tsv"], "edger"),
        ("ma-plot", genomics_de_tables["limma_tsv"], "limma"),
    ):
        out_pdf = tmp_path / f"{tid}_{preset}.pdf"
        out_svg = tmp_path / f"{tid}_{preset}.svg"
        opts = {"preset": preset, "domain_profile": "biomedical"}
        render_template(tid, tsv_path, out_pdf, options=opts)
        render_template(tid, tsv_path, out_svg, options=opts)
        assert_valid_pdf(out_pdf)
        assert_valid_svg(out_svg)
        assert_qc_clean(out_pdf, allow_warnings=True)
        assert_qc_clean(out_svg, allow_warnings=True)


def test_scenario5_gwas_10k_manhattan_and_qq_rasterized_lambda_gc(
    gwas_10k_data: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Scenario 5B: 10k-SNP GWAS Manhattan & QQ rasterize clouds, keep vector axes/text, exact lambda_GC."""
    import matplotlib.pyplot as plt
    import numpy as np
    from scipy.stats import chi2

    from scifig import qc
    from scifig.plots import make_manhattan_plot, make_qq_plot
    from scifig.style import FigureStyle, apply_publication_style
    from scifig.template_plots import render_template

    apply_publication_style(FigureStyle(font_size=8.5), domain_profile="biomedical")
    gwas_rows = _read_tsv_rows(gwas_10k_data["tsv"])
    assert len(gwas_rows) == gwas_10k_data["total_n"]

    # Independent analytical lambda_GC = median(chi2_1) / chi2.ppf(0.5, 1)
    evaluable_p = [
        max(float(r["p"]), 1e-300)
        for r in gwas_rows
        if r["p"] is not None and math.isfinite(float(r["p"]))
    ]
    assert len(evaluable_p) == gwas_10k_data["evaluable_n"]
    chi2_obs = chi2.isf(np.asarray(evaluable_p, dtype=float), df=1)
    expected_lambda_gc = float(np.median(chi2_obs) / chi2.ppf(0.5, df=1))
    assert 0.90 <= expected_lambda_gc <= 1.12

    # 1. Manhattan plot (>5000 points rasterized, vector axes/lines/text)
    fig_man, ax_man = plt.subplots(figsize=(8.0, 3.8))
    with assert_no_plt_figure_calls():
        meta_man = assert_no_stray_figures(
            call_with_supported_kwargs,
            make_manhattan_plot,
            ax_man,
            gwas_rows,
        )
    assert_dense_scatter_rasterized_vector_axes(ax_man, min_points=5000)

    man_colls = [c for c in ax_man.collections if hasattr(c, "get_offsets") and len(c.get_offsets()) > 0]
    man_offs = np.vstack([c.get_offsets() for c in man_colls])
    assert len(man_offs) == gwas_10k_data["evaluable_n"]
    assert np.all(np.isfinite(man_offs)), "Manhattan coordinates contain non-finite values!"
    assert isinstance(meta_man, dict), f"make_manhattan_plot must return metadata dict, got {type(meta_man)}"
    man_na = first_not_none(meta_man.get("na_excluded_n"), meta_man.get("missing_n"), meta_man.get("excluded_n"))
    man_zero = first_not_none(
        meta_man.get("zero_p_capped_n"),
        meta_man.get("zero_padj_capped_n"),
        meta_man.get("capped_zero_p_n"),
    )
    assert man_na is not None and int(man_na) == gwas_10k_data["na_excluded_n"] == 10, (
        f"make_manhattan_plot metadata missing/wrong na_excluded_n==10: {meta_man!r}"
    )
    assert man_zero is not None and int(man_zero) == gwas_10k_data["zero_p_capped_n"] == 2, (
        f"make_manhattan_plot metadata missing/wrong zero_p_capped_n==2: {meta_man!r}"
    )

    h_ys = [
        float(ln.get_ydata()[0])
        for ln in ax_man.lines
        if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
    ]
    assert any(abs(y - (-math.log10(5e-8))) < 0.05 for y in h_ys), f"Missing 5e-8 line in {h_ys}"
    assert any(abs(y - (-math.log10(1e-5))) < 0.05 for y in h_ys), f"Missing 1e-5 line in {h_ys}"

    # 2. QQ plot (>5000 points rasterized, vector axes/text, exact lambda_GC to 1e-4)
    raw_p_list = [r["p"] for r in gwas_rows]
    fig_qq, ax_qq = plt.subplots(figsize=(4.6, 4.6))
    with assert_no_plt_figure_calls():
        meta_qq = assert_no_stray_figures(
            call_with_supported_kwargs,
            make_qq_plot,
            ax_qq,
            raw_p_list,
        )
    assert_dense_scatter_rasterized_vector_axes(ax_qq, min_points=5000)
    assert isinstance(meta_qq, dict) and meta_qq.get("lambda_gc") is not None
    lambda_gc = float(meta_qq["lambda_gc"])
    assert 0.90 <= lambda_gc <= 1.12, f"lambda_GC {lambda_gc} outside [0.90, 1.12]"
    assert lambda_gc == pytest.approx(expected_lambda_gc, abs=1e-4), (
        f"QQ lambda_GC {lambda_gc:.6f} != analytical oracle {expected_lambda_gc:.6f}"
    )

    qq_ax_txt = " | ".join(extract_axes_texts(ax_qq)).lower()
    assert "lambda" in qq_ax_txt or "λ" in qq_ax_txt

    # 3. Rendered PDF + SVG & clean vector text audit
    man_pdf, man_svg = tmp_path / "gwas_manhattan.pdf", tmp_path / "gwas_manhattan.svg"
    qq_pdf, qq_svg = tmp_path / "gwas_qq.pdf", tmp_path / "gwas_qq.svg"
    render_template("manhattan", gwas_10k_data["tsv"], man_pdf, options={"domain_profile": "biomedical"})
    render_template("manhattan", gwas_10k_data["tsv"], man_svg, options={"domain_profile": "biomedical"})
    render_template("qq-plot", gwas_10k_data["tsv"], qq_pdf, options={"domain_profile": "biomedical"})
    render_template("qq-plot", gwas_10k_data["tsv"], qq_svg, options={"domain_profile": "biomedical"})

    for pdf_p, svg_p in ((man_pdf, man_svg), (qq_pdf, qq_svg)):
        assert_valid_pdf(pdf_p)
        assert_valid_svg(svg_p)
        report = assert_qc_clean(pdf_p, allow_warnings=True)
        assert_qc_clean(svg_p, allow_warnings=True)
        assert int(report.get("extractable_text_chars", 0)) > 0, (
            f"Rasterized GWAS scatter must preserve extractable vector text in {pdf_p}: {report!r}"
        )

    qq_pdf_txt = extract_pdf_text(qq_pdf).lower()
    assert "lambda" in qq_pdf_txt or "λ" in qq_pdf_txt, f"QQ PDF missing lambda_GC annotation: {qq_pdf_txt!r}"
    # Confirm audit_pdf directly reports zero errors
    assert not [f for f in qc.audit_pdf(qq_pdf)["findings"] if f["severity"] == "error"]


def test_scenario5_pca_sbs96_enrichment_and_vaf_coverage_reuse(
    pca_matrix_data: dict[str, Any],
    sbs96_spectrum_data: dict[str, Any],
    enrichment_table: dict[str, Any],
    vaf_coverage_data: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Scenario 5C: PCA+scree SVD oracle, SBS96 counts/freq/missing, enrichment padj==0, VAF/coverage reuse."""
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.patches import Rectangle

    from scifig.plots import (
        make_enrichment_dotplot,
        make_mutational_spectrum,
        make_pca_plot,
    )
    from scifig.style import FigureStyle, apply_publication_style
    from scifig.template_plots import render_template

    apply_publication_style(FigureStyle(font_size=8.5), domain_profile="biomedical")

    # ------------------------------------------------------------------
    # 1. PCA + Scree matching NumPy SVD oracle within 0.1%
    # ------------------------------------------------------------------
    evr = pca_matrix_data["explained_variance_ratio"]
    expected_pc1_pct = float(evr[0]) * 100.0
    expected_pc2_pct = float(evr[1]) * 100.0
    assert expected_pc1_pct + expected_pc2_pct > 65.0

    fig_pca, (ax_pca, ax_scree) = plt.subplots(1, 2, figsize=(7.6, 3.8))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_pca_plot,
            (ax_pca, ax_scree),
            pca_matrix_data["matrix"],
            groups=pca_matrix_data["groups"],
            show_scree=True,
        )
    m_pc1 = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", ax_pca.get_xlabel())
    m_pc2 = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", ax_pca.get_ylabel())
    assert m_pc1 is not None, f"PC1 axis label missing '% variance explained': {ax_pca.get_xlabel()!r}"
    assert m_pc2 is not None, f"PC2 axis label missing '% variance explained': {ax_pca.get_ylabel()!r}"
    assert float(m_pc1.group(1)) == pytest.approx(expected_pc1_pct, abs=0.1)
    assert float(m_pc2.group(1)) == pytest.approx(expected_pc2_pct, abs=0.1)
    assert len(ax_scree.patches) > 0 or len(ax_scree.lines) > 0

    pca_pdf, pca_svg = tmp_path / "pca.pdf", tmp_path / "pca.svg"
    render_template("pca-variance", pca_matrix_data["raw_tsv"], pca_pdf, options={"domain_profile": "biomedical"})
    render_template("pca-variance", pca_matrix_data["raw_tsv"], pca_svg, options={"domain_profile": "biomedical"})
    assert_valid_pdf(pca_pdf)
    assert_valid_svg(pca_svg)
    assert_qc_clean(pca_pdf, allow_warnings=True)
    assert_qc_clean(pca_svg, allow_warnings=True)

    # ------------------------------------------------------------------
    # 2. SBS96 Mutational Spectrum (counts, frequency, and 95-channel missingness guard)
    # ------------------------------------------------------------------
    channels = sbs96_spectrum_data["channels"]
    counts = sbs96_spectrum_data["counts"]
    channel_map = dict(zip(channels, counts))

    fig_c, ax_c = plt.subplots(figsize=(10.0, 3.2))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_mutational_spectrum,
            ax_c,
            channel_map,
            alias_kwargs={("mode", "y_mode"): "counts", ("normalize",): False},
        )
    bars_c = sorted(
        [p for p in ax_c.patches if isinstance(p, Rectangle) and p.get_height() >= 0 and p.get_width() < 2.0],
        key=lambda p: float(p.get_x()),
    )
    heights_c = [float(p.get_height()) for p in bars_c]
    assert len(heights_c) == 96
    assert sum(heights_c) == pytest.approx(1000.0, abs=1e-6)
    assert heights_c == pytest.approx(counts, abs=1e-6)
    texts_c = " | ".join(extract_axes_texts(ax_c))
    for cls in ("C>A", "C>G", "C>T", "T>A", "T>C", "T>G"):
        assert cls in texts_c, f"Missing pyrimidine substitution class {cls!r}"

    fig_f, ax_f = plt.subplots(figsize=(10.0, 3.2))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_mutational_spectrum,
            ax_f,
            channel_map,
            alias_kwargs={("mode", "y_mode"): "frequency", ("normalize",): True},
        )
    bars_f = sorted(
        [p for p in ax_f.patches if isinstance(p, Rectangle) and p.get_height() >= 0 and p.get_width() < 2.0],
        key=lambda p: float(p.get_x()),
    )
    heights_f = [float(p.get_height()) for p in bars_f]
    assert len(heights_f) == 96
    assert sum(heights_f) == pytest.approx(1.0, abs=1e-5)
    assert ax_f.get_ylabel().strip().lower() != ax_c.get_ylabel().strip().lower(), (
        f"Counts and frequency SBS96 modes must have distinct y-axis labels: "
        f"counts={ax_c.get_ylabel()!r}, freq={ax_f.get_ylabel()!r}"
    )

    # 95-channel missingness guard (NEVER silently zero-fill without error or explicit flag)
    partial_map = {ch: cnt for ch, cnt in zip(channels[:-1], counts[:-1])}
    missing_ch = sbs96_spectrum_data["missing_channel"]
    fig_miss, ax_miss = plt.subplots(figsize=(10.0, 3.2))
    flagged_missing = False
    try:
        meta_miss = call_with_supported_kwargs(
            make_mutational_spectrum,
            ax_miss,
            partial_map,
            alias_kwargs={("mode", "y_mode"): "counts", ("normalize",): False},
        )
    except ValueError as exc:
        assert missing_ch in str(exc) or "missing" in str(exc).lower() or "96" in str(exc)
        flagged_missing = True
    else:
        # If not raising ValueError, must explicitly report missing channel(s) in metadata/warnings
        if isinstance(meta_miss, dict):
            missing_reported = first_not_none(
                meta_miss.get("missing_channels"),
                meta_miss.get("missing_n"),
                meta_miss.get("warnings"),
            )
            if missing_reported:
                blob = str(missing_reported)
                if missing_ch in blob or "1" in blob or "missing" in blob.lower():
                    flagged_missing = True
    assert flagged_missing, (
        f"95-channel SBS96 input missing {missing_ch!r} was silently zero-filled without raising "
        "ValueError or explicitly reporting missing_channels!"
    )

    sbs_pdf, sbs_svg = tmp_path / "sbs96.pdf", tmp_path / "sbs96.svg"
    render_template("mutational-spectrum", sbs96_spectrum_data["full_tsv"], sbs_pdf, options={"domain_profile": "biomedical"})
    render_template("mutational-spectrum", sbs96_spectrum_data["full_tsv"], sbs_svg, options={"domain_profile": "biomedical"})
    assert_valid_pdf(sbs_pdf)
    assert_valid_svg(sbs_svg)
    assert_qc_clean(sbs_pdf, allow_warnings=True)
    assert_qc_clean(sbs_svg, allow_warnings=True)

    # ------------------------------------------------------------------
    # 3. Enrichment Dot Plot (includes padj == 0.0 pathway)
    # ------------------------------------------------------------------
    n_pathways = len(enrichment_table["rows"])
    fig_enr, ax_enr = plt.subplots(figsize=(6.8, 5.6))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_enrichment_dotplot,
            ax_enr,
            enrichment_table["rows"],
            alias_kwargs={("top_n", "max_terms", "n_top"): n_pathways},
        )
    assert len(fig_enr.axes) >= 2, "Enrichment dotplot must attach a colorbar axes"
    assert ax_enr.get_legend() is not None or len(fig_enr.legends) >= 1, (
        "Enrichment dotplot must include a gene-count size legend"
    )
    sc_colls = [c for c in ax_enr.collections if hasattr(c, "get_sizes") and len(c.get_sizes()) >= 5]
    assert sc_colls
    sc = sc_colls[0]
    offs = np.asarray(sc.get_offsets(), dtype=float)
    assert len(offs) == n_pathways and np.all(np.isfinite(offs))
    sizes = np.asarray(sc.get_sizes(), dtype=float)
    assert len(sizes) == n_pathways and np.all(np.isfinite(sizes)) and np.max(sizes) > np.min(sizes)
    c_arr = sc.get_array()
    if c_arr is not None and len(c_arr) > 0:
        assert np.all(np.isfinite(np.asarray(c_arr, dtype=float)))
    else:
        assert np.all(np.isfinite(np.asarray(sc.get_facecolors(), dtype=float)))
    cbar_ax = fig_enr.axes[1]
    assert np.all(np.isfinite(cbar_ax.get_ylim())) and np.all(np.isfinite(cbar_ax.get_xlim()))

    enr_pdf, enr_svg = tmp_path / "enrichment.pdf", tmp_path / "enrichment.svg"
    render_template("enrichment-dotplot", enrichment_table["tsv"], enr_pdf, options={"domain_profile": "biomedical"})
    render_template("enrichment-dotplot", enrichment_table["tsv"], enr_svg, options={"domain_profile": "biomedical"})
    assert_valid_pdf(enr_pdf)
    assert_valid_svg(enr_svg)
    assert_qc_clean(enr_pdf, allow_warnings=True)
    assert_qc_clean(enr_svg, allow_warnings=True)

    # ------------------------------------------------------------------
    # 4. VAF & Coverage Generic Template Reuse
    # ------------------------------------------------------------------
    for tid, tsv_path, stem in (
        ("distribution-histogram", vaf_coverage_data["vaf_tsv"], "vaf_hist"),
        ("distribution-violin", vaf_coverage_data["coverage_tsv"], "coverage_violin"),
    ):
        out_pdf = tmp_path / f"{stem}.pdf"
        out_svg = tmp_path / f"{stem}.svg"
        render_template(tid, tsv_path, out_pdf, options={"domain_profile": "biomedical"})
        render_template(tid, tsv_path, out_svg, options={"domain_profile": "biomedical"})
        assert_valid_pdf(out_pdf)
        assert_valid_svg(out_svg)
        assert_qc_clean(out_pdf, allow_warnings=True)
        assert_qc_clean(out_svg, allow_warnings=True)
