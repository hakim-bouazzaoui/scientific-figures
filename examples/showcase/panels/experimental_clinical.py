"""Fignimble experimental & survival panels driven by precomputed stats.json artifacts."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from scifig.plots import make_dose_response, make_kaplan_meier, make_superplot
from scifig.stats import load_stats_result
from style import BRICK, NAVY, SLATE, TEAL

SHOWCASE_DIR = Path(__file__).resolve().parents[1]
STATS_DIR = SHOWCASE_DIR / "stats"
DONOR_TONES = ("#334155", "#64748B", "#94A3B8", "#CBD5E1")


def draw_superplot(fig) -> None:
    """Nested donor-organoid gamma-H2AX SuperPlot with precomputed Dunnett p-values."""
    ax = fig.add_subplot()
    rng = np.random.default_rng(42)
    centers = {
        "WT": [4.2, 5.1, 4.6, 5.3],
        "RAD51C-KO": [14.8, 16.5, 13.9, 15.8],
        "BRCA2-KO": [22.4, 24.1, 21.6, 25.0],
    }
    groups, values, reps = [], [], []
    for arm in ("WT", "RAD51C-KO", "BRCA2-KO"):
        for idx, c in enumerate(centers[arm]):
            donor = f"Donor {idx + 1}"
            pts = np.clip(rng.normal(c, 2.2, size=8), 0.5, 36.0)
            for v in pts:
                groups.append(arm)
                values.append(float(v))
                reps.append(donor)

    sp_stats = load_stats_result(STATS_DIR / "superplot_stats.json")
    make_superplot(
        ax,
        groups,
        values,
        reps,
        group_order=["WT", "RAD51C-KO", "BRCA2-KO"],
        summary="mean_sd",
        replicate_colors=DONOR_TONES,
        tech_size=7.0,
        tech_alpha=0.28,
        bio_size=22.0,
        width=0.52,
        stats=sp_stats,
        ylabel="\u03b3H2AX+ foci/cell (mean \u00b1 SD)",
        bracket_kwargs={"fontsize": 6.2, "tip_fraction": 0.015, "step_fraction": 0.095},
    )
    if ax.get_legend():
        ax.get_legend().remove()
    ax.set_ylim(0.0, 34.5)
    ax.tick_params(axis="x", labelsize=6.1)
    ax.text(0.98, 0.03, "N = 4 donors/group", transform=ax.transAxes, ha="right", va="bottom", fontsize=6.0, color=SLATE)


def draw_dose_response(fig) -> None:
    """Isogenic synthetic-lethal 4PL dose-response curves + seeded WT selectivity control."""
    ax = fig.add_subplot()
    rng = np.random.default_rng(108)
    base_doses = np.array([0.1, 1.0, 3.0, 10.0, 30.0, 100.0, 1000.0, 10000.0])
    doses_all, resp_all, grp_all = [], [], []
    for label, ic50_true, hill, bottom in (
        ("BRCA2-KO", 11.2, 1.25, 5.5),
        ("RAD51C-KO", 118.0, 1.08, 12.0),
    ):
        for d in base_doses:
            mean_y = bottom + (100.0 - bottom) / (1.0 + (d / ic50_true) ** hill)
            reps = np.clip(mean_y + rng.normal(0.0, 2.3, size=4), 0.0, 106.0)
            for r in reps:
                doses_all.append(float(d))
                resp_all.append(float(r))
                grp_all.append(label)

    dr_stats = load_stats_result(STATS_DIR / "dose_response_stats.json")
    make_dose_response(
        ax,
        doses_all,
        resp_all,
        groups=grp_all,
        group_order=["BRCA2-KO", "RAD51C-KO"],
        stats=dr_stats,
        summary="mean_sd",
        show_points=False,
        show_ic50=False,
        colors=[BRICK, TEAL],
        xlabel="PARP inhibitor (nM)",
        ylabel="Organoid viability (%, mean \u00b1 SD)",
    )
    # Distinguish BRCA2-KO ('o') and RAD51C-KO ('^') errorbar markers for CVD safety
    marker_map = {"BRCA2-KO": "o", "RAD51C-KO": "^"}
    for cont in ax.containers:
        lbl = getattr(cont, "get_label", lambda: "")()
        if lbl in marker_map and hasattr(cont, "lines") and cont.lines and cont.lines[0] is not None:
            cont.lines[0].set_marker(marker_map[lbl])
            cont.lines[0].set_markersize(3.2)

    # Seeded Isogenic WT selectivity control generated alongside stats
    wt_ctrl = json.loads((STATS_DIR / "wt_control_viability.json").read_text(encoding="utf-8"))
    ax.errorbar(
        wt_ctrl["doses"],
        wt_ctrl["mean"],
        yerr=wt_ctrl["sd"],
        color=SLATE,
        linestyle="--",
        linewidth=1.15,
        marker="s",
        markersize=2.8,
        capsize=1.8,
        elinewidth=0.75,
        label="Isogenic WT",
        zorder=2,
    )
    dr_groups = dr_stats["model"]["groups"]
    for gname, col, tx, ty, ha, va in (
        ("BRCA2-KO", BRICK, 5.2, 42.0, "right", "top"),
        ("RAD51C-KO", TEAL, 195.0, 62.0, "left", "bottom"),
    ):
        gm = dr_groups[gname]
        ic50 = float(gm["ic50"])
        mid_y = 0.5 * (float(gm["bottom"]) + float(gm["top"]))
        ax.axvline(ic50, color=col, linestyle=":", linewidth=0.85, alpha=0.75, zorder=2)
        ax.scatter([ic50], [mid_y], marker="D", s=18.0, color=col, edgecolor="#111111", linewidth=0.5, zorder=5)
        ax.text(
            tx,
            ty,
            f"IC50 = {ic50:.0f} nM" if ic50 >= 100 else f"IC50 = {ic50:.1f} nM",
            ha=ha,
            va=va,
            fontsize=6.0,
            color=col,
            zorder=6,
        )
    ax.legend(frameon=False, loc="lower left", fontsize=5.9, handlelength=1.6)


def draw_survival(fig) -> None:
    """Progression-free survival Kaplan-Meier curves (BRICK=HRD-high, NAVY=HRD-low)."""
    fig.set_layout_engine(None)
    km_stats = load_stats_result(STATS_DIR / "survival_stats.json")
    gs = fig.add_gridspec(1, 1, left=0.22, right=0.97, top=0.95, bottom=0.11)
    res = make_kaplan_meier(
        gs[0],
        stats=km_stats,
        group_order=["HRD-high", "HRD-low"],
        show_risk_table=True,
        risk_table_times=[0, 6, 12, 18, 24],
        colors={"HRD-high": BRICK, "HRD-low": NAVY},
        xlabel="Follow-up (months)",
        ylabel="PFS on PARPi",
        height_ratios=(3.55, 1.05),
        hspace=0.33,
        linewidth=1.35,
        censor_size=4.2,
        ci_alpha=0.14,
    )
    ax_km = res["ax_km"]
    ax_risk = res["ax_risk"]
    ax_km.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax_km.set_xlim(-0.8, 25.2)

    grp_map = {str(g["group"]): g for g in km_stats["survival"]["groups"]}
    m_hi = grp_map["HRD-high"]["median_survival"]
    m_lo = grp_map["HRD-low"]["median_survival"]
    if m_hi is not None and m_lo is not None:
        handles, _labels = ax_km.get_legend_handles_labels()
        new_labels = [
            f"HRD-high (mPFS {m_hi:.1f} mo)",
            f"HRD-low (mPFS {m_lo:.1f} mo)",
        ]
        ax_km.legend(handles, new_labels, frameon=False, loc="upper right", fontsize=5.9)
    else:
        ax_km.legend(frameon=False, loc="upper right", fontsize=6.0)

    for txt in ax_km.texts:
        if "Log-rank" in txt.get_text():
            txt.set_fontsize(6.1)

    if ax_risk is not None:
        ax_risk.set_xlim(-0.8, 25.2)
        ax_risk.title.set_fontsize(6.4)
        ax_risk.tick_params(axis="y", labelsize=6.0)
        for ylbl in ax_risk.get_yticklabels():
            name = ylbl.get_text()
            if "HRD-high" in name:
                ylbl.set_color(BRICK)
                ylbl.set_fontweight("bold")
            elif "HRD-low" in name:
                ylbl.set_color(NAVY)
                ylbl.set_fontweight("bold")
        for txt in ax_risk.texts:
            txt.set_ha("center")
            txt.set_fontsize(6.0)
