"""Generate a seven-panel translational oncology figure for the README.

Synthetic dataset tracing KRAS-G12D inhibition (KIN-402) from cellular
selectivity through clinical survival:
  a. In vitro 4-parameter Hill dose-response with KRAS-WT selectivity control
  b. Nested in vivo Ki-67 SuperPlot across N = 4 cohorts per arm (Dunnett vs Vehicle)
  c. Differential RNA-seq Volcano plot (BH FDR, italic pathway markers)
  d. Phase II RECIST v1.1 Waterfall plot with Wilson 95% CI objective response rate
  e. Matched longitudinal target-lesion Spider trajectories over 12 months
  f. Phase II progression-free survival Kaplan-Meier curves + number-at-risk table
  g. Multivariable Cox proportional hazards Forest plot on the same cohort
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
    make_forest_plot,
    make_kaplan_meier,
    make_spider_plot,
    make_superplot,
    make_volcano_plot,
    make_waterfall_plot,
)
from scifig.stats import (
    adjust_pvalues,
    compare_posthoc,
    cox_ph,
    fit_dose_response,
    kaplan_meier,
    proportion_ci,
)

NAVY = "#1B4965"
TEAL = "#1F7A8C"
BRICK = "#B54434"
SLATE = "#64748B"
MUTED_SLATE = "#94A3B8"
INK = "#0F172A"
COHORT_TONES = ("#1B4965", "#2E6F95", "#5C9EAD", "#1F7A8C")

STYLE_RC: dict[str, object] = {
    "font.family": "sans-serif",
    "font.sans-serif": ["Liberation Sans", "Arial", "Helvetica", "DejaVu Sans"],
    "font.size": 8.6,
    "axes.titlesize": 9.0,
    "axes.labelsize": 8.8,
    "xtick.labelsize": 8.0,
    "ytick.labelsize": 8.0,
    "legend.fontsize": 7.8,
    "axes.linewidth": 0.85,
    "axes.edgecolor": "#1E293B",
    "xtick.color": "#1E293B",
    "ytick.color": "#1E293B",
    "xtick.major.width": 0.8,
    "ytick.major.width": 0.8,
    "xtick.major.size": 3.0,
    "ytick.major.size": 3.0,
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
        from scipy.stats import norm

        rng = np.random.default_rng(42)
        fig = plt.figure(figsize=(12.4, 11.0), facecolor="white")
        outer = fig.add_gridspec(
            3,
            1,
            height_ratios=[1.0, 0.94, 1.20],
            left=0.068,
            right=0.982,
            top=0.968,
            bottom=0.052,
            hspace=0.33,
        )

        # ==================================================================
        # ROW 1: Preclinical pharmacology, nested in vivo biology, RNA-seq
        # ==================================================================
        gs_r1 = outer[0].subgridspec(1, 3, width_ratios=[1.10, 0.96, 1.16], wspace=0.29)

        # ------------------------------------------------------------------
        # Panel a: 4PL dose-response + KRAS-WT selectivity control
        # ------------------------------------------------------------------
        ax_a = fig.add_subplot(gs_r1[0])
        base_doses = np.array([0.1, 1.0, 3.0, 10.0, 30.0, 100.0, 1000.0, 10000.0])
        doses_all, resp_all, grp_all = [], [], []
        for label, ic50_true, hill, bottom in (
            ("KRAS-G12D + KIN-402", 8.8, 1.25, 6.0),
            ("KRAS-G12D + Chemo", 410.0, 1.05, 19.0),
        ):
            for d in base_doses:
                mean_y = bottom + (100.0 - bottom) / (1.0 + (d / ic50_true) ** hill)
                reps = np.clip(mean_y + rng.normal(0.0, 2.5, size=4), 0.0, 106.0)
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
            group_order=["KRAS-G12D + KIN-402", "KRAS-G12D + Chemo"],
            stats=dr_stats,
            summary="mean_sd",
            show_points=False,
            show_ic50=False,
            colors=[NAVY, BRICK],
            xlabel="Concentration (nM)",
            ylabel="Organoid viability (%, mean ± SD)",
        )
        # KRAS-WT selectivity control (insensitive across range)
        wt_y = np.array([99.5, 99.0, 98.2, 97.4, 96.1, 94.8, 91.5, 87.2])
        wt_sd = np.array([2.1, 2.3, 2.0, 2.2, 2.4, 2.5, 2.8, 3.0])
        ax_a.errorbar(
            base_doses,
            wt_y,
            yerr=wt_sd,
            color=SLATE,
            linestyle="--",
            linewidth=1.35,
            marker="s",
            markersize=3.6,
            capsize=2.2,
            elinewidth=0.9,
            label="KRAS-WT + KIN-402",
            zorder=2,
        )
        dr_groups = dr_stats["model"]["groups"]
        callouts_a = (
            ("KRAS-G12D + KIN-402", NAVY, 6.2, 46.0, "right", "top"),
            ("KRAS-G12D + Chemo", BRICK, 650.0, 62.0, "left", "bottom"),
        )
        for gname, color, tx, ty, ha, va in callouts_a:
            gm = dr_groups[gname]
            ic50 = float(gm["ic50"])
            mid_y = 0.5 * (float(gm["bottom"]) + float(gm["top"]))
            ax_a.axvline(ic50, color=color, linestyle=":", linewidth=0.95, alpha=0.72, zorder=2)
            ax_a.scatter(
                [ic50],
                [mid_y],
                marker="D",
                s=30.0,
                color=color,
                edgecolor="#111111",
                linewidth=0.6,
                zorder=5,
            )
            ax_a.text(
                tx,
                ty,
                f"IC50 = {ic50:.0f} nM" if ic50 >= 100 else f"IC50 = {ic50:.1f} nM",
                ha=ha,
                va=va,
                fontsize=7.6,
                color=color,
                zorder=6,
            )
        ax_a.legend(frameon=False, loc="lower left", fontsize=7.4, handlelength=1.8)
        add_panel_label(ax_a, "a", dx_pt=-28.0, dy_pt=6.0, fontsize=12.0, ha="left")

        # ------------------------------------------------------------------
        # Panel b: Nested 3-arm SuperPlot (Dunnett vs Vehicle on bio N = 4)
        # ------------------------------------------------------------------
        ax_b = fig.add_subplot(gs_r1[1])
        sp_groups, sp_vals, sp_reps = [], [], []
        arm_means: dict[str, list[float]] = {"Vehicle": [], "Chemo": [], "KIN-402": []}
        arm_centers = {
            "Vehicle": [69.0, 72.5, 67.0, 73.5],
            "Chemo": [53.0, 56.5, 51.0, 58.0],
            "KIN-402": [26.5, 30.5, 24.5, 29.0],
        }
        for arm in ("Vehicle", "Chemo", "KIN-402"):
            for idx, center in enumerate(arm_centers[arm]):
                cohort_id = f"Cohort {idx + 1}"
                pts = rng.normal(center, 3.6, size=8)
                arm_means[arm].append(float(np.mean(pts)))
                for val in pts:
                    sp_groups.append(arm)
                    sp_vals.append(float(val))
                    sp_reps.append(cohort_id)

        sp_stats = compare_posthoc(
            arm_means,
            method="dunnett",
            control="Vehicle",
            seed=42,
            experimental_unit="cohort",
        )
        make_superplot(
            ax_b,
            sp_groups,
            sp_vals,
            sp_reps,
            group_order=["Vehicle", "Chemo", "KIN-402"],
            summary="mean_sd",
            replicate_colors=COHORT_TONES,
            tech_size=10.0,
            tech_alpha=0.25,
            bio_size=30.0,
            width=0.52,
            stats=sp_stats,
            ylabel="Ki-67+ tumor nuclei (%, mean ± SD)",
            bracket_kwargs={"fontsize": 7.8, "tip_fraction": 0.015, "step_fraction": 0.08},
        )
        if ax_b.get_legend():
            ax_b.get_legend().remove()
        ax_b.set_ylim(12.0, 102.0)
        ax_b.text(
            0.98,
            0.03,
            "N = 4 cohorts/arm",
            transform=ax_b.transAxes,
            ha="right",
            va="bottom",
            fontsize=7.5,
            color="#475569",
        )
        add_panel_label(ax_b, "b", dx_pt=-28.0, dy_pt=6.0, fontsize=12.0, ha="left")

        # ------------------------------------------------------------------
        # Panel c: Realistic RNA-seq Volcano plot + italic labels
        # ------------------------------------------------------------------
        ax_c = fig.add_subplot(gs_r1[2])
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
            ("DUSP6", -3.15, 2.2e-11, (-3.95, 11.4), "left"),
            ("SPRY2", -2.55, 6.0e-9, (-3.85, 8.9), "left"),
            ("MYC", -2.05, 9.5e-7, (-3.35, 6.7), "left"),
            ("CCND1", -1.55, 7.5e-5, (-2.85, 4.9), "left"),
            ("CDKN1A", 2.95, 4.5e-10, (3.80, 10.6), "right"),
            ("BCL2L11", 2.30, 1.8e-7, (3.65, 7.8), "right"),
            ("GADD45A", 1.78, 3.2e-5, (3.45, 5.4), "right"),
        ]
        all_p = np.concatenate([raw_p, np.array([h[2] for h in curated_hits])])
        padj_all = adjust_pvalues(all_p.tolist(), method="fdr_bh")["p_adjusted"]

        volcano_rows = [
            {"gene": f"G_{i}", "log2FoldChange": float(obs_lfc[i]), "padj": float(padj_all[i])}
            for i in range(n_bg)
        ]
        for k, (gname, lfc, _raw_p, _xy, _ha) in enumerate(curated_hits):
            volcano_rows.append(
                {
                    "gene": gname,
                    "log2FoldChange": lfc,
                    "padj": float(padj_all[n_bg + k]),
                }
            )

        v_meta = make_volcano_plot(
            ax_c,
            volcano_rows,
            preset="deseq2",
            fc_threshold=1.0,
            alpha=0.05,
            top_n=0,
            highlight_genes=[],
            colors={"down": NAVY, "up": BRICK, "ns": "#CBD5E1"},
            point_size=10.5,
            alpha_points=0.68,
            xlabel="log2 fold change (KIN-402 / Vehicle)",
            ylabel="-log10(FDR)",
            show_legend=False,
            show_counts_note=False,
        )
        ax_c.set_xlim(-4.3, 4.15)
        ax_c.set_ylim(-0.25, 13.0)
        for gname, lfc, _raw_p, (tx, ty), ha in curated_hits:
            row_hit = next(r for r in volcano_rows if r["gene"] == gname)
            yp = -np.log10(max(float(row_hit["padj"]), 1e-300))
            ax_c.scatter([lfc], [yp], s=20.0, color=NAVY if lfc < 0 else BRICK, edgecolor=INK, linewidth=0.5, zorder=5)
            ax_c.annotate(
                gname,
                xy=(lfc, yp),
                xytext=(tx, ty),
                fontsize=7.6,
                fontstyle="italic",
                color=INK,
                ha=ha,
                va="center",
                arrowprops={"arrowstyle": "-", "lw": 0.55, "color": SLATE, "shrinkA": 0, "shrinkB": 2.5},
                zorder=6,
            )
        ax_c.text(
            0.03,
            0.97,
            f"Down: {v_meta['down_n']}",
            transform=ax_c.transAxes,
            ha="left",
            va="top",
            fontsize=7.6,
            fontweight="bold",
            color=NAVY,
        )
        ax_c.text(
            0.97,
            0.97,
            f"Up: {v_meta['up_n']}",
            transform=ax_c.transAxes,
            ha="right",
            va="top",
            fontsize=7.6,
            fontweight="bold",
            color=BRICK,
        )
        add_panel_label(ax_c, "c", dx_pt=-28.0, dy_pt=6.0, fontsize=12.0, ha="left")

        # ==================================================================
        # ROW 2: Paired clinical tumor response (Waterfall + Spider)
        # ==================================================================
        gs_r2 = outer[1].subgridspec(1, 2, width_ratios=[1.42, 1.0], wspace=0.22)

        # ------------------------------------------------------------------
        # Panel d: Phase II RECIST v1.1 Waterfall (n = 48)
        # ------------------------------------------------------------------
        ax_d = fig.add_subplot(gs_r2[0])
        pd_vals = np.linspace(54.0, 21.0, 5) + rng.normal(0.0, 1.5, size=5)
        pd_vals = np.clip(pd_vals, 20.5, 58.0)
        sd_vals = np.linspace(16.0, -28.0, 16) + rng.normal(0.0, 1.6, size=16)
        sd_vals = np.clip(sd_vals, -29.2, 18.5)
        pr_vals = np.linspace(-32.0, -78.0, 23) + rng.normal(0.0, 2.0, size=23)
        pr_vals = np.clip(pr_vals, -83.0, -30.5)
        cr_vals = np.array([-89.0, -94.0, -98.0, -100.0])

        wf_changes = np.concatenate([pd_vals, sd_vals, pr_vals, cr_vals])
        wf_groups = (
            ["PD"] * len(pd_vals)
            + ["SD"] * len(sd_vals)
            + ["PR"] * len(pr_vals)
            + ["CR"] * len(cr_vals)
        )
        recist_colors = {"CR": TEAL, "PR": NAVY, "SD": MUTED_SLATE, "PD": BRICK}
        make_waterfall_plot(
            ax_d,
            wf_changes.tolist(),
            groups=wf_groups,
            colors=recist_colors,
            bar_width=0.78,
            show_patient_labels=False,
            xlabel="Evaluable Phase II patients (n = 48)",
            ylabel="Best target-lesion change (%)",
        )
        for patch in ax_d.patches:
            patch.set_linewidth(0.35)
            patch.set_edgecolor("#1E293B")
        ax_d.set_ylim(-106.0, 68.0)
        ax_d.set_xlim(-1.0, 48.0)
        from matplotlib.patches import Patch

        wf_handles = [Patch(facecolor=recist_colors[k], edgecolor="#1E293B", linewidth=0.4, label=k) for k in ("CR", "PR", "SD", "PD")]
        ax_d.legend(handles=wf_handles, frameon=False, loc="upper right", ncol=4, fontsize=7.6, handlelength=1.1, columnspacing=1.0)
        orr_lo, orr_hi = proportion_ci(27, 48, method="wilson")
        ax_d.text(
            0.025,
            0.08,
            f"ORR: 56.2% (27/48; 95% CI {100 * orr_lo:.0f}-{100 * orr_hi:.0f}%)",
            transform=ax_d.transAxes,
            ha="left",
            va="bottom",
            fontsize=7.8,
            fontweight="bold",
            color=NAVY,
        )
        add_panel_label(ax_d, "d", dx_pt=-28.0, dy_pt=6.0, fontsize=12.0, ha="left")

        # ------------------------------------------------------------------
        # Panel e: Matched longitudinal Spider trajectories (months 0-12)
        # ------------------------------------------------------------------
        ax_e = fig.add_subplot(gs_r2[1])
        time_pts = np.array([0.0, 2.0, 4.0, 6.0, 8.0, 10.0, 12.0])
        spider_rows: list[dict[str, object]] = []
        patient_specs = (
            [("CR", target) for target in (-90.0, -96.0)]
            + [("PR", target) for target in np.linspace(-35.0, -76.0, 12)]
            + [("SD", target) for target in np.linspace(-22.0, 12.0, 8)]
            + [("PD", target) for target in (26.0, 34.0, 45.0, 52.0)]
        )
        for p_idx, (cat, asymp) in enumerate(patient_specs):
            n_visits = len(time_pts) if cat in {"CR", "PR"} else (rng.integers(5, 8) if cat == "SD" else rng.integers(3, 6))
            for t_idx in range(int(n_visits)):
                t = float(time_pts[t_idx])
                if t == 0.0:
                    val = 0.0
                elif cat == "PD":
                    val = float(asymp * (t / 6.0) + rng.normal(0.0, 2.5))
                else:
                    val = float(asymp * (1.0 - np.exp(-0.42 * t)) + rng.normal(0.0, 2.4))
                spider_rows.append(
                    {
                        "patient": f"PT{p_idx:02d}",
                        "time": t,
                        "change": float(np.clip(val, -100.0, 62.0)),
                        "group": cat,
                    }
                )

        make_spider_plot(
            ax_e,
            spider_rows,
            colors=recist_colors,
            linewidth=1.05,
            markersize=2.4,
            alpha=0.72,
            xlabel="Time on treatment (months)",
            ylabel="Target-lesion change (%)",
        )
        if ax_e.get_legend():
            ax_e.get_legend().remove()
        ax_e.set_ylim(-106.0, 68.0)
        ax_e.set_xlim(-0.2, 12.4)
        ax_e.set_xticks([0, 2, 4, 6, 8, 10, 12])
        add_panel_label(ax_e, "e", dx_pt=-28.0, dy_pt=6.0, fontsize=12.0, ha="left")

        # ==================================================================
        # ROW 3: Randomized survival (KM + risk table) & Multivariable Cox PH
        # ==================================================================
        gs_r3 = outer[2].subgridspec(1, 2, width_ratios=[1.02, 1.30], wspace=0.44)

        # Simulate unified n = 126 Phase II cohort for both f and g
        n_trt, n_ctrl = 64, 62
        n_total = n_trt + n_ctrl
        arm_bin = np.array([1] * n_trt + [0] * n_ctrl, dtype=int)
        ctdna_high = (rng.random(n_total) < 0.45).astype(int)
        liver_mets = (rng.random(n_total) < 0.38).astype(int)
        ecog_1 = (rng.random(n_total) < 0.42).astype(int)
        prior_2plus = (rng.random(n_total) < 0.34).astype(int)
        age_65plus = (rng.random(n_total) < 0.48).astype(int)

        lin_pred = (
            -0.95 * arm_bin
            + 0.65 * ctdna_high
            + 0.52 * liver_mets
            + 0.30 * ecog_1
            + 0.24 * prior_2plus
            + 0.14 * age_65plus
        )
        # Weibull proportional hazards event times spanning 0-24 months + admin censoring
        u_ev = np.clip(rng.random(n_total), 1e-4, 0.9999)
        t_ev = ((-np.log(u_ev)) / (0.022 * np.exp(lin_pred))) ** (1.0 / 1.32)
        t_cens = rng.uniform(14.0, 26.0, size=n_total)
        durations = np.minimum(np.minimum(t_ev, t_cens), 24.0)
        events = ((t_ev <= t_cens) & (t_ev <= 24.0)).astype(int)
        arms = ["KIN-402" if b == 1 else "Chemo" for b in arm_bin]

        # ------------------------------------------------------------------
        # Panel f: Kaplan-Meier PFS + aligned at-risk table
        # ------------------------------------------------------------------
        km_stats = kaplan_meier(
            durations,
            events,
            groups=arms,
            group_order=["KIN-402", "Chemo"],
        )
        km_res = make_kaplan_meier(
            gs_r3[0],
            stats=km_stats,
            group_order=["KIN-402", "Chemo"],
            show_risk_table=True,
            risk_table_times=[0, 6, 12, 18, 24],
            colors={"KIN-402": NAVY, "Chemo": BRICK},
            xlabel="Time from randomization (months)",
            ylabel="Progression-free survival",
            height_ratios=(3.1, 1.05),
            hspace=0.40,
            linewidth=1.55,
            censor_size=5.0,
            ci_alpha=0.14,
        )
        ax_km = km_res["ax_km"]
        grp_map = {str(g["group"]): g for g in km_stats["survival"]["groups"]}
        m_trt = grp_map["KIN-402"]["median_survival"]
        m_ctl = grp_map["Chemo"]["median_survival"]
        if m_trt is not None and m_ctl is not None:
            ax_km.text(
                0.04,
                0.16,
                f"Median PFS: {m_trt:.1f} vs {m_ctl:.1f} mo",
                transform=ax_km.transAxes,
                ha="left",
                va="bottom",
                fontsize=7.9,
                color="#334155",
            )
        ax_km.legend(frameon=False, loc="upper right", fontsize=7.8)
        add_panel_label(ax_km, "f", dx_pt=-28.0, dy_pt=6.0, fontsize=12.0, ha="left")

        # ------------------------------------------------------------------
        # Panel g: Multivariable Cox PH Forest plot
        # ------------------------------------------------------------------
        ax_g = fig.add_subplot(gs_r3[1])
        covs = {
            "KIN-402 vs Chemo": arm_bin,
            "ctDNA \u2265 median": ctdna_high,
            "Liver metastases": liver_mets,
            "ECOG PS 1 vs 0": ecog_1,
            "\u2265 2 prior regimens": prior_2plus,
            "Age \u2265 65 yr": age_65plus,
        }
        cox_res = cox_ph(durations, events, covs)
        coefs = cox_res["model"]["coefficients"]
        f_labels = [str(c["term"]) for c in coefs]
        f_hrs = [float(c["hazard_ratio"]) for c in coefs]
        f_lo = [float(c["ci_lower"]) for c in coefs]
        f_hi = [float(c["ci_upper"]) for c in coefs]
        f_p = [float(c["p_raw"]) for c in coefs]
        f_colors = [NAVY if hr < 1.0 else (BRICK if p < 0.05 else SLATE) for hr, p in zip(f_hrs, f_p)]

        make_forest_plot(
            ax_g,
            f_labels,
            f_hrs,
            f_lo,
            f_hi,
            p_values=f_p,
            null_value=1.0,
            log_scale=True,
            show_table=True,
            measure="HR",
            colors=f_colors,
            marker_size=5.0,
            linewidth=1.35,
            xlabel="Adjusted hazard ratio (95% CI)",
        )
        add_panel_label(ax_g, "g", dx_pt=-88.0, dy_pt=6.0, fontsize=12.0, ha="left")

    return fig


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render 7-panel translational oncology example figure.")
    parser.add_argument(
        "--png",
        default="docs/assets/example-multipanel.png",
        help="Output PNG path (default: docs/assets/example-multipanel.png)",
    )
    parser.add_argument(
        "--pdf",
        default=None,
        help="Optional PDF output path for vector audit",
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
