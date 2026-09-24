"""Publication-oriented visual defaults.

The default palette and high-level conventions are a clean implementation of
visual patterns observed in ChenLiu-1996/figures4papers. No upstream source code
is copied here. See docs/REFERENCE_SOURCES.md for provenance and licensing notes.
"""

from __future__ import annotations

from dataclasses import dataclass

import matplotlib as mpl
from matplotlib.colors import to_rgb


PALETTE: dict[str, str] = {
    "blue_main": "#0F4D92",
    "blue_secondary": "#3775BA",
    "green_1": "#DDF3DE",
    "green_2": "#AADCA9",
    "green_3": "#8BCF8B",
    "red_1": "#F6CFCB",
    "red_2": "#E9A6A1",
    "red_strong": "#B64342",
    "neutral": "#CFCECE",
    "highlight": "#FFD700",
    "teal": "#42949E",
    "violet": "#9A4D8E",
    "gray_mid": "#767676",
    "gray_dark": "#4D4D4D",
    "gray_deep": "#272727",
    "concept_gray": "#6F6F6F",
}

DEFAULT_COLORS = (
    PALETTE["blue_main"],
    PALETTE["green_3"],
    PALETTE["red_strong"],
    PALETTE["teal"],
    PALETTE["violet"],
    PALETTE["neutral"],
)


@dataclass(frozen=True)
class FigureStyle:
    """Physical/typographic defaults for quantitative scientific figures."""

    font_size: float = 16
    axes_linewidth: float = 2.5
    line_width: float = 2.4
    font_family: tuple[str, ...] = ("Arial", "Helvetica", "DejaVu Sans", "sans-serif")
    use_tex: bool = False
    show_top_spine: bool = False
    show_right_spine: bool = False
    legend_frame: bool = False
    svg_text_editable: bool = True
    pdf_fonttype: int = 42


def apply_publication_style(style: FigureStyle | None = None) -> FigureStyle:
    """Apply the repository house defaults to Matplotlib rcParams.

    Call once at the start of a plotting script. Journal or medium-specific
    profiles may override these values afterwards.
    """

    style = style or FigureStyle()
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": list(style.font_family),
            "font.size": style.font_size,
            "axes.linewidth": style.axes_linewidth,
            "axes.spines.top": style.show_top_spine,
            "axes.spines.right": style.show_right_spine,
            "legend.frameon": style.legend_frame,
            "lines.linewidth": style.line_width,
            "text.usetex": style.use_tex,
            "svg.fonttype": "none" if style.svg_text_editable else "path",
            "pdf.fonttype": style.pdf_fonttype,
            "ps.fonttype": style.pdf_fonttype,
            "savefig.facecolor": "white",
            "savefig.edgecolor": "none",
        }
    )
    return style


def is_dark(color: str, threshold: float = 0.52) -> bool:
    """Return True when a color is dark enough to prefer light overlaid text."""

    red, green, blue = to_rgb(color)
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return luminance < threshold
