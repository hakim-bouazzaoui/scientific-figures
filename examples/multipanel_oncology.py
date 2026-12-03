"""Generate the four-panel translational oncology example figure in docs/assets/.

Synthetic dataset illustrating a selective KRAS-G12D inhibitor (KIN-402) across:
  a. In vitro 4-parameter Hill dose-response (fit_dose_response + make_dose_response)
  b. In vivo Ki-67 SuperPlot across 5 cohorts per arm (compare_independent + make_superplot)
  c. Differential RNA-seq Volcano plot (make_volcano_plot)
  d. Phase II progression-free survival with at-risk table (kaplan_meier + make_kaplan_meier)
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np

from scifig.export import finalize_figure
from scifig.layout import add_panel_label
from scifig.plots import (
    make_dose_response,
    make_kaplan_meier,
    make_superplot,
    make_volcano_plot,
)
from scifig.stats import compare_independent, fit_dose_response, kaplan_meier

NAVY = "#1B4F72"
BRICK = "#B83B3B"
SLATE = "#64748B"
COHORT_PALETTE = ("#1B4F72", "#2A9D8F", "#D97706", "#7C3AED", "#B83B3B")

STYLE_RC: dict[str, object] = {
    "font.family": "sans-serif",
    "font.sans-serif": ["Liberation Sans", "Arial", "Helvetica", "DejaVu Sans"],
    "font.size": 9.2,
    "axes.titlesize": 9.8,
    "axes.labelsize": 9.2,
    "xtick.labelsize": 8.4,
    "ytick.labelsize": 8.4,
    "legend.fontsize": 8.2,
    "axes.linewidth": 1.0,
    "xtick.major.width": 0.9,
    "ytick.major.width": 0.9,
    "xtick.major.size": 3.5,
    "ytick.major.size": 3.5,
    "xtick.direction": "out",
    "ytick.direction": "out",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "legend.frameon": False,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "svg.fonttype": "none",
}


def build_figure() -> plt.Figure:
    with mpl.rc_context(STYLE_RC):
        rng = np.random.default_rng(42)
        fig = plt.figure(figsize=(10.6, 8.2), facecolor="white")
        gs = fig.add_gridspec(
            2,
            2,
            left=0.075,
            right=0.975,
            top=0.935,
            bottom=0.075,
            wspace=0.28,
            hspace=0.35,
        )

        # ------------------------------------------------------------------
        # Panel a: 4PL dose-response curve (KIN-402 vs Chemotherapy)
        # ------------------------------------------------------------------
        ax_a = fig.add_subplot(gs[0, 0])
        base_doses = np.array([0.1, 1.0, 3.0, 10.0, 30.0, 100.0, 1000.0, 10000.0])
        doses_all, resp_all, grp_all = [], [], []
        for label, ic50_true, hill, bottom in (
            ("KIN-402", 9.5, 1.25, 6.0),
            ("Chemotherapy", 420.0, 1.05, 18.0),
        ):
            for d in base_doses:
                mean_y = bottom + (100.0 - bottom) / (1.0 + (d / ic50_true) ** hill)
                reps = np.clip(mean_y + rng.normal(0.0, 2.6, size=4), 0.0, 106.0)
                for r in reps:
                    doses_all.append(float(d))
                    resp_all.append(float(r))
                    grp_all.append(label)

        dr_stats = fit_dose_response(
            doses_all,
            resp_all,
            groups=grp_all,
            model="4pl",
            dose_unit="nM",
        )
        make_dose_response(
            ax_a,
            doses_all,
            resp_all,
            groups=grp_all,
            group_order=["KIN-402", "Chemotherapy"],
            stats=dr_stats,
            summary="mean_sd",
            show_points=False,
            show_ic50=False,
            colors=[NAVY, SLATE],
            xlabel="Concentration (nM)",
            ylabel="Organoid viability (%, mean ± SD)",
        )
        dr_groups = dr_stats["model"]["groups"]
        callouts = (
            ("KIN-402", NAVY, 6.4, 47.0, "right", "top"),
            ("Chemotherapy", SLATE, 640.0, 62.0, "left", "bottom"),
        )
        for gname, color, tx, ty, ha, va in callouts:
            gm = dr_groups[gname]
            ic50 = float(gm["ic50"])
            lo, hi = float(gm["ic50_ci_lower"]), float(gm["ic50_ci_upper"])
            mid_y = 0.5 * (float(gm["bottom"]) + float(gm["top"]))
            ax_a.axvline(ic50, color=color, linestyle=":", linewidth=1.0, alpha=0.75, zorder=2)
            ax_a.scatter(
                [ic50],
                [mid_y],
                marker="D",
                s=40.0,
                color=color,
                edgecolor="#111111",
                linewidth=0.7,
                zorder=5,
            )
            ax_a.text(
                tx,
                ty,
                f"IC50 = {ic50:.3g} nM\n(95% CI {lo:.3g}-{hi:.3g})",
                ha=ha,
                va=va,
                fontsize=7.8,
                color=color,
                zorder=6,
            )

        ax_a.set_title(
            "In vitro potency (KRAS-G12D organoids)",
            loc="left",
            pad=8,
            fontweight="bold",
            color="#1E293B",
        )
        add_panel_label(ax_a, "a", dx_pt=-28.0, dy_pt=8.0, fontsize=12.0, ha="left")

        # ------------------------------------------------------------------
        # Panel b: Biological-replicate SuperPlot (N = 5 cohorts per arm)
        # ------------------------------------------------------------------
        ax_b = fig.add_subplot(gs[0, 1])
        sp_groups, sp_vals, sp_reps = [], [], []
        veh_means, trt_means = [], []
        veh_centers = [68.0, 72.5, 65.5, 70.0, 74.0]
        trt_centers = [29.0, 33.5, 26.5, 31.0, 35.0]
        for idx in range(5):
            cohort_id = f"Cohort {idx + 1}"
            v_pts = rng.normal(veh_centers[idx], 4.2, size=7)
            t_pts = rng.normal(trt_centers[idx], 3.8, size=7)
            veh_means.append(float(np.mean(v_pts)))
            trt_means.append(float(np.mean(t_pts)))
            for val in v_pts:
                sp_groups.append("Vehicle")
                sp_vals.append(float(val))
                sp_reps.append(cohort_id)
            for val in t_pts:
                sp_groups.append("KIN-402")
                sp_vals.append(float(val))
                sp_reps.append(cohort_id)

        sp_stats = compare_independent(
            veh_means,
            trt_means,
            group_names=("Vehicle", "KIN-402"),
            method="welch_t",
            experimental_unit="cohort",
        )
        make_superplot(
            ax_b,
            sp_groups,
            sp_vals,
            sp_reps,
            group_order=["Vehicle", "KIN-402"],
            summary="mean_sd",
            replicate_colors=COHORT_PALETTE,
            stats=sp_stats,
            ylabel="Ki-67+ tumor cells (%, mean ± SD)",
            bracket_kwargs={"fontsize": 8.6},
        )
        ax_b.set_ylim(10.0, 96.0)
        handles_b, labels_b = ax_b.get_legend_handles_labels()
        if handles_b:
            ax_b.legend(
                handles_b,
                labels_b,
                title="Cohorts (mean ± SD)",
                frameon=False,
                loc="upper right",
                bbox_to_anchor=(0.99, 0.87),
                fontsize=7.9,
                title_fontsize=8.1,
            )
        ax_b.set_title(
            "In vivo proliferation (N = 5 cohorts per arm)",
            loc="left",
            pad=8,
            fontweight="bold",
            color="#1E293B",
        )
        add_panel_label(ax_b, "b", dx_pt=-28.0, dy_pt=8.0, fontsize=12.0, ha="left")

        # ------------------------------------------------------------------
        # Panel c: Differential RNA-seq Volcano plot
        # ------------------------------------------------------------------
        ax_c = fig.add_subplot(gs[1, 0])
        volcano_rows = []
        for idx in range(750):
            lfc = float(rng.normal(0.0, 0.72))
            z = abs(lfc) * rng.uniform(1.4, 3.6) + abs(rng.normal(0.0, 0.8))
            padj = float(np.clip(10.0 ** (-0.42 * (z**1.35)), 1e-11, 0.99))
            volcano_rows.append({"gene": f"GENE_{idx}", "log2FoldChange": lfc, "padj": padj})

        curated_hits = [
            ("DUSP6", -3.20, 2.5e-11),
            ("SPRY2", -2.75, 4.0e-9),
            ("MYC", -2.20, 4.5e-7),
            ("CDKN1A", 2.85, 1.8e-10),
            ("BCL2L11", 2.25, 1.2e-7),
            ("GADD45A", 1.85, 4.5e-6),
        ]
        for gname, lfc, padj in curated_hits:
            volcano_rows.append({"gene": gname, "log2FoldChange": lfc, "padj": padj})

        make_volcano_plot(
            ax_c,
            volcano_rows,
            preset="deseq2",
            fc_threshold=1.0,
            alpha=0.05,
            top_n=0,
            highlight_genes=[g for g, _, _ in curated_hits],
            colors={"down": NAVY, "up": BRICK, "ns": "#CBD5E1"},
            point_size=14.0,
            alpha_points=0.75,
            xlabel="log2 fold change (KIN-402 vs Vehicle)",
            ylabel="-log10 adjusted p-value",
            show_legend=True,
        )
        ax_c.set_xlim(-4.1, 3.85)
        ax_c.set_ylim(-0.3, 12.8)
        handles, labels = ax_c.get_legend_handles_labels()
        if handles:
            leg_c = ax_c.legend(
                handles,
                labels,
                frameon=True,
                facecolor="white",
                edgecolor="none",
                framealpha=0.92,
                loc="upper center",
                ncol=3,
                fontsize=7.9,
                handletextpad=0.25,
                columnspacing=0.9,
            )
            leg_c.set_zorder(10)
        ax_c.set_title(
            "Transcriptomic response at 24 h (RNA-seq)",
            loc="left",
            pad=8,
            fontweight="bold",
            color="#1E293B",
        )
        add_panel_label(ax_c, "c", dx_pt=-28.0, dy_pt=8.0, fontsize=12.0, ha="left")

        # ------------------------------------------------------------------
        # Panel d: Kaplan-Meier progression-free survival + risk table
        # ------------------------------------------------------------------
        n_trt, n_ctrl = 64, 62
        t_trt_ev = rng.weibull(1.45, size=n_trt) * 16.5
        t_ctrl_ev = rng.weibull(1.35, size=n_ctrl) * 8.8
        c_trt = rng.uniform(10.0, 24.0, size=n_trt)
        c_ctrl = rng.uniform(9.0, 24.0, size=n_ctrl)

        dur_trt = np.minimum(np.minimum(t_trt_ev, c_trt), 24.0)
        evt_trt = ((t_trt_ev <= c_trt) & (t_trt_ev <= 24.0)).astype(int)
        dur_ctrl = np.minimum(np.minimum(t_ctrl_ev, c_ctrl), 24.0)
        evt_ctrl = ((t_ctrl_ev <= c_ctrl) & (t_ctrl_ev <= 24.0)).astype(int)

        durations = np.concatenate([dur_trt, dur_ctrl])
        events = np.concatenate([evt_trt, evt_ctrl])
        arms = ["KIN-402"] * n_trt + ["Control"] * n_ctrl

        km_stats = kaplan_meier(
            durations,
            events,
            groups=arms,
            group_order=["KIN-402", "Control"],
        )
        km_res = make_kaplan_meier(
            gs[1, 1],
            stats=km_stats,
            group_order=["KIN-402", "Control"],
            show_risk_table=True,
            risk_table_times=[0, 6, 12, 18, 24],
            colors={"KIN-402": NAVY, "Control": BRICK},
            xlabel="Time from randomization (months)",
            ylabel="Progression-free survival",
            height_ratios=(3.0, 1.15),
            hspace=0.45,
        )
        ax_km = km_res["ax_km"]
        ax_km.set_title(
            "Phase II progression-free survival",
            loc="left",
            pad=8,
            fontweight="bold",
            color="#1E293B",
        )
        add_panel_label(ax_km, "d", dx_pt=-28.0, dy_pt=8.0, fontsize=12.0, ha="left")

    return fig


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render 4-panel translational oncology example figure.")
    parser.add_argument(
        "--png",
        default="docs/assets/example-multipanel.png",
        help="Output PNG path (default: docs/assets/example-multipanel.png)",
    )
    parser.add_argument(
        "--pdf",
        default=None,
        help="Optional PDF output path for vector inspection / scifig audit",
    )
    parser.add_argument("--dpi", type=int, default=300, help="Raster DPI (default: 300)")
    args = parser.parse_args(argv)

    with mpl.rc_context(STYLE_RC):
        fig = build_figure()
        finalize_figure(
            fig,
            Path(args.png),
            formats=["png"],
            dpi=args.dpi,
            close=(args.pdf is None),
        )
        if args.pdf:
            finalize_figure(
                fig,
                Path(args.pdf),
                formats=["pdf"],
                dpi=args.dpi,
                close=True,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
