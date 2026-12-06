"""Journal profile compliance QC primitives."""

from __future__ import annotations

import re
from typing import Any, Mapping

from .common import _finding


def audit_against_journal_profile(
    reports: list[dict[str, Any]],
    profile: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate rendered PDF and raster audit reports against explicit journal requirements."""

    requirements = profile.get("requirements") or {}
    if not isinstance(requirements, Mapping):
        requirements = {}

    findings: list[dict[str, Any]] = []

    min_dpi = requirements.get("minimum_raster_dpi")
    if min_dpi is None and isinstance(requirements.get("dpi"), Mapping):
        min_dpi = requirements["dpi"].get("photo")
    if min_dpi is not None:
        required_dpi = float(min_dpi)
        for report in reports:
            if report.get("kind") != "raster":
                continue
            dpi = report.get("dpi")
            if isinstance(dpi, (list, tuple)) and len(dpi) >= 2:
                dx, dy = float(dpi[0]), float(dpi[1])
            else:
                dx, dy = 0.0, 0.0
            if dx < required_dpi - 0.5 or dy < required_dpi - 0.5:
                findings.append(
                    _finding(
                        "warning",
                        "journal_raster_dpi_below_minimum",
                        f"{report.get('path')}: raster DPI ({dx:.1f}, {dy:.1f}) is below journal minimum {required_dpi}",
                        path=report.get("path"),
                        dpi=[round(dx, 1), round(dy, 1)],
                        minimum_raster_dpi=required_dpi,
                    )
                )

    min_font_req = requirements.get("min_font_pt")
    if min_font_req is None:
        min_font_req = requirements.get("min_font")
    if min_font_req is not None:
        required_min_font = float(min_font_req)
        for report in reports:
            if report.get("kind") != "pdf":
                continue
            pdf_min_font = report.get("min_font_pt")
            if pdf_min_font is not None and float(pdf_min_font) < required_min_font - 0.05:
                findings.append(
                    _finding(
                        "warning",
                        "journal_font_too_small",
                        f"{report.get('path')}: minimum font size {pdf_min_font} pt is below journal minimum {required_min_font} pt",
                        path=report.get("path"),
                        min_font_pt=pdf_min_font,
                        required_min_font_pt=required_min_font,
                    )
                )

    allowed_families = requirements.get("allowed_font_families")
    if isinstance(allowed_families, (list, tuple)) and allowed_families:
        allowed_norm = [
            re.sub(r"[\s\-_]+", "", str(fam).lower())
            for fam in allowed_families
            if str(fam).strip()
        ]
        for report in reports:
            if report.get("kind") != "pdf":
                continue
            for font in report.get("fonts", []):
                raw_base = str(font.get("basefont") or "")
                cleaned = re.sub(r"^[A-Z]{6}\+", "", raw_base)
                cleaned_norm = re.sub(r"[\s\-_]+", "", cleaned.lower())
                if cleaned_norm and not any(
                    fam in cleaned_norm for fam in allowed_norm
                ):
                    findings.append(
                        _finding(
                            "warning",
                            "journal_disallowed_font",
                            f"{report.get('path')}: font {cleaned!r} is not in allowed families {list(allowed_families)}",
                            path=report.get("path"),
                            font=cleaned,
                            allowed_font_families=list(allowed_families),
                        )
                    )

    widths = requirements.get("widths")
    if isinstance(widths, Mapping) and widths:
        numeric_widths = [
            float(val)
            for val in widths.values()
            if isinstance(val, (int, float)) and not isinstance(val, bool)
        ]
        if numeric_widths:
            max_width_mm = max(numeric_widths)
            for report in reports:
                if report.get("kind") != "pdf":
                    continue
                width_mm = report.get("width_mm")
                if width_mm is not None and float(width_mm) > max_width_mm + 0.5:
                    findings.append(
                        _finding(
                            "warning",
                            "journal_width_exceeds_maximum",
                            f"{report.get('path')}: PDF width {width_mm} mm exceeds journal maximum {max_width_mm} mm",
                            path=report.get("path"),
                            width_mm=width_mm,
                            max_width_mm=max_width_mm,
                        )
                    )

    return {
        "journal": profile.get("journal"),
        "status": profile.get("status"),
        "findings": findings,
    }
