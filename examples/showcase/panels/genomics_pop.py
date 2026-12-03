"""Fignimble genomics panels: GWAS Manhattan (rasterized cloud), QQ, and COSMIC SBS96 spectrum."""

from __future__ import annotations

import numpy as np

from scifig.plots import (
    make_manhattan_plot,
    make_mutational_spectrum,
    make_qq_plot,
)
from scifig.plots.genomics import SBS96_BASES, SBS96_CHANNELS
from style import BRICK, INK, NAVY, SLATE, STEEL, TEAL


def _simulate_gwas(seed: int = 42):
    rng = np.random.default_rng(seed)
    chr_weights = np.array(
        [10, 9.8, 8.2, 7.6, 7.2, 6.8, 6.4, 6.0, 5.5, 5.4, 5.4, 5.3, 4.6, 4.3, 4.1, 3.8, 3.6, 3.4, 2.7, 2.8, 2.2, 2.3]
    )
    chr_counts = np.maximum(np.round(chr_weights / chr_weights.sum() * 8500).astype(int), 110)

    chr_list: list[str] = []
    pos_list: list[float] = []
    p_list: list[float] = []
    snp_list: list[str] = []

    peaks = {
        9: (0.48, 8.4, "CDKN2A"),
        13: (0.52, 10.6, "BRCA2"),
        17: (0.64, 9.7, "RAD51C"),
        15: (0.45, 7.9, "TP53BP1"),
    }

    for chrom in range(1, 23):
        n_c = int(chr_counts[chrom - 1])
        pos = np.sort(rng.uniform(1e6, chr_weights[chrom - 1] * 2.5e7, size=n_c))
        # Uniform null with subtle realistic LD peak around selected loci
        pvals = rng.uniform(1e-4, 1.0, size=n_c) ** 1.02
        if chrom in peaks:
            frac, peak_logp, gene_lbl = peaks[chrom]
            center = pos[int(frac * n_c)]
            bw = 1.6e6
            dist = np.abs(pos - center) / bw
            in_peak = dist < 3.0
            for idx in np.flatnonzero(in_peak):
                boost = peak_logp * np.exp(-0.55 * (dist[idx] ** 2)) + rng.uniform(0.0, 1.1)
                pvals[idx] = min(pvals[idx], 10.0 ** (-max(boost, 1.0)))
            lead_idx = int(np.argmin(pvals))
            names = [""] * n_c
            names[lead_idx] = gene_lbl
        else:
            names = [""] * n_c

        chr_list.extend([str(chrom)] * n_c)
        pos_list.extend(pos.tolist())
        p_list.extend(np.clip(pvals, 1e-13, 1.0).tolist())
        snp_list.extend(names)

    return {"chromosome": chr_list, "position": pos_list, "pvalue": p_list, "snp": snp_list}


def draw_manhattan(fig) -> None:
    """GWAS Manhattan plot across 8,500 SNPs (>5,000 threshold rasterized cleanly)."""
    ax = fig.add_subplot()
    gwas = _simulate_gwas(42)
    make_manhattan_plot(
        ax,
        gwas,
        colors=[NAVY, STEEL],
        highlight_color=BRICK,
        point_size=4.5,
        alpha_points=0.78,
        rasterize_threshold=5000,
        top_n=0,
        xlabel="Chromosome",
        ylabel="-log10(p)",
    )
    ticks = ax.get_xticks()
    keep = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 21}
    ax.set_xticks(ticks)
    ax.set_xticklabels([str(i + 1) if i in keep else "" for i in range(len(ticks))], fontsize=5.8)

    # Annotate exact peak coordinates via data lookups
    pvals = np.asarray(gwas["pvalue"])
    snps = gwas["snp"]
    # Reconstruct plotted genome-wide significant points from the highlighted collection (zorder 4)
    offsets = {
        "CDKN2A": (-14.0, 6.0, "right"),
        "BRCA2": (-10.0, 4.0, "right"),
        "TP53BP1": (0.0, 11.0, "center"),
        "RAD51C": (12.0, 4.0, "left"),
    }
    sig_pts = ax.collections[1].get_offsets() if len(ax.collections) > 1 else np.empty((0, 2))
    labeled = []
    for i, s in enumerate(snps):
        if s:
            labeled.append((s, -np.log10(pvals[i])))
    for name, target_y in labeled:
        if len(sig_pts) == 0:
            continue
        best = int(np.argmin(np.abs(sig_pts[:, 1] - target_y)))
        sx, sy = float(sig_pts[best, 0]), float(sig_pts[best, 1])
        dx, dy, ha = offsets[name]
        ax.annotate(
            name,
            xy=(sx, sy),
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=6.2,
            fontstyle="italic",
            color=INK,
            ha=ha,
            va="center",
            arrowprops={"arrowstyle": "-", "lw": 0.5, "color": SLATE, "shrinkA": 0, "shrinkB": 2.0},
            zorder=6,
        )
    ax.set_ylim(0.0, 13.8)
    ax.text(
        0.985,
        0.95,
        "8,500 SNPs",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=6.2,
        color=SLATE,
    )


def draw_qq(fig) -> None:
    """Paired GWAS Quantile-Quantile plot with 95% order-statistic band and lambda_GC."""
    ax = fig.add_subplot()
    gwas = _simulate_gwas(42)
    meta = make_qq_plot(
        ax,
        gwas["pvalue"],
        show_lambda_gc=False,
        show_ci=True,
        rasterize_threshold=5000,
        color=NAVY,
        ci_color="#CBD5E1",
        point_size=6.5,
        alpha_points=0.82,
        xlabel="Expected -log10(p)",
        ylabel="Observed -log10(p)",
    )
    ax.text(
        0.07,
        0.93,
        f"\u03bbGC = {meta['lambda_gc']:.3f}",
        transform=ax.transAxes,
        ha="left",
        va="top",
        fontsize=6.6,
        fontweight="bold",
        color=INK,
    )
    ax.set_ylim(0.0, 13.8)


def draw_sbs96(fig) -> None:
    """96-channel COSMIC SBS3/HRD somatic trinucleotide mutational spectrum."""
    fig.set_layout_engine(None)
    ax = fig.add_axes([0.24, 0.21, 0.74, 0.63])
    rng = np.random.default_rng(7)
    counts: dict[str, float] = {}
    for ch in SBS96_CHANNELS:
        sub = ch[2:5]
        ctx_cpg = ch.endswith("]G") and sub == "C>T"
        if sub == "C>A":
            base = 42.0 + 18.0 * (ch[0] in ("T", "C"))
        elif sub == "C>G":
            base = 34.0 + 26.0 * (ch[0] == "T" and ch[-1] in ("A", "T"))
        elif sub == "C>T":
            base = 48.0 + (72.0 if ctx_cpg else 12.0)
        elif sub == "T>A":
            base = 24.0 + 10.0 * (ch[-1] == "A")
        elif sub == "T>C":
            base = 36.0 + 18.0 * (ch[0] == "A")
        else:
            base = 20.0
        counts[ch] = max(4.0, float(base + rng.normal(0.0, 4.5)))

    sbs_palette = {
        "C>A": "#2E6F95",
        "C>G": "#1E293B",
        "C>T": BRICK,
        "T>A": "#CBD5E1",
        "T>C": TEAL,
        "T>G": "#7C5268",
    }
    make_mutational_spectrum(
        ax,
        counts,
        mode="frequency",
        class_colors=sbs_palette,
        xlabel="SBS96 trinucleotide context",
        ylabel="Rel. frequency",
    )
    # Harmonize header text size to fit cleanly in compact 59 mm panel
    for txt in ax.texts:
        txt.set_fontsize(6.0)
    ax.tick_params(axis="x", labelsize=6.0)
    ax.text(
        0.98,
        0.92,
        "HRD signature (SBS3)\nCosine sim. = 0.96",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=6.1,
        color=INK,
    )
    _ = SBS96_BASES
