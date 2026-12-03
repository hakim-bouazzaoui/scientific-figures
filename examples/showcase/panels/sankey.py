"""Fignimble panel: four-stage alluvial Sankey flow diagram (N = 240 donors)."""

from __future__ import annotations

from matplotlib.patches import FancyBboxPatch, PathPatch
from matplotlib.path import Path

from style import BRICK, INK, SLATE, TEAL

CHARCOAL_DARK = "#334155"
CHARCOAL_MID = "#64748B"


def draw_sankey(fig) -> None:
    """Render a mass-conserving 4-stage cohort stratification alluvial diagram."""
    fig.set_layout_engine(None)
    ax = fig.add_axes([0.02, 0.04, 0.96, 0.87])
    ax.set_axis_off()

    # Exact flow conservation across 4 stages (total N = 240 at every stage).
    # Chromatic hues encode the 3 biological lineages strictly:
    #   HRD / SBS3 -> DDR-deficient = BRICK (#B54434)
    #   MAPK-act. -> Proliferative  = TEAL  (#1F7A8C)
    #   Euploid WT -> Quiescent     = SLATE (#64748B)
    # Entry (Cohort) and exit (Assay stratum) structural bars stay neutral charcoal.
    stages = [
        (
            "Cohort",
            0.03,
            [
                ("Discovery", 152, CHARCOAL_DARK),
                ("Replication", 88, CHARCOAL_MID),
            ],
        ),
        (
            "Genomic class",
            0.345,
            [
                ("HRD / SBS3", 92, BRICK),
                ("MAPK-act.", 84, TEAL),
                ("Euploid WT", 64, SLATE),
            ],
        ),
        (
            "Transcriptome",
            0.66,
            [
                ("DDR-deficient", 88, BRICK),
                ("Proliferative", 90, TEAL),
                ("Quiescent", 62, SLATE),
            ],
        ),
        (
            "Assay stratum",
            0.97,
            [
                ("PARPi arm", 124, CHARCOAL_DARK),
                ("Control arm", 116, CHARCOAL_MID),
            ],
        ),
    ]

    # Edges: (stage_idx, src_node, dst_node, weight, ribbon_color)
    # Stage 2->3 routes 62 DDR-deficient + 62 non-DDR (= 124) into PARPi arm,
    # matching Panel l's n=62 HRD-high vs n=62 HRD-low randomized PFS cohort.
    flows = [
        # Stage 0 -> Stage 1 (colored by target biological lineage)
        (0, "Discovery", "HRD / SBS3", 60, BRICK),
        (0, "Discovery", "MAPK-act.", 54, TEAL),
        (0, "Discovery", "Euploid WT", 38, SLATE),
        (0, "Replication", "HRD / SBS3", 32, BRICK),
        (0, "Replication", "MAPK-act.", 30, TEAL),
        (0, "Replication", "Euploid WT", 26, SLATE),
        # Stage 1 -> Stage 2 (colored by source biological lineage)
        (1, "HRD / SBS3", "DDR-deficient", 76, BRICK),
        (1, "HRD / SBS3", "Proliferative", 16, BRICK),
        (1, "MAPK-act.", "DDR-deficient", 10, TEAL),
        (1, "MAPK-act.", "Proliferative", 62, TEAL),
        (1, "MAPK-act.", "Quiescent", 12, TEAL),
        (1, "Euploid WT", "DDR-deficient", 2, SLATE),
        (1, "Euploid WT", "Proliferative", 12, SLATE),
        (1, "Euploid WT", "Quiescent", 50, SLATE),
        # Stage 2 -> Stage 3 (colored by source transcriptomic lineage; PARPi = 62 + 62 = 124)
        (2, "DDR-deficient", "PARPi arm", 62, BRICK),
        (2, "DDR-deficient", "Control arm", 26, BRICK),
        (2, "Proliferative", "PARPi arm", 46, TEAL),
        (2, "Proliferative", "Control arm", 44, TEAL),
        (2, "Quiescent", "PARPi arm", 16, SLATE),
        (2, "Quiescent", "Control arm", 46, SLATE),
    ]

    total_n = 240.0
    gap = 0.058
    node_w = 0.023
    usable_h = 0.96

    node_pos: dict[tuple[int, str], tuple[float, float, float, str]] = {}
    for s_idx, (title, x_pos, nodes) in enumerate(stages):
        total_gap = gap * max(len(nodes) - 1, 0)
        scale = (usable_h - total_gap) / total_n
        y_top = 0.98
        if s_idx == 0:
            hx, h_ha = x_pos - node_w * 0.5, "left"
        elif s_idx == len(stages) - 1:
            hx, h_ha = x_pos + node_w * 0.5, "right"
        else:
            hx, h_ha = x_pos, "center"
        ax.text(
            hx,
            1.045,
            title,
            ha=h_ha,
            va="bottom",
            fontsize=7.0,
            fontweight="bold",
            color=INK,
        )
        for name, val, col in nodes:
            h_node = val * scale
            y_bot = y_top - h_node
            node_pos[(s_idx, name)] = (x_pos, y_bot, y_top, col)
            rect = FancyBboxPatch(
                (x_pos - node_w * 0.5, y_bot),
                node_w,
                h_node,
                boxstyle="round,pad=0.0,rounding_size=0.004",
                facecolor=col,
                edgecolor="#1E293B",
                linewidth=0.55,
                zorder=4,
            )
            ax.add_patch(rect)

            y_mid = 0.5 * (y_bot + y_top)
            label_str = f"{name}\n(n = {val})"
            if s_idx == len(stages) - 1:
                tx, ha = x_pos - node_w * 0.85, "right"
            else:
                tx, ha = x_pos + node_w * 0.85, "left"
            ax.text(
                tx,
                y_mid,
                label_str,
                ha=ha,
                va="center",
                fontsize=6.1,
                fontweight="bold" if s_idx in (0, 3) else "normal",
                color=INK,
                bbox={"boxstyle": "round,pad=0.14", "facecolor": "white", "edgecolor": "none", "alpha": 0.80},
                zorder=6,
            )
            y_top = y_bot - gap

    scale_by_stage = [
        (usable_h - gap * max(len(nodes) - 1, 0)) / total_n for _, _, nodes in stages
    ]
    out_cursor = {k: v[2] for k, v in node_pos.items()}
    in_cursor = {k: v[2] for k, v in node_pos.items()}

    for s_idx, src, dst, val, col in flows:
        x0, _, _, _ = node_pos[(s_idx, src)]
        x1, _, _, _ = node_pos[(s_idx + 1, dst)]
        h0 = val * scale_by_stage[s_idx]
        h1 = val * scale_by_stage[s_idx + 1]

        sy_top = out_cursor[(s_idx, src)]
        sy_bot = sy_top - h0
        out_cursor[(s_idx, src)] = sy_bot

        dy_top = in_cursor[(s_idx + 1, dst)]
        dy_bot = dy_top - h1
        in_cursor[(s_idx + 1, dst)] = dy_bot

        sx = x0 + node_w * 0.5
        dx = x1 - node_w * 0.5
        ctrl = 0.48 * (dx - sx)

        verts = [
            (sx, sy_top),
            (sx + ctrl, sy_top),
            (dx - ctrl, dy_top),
            (dx, dy_top),
            (dx, dy_bot),
            (dx - ctrl, dy_bot),
            (sx + ctrl, sy_bot),
            (sx, sy_bot),
            (sx, sy_top),
        ]
        codes = [
            Path.MOVETO,
            Path.CURVE4,
            Path.CURVE4,
            Path.CURVE4,
            Path.LINETO,
            Path.CURVE4,
            Path.CURVE4,
            Path.CURVE4,
            Path.CLOSEPOLY,
        ]
        patch = PathPatch(
            Path(verts, codes),
            facecolor=col,
            edgecolor="none",
            alpha=0.26,
            zorder=2,
        )
        ax.add_patch(patch)

    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.12)
