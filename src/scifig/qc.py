"""Rendered-output, geometry, color, and reproducibility QC primitives."""

from __future__ import annotations

import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable, Mapping

from .export import read_png_dpi


def sha256_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def repro_lock(
    *,
    data_files: list[str | Path] | None = None,
    code_files: list[str | Path] | None = None,
    output_files: list[str | Path] | None = None,
) -> dict[str, dict[str, str]]:
    """Backward-compatible deterministic hash manifest."""

    def group(paths: list[str | Path] | None) -> dict[str, str]:
        return {str(Path(path)): sha256_file(path) for path in paths or []}

    return {
        "data_hashes": group(data_files),
        "code_hashes": group(code_files),
        "output_hashes": group(output_files),
    }


def audit_repro_lock(lock: dict[str, dict[str, str]]) -> list[str]:
    reasons: list[str] = []
    for group_name in ("data_hashes", "code_hashes", "output_hashes"):
        for raw_path, expected in lock.get(group_name, {}).items():
            path = Path(raw_path)
            if not path.is_file():
                reasons.append(f"{group_name}: missing {raw_path}")
            elif sha256_file(path) != expected:
                reasons.append(f"{group_name}: hash drift {raw_path}")
    return reasons


def _finding(
    severity: str,
    code: str,
    message: str,
    **extra: Any,
) -> dict[str, Any]:
    return {"severity": severity, "code": code, "message": message, **extra}


def audit_raster(
    path: str | Path,
    *,
    min_width_px: int = 64,
    min_height_px: int = 64,
    min_luma_stddev: float = 1.0,
    min_dpi: float | None = None,
) -> dict[str, Any]:
    """Detect empty, tiny, all-transparent, near-blank, or low-DPI raster outputs."""

    try:
        from PIL import Image, ImageStat
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Raster QC requires Pillow; install scientific-figures[qc]"
        ) from exc

    target = Path(path)
    findings: list[dict[str, Any]] = []
    if not target.is_file() or target.stat().st_size == 0:
        return {
            "path": str(target),
            "kind": "raster",
            "findings": [
                _finding(
                    "error",
                    "missing_or_empty",
                    "raster output is missing or empty",
                )
            ],
        }

    with Image.open(target) as image:
        width, height = image.size
        if target.suffix.lower() == ".png":
            dx, dy = read_png_dpi(target)
        else:
            raw_dpi = image.info.get("dpi")
            if isinstance(raw_dpi, (tuple, list)) and len(raw_dpi) >= 2:
                try:
                    dx, dy = float(raw_dpi[0]), float(raw_dpi[1])
                except (TypeError, ValueError):
                    dx, dy = 0.0, 0.0
            else:
                dx, dy = 0.0, 0.0

        dpi_pair = (
            [round(dx, 1), round(dy, 1)]
            if (dx > 0.0 and dy > 0.0)
            else [0.0, 0.0]
        )
        if min_dpi is not None and (dx < min_dpi - 0.5 or dy < min_dpi - 0.5):
            findings.append(
                _finding(
                    "warning",
                    "low_or_missing_dpi",
                    f"raster DPI ({dx:.1f}, {dy:.1f}) is below required {min_dpi}",
                    dpi=dpi_pair,
                    min_dpi=min_dpi,
                )
            )

        if width < min_width_px or height < min_height_px:
            findings.append(
                _finding(
                    "error",
                    "tiny_raster",
                    f"raster is only {width}x{height} px",
                    width_px=width,
                    height_px=height,
                )
            )

        if "A" in image.getbands():
            alpha = image.getchannel("A")
            extrema = alpha.getextrema()
            if extrema == (0, 0):
                findings.append(
                    _finding(
                        "error",
                        "fully_transparent",
                        "all raster pixels are fully transparent",
                    )
                )

        luma = image.convert("L")
        stat = ImageStat.Stat(luma)
        stddev = float(stat.stddev[0])
        mean = float(stat.mean[0])
        extrema = tuple(int(v) for v in luma.getextrema())
        if stddev < min_luma_stddev:
            findings.append(
                _finding(
                    "error",
                    "near_blank",
                    f"luminance standard deviation is only {stddev:.3f}",
                    luma_stddev=stddev,
                    luma_mean=mean,
                )
            )
        elif extrema[1] - extrema[0] < 4:
            findings.append(
                _finding(
                    "warning",
                    "low_dynamic_range",
                    f"luminance range is only {extrema[0]}..{extrema[1]}",
                    luma_range=list(extrema),
                )
            )

    return {
        "path": str(target),
        "kind": "raster",
        "sha256": sha256_file(target),
        "width_px": width,
        "height_px": height,
        "dpi": dpi_pair,
        "luma_mean": round(mean, 4),
        "luma_stddev": round(stddev, 4),
        "findings": findings,
    }


def _rect_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> tuple[float, float, float]:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    area = max(0.0, width) * max(0.0, height)
    return max(0.0, width), max(0.0, height), area


def _inset_word_box(
    box: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    inset = 0.16 * (box[3] - box[1])
    return (box[0], box[1] + inset, box[2], box[3] - inset)


def audit_pdf(
    path: str | Path,
    *,
    require_embedded_fonts: bool = True,
    collision_area_pt2: float = 1.0,
    qa_overlay_path: str | Path | None = None,
) -> dict[str, Any]:
    """Audit PDF text extraction, fonts, replacement glyphs, dimensions, and text collisions."""

    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "PDF QC requires PyMuPDF; install scientific-figures[qc]"
        ) from exc

    target = Path(path)
    if not target.is_file() or target.stat().st_size == 0:
        return {
            "path": str(target),
            "kind": "pdf",
            "findings": [
                _finding(
                    "error",
                    "missing_or_empty",
                    "PDF output is missing or empty",
                )
            ],
        }

    doc = pymupdf.open(target)
    findings: list[dict[str, Any]] = []
    font_records: dict[tuple[int, str], dict[str, Any]] = {}
    collision_boxes: list[
        tuple[int, tuple[float, float, float, float]]
    ] = []
    total_text_chars = 0
    font_sizes: list[float] = []

    if len(doc) > 0:
        first_rect = doc[0].rect
        width_mm = round(first_rect.width * 25.4 / 72.0, 2)
        height_mm = round(first_rect.height * 25.4 / 72.0, 2)
    else:
        width_mm = 0.0
        height_mm = 0.0

    for page_index, page in enumerate(doc):
        text = page.get_text("text") or ""
        total_text_chars += len(text)
        if "\ufffd" in text:
            findings.append(
                _finding(
                    "error",
                    "replacement_glyph",
                    f"Unicode replacement glyph found on page {page_index + 1}",
                    page=page_index + 1,
                )
            )

        text_dict = page.get_text("dict") or {}
        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    if str(span.get("text", "")).strip():
                        size = span.get("size")
                        if size is not None and float(size) > 0:
                            font_sizes.append(float(size))

        for font in page.get_fonts(full=True):
            xref = int(font[0])
            basefont = str(font[3]) if len(font) > 3 else "unknown"
            key = (xref, basefont)
            if key in font_records:
                continue
            embedded = False
            if xref > 0:
                try:
                    extracted = doc.extract_font(xref)
                    embedded = bool(
                        extracted and len(extracted) >= 4 and extracted[3]
                    )
                except Exception:
                    embedded = False
            font_records[key] = {
                "xref": xref,
                "basefont": basefont,
                "embedded": embedded,
            }
            if require_embedded_fonts and not embedded:
                findings.append(
                    _finding(
                        "warning",
                        "font_not_embedded",
                        f"font {basefont!r} is not embedded",
                        page=page_index + 1,
                        font=basefont,
                        xref=xref,
                    )
                )

        words = page.get_text("words") or []
        word_boxes: list[tuple[float, float, float, float, str]] = []
        for word in words:
            x0, y0, x1, y1 = map(float, word[:4])
            label = str(word[4])
            if not label.strip():
                continue
            word_boxes.append((x0, y0, x1, y1, label))
            rect = page.rect
            if (
                x0 < -0.5
                or y0 < -0.5
                or x1 > rect.width + 0.5
                or y1 > rect.height + 0.5
            ):
                findings.append(
                    _finding(
                        "warning",
                        "text_outside_page",
                        f"text {label!r} extends outside page bounds",
                        page=page_index + 1,
                        text=label,
                    )
                )

        for index, first in enumerate(word_boxes):
            box_a = first[:4]
            inset_a = _inset_word_box(box_a)
            area_a = max(
                0.0,
                (inset_a[2] - inset_a[0]) * (inset_a[3] - inset_a[1]),
            )
            for second in word_boxes[index + 1 :]:
                box_b = second[:4]
                inset_b = _inset_word_box(box_b)
                _, _, area = _rect_overlap(inset_a, inset_b)
                if area <= collision_area_pt2:
                    continue
                area_b = max(
                    0.0,
                    (inset_b[2] - inset_b[0]) * (inset_b[3] - inset_b[1]),
                )
                if (
                    min(area_a, area_b) <= 0
                    or area / min(area_a, area_b) < 0.08
                ):
                    continue
                findings.append(
                    _finding(
                        "warning",
                        "text_collision",
                        f"overlapping text: {first[4]!r} / {second[4]!r}",
                        page=page_index + 1,
                        overlap_area_pt2=round(area, 3),
                    )
                )
                collision_boxes.extend(
                    [
                        (page_index, tuple(box_a)),
                        (page_index, tuple(box_b)),
                    ]
                )

    if total_text_chars == 0:
        findings.append(
            _finding(
                "warning",
                "no_extractable_text",
                "PDF contains no extractable text; text may have been outlined or rasterized",
            )
        )

    overlay_written = None
    if qa_overlay_path and collision_boxes:
        overlay_doc = pymupdf.open(target)
        for page_index, box in collision_boxes:
            page = overlay_doc[page_index]
            rect = pymupdf.Rect(*box)
            annot = page.add_rect_annot(rect)
            annot.set_colors(stroke=(1, 0, 0))
            annot.set_border(width=0.8)
            annot.update()
        overlay_target = Path(qa_overlay_path)
        overlay_target.parent.mkdir(parents=True, exist_ok=True)
        overlay_doc.save(overlay_target)
        overlay_doc.close()
        overlay_written = str(overlay_target)

    page_count = len(doc)
    doc.close()
    return {
        "path": str(target),
        "kind": "pdf",
        "sha256": sha256_file(target),
        "page_count": page_count,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "min_font_pt": round(min(font_sizes), 2) if font_sizes else None,
        "max_font_pt": round(max(font_sizes), 2) if font_sizes else None,
        "extractable_text_chars": total_text_chars,
        "fonts": sorted(
            font_records.values(),
            key=lambda item: (item["basefont"], item["xref"]),
        ),
        "qa_overlay": overlay_written,
        "findings": findings,
    }


def audit_svg(path: str | Path) -> dict[str, Any]:
    """Audit SVG XML validity, viewport geometry, extractable text, external links, and typography."""

    target = Path(path)
    if not target.is_file() or target.stat().st_size == 0:
        return {
            "path": str(target),
            "kind": "svg",
            "findings": [
                _finding(
                    "error",
                    "missing_or_empty",
                    "SVG output is missing or empty",
                )
            ],
        }

    raw = target.read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        return {
            "path": str(target),
            "kind": "svg",
            "findings": [
                _finding(
                    "error",
                    "missing_or_empty",
                    "SVG output is missing or empty",
                )
            ],
        }

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        return {
            "path": str(target),
            "kind": "svg",
            "sha256": sha256_file(target),
            "findings": [
                _finding(
                    "error",
                    "invalid_svg_xml",
                    f"SVG XML could not be parsed: {exc}",
                )
            ],
        }

    findings: list[dict[str, Any]] = []
    root_tag = root.tag.split("}", 1)[-1]
    if root_tag != "svg":
        findings.append(
            _finding(
                "error",
                "invalid_svg_root",
                f"expected <svg> root element, got <{root_tag}>",
            )
        )

    view_box = root.attrib.get("viewBox")
    if not view_box or not view_box.strip():
        findings.append(
            _finding(
                "warning",
                "missing_viewbox",
                "SVG root element is missing a viewBox attribute",
            )
        )

    width_attr = root.attrib.get("width")
    height_attr = root.attrib.get("height")
    if not width_attr or not height_attr:
        findings.append(
            _finding(
                "warning",
                "missing_dimensions",
                "SVG root element is missing explicit width or height attributes",
                width=width_attr,
                height=height_attr,
            )
        )

    total_text_chars = 0
    saw_replacement_glyph = False
    for element in root.iter():
        tag = element.tag.split("}", 1)[-1]
        if tag == "text":
            full_text = "".join(element.itertext())
            if "\ufffd" in full_text and not saw_replacement_glyph:
                saw_replacement_glyph = True
                findings.append(
                    _finding(
                        "error",
                        "replacement_glyph",
                        "Unicode replacement glyph found in SVG text",
                    )
                )
            stripped = full_text.strip()
            if stripped:
                total_text_chars += len(stripped)
                tics = [
                    token
                    for token in ("\u2014", "->", "=>")
                    if token in stripped
                ]
                if tics:
                    findings.append(
                        _finding(
                            "warning",
                            "llm_typography_tic",
                            f"SVG text contains discouraged typography ({', '.join(tics)}): {stripped!r}",
                            text=stripped,
                            tics=tics,
                        )
                    )
        elif tag == "image":
            for attr_name, attr_val in element.attrib.items():
                if attr_name.split("}", 1)[-1] == "href":
                    href = str(attr_val).strip()
                    if href.lower().startswith(("http://", "https://")):
                        findings.append(
                            _finding(
                                "warning",
                                "external_image_href",
                                f"SVG <image> references external URL: {href}",
                                href=href,
                            )
                        )

    return {
        "path": str(target),
        "kind": "svg",
        "sha256": sha256_file(target),
        "viewBox": view_box,
        "width": width_attr,
        "height": height_attr,
        "extractable_text_chars": total_text_chars,
        "findings": findings,
    }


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


def _srgb_channel(value: float) -> float:
    return (
        value / 12.92
        if value <= 0.04045
        else ((value + 0.055) / 1.055) ** 2.4
    )


def _hex_rgb(color: str) -> tuple[float, float, float]:
    value = color.lstrip("#")
    if len(value) != 6:
        raise ValueError(f"Expected #RRGGBB color, got {color!r}")
    return tuple(
        int(value[index : index + 2], 16) / 255.0
        for index in (0, 2, 4)
    )  # type: ignore[return-value]


def relative_luminance(color: str) -> float:
    red, green, blue = (
        _srgb_channel(channel) for channel in _hex_rgb(color)
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first: str, second: str) -> float:
    high, low = sorted(
        (relative_luminance(first), relative_luminance(second)),
        reverse=True,
    )
    return (high + 0.05) / (low + 0.05)


def _rgb_to_lab(color: str) -> tuple[float, float, float]:
    r, g, b = (_srgb_channel(channel) for channel in _hex_rgb(color))
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = (0.2126729 * r + 0.7151522 * g + 0.0721750 * b) / 1.00000
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883

    delta = 6 / 29

    def f(value: float) -> float:
        return (
            value ** (1 / 3)
            if value > delta**3
            else value / (3 * delta**2) + 4 / 29
        )

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e76(first: str, second: str) -> float:
    a = _rgb_to_lab(first)
    b = _rgb_to_lab(second)
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def audit_color_set(
    colors: Mapping[str, str],
    *,
    background: str = "#FFFFFF",
    min_contrast: float = 3.0,
    min_delta_e: float = 12.0,
) -> dict[str, Any]:
    """Check contrast and basic perceptual separation.

    Delta-E is a general perceptual-distance screen, not a color-vision-
    deficiency simulation. Figures encoding categories by color alone still
    need redundant markers, line styles, labels, or hatching when appropriate.
    """

    findings: list[dict[str, Any]] = []
    items = [
        (str(name), str(color).upper())
        for name, color in colors.items()
    ]
    for name, color in items:
        ratio = contrast_ratio(color, background)
        if ratio < min_contrast:
            findings.append(
                _finding(
                    "warning",
                    "low_background_contrast",
                    f"{name!r} has contrast {ratio:.2f}:1 against {background}",
                    role=name,
                    color=color,
                    contrast=round(ratio, 3),
                )
            )
    for index, (name_a, color_a) in enumerate(items):
        for name_b, color_b in items[index + 1 :]:
            distance = delta_e76(color_a, color_b)
            if distance < min_delta_e:
                findings.append(
                    _finding(
                        "warning",
                        "low_color_separation",
                        (
                            f"{name_a!r} and {name_b!r} are close in CIELAB "
                            f"(ΔE76={distance:.1f})"
                        ),
                        roles=[name_a, name_b],
                        delta_e76=round(distance, 3),
                    )
                )
    return {
        "background": background,
        "min_contrast": min_contrast,
        "min_delta_e76": min_delta_e,
        "findings": findings,
    }


def audit_accessibility_contract(
    contract: Mapping[str, Any],
) -> dict[str, Any]:
    """Audit contract-level accessibility declarations independently of color."""

    accessibility = contract.get("accessibility") or {}
    findings: list[dict[str, Any]] = []
    if not isinstance(accessibility, Mapping):
        return {
            "findings": [
                _finding(
                    "error",
                    "invalid_accessibility_contract",
                    "accessibility must be a mapping",
                )
            ]
        }
    if accessibility.get("color_only_encoding") is True:
        findings.append(
            _finding(
                "warning",
                "color_only_encoding",
                "categories are declared as color-only; add labels, markers, line styles, or hatching",
            )
        )
    if contract.get("purpose") == "web" and not accessibility.get("alt_text"):
        findings.append(
            _finding(
                "warning",
                "missing_alt_text",
                "web figure contract has no accessibility.alt_text",
            )
        )
    redundant = accessibility.get("redundant_encodings")
    if (
        accessibility.get("color_only_encoding") is False
        and redundant is not None
        and not isinstance(redundant, list)
    ):
        findings.append(
            _finding(
                "warning",
                "invalid_redundant_encodings",
                "accessibility.redundant_encodings should be a list",
            )
        )
    return {"findings": findings}


def _is_finite_real(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _is_valid_prob(value: Any) -> bool:
    return _is_finite_real(value) and 0.0 <= float(value) <= 1.0


def audit_statistics_contract(
    contract: Mapping[str, Any],
    *,
    project_root: str | Path = ".",
    stats_payload: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Audit contract-level statistical integrity invariants and linked ``stats.json`` provenance.

    Preserves 100% backward compatibility with legacy contracts where
    ``contract["statistics"]`` is absent or empty ``{}`` (producing zero findings).
    """

    from .stats.schema import (
        StatsValidationError,
        canonical_stats_sha256,
        load_stats_result,
        stats_validation_errors,
    )

    figure_id = contract.get("figure_id")
    raw_stats = contract.get("statistics")
    if raw_stats is None:
        stats: Mapping[str, Any] = {}
    elif not isinstance(raw_stats, Mapping):
        return {
            "figure_id": figure_id,
            "stats_file": None,
            "findings": [
                _finding(
                    "error",
                    "invalid_statistics_contract",
                    "statistics must be a mapping",
                )
            ],
        }
    else:
        stats = raw_stats

    if not stats and stats_payload is None:
        return {
            "figure_id": figure_id,
            "stats_file": None,
            "findings": [],
        }

    findings: list[dict[str, Any]] = []

    # 1. Resolve stats_file / results_file and verify schema + SHA-256 hash
    raw_sf = stats.get("stats_file")
    raw_rf = stats.get("results_file")
    sf_clean: str | None = None
    rf_clean: str | None = None

    if isinstance(raw_sf, str):
        if raw_sf.strip():
            sf_clean = raw_sf.strip()
        else:
            findings.append(
                _finding(
                    "error",
                    "invalid_stats_file_reference",
                    "statistics.stats_file must not be empty or whitespace-only",
                )
            )
    elif raw_sf is not None:
        findings.append(
            _finding(
                "error",
                "invalid_stats_file_reference",
                "statistics.stats_file must be a string or null",
            )
        )

    if isinstance(raw_rf, str):
        if raw_rf.strip():
            rf_clean = raw_rf.strip()
        else:
            findings.append(
                _finding(
                    "error",
                    "invalid_stats_file_reference",
                    "statistics.results_file must not be empty or whitespace-only",
                )
            )
    elif raw_rf is not None:
        findings.append(
            _finding(
                "error",
                "invalid_stats_file_reference",
                "statistics.results_file must be a string or null",
            )
        )

    if sf_clean and rf_clean and sf_clean != rf_clean:
        findings.append(
            _finding(
                "error",
                "conflicting_stats_file_refs",
                f"statistics.stats_file ({sf_clean!r}) conflicts with statistics.results_file ({rf_clean!r})",
                stats_file=sf_clean,
                results_file=rf_clean,
            )
        )

    stats_ref = sf_clean or rf_clean
    expected_sha = stats.get("stats_sha256")
    if expected_sha and not stats_ref:
        findings.append(
            _finding(
                "error",
                "stats_sha256_without_file",
                "statistics.stats_sha256 is set without statistics.stats_file or statistics.results_file",
            )
        )

    loaded_payload: dict[str, Any] | None = None
    if stats_ref:
        ref_path = Path(stats_ref)
        resolved_path = ref_path if ref_path.is_absolute() else (Path(project_root) / ref_path)
        if not resolved_path.is_file():
            findings.append(
                _finding(
                    "error",
                    "missing_stats_file",
                    f"Declared stats file does not exist: {resolved_path}",
                    stats_file=stats_ref,
                    path=str(resolved_path),
                )
            )
        else:
            actual_file_sha = sha256_file(resolved_path)
            try:
                loaded_payload = load_stats_result(resolved_path)
            except (StatsValidationError, OSError, ValueError) as exc:
                findings.append(
                    _finding(
                        "error",
                        "invalid_stats_file",
                        f"Declared stats file failed parsing or schema validation: {exc}",
                        stats_file=stats_ref,
                        path=str(resolved_path),
                    )
                )
            if isinstance(expected_sha, str) and expected_sha.strip():
                expected_norm = expected_sha.strip().lower()
                matches_file = actual_file_sha.lower() == expected_norm
                matches_canonical = (
                    loaded_payload is not None
                    and canonical_stats_sha256(loaded_payload).lower() == expected_norm
                )
                if not (matches_file or matches_canonical):
                    findings.append(
                        _finding(
                            "error",
                            "stats_sha256_drift",
                            f"stats_sha256 mismatch for {stats_ref!r}: expected {expected_norm}, got {actual_file_sha}",
                            stats_file=stats_ref,
                            path=str(resolved_path),
                            expected_sha256=expected_norm,
                            actual_sha256=actual_file_sha,
                        )
                    )
            elif contract.get("qc_level") == "final":
                findings.append(
                    _finding(
                        "warning",
                        "missing_stats_sha256",
                        f"final figure contract references {stats_ref!r} without freezing statistics.stats_sha256",
                        stats_file=stats_ref,
                    )
                )

    if stats_payload is not None:
        if not isinstance(stats_payload, Mapping):
            findings.append(
                _finding(
                    "error",
                    "invalid_stats_payload",
                    "stats_payload must be a mapping",
                )
            )
        else:
            payload_errors = stats_validation_errors(dict(stats_payload))
            if payload_errors:
                findings.append(
                    _finding(
                        "error",
                        "invalid_stats_payload",
                        "Supplied stats_payload failed schema validation: " + "; ".join(payload_errors[:3]),
                        errors=payload_errors,
                    )
                )

    effective_payload: Mapping[str, Any] | None = (
        loaded_payload
        if loaded_payload is not None
        else (stats_payload if isinstance(stats_payload, Mapping) else None)
    )

    design = (
        effective_payload.get("design")
        if isinstance(effective_payload, Mapping) and isinstance(effective_payload.get("design"), Mapping)
        else {}
    )
    params = (
        effective_payload.get("parameters")
        if isinstance(effective_payload, Mapping) and isinstance(effective_payload.get("parameters"), Mapping)
        else {}
    )
    sample_sizes = (
        effective_payload.get("sample_sizes")
        if isinstance(effective_payload, Mapping) and isinstance(effective_payload.get("sample_sizes"), Mapping)
        else {}
    )
    comparisons = (
        effective_payload.get("comparisons")
        if isinstance(effective_payload, Mapping) and isinstance(effective_payload.get("comparisons"), list)
        else []
    )

    # 2. Missing error_bar_type / unlabeled uncertainty
    error_bar_type = stats.get("error_bar_type")
    if not (isinstance(error_bar_type, str) and error_bar_type.strip()):
        findings.append(
            _finding(
                "warning",
                "missing_error_bar_type",
                "statistics does not declare error_bar_type (specify 'SD', 'SEM', 'IQR', 'CI95', 'CI', 'range', or 'none')",
            )
        )

    # 3. Normality-gate auto-selection check
    if stats.get("normality_gate_used") is True or params.get("normality_gate_used") is True:
        findings.append(
            _finding(
                "warning",
                "normality_gate_used",
                "normality_gate_used is true; do not auto-select parametric vs nonparametric tests solely via normality testing",
            )
        )

    # 4. Star-only notation policy in survival / oncology domain context
    domain_context = stats.get("domain_context") or design.get("domain_context")
    annotation_style = stats.get("annotation_style")
    if domain_context in {"survival", "oncology"} and annotation_style == "stars":
        findings.append(
            _finding(
                "error",
                "stars_forbidden_in_clinical_context",
                f"annotation_style='stars' is forbidden in domain_context={domain_context!r}; use explicit p-values ('explicit_p') or 'none'",
                domain_context=domain_context,
                annotation_style=annotation_style,
            )
        )

    # 5. Multiple comparisons without multiple_testing_correction or missing p_adjusted
    tests_declared = stats.get("tests_declared")
    mtc_raw = stats.get("multiple_testing_correction")
    mtc_str = mtc_raw.strip() if isinstance(mtc_raw, str) else ""
    has_mtc = bool(mtc_str) and mtc_str.casefold() != "none"
    multi_tests = isinstance(tests_declared, list) and len(tests_declared) > 1
    multi_comps = len(comparisons) > 1

    if (multi_tests or multi_comps) and not has_mtc:
        findings.append(
            _finding(
                "warning",
                "missing_multiple_testing_correction",
                "multiple statistical tests or pairwise comparisons declared without specifying statistics.multiple_testing_correction",
                n_tests_declared=len(tests_declared) if isinstance(tests_declared, list) else 0,
                n_comparisons=len(comparisons),
            )
        )

    if comparisons and (has_mtc or multi_comps):
        missing_adj_n = sum(
            1
            for comp in comparisons
            if isinstance(comp, Mapping) and not _is_finite_real(comp.get("p_adjusted"))
        )
        if missing_adj_n > 0:
            findings.append(
                _finding(
                    "warning",
                    "missing_adjusted_pvalues",
                    f"{missing_adj_n} comparison(s) lack finite p_adjusted despite multiple testing / declared correction {mtc_str or 'none'!r}",
                    missing_p_adjusted_n=missing_adj_n,
                    multiple_testing_correction=mtc_str or None,
                )
            )

    # 6. Pseudoreplication check for biological_and_technical designs
    replicate_structure = stats.get("replicate_structure") or design.get("replicate_structure")
    experimental_unit = stats.get("experimental_unit") or design.get("experimental_unit")
    if replicate_structure == "biological_and_technical":
        pooled_flag = bool(
            stats.get("pooled_technical_replicates") is True
            or params.get("pooled_technical_replicates") is True
        )
        unit_lower = str(experimental_unit).strip().casefold() if isinstance(experimental_unit, str) else ""
        technical_tokens = (
            "technical",
            "cell",
            "well",
            "field",
            "fov",
            "measurement",
            "observation",
            "pooled",
        )
        unit_missing_or_tech = (not unit_lower) or any(tok in unit_lower for tok in technical_tokens)

        exceeds_bio_n = False
        bio_counts = sample_sizes.get("biological_replicates_per_group")
        if isinstance(bio_counts, Mapping):
            for comp in comparisons:
                if not isinstance(comp, Mapping):
                    continue
                for g_key, n_key in (("group1", "n1"), ("group2", "n2")):
                    grp = comp.get(g_key)
                    n_val = comp.get(n_key)
                    if (
                        grp in bio_counts
                        and _is_finite_real(n_val)
                        and _is_finite_real(bio_counts[grp])
                        and float(n_val) > float(bio_counts[grp])
                    ):
                        exceeds_bio_n = True

        if pooled_flag or unit_missing_or_tech or exceeds_bio_n:
            findings.append(
                _finding(
                    "warning",
                    "possible_pseudoreplication",
                    "replicate_structure='biological_and_technical' indicates pooled technical replicates or missing/technical experimental_unit; run inference at the biological-replicate level",
                    experimental_unit=experimental_unit,
                    pooled_technical_replicates=pooled_flag,
                    exceeds_biological_n=exceeds_bio_n,
                )
            )

    # 7. Fabricated/invalid p-values, unmapped groups, and missing-data/denominator honesty
    invalid_p_n = 0
    unmapped_groups: set[str] = set()
    declared_groups = (
        {str(g) for g in design.get("groups", [])}
        if isinstance(design.get("groups"), list) and design.get("groups")
        else set()
    )
    for comp in comparisons:
        if not isinstance(comp, Mapping):
            invalid_p_n += 1
            continue
        p_raw = comp.get("p_raw")
        p_adj = comp.get("p_adjusted")
        if (
            (p_raw is None and p_adj is None)
            or (p_raw is not None and not _is_valid_prob(p_raw))
            or (p_adj is not None and not _is_valid_prob(p_adj))
        ):
            invalid_p_n += 1
        if declared_groups:
            for g_key in ("group1", "group2"):
                grp = comp.get(g_key)
                if grp is not None and str(grp) not in declared_groups:
                    unmapped_groups.add(str(grp))

    if invalid_p_n > 0:
        findings.append(
            _finding(
                "error",
                "invalid_or_fabricated_pvalue",
                f"{invalid_p_n} comparison(s) contain missing, non-finite, or out-of-range p-values",
                invalid_count=invalid_p_n,
            )
        )

    if unmapped_groups:
        findings.append(
            _finding(
                "warning",
                "unmapped_comparison_group",
                f"Comparison group(s) not declared in design.groups: {', '.join(sorted(unmapped_groups))}",
                unmapped_groups=sorted(unmapped_groups),
            )
        )

    contract_missing_n = stats.get("missing_n")
    payload_missing_n = sample_sizes.get("missing_n")
    contract_has_missing = _is_finite_real(contract_missing_n) and float(contract_missing_n) > 0.0
    payload_has_missing = _is_finite_real(payload_missing_n) and float(payload_missing_n) > 0.0
    has_denom_note = bool(
        isinstance(stats.get("evaluable_denominator_note"), str)
        and stats["evaluable_denominator_note"].strip()
    )
    has_missing_note = bool(
        isinstance(stats.get("missing_data_handling"), str)
        and stats["missing_data_handling"].strip()
    )
    payload_has_evaluable_n = _is_finite_real(sample_sizes.get("evaluable_n"))

    if not (has_denom_note or has_missing_note):
        if contract_has_missing or (
            payload_has_missing
            and (not payload_has_evaluable_n or domain_context == "genomics")
        ):
            findings.append(
                _finding(
                    "warning",
                    "missing_denominator_or_missingness_note",
                    "missing_n > 0 without statistics.evaluable_denominator_note or statistics.missing_data_handling",
                    missing_n=contract_missing_n if contract_has_missing else payload_missing_n,
                    domain_context=domain_context,
                )
            )

    return {
        "figure_id": figure_id,
        "stats_file": stats_ref,
        "findings": findings,
    }


def audit_outputs(
    paths: Iterable[str | Path],
    *,
    qa_dir: str | Path | None = None,
    min_dpi: float | None = None,
) -> dict[str, Any]:
    """Dispatch file-level audits by output type."""

    reports: list[dict[str, Any]] = []
    unsupported: list[str] = []
    qa_root = Path(qa_dir) if qa_dir else None
    for raw_path in paths:
        path = Path(raw_path)
        suffix = path.suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
            reports.append(audit_raster(path, min_dpi=min_dpi))
        elif suffix == ".pdf":
            overlay = (
                qa_root / f"{path.stem}.qa-collisions.pdf"
                if qa_root
                else None
            )
            reports.append(audit_pdf(path, qa_overlay_path=overlay))
        elif suffix == ".svg":
            reports.append(audit_svg(path))
        else:
            unsupported.append(str(path))
    return {"reports": reports, "unsupported": unsupported}


def findings_summary(
    reports: Iterable[dict[str, Any]],
) -> dict[str, int]:
    counts = {"error": 0, "warning": 0, "info": 0}
    for report in reports:
        for finding in report.get("findings", []):
            severity = finding.get("severity", "info")
            counts[severity] = counts.get(severity, 0) + 1
    return counts


def write_audit_report(report: dict[str, Any], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return target
