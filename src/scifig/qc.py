"""Rendered-output, geometry, color, and reproducibility QC primitives."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping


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
) -> dict[str, Any]:
    """Detect empty, tiny, all-transparent, or near-blank raster outputs."""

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


def audit_pdf(
    path: str | Path,
    *,
    require_embedded_fonts: bool = True,
    collision_area_pt2: float = 1.0,
    qa_overlay_path: str | Path | None = None,
) -> dict[str, Any]:
    """Audit PDF text extraction, fonts, replacement glyphs, and text collisions."""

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
            area_a = max(
                0.0,
                (box_a[2] - box_a[0]) * (box_a[3] - box_a[1]),
            )
            for second in word_boxes[index + 1 :]:
                box_b = second[:4]
                _, _, area = _rect_overlap(box_a, box_b)
                if area <= collision_area_pt2:
                    continue
                area_b = max(
                    0.0,
                    (box_b[2] - box_b[0]) * (box_b[3] - box_b[1]),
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
        "extractable_text_chars": total_text_chars,
        "fonts": sorted(
            font_records.values(),
            key=lambda item: (item["basefont"], item["xref"]),
        ),
        "qa_overlay": overlay_written,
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


def audit_outputs(
    paths: Iterable[str | Path],
    *,
    qa_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Dispatch file-level audits by output type."""

    reports: list[dict[str, Any]] = []
    unsupported: list[str] = []
    qa_root = Path(qa_dir) if qa_dir else None
    for raw_path in paths:
        path = Path(raw_path)
        suffix = path.suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
            reports.append(audit_raster(path))
        elif suffix == ".pdf":
            overlay = (
                qa_root / f"{path.stem}.qa-collisions.pdf"
                if qa_root
                else None
            )
            reports.append(audit_pdf(path, qa_overlay_path=overlay))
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
