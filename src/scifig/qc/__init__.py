"""Rendered-output, geometry, color, editorial, parity, and reproducibility QC primitives."""

from __future__ import annotations

from .color import (
    audit_color_set,
    contrast_ratio,
    delta_e76,
    relative_luminance,
)
from .common import (
    _finding,
    audit_repro_lock,
    findings_summary,
    repro_lock,
    sha256_file,
    write_audit_report,
)
from .contracts import (
    audit_accessibility_contract,
    audit_statistics_contract,
)
from .dispatch import audit_outputs
from .editorial import audit_svg_editorial
from .journal import audit_against_journal_profile
from .parity import audit_format_parity
from .pdf import _inset_word_box, _rect_overlap, audit_pdf
from .raster import audit_raster
from .svg import audit_svg

__all__ = [
    "_finding",
    "_inset_word_box",
    "_rect_overlap",
    "audit_accessibility_contract",
    "audit_against_journal_profile",
    "audit_color_set",
    "audit_format_parity",
    "audit_outputs",
    "audit_pdf",
    "audit_raster",
    "audit_repro_lock",
    "audit_statistics_contract",
    "audit_svg",
    "audit_svg_editorial",
    "contrast_ratio",
    "delta_e76",
    "findings_summary",
    "relative_luminance",
    "repro_lock",
    "sha256_file",
    "write_audit_report",
]
