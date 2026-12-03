"""Fignimble transcriptomics & pathway panels: DESeq2 Volcano, multi-omic PCA, enrichment."""

from __future__ import annotations

import numpy as np
from scipy.stats import norm

from scifig.plots import make_enrichment_dotplot, make_pca_plot, make_volcano_plot
from scifig.stats import adjust_pvalues
from style import BRICK, INK, NAVY, SLATE, TEAL


def draw_volcano(fig) -> None:
    """DESeq2 differential expression volcano plot with BH FDR and italic callouts."""
    ax = fig.add_subplot()
    rng = np.random.default_rng(42)
    n_bg = 1500
    se_bg = rng.lognormal(mean=-1.68, sigma=0.30, size=n_bg)
    is_reg = rng.random(n_bg) < 0.16
    true_lfc = np.where(
        is_reg,
        rng.choice([-1.0, 1.0], size=n_bg) * rng.normal(1.25, 0.55, size=n_bg),
        rng.normal(0.0, 0.24, size=n_bg),
    )
    obs_lfc = true_lfc + rng.normal(0.0, se_bg)
    z_scores = np.where(
        is_reg,
        np.abs(obs_lfc) / np.maximum(se_bg * 0.72, 0.12),
        np.abs(rng.normal(0.0, 0.85, size=n_bg)),
    )
    raw_p = 2.0 * norm.sf(z_scores)

    curated_hits = [
        ("BRCA2", -3.10, 2.5e-11, (-3.85, 11.4), "left"),
        ("RAD51C", -2.50, 7.0e-9, (-3.85, 8.8), "left"),
        ("DUSP6", -1.90, 9.5e-7, (-3.45, 6.2), "left"),
        ("CDKN1A", 2.95, 4.5e-10, (3.85, 10.6), "right"),
        ("GADD45A", 2.25, 1.8e-7, (3.75, 7.7), "right"),
        ("CXCL10", 1.72, 3.2e-5, (3.65, 5.2), "right"),
    ]
    all_p = np.concatenate([raw_p, np.array([h[2] for h in curated_hits])])
    padj_all = adjust_pvalues(all_p.tolist(), method="fdr_bh")["p_adjusted"]

    volcano_rows = [
        {"gene": f"G_{i}", "log2FoldChange": float(obs_lfc[i]), "padj": float(padj_all[i])}
        for i in range(n_bg)
    ]
    for k, (gname, lfc, _rp, _xy, _ha) in enumerate(curated_hits):
        volcano_rows.append({"gene": gname, "log2FoldChange": lfc, "padj": float(padj_all[n_bg + k])})

    v_meta = make_volcano_plot(
        ax,
        volcano_rows,
        preset="deseq2",
        fc_threshold=1.0,
        alpha=0.05,
        top_n=0,
        highlight_genes=[],
        colors={"down": NAVY, "up": BRICK, "ns": "#CBD5E1"},
        point_size=7.0,
        alpha_points=0.70,
        xlabel="log2 FC (HRD / WT)",
        ylabel="-log10(FDR)",
        show_legend=False,
        show_counts_note=False,
    )
    ax.set_xlim(-4.2, 4.2)
    ax.set_ylim(-0.25, 13.0)
    for gname, lfc, _rp, (tx, ty), ha in curated_hits:
        row_hit = next(r for r in volcano_rows if r["gene"] == gname)
        yp = -np.log10(max(float(row_hit["padj"]), 1e-300))
        ax.scatter([lfc], [yp], s=14.0, color=NAVY if lfc < 0 else BRICK, edgecolor=INK, linewidth=0.45, zorder=5)
        ax.annotate(
            gname,
            xy=(lfc, yp),
            xytext=(tx, ty),
            fontsize=6.2,
            fontstyle="italic",
            color=INK,
            ha=ha,
            va="center",
            arrowprops={"arrowstyle": "-", "lw": 0.48, "color": SLATE, "shrinkA": 0, "shrinkB": 2.0},
            zorder=6,
        )
    ax.text(0.03, 0.97, f"Down: {v_meta['down_n']}", transform=ax.transAxes, ha="left", va="top", fontsize=6.4, fontweight="bold", color=NAVY)
    ax.text(0.97, 0.97, f"Up: {v_meta['up_n']}", transform=ax.transAxes, ha="right", va="top", fontsize=6.4, fontweight="bold", color=BRICK)


def draw_pca(fig) -> None:
    """Multi-omic transcriptomic PCA with 95% confidence ellipses."""
    ax = fig.add_subplot()
    rng = np.random.default_rng(19)
    specs = [
        ("HRD / SBS3", 18, np.array([-2.3, 1.3, 0.3, 0.2, 0.0, 0.0]), BRICK),
        ("MAPK-act.", 18, np.array([2.2, 1.2, -0.4, 0.1, 0.2, 0.0]), TEAL),
        ("Euploid WT", 16, np.array([1.2, -2.3, 0.2, -0.2, -0.2, 0.1]), SLATE),
    ]
    rows_x = []
    groups = []
    for name, n_s, center, _col in specs:
        pts = center + rng.normal(0.0, 0.72, size=(n_s, 6))
        rows_x.append(pts)
        groups.extend([name] * n_s)
    matrix = np.vstack(rows_x)

    make_pca_plot(
        ax,
        matrix,
        groups=groups,
        show_scree=False,
        show_ellipses=True,
        colors=[BRICK, TEAL, SLATE],
        point_size=22.0,
        alpha_points=0.88,
    )
    leg = ax.legend(frameon=True, facecolor="white", edgecolor="none", framealpha=0.88, loc="lower left", fontsize=6.0, handletextpad=0.3)
    leg.set_zorder(7)


def draw_enrichment(fig) -> None:
    """Reactome/GO pathway enrichment dot plot with FDR colorbar and size legend."""
    fig.set_layout_engine(None)
    ax = fig.add_axes([0.46, 0.18, 0.37, 0.77])
    pathways = [
        {"term": "Homologous recomb.", "gene_ratio": 0.42, "count": 28, "padj": 1.2e-9},
        {"term": "Replication fork repair", "gene_ratio": 0.36, "count": 24, "padj": 8.4e-8},
        {"term": "G2/M damage checkpoint", "gene_ratio": 0.31, "count": 19, "padj": 1.6e-6},
        {"term": "p53 signaling network", "gene_ratio": 0.28, "count": 21, "padj": 9.2e-6},
        {"term": "Type I IFN response", "gene_ratio": 0.24, "count": 15, "padj": 4.8e-5},
        {"term": "MAPK / ERK cascade", "gene_ratio": 0.18, "count": 11, "padj": 4.2e-4},
    ]
    make_enrichment_dotplot(
        ax,
        pathways,
        top_n=6,
        cmap="YlGnBu",
        size_range=(18.0, 115.0),
        max_label_chars=28,
        xlabel="Gene ratio",
        colorbar_label="-log10(FDR)",
    )
    ax.set_xlim(0.14, 0.47)
    ax.set_ylim(-0.75, 5.65)
    ax.tick_params(axis="y", labelsize=6.0)
    # Tighten colorbar and size legend font sizes to fit inside 69x48 mm panel
    if len(fig.axes) > 1:
        cax = fig.axes[1]
        cax.tick_params(labelsize=5.8)
        cax.yaxis.label.set_size(6.4)
    leg = ax.get_legend()
    if leg:
        leg.get_title().set_fontsize(6.0)
        for txt in leg.get_texts():
            txt.set_fontsize(5.8)
