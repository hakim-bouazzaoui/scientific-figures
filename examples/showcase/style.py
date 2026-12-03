"""Shared editorial palette and typography for the 12-panel scifig + Fignimble showcase."""

from __future__ import annotations

from fignimble import Labels, Style

NAVY = "#1B4965"
TEAL = "#1F7A8C"
STEEL = "#4A7C9B"
BRICK = "#B54434"
SLATE = "#64748B"
MUTED_SLATE = "#94A3B8"
LIGHT_BORDER = "#CBD5E1"
CARD_BG = "#F8FAFC"
INK = "#0F172A"
COHORT_TONES = ("#1B4965", "#2E6F95", "#5C9EAD", "#1F7A8C")

STYLE = Style(
    font="Liberation Sans",
    size=6.8,
    linewidth=0.65,
    min_font=5.0,
    min_dpi=300,
    despine=True,
    align_axes=False,
    labels=Labels(
        format="{}",
        case="lower",
        font="Liberation Sans",
        size=10.5,
        weight="bold",
        color=INK,
        dx=-3.2,
        dy=-0.8,
        align=True,
    ),
    rc={
        "font.family": "sans-serif",
        "font.sans-serif": ["Liberation Sans", "Arial", "Helvetica", "DejaVu Sans"],
        "axes.edgecolor": "#1E293B",
        "xtick.color": "#1E293B",
        "ytick.color": "#1E293B",
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.major.size": 2.6,
        "ytick.major.size": 2.6,
        "legend.frameon": False,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
    },
)
