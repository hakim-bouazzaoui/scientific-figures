"""Build all statistical artifacts, pyCirclize Circos asset, and Fignimble outputs for the showcase.

Run from repository root:
    .venv/bin/python examples/showcase/build_showcase.py --png docs/assets/example-multipanel.png
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import matplotlib as mpl
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from scifig.adapters.fignimble import plan as plan_fignimble
from scifig.contract import load_contract, validate_contract
from scifig.export import set_png_dpi
from scifig.stats import (
    compare_posthoc,
    fit_dose_response,
    kaplan_meier,
    write_stats_result,
)

SHOWCASE_DIR = Path(__file__).resolve().parent
STATS_DIR = SHOWCASE_DIR / "stats"
ASSETS_DIR = SHOWCASE_DIR / "assets"

NAVY = "#1B4965"
TEAL = "#1F7A8C"
BRICK = "#B54434"
SLATE = "#64748B"


def generate_stats_artifacts() -> dict[str, Path]:
    """Compute and validate standalone stats.json files consumed by showcase panels j-l."""
    STATS_DIR.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)

    # 1. SuperPlot donor-level means (N = 4 donors per genotype) -> Dunnett vs WT
    centers = {
        "WT": [4.2, 5.1, 4.6, 5.3],
        "RAD51C-KO": [14.8, 16.5, 13.9, 15.8],
        "BRCA2-KO": [22.4, 24.1, 21.6, 25.0],
    }
    donor_means: dict[str, list[float]] = {k: [] for k in centers}
    for arm, ctr_list in centers.items():
        for ctr in ctr_list:
            pts = np.clip(rng.normal(ctr, 2.2, size=8), 0.5, 36.0)
            donor_means[arm].append(float(np.mean(pts)))

    sp_stats = compare_posthoc(
        donor_means,
        method="dunnett",
        control="WT",
        seed=42,
        experimental_unit="donor_line",
    )
    sp_path = STATS_DIR / "superplot_stats.json"
    write_stats_result(sp_stats, sp_path)

    # 2. Isogenic 4PL dose-response curves + seeded Isogenic WT control
    rng_dr = np.random.default_rng(108)
    base_doses = np.array([0.1, 1.0, 3.0, 10.0, 30.0, 100.0, 1000.0, 10000.0])
    doses_all, resp_all, grp_all = [], [], []
    for label, ic50_true, hill, bottom in (
        ("BRCA2-KO", 11.2, 1.25, 5.5),
        ("RAD51C-KO", 118.0, 1.08, 12.0),
    ):
        for d in base_doses:
            mean_y = bottom + (100.0 - bottom) / (1.0 + (d / ic50_true) ** hill)
            reps = np.clip(mean_y + rng_dr.normal(0.0, 2.3, size=4), 0.0, 106.0)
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
    dr_path = STATS_DIR / "dose_response_stats.json"
    write_stats_result(dr_stats, dr_path)

    wt_means: list[float] = []
    wt_sds: list[float] = []
    for d in base_doses:
        wt_center = 85.0 + (100.0 - 85.0) / (1.0 + (d / 4500.0) ** 0.7)
        reps = np.clip(wt_center + rng_dr.normal(0.0, 2.2, size=4), 0.0, 106.0)
        wt_means.append(float(np.mean(reps)))
        wt_sds.append(float(np.std(reps, ddof=1)))
    wt_path = STATS_DIR / "wt_control_viability.json"
    wt_path.write_text(
        json.dumps({"doses": base_doses.tolist(), "mean": wt_means, "sd": wt_sds}, indent=2) + "\n",
        encoding="utf-8",
    )

    # 3. Phase II progression-free survival on PARPi (n = 124, HRD-high vs HRD-low)
    rng_km = np.random.default_rng(77)
    n_hi, n_lo = 62, 62
    arms = ["HRD-high"] * n_hi + ["HRD-low"] * n_lo
    rates = np.array([0.044] * n_hi + [0.105] * n_lo)
    u = np.clip(rng_km.random(n_hi + n_lo), 1e-4, 0.9999)
    t_ev = (-np.log(u) / rates) ** 0.92
    t_cens = rng_km.uniform(14.0, 26.0, size=n_hi + n_lo)
    durations = np.minimum(np.minimum(t_ev, t_cens), 24.0)
    events = ((t_ev <= t_cens) & (t_ev <= 24.0)).astype(int)

    km_stats = kaplan_meier(
        durations,
        events,
        groups=arms,
        group_order=["HRD-high", "HRD-low"],
    )
    km_path = STATS_DIR / "survival_stats.json"
    write_stats_result(km_stats, km_path)

    return {
        "superplot": sp_path,
        "dose_response": dr_path,
        "wt_control": wt_path,
        "survival": km_path,
    }


def generate_circos_asset() -> Path:
    """Render vector pyCirclize genome-wide CNV + SV Circos asset at 1:1 target size."""
    from pycirclize import Circos

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    out_pdf = ASSETS_DIR / "circos_genome.pdf"

    sectors = {
        "1": 249, "2": 242, "3": 198, "4": 190, "5": 181, "6": 171, "7": 159,
        "8": 145, "9": 138, "10": 134, "11": 135, "12": 133, "13": 114, "14": 107,
        "15": 102, "16": 90, "17": 83, "18": 80, "19": 59, "20": 64, "21": 47, "22": 51,
    }
    rng = np.random.default_rng(123)
    show_labels = {"1", "2", "3", "4", "5", "6", "7", "8", "9", "11", "13", "15", "17", "20", "22"}
    hrd_loci = {"9", "13", "17"}

    circos_rc = {
        "font.family": "sans-serif",
        "font.sans-serif": ["Liberation Sans", "Arial", "Helvetica", "DejaVu Sans"],
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    }
    with mpl.rc_context(circos_rc):
        circos = Circos(sectors, space=2.4)
        for s_idx, sector in enumerate(circos.sectors):
            is_hrd = sector.name in hrd_loci
            if sector.name in show_labels:
                sector.text(
                    sector.name,
                    r=105,
                    size=6.3,
                    adjust_rotation=False,
                    color=BRICK if is_hrd else "#334155",
                    fontweight="bold" if is_hrd else "normal",
                )
            # Quiet neutral outer ideograms so CNV & SV tracks stand out cleanly
            outer_track = sector.add_track((90, 96))
            ideogram_fc = "#CBD5E1" if is_hrd else ("#E2E8F0" if s_idx % 2 == 0 else "#F1F5F9")
            outer_track.axis(fc=ideogram_fc, ec=BRICK if is_hrd else "#64748B", lw=0.65 if is_hrd else 0.4)

            cnv_track = sector.add_track((67, 87))
            cnv_track.axis(fc="#F8FAFC", ec="#CBD5E1", lw=0.35)
            n_bins = max(8, int(sector.size // 7))
            x_mid = np.linspace(sector.start + 3.0, sector.end - 3.0, n_bins)
            vals = rng.normal(0.0, 0.28, size=n_bins)
            if sector.name == "8":
                vals[len(vals) // 2 :] = np.clip(vals[len(vals) // 2 :] + 0.68, 0.2, 1.0)
            if sector.name in hrd_loci:
                vals[: len(vals) // 2] = np.clip(vals[: len(vals) // 2] - 0.62, -1.0, -0.2)
            vals = np.clip(vals, -1.0, 1.0)
            bar_w = (sector.size / n_bins) * 0.72
            pos_mask = vals >= 0
            neg_mask = vals < 0
            if np.any(pos_mask):
                cnv_track.bar(x_mid[pos_mask], vals[pos_mask], width=bar_w, bottom=0.0, vmin=-1.05, vmax=1.05, color=BRICK, lw=0)
            if np.any(neg_mask):
                cnv_track.bar(x_mid[neg_mask], np.abs(vals[neg_mask]), width=bar_w, bottom=vals[neg_mask], vmin=-1.05, vmax=1.05, color=NAVY, lw=0)

        sv_links = [
            (("13", 32, 39), ("17", 54, 61), BRICK, 0.56),
            (("9", 20, 27), ("17", 6, 13), BRICK, 0.50),
            (("8", 122, 130), ("11", 65, 73), BRICK, 0.45),
            (("3", 172, 180), ("13", 34, 42), TEAL, 0.48),
            (("1", 150, 158), ("6", 88, 96), TEAL, 0.45),
            (("2", 185, 193), ("19", 28, 35), TEAL, 0.42),
            (("5", 72, 80), ("15", 50, 58), SLATE, 0.40),
        ]
        for reg1, reg2, col, alpha in sv_links:
            circos.link(reg1, reg2, r1=64, r2=64, color=col, alpha=alpha, lw=0.65)

        fig = circos.plotfig(figsize=(2.56, 2.26))
        fig.subplots_adjust(bottom=0.09, top=0.95, left=0.04, right=0.96)
        circos_handles = [
            Patch(facecolor=BRICK, edgecolor="none", label="CNV gain"),
            Patch(facecolor=NAVY, edgecolor="none", label="CNV loss"),
            Line2D([0], [0], color=BRICK, lw=1.1, label="HRD SV"),
        ]
        fig.legend(
            handles=circos_handles,
            loc="lower center",
            ncol=3,
            frameon=False,
            fontsize=5.8,
            handlelength=1.0,
            columnspacing=0.9,
            bbox_to_anchor=(0.5, 0.0),
        )
        fig.savefig(out_pdf, bbox_inches="tight", pad_inches=0.02, facecolor="white")

    return out_pdf


def _run_fignimble_export(output_path: Path, dpi: int) -> None:
    spec = {
        "schema_version": 1,
        "renderer_id": "fignimble",
        "figure_type": "multipanel",
        "inputs": {"figure": str(SHOWCASE_DIR / "fig_showcase.py")},
        "output": {"path": str(output_path), "dpi": dpi},
        "options": {
            "project_dir": str(SHOWCASE_DIR),
            "domain_profile": "biomedical",
            "strict_preflight": False,
        },
    }
    with tempfile.TemporaryDirectory(prefix="scifig-showcase-") as tmp_dir:
        plan = plan_fignimble(spec, tmp_dir)
        subprocess.run(plan["command"], check=True)
    if output_path.suffix.lower() == ".png":
        set_png_dpi(output_path, dpi)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build 12-panel Fignimble + pyCirclize + stats.json showcase figure.")
    parser.add_argument(
        "--png",
        default="docs/assets/example-multipanel.png",
        help="Output PNG path (default: docs/assets/example-multipanel.png)",
    )
    parser.add_argument("--pdf", default=None, help="Optional vector PDF output path for audit")
    parser.add_argument("--dpi", type=int, default=300, help="Raster DPI (default: 300)")
    args = parser.parse_args(argv)

    generate_stats_artifacts()
    generate_circos_asset()

    contract = load_contract(SHOWCASE_DIR / "contract.yaml")
    validate_contract(contract)

    png_path = Path(args.png).resolve()
    _run_fignimble_export(png_path, args.dpi)

    if args.pdf:
        pdf_path = Path(args.pdf).resolve()
        _run_fignimble_export(pdf_path, args.dpi)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
