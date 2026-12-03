"""Fignimble genomics panels: GWAS Manhattan (rasterized cloud), QQ, and COSMIC SBS3 spectrum."""

from __future__ import annotations

import numpy as np

from scifig.plots import (
    make_manhattan_plot,
    make_mutational_spectrum,
    make_qq_plot,
)
from scifig.plots.genomics import SBS96_CHANNELS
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
        9: (0.48, 8.6, "CDKN2A"),
        13: (0.52, 11.4, "BRCA2"),
        15: (0.45, 7.8, "TP53BP1"),
        17: (0.64, 9.8, "RAD51C"),
    }

    for chrom in range(1, 23):
        n_c = int(chr_counts[chrom - 1])
        pos = np.sort(rng.uniform(1e6, chr_weights[chrom - 1] * 2.5e7, size=n_c))
        # Calibrated uniform null background so QQ hugs the diagonal before true LD loci
        pvals = rng.uniform(1e-4, 1.0, size=n_c)
        if chrom in peaks:
            frac, peak_logp, gene_lbl = peaks[chrom]
            center = pos[int(frac * n_c)]
            bw = 0.52e6
            dist = np.abs(pos - center) / bw
            in_peak = dist < 2.2
            for idx in np.flatnonzero(in_peak):
                boost = peak_logp * np.exp(-1.15 * (dist[idx] ** 2)) + rng.uniform(0.0, 0.7)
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
    """GWAS Manhattan plot across 8,500 variants (>5,000 threshold rasterized cleanly)."""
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
    orig_labels = [t.get_text() for t in ax.get_xticklabels()]
    keep_labels = {"1", "2", "3", "4", "5", "6", "7", "8", "9", "11", "13", "15", "17", "20", "22"}
    ax.set_xticks(ticks)
    ax.set_xticklabels([lbl if lbl in keep_labels else "" for lbl in orig_labels], fontsize=5.8)

    pvals = np.asarray(gwas["pvalue"])
    snps = gwas["snp"]
    offsets = {
        "CDKN2A": (-14.0, 6.0, "right"),
        "BRCA2": (-10.0, 3.0, "right"),
        "TP53BP1": (0.0, 14.0, "center"),
        "RAD51C": (11.0, 4.0, "left"),
    }
    sig_pts = ax.collections[1].get_offsets() if len(ax.collections) > 1 else np.empty((0, 2))
    labeled = [(s, -np.log10(pvals[i])) for i, s in enumerate(snps) if s]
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
    ax.set_ylim(0.0, 14.0)
    ax.text(
        0.985,
        0.95,
        "8,500 variants",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=6.1,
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
    ax.set_ylim(0.0, 14.0)


def draw_sbs96(fig) -> None:
    """96-channel COSMIC SBS3/HRD somatic trinucleotide mutational spectrum (broad pedestal)."""
    fig.set_layout_engine(None)
    ax = fig.add_axes([0.22, 0.16, 0.76, 0.68])
    rng = np.random.default_rng(7)

    # Authentic broad SBS3 (HRD) pedestal across all 6 classes (no SBS1 CpG spikes)
    class_means = {
        "C>A": 28.0,
        "C>G": 27.0,
        "C>T": 31.0,
        "T>A": 21.0,
        "T>C": 25.0,
        "T>G": 18.0,
    }
    expected: dict[str, float] = {}
    counts: dict[str, float] = {}
    for ch in SBS96_CHANNELS:
        sub = ch[2:5]
        ctx_bias = 1.0
        if sub == "C>A" and ch[-1] in ("A", "C"):
            ctx_bias = 1.18
        elif sub == "C>G" and ch[0] == "T":
            ctx_bias = 1.15
        elif sub == "C>T" and ch[0] in ("C", "T") and ch[-1] in ("A", "T"):
            ctx_bias = 1.16
        elif sub == "T>C" and ch[0] == "A":
            ctx_bias = 1.14
        base = class_means[sub] * ctx_bias
        expected[ch] = base
        counts[ch] = max(4.0, float(base + rng.normal(0.0, 3.2)))

    obs_vec = np.array([counts[ch] for ch in SBS96_CHANNELS], dtype=float)
    ref_vec = np.array([expected[ch] for ch in SBS96_CHANNELS], dtype=float)
    cos_sim = float(np.dot(obs_vec, ref_vec) / (np.linalg.norm(obs_vec) * np.linalg.norm(ref_vec)))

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
        xlabel="96 trinucleotide channels",
        ylabel="Rel. frequency",
    )
    # Top colored headers already label C>A .. T>G cleanly; avoid bottom duplication
    ax.set_xticklabels([])
    max_val = max(float(obs_vec.max() / obs_vec.sum()), 0.020)
    ax.set_ylim(0.0, max_val * 1.32)
    for txt in ax.texts:
        txt.set_fontsize(6.0)
    ax.text(
        0.98,
        0.94,
        f"HRD signature (SBS3)\nCosine sim. = {cos_sim:.2f}",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=6.0,
        color=INK,
    )
