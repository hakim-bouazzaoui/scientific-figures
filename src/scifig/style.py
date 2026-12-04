"""Publication-oriented visual defaults.

The default palette and high-level conventions are a clean implementation of
visual patterns observed in ChenLiu-1996/figures4papers. No upstream source code
is copied here. See docs/REFERENCE_SOURCES.md for provenance and licensing notes.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

import matplotlib as mpl
from matplotlib.colors import to_rgb

from .resource_loader import load_domain_profile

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
    "teal_deep": "#1F7A8C",
    "violet": "#9A4D8E",
    "gray_mid": "#767676",
    "gray_dark": "#4D4D4D",
    "gray_deep": "#272727",
    "concept_gray": "#6F6F6F",
}

DEFAULT_COLORS = (
    PALETTE["blue_main"],
    PALETTE["red_strong"],
    PALETTE["teal_deep"],
    PALETTE["violet"],
    PALETTE["blue_secondary"],
    PALETTE["gray_dark"],
)

_DOMAIN_FORBIDDEN_RC_KEYS: frozenset[str] = frozenset(
    {
        # Canvas geometry & DPI
        "figure.figsize",
        "figure.dpi",
        "savefig.dpi",
        "savefig.bbox",
        # Palette / color cycle / colormap
        "axes.prop_cycle",
        "image.cmap",
        # Background / transparency / dark mode
        "figure.facecolor",
        "axes.facecolor",
        "savefig.facecolor",
        "savefig.edgecolor",
        "savefig.transparent",
        # Typography, font sizes & journal lineweights
        "font.family",
        "font.sans-serif",
        "font.serif",
        "font.monospace",
        "font.size",
        "font.weight",
        "axes.titlesize",
        "axes.labelsize",
        "xtick.labelsize",
        "ytick.labelsize",
        "legend.fontsize",
        "legend.title_fontsize",
        "figure.titlesize",
        "figure.labelsize",
        "text.usetex",
        "pdf.fonttype",
        "ps.fonttype",
        "svg.fonttype",
        "axes.linewidth",
        "lines.linewidth",
        "patch.linewidth",
        "xtick.major.width",
        "ytick.major.width",
    }
)

_ACTIVE_DOMAIN_RESTORE: dict[str, Any] = {}


@dataclass(frozen=True)
class FigureStyle:
    """Physical/typographic defaults for quantitative scientific figures."""

    font_size: float = 16
    axes_linewidth: float = 2.5
    line_width: float = 2.4
    font_family: tuple[str, ...] = (
        "Arial",
        "Helvetica",
        "Liberation Sans",
        "DejaVu Sans",
        "sans-serif",
    )
    use_tex: bool = False
    show_top_spine: bool = False
    show_right_spine: bool = False
    legend_frame: bool = False
    svg_text_editable: bool = True
    pdf_fonttype: int = 42


def _style_to_rc(style: FigureStyle) -> dict[str, Any]:
    return {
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


def get_domain_defaults(
    domain_profile: str | dict[str, Any] | None,
) -> dict[str, Any]:
    """Return the parsed domain profile dictionary, or an empty dict if None."""

    if domain_profile is None:
        return {}
    if isinstance(domain_profile, str):
        return load_domain_profile(domain_profile)
    if isinstance(domain_profile, dict):
        return dict(domain_profile)
    raise TypeError(
        f"domain_profile must be a profile name, mapping, or None; got {type(domain_profile).__name__}"
    )


def resolve_domain_rc(
    domain_profile: str | dict[str, Any] | None,
) -> dict[str, Any]:
    """Extract safe, non-locking Matplotlib rcParams from a domain profile.

    Typography, canvas geometry, color palettes, and background/transparency keys
    are always stripped so domain conventions never override journal/medium profiles.
    """

    profile = get_domain_defaults(domain_profile)
    if not profile:
        return {}
    raw_rc = profile.get("rc_defaults")
    if raw_rc is None:
        return {}
    if not isinstance(raw_rc, dict):
        raise TypeError("domain profile rc_defaults must be a mapping")
    return {
        key: value
        for key, value in raw_rc.items()
        if key not in _DOMAIN_FORBIDDEN_RC_KEYS
    }


def _validate_rc_updates(updates: dict[str, Any]) -> None:
    """Validate rcParam keys and values against Matplotlib without mutating rcParams."""

    for key, value in updates.items():
        if key not in mpl.rcParams:
            raise KeyError(f"{key!r} is not a valid rcParam")
        validator = mpl.rcParams.validate.get(key)
        if validator is not None:
            validator(value)


def apply_publication_style(
    style: FigureStyle | None = None,
    *,
    domain_profile: str | dict[str, Any] | None = None,
) -> FigureStyle:
    """Apply the repository house defaults and optional domain conventions to rcParams.

    Precedence enforced here:
    house defaults < optional ``domain_profile`` < explicit ``FigureStyle`` overrides.
    Journal or medium-specific profiles may override these values afterwards.
    """

    house = FigureStyle()
    house_rc = _style_to_rc(house)
    domain_rc = resolve_domain_rc(domain_profile)
    style_rc = _style_to_rc(style) if style is not None else None

    merged = dict(house_rc)
    merged.update(domain_rc)
    if style_rc is not None:
        for key, value in style_rc.items():
            if value != house_rc[key]:
                merged[key] = value

    _validate_rc_updates(domain_rc)
    _validate_rc_updates(merged)

    if _ACTIVE_DOMAIN_RESTORE:
        mpl.rcParams.update(_ACTIVE_DOMAIN_RESTORE)
        _ACTIVE_DOMAIN_RESTORE.clear()

    for key in domain_rc:
        if key not in house_rc:
            _ACTIVE_DOMAIN_RESTORE[key] = copy.deepcopy(mpl.rcParams[key])

    mpl.rcParams.update(merged)
    return style or house


def is_dark(color: str, threshold: float = 0.52) -> bool:
    """Return True when a color is dark enough to prefer light overlaid text."""

    red, green, blue = to_rgb(color)
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return luminance < threshold
