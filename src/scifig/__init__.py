"""Core utilities for scientific-figures."""

from .contract import (
    canonical_contract_sha256,
    load_contract,
    new_contract,
    validate_contract,
)
from .derivatives import derive_medium, derive_powerpoint_bundle
from .export import finalize_figure
from .figure_set import audit_figure_set, build_figure_set, load_figure_set
from .layout import (
    add_panel_label,
    audit_alignment_manifest,
    named_panel_bbox_points,
    panel_bbox_points,
    write_geometry_manifest,
)
from .manifest import (
    audit_figure_manifest,
    build_figure_manifest,
    write_manifest,
)
from .palette import (
    audit_palette_contracts,
    canonical_palette_sha256,
    freeze_paper_palette,
    load_paper_palette,
    validate_paper_palette,
)
from .plots import (
    make_forest_plot,
    make_grouped_bar,
    make_heatmap,
    make_scatter,
    make_trend,
)
from .qc import audit_color_set, audit_outputs, audit_pdf, audit_raster
from .registry import candidate_renderers, get_renderer, route_renderer
from .style import FigureStyle, PALETTE, apply_publication_style, is_dark
from .text_artifacts import build_text_artifacts

__all__ = [
    "FigureStyle",
    "PALETTE",
    "add_panel_label",
    "apply_publication_style",
    "audit_alignment_manifest",
    "audit_color_set",
    "audit_figure_manifest",
    "audit_figure_set",
    "audit_outputs",
    "audit_palette_contracts",
    "audit_pdf",
    "audit_raster",
    "build_figure_manifest",
    "build_figure_set",
    "build_text_artifacts",
    "candidate_renderers",
    "canonical_contract_sha256",
    "canonical_palette_sha256",
    "derive_medium",
    "derive_powerpoint_bundle",
    "finalize_figure",
    "freeze_paper_palette",
    "get_renderer",
    "is_dark",
    "load_contract",
    "load_figure_set",
    "load_paper_palette",
    "make_forest_plot",
    "make_grouped_bar",
    "make_heatmap",
    "make_scatter",
    "make_trend",
    "named_panel_bbox_points",
    "new_contract",
    "panel_bbox_points",
    "route_renderer",
    "validate_contract",
    "validate_paper_palette",
    "write_geometry_manifest",
    "write_manifest",
]
