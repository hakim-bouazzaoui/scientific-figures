"""Cross-format sibling parity QC (SVG vs PDF vs raster dimensions, text, and pixels)."""

from __future__ import annotations

import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from .common import _finding
from .svg import extract_svg_summary

_RASTER_SUFFIXES: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".tif", ".tiff"})
_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _tokenize_text(text: str) -> Counter[str]:
    norm = unicodedata.normalize("NFKC", text).replace("\u2212", "-")
    return Counter(_TOKEN_RE.findall(norm.casefold()))


def _read_pdf_summary(path: Path) -> dict[str, Any]:
    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "PDF parity QC requires PyMuPDF; install scientific-figures[qc]"
        ) from exc

    doc = pymupdf.open(path)
    try:
        if len(doc) > 0:
            rect = doc[0].rect
            width_mm = round(rect.width * 25.4 / 72.0, 2)
            height_mm = round(rect.height * 25.4 / 72.0, 2)
            aspect = (rect.width / rect.height) if rect.height > 0.0 else None
        else:
            width_mm, height_mm, aspect = 0.0, 0.0, None
        text_parts = [(page.get_text("text") or "") for page in doc]
    finally:
        doc.close()

    return {
        "width_mm": width_mm,
        "height_mm": height_mm,
        "aspect": aspect,
        "text": "\n".join(text_parts),
    }


def _read_raster_summary(path: Path) -> dict[str, Any]:
    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Raster parity QC requires Pillow; install scientific-figures[qc]"
        ) from exc

    from ..export import read_png_dpi

    with Image.open(path) as img:
        w_px, h_px = img.size
        if path.suffix.lower() == ".png":
            dx, dy = read_png_dpi(path)
        else:
            raw_dpi = img.info.get("dpi")
            if isinstance(raw_dpi, (tuple, list)) and len(raw_dpi) >= 2:
                try:
                    dx, dy = float(raw_dpi[0]), float(raw_dpi[1])
                except (TypeError, ValueError):
                    dx, dy = 0.0, 0.0
            else:
                dx, dy = 0.0, 0.0

    width_mm = round(w_px * 25.4 / dx, 2) if dx > 0.0 else None
    height_mm = round(h_px * 25.4 / dy, 2) if dy > 0.0 else None
    aspect = (w_px / h_px) if h_px > 0 else None
    return {
        "width_mm": width_mm,
        "height_mm": height_mm,
        "aspect": aspect,
        "width_px": w_px,
        "height_px": h_px,
    }


def _compare_pdf_and_raster_pixels(
    pdf_path: Path,
    raster_path: Path,
    *,
    max_side_px: int = 1200,
    pixel_diff_threshold: float = 20.0,
) -> tuple[float, float]:
    try:
        import numpy as np
        import pymupdf
        from PIL import Image
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Visual parity QC requires PyMuPDF, Pillow, and NumPy; install scientific-figures[qc]"
        ) from exc

    with Image.open(raster_path) as raw_img:
        if raw_img.mode in ("RGBA", "LA") or (
            raw_img.mode == "P" and "transparency" in raw_img.info
        ):
            rgba = raw_img.convert("RGBA")
            bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            png_rgb = Image.alpha_composite(bg, rgba).convert("RGB")
        else:
            png_rgb = raw_img.convert("RGB")

    w_png, h_png = png_rgb.size
    longest = max(w_png, h_png)
    if longest > max_side_px and longest > 0:
        shrink = max_side_px / float(longest)
        cmp_w = max(1, round(w_png * shrink))
        cmp_h = max(1, round(h_png * shrink))
        png_rgb = png_rgb.resize((cmp_w, cmp_h), Image.Resampling.LANCZOS)
    else:
        cmp_w, cmp_h = w_png, h_png

    doc = pymupdf.open(pdf_path)
    try:
        if len(doc) == 0:
            return 255.0, 1.0
        page = doc[0]
        scale_x = cmp_w / page.rect.width if page.rect.width > 0 else 1.0
        scale_y = cmp_h / page.rect.height if page.rect.height > 0 else 1.0
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale_x, scale_y), alpha=False)
        pdf_rgb = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    finally:
        doc.close()

    if pdf_rgb.size != (cmp_w, cmp_h):
        pdf_rgb = pdf_rgb.resize((cmp_w, cmp_h), Image.Resampling.LANCZOS)

    png_arr = np.asarray(png_rgb, dtype=np.float32)
    pdf_arr = np.asarray(pdf_rgb, dtype=np.float32)
    abs_diff = np.abs(pdf_arr - png_arr)
    pixel_mae = float(abs_diff.mean())
    diff_mask = abs_diff.mean(axis=2) > pixel_diff_threshold
    diff_pixel_frac = float(diff_mask.mean())
    return pixel_mae, diff_pixel_frac


def _group_parity_paths(paths: list[Path]) -> list[dict[str, Path]]:
    existing = [p for p in paths if p.is_file() and p.stat().st_size > 0]
    svgs = [p for p in existing if p.suffix.lower() == ".svg"]
    pdfs = [p for p in existing if p.suffix.lower() == ".pdf"]
    rasters = [p for p in existing if p.suffix.lower() in _RASTER_SUFFIXES]

    # Single bundle with at most one file per format: compare directly even if stems differ.
    if len(svgs) <= 1 and len(pdfs) <= 1 and len(rasters) <= 1:
        bundle: dict[str, Path] = {}
        if svgs:
            bundle["svg"] = svgs[0]
        if pdfs:
            bundle["pdf"] = pdfs[0]
        if rasters:
            bundle["raster"] = rasters[0]
        return [bundle] if len(bundle) >= 2 else []

    # Multi-figure batch: group siblings by (parent directory, stem).
    groups: dict[tuple[Path, str], dict[str, Path]] = {}
    for p in existing:
        suffix = p.suffix.lower()
        if suffix == ".svg":
            kind = "svg"
        elif suffix == ".pdf":
            kind = "pdf"
        elif suffix in _RASTER_SUFFIXES:
            kind = "raster"
        else:
            continue
        key = (p.parent.resolve(), p.stem)
        slot = groups.setdefault(key, {})
        # Prefer PNG over other rasters if both exist for same stem
        if kind == "raster" and "raster" in slot and slot["raster"].suffix.lower() == ".png":
            continue
        slot[kind] = p
    return [bundle for bundle in groups.values() if len(bundle) >= 2]


def audit_format_parity(
    paths: Iterable[str | Path],
    *,
    dim_tol_mm: float = 0.5,
    min_text_recall: float = 0.90,
    max_pixel_mae: float = 6.0,
    max_diff_pixel_frac: float = 0.03,
) -> dict[str, Any]:
    """Audit physical dimension, text token recall, and visual pixel parity across sibling formats."""

    norm_paths = [Path(p) for p in paths]
    groups = _group_parity_paths(norm_paths)
    findings: list[dict[str, Any]] = []
    dimensions_mm: dict[str, dict[str, float | None]] = {}
    comparisons: list[dict[str, Any]] = []

    overall_text_recall: float | None = None
    overall_pixel_mae: float | None = None
    overall_diff_frac: float | None = None

    for bundle in groups:
        meta: dict[str, dict[str, Any]] = {}
        if "svg" in bundle:
            try:
                svg_info = extract_svg_summary(bundle["svg"])
            except ET.ParseError:
                svg_info = None
            if svg_info is not None:
                meta["svg"] = svg_info
                dimensions_mm[str(bundle["svg"])] = {
                    "width_mm": svg_info["width_mm"],
                    "height_mm": svg_info["height_mm"],
                    "aspect": round(svg_info["aspect"], 4) if svg_info["aspect"] is not None else None,
                }
        if "pdf" in bundle:
            pdf_info = _read_pdf_summary(bundle["pdf"])
            meta["pdf"] = pdf_info
            dimensions_mm[str(bundle["pdf"])] = {
                "width_mm": pdf_info["width_mm"],
                "height_mm": pdf_info["height_mm"],
                "aspect": round(pdf_info["aspect"], 4) if pdf_info["aspect"] is not None else None,
            }
        if "raster" in bundle:
            ras_info = _read_raster_summary(bundle["raster"])
            meta["raster"] = ras_info
            dimensions_mm[str(bundle["raster"])] = {
                "width_mm": ras_info["width_mm"],
                "height_mm": ras_info["height_mm"],
                "aspect": round(ras_info["aspect"], 4) if ras_info["aspect"] is not None else None,
            }

        # 1. Pairwise physical mm and aspect ratio parity
        kinds = [k for k in ("svg", "pdf", "raster") if k in meta]
        for idx, kind_a in enumerate(kinds):
            for kind_b in kinds[idx + 1 :]:
                info_a = meta[kind_a]
                info_b = meta[kind_b]
                wa, ha = info_a.get("width_mm"), info_a.get("height_mm")
                wb, hb = info_b.get("width_mm"), info_b.get("height_mm")
                if wa is not None and ha is not None and wb is not None and hb is not None:
                    dw = abs(float(wa) - float(wb))
                    dh = abs(float(ha) - float(hb))
                    if dw > dim_tol_mm or dh > dim_tol_mm:
                        findings.append(
                            _finding(
                                "warning",
                                "parity_dimension_mismatch",
                                (
                                    f"physical dimension mismatch between {kind_a} ({wa}x{ha} mm) "
                                    f"and {kind_b} ({wb}x{hb} mm); tolerance {dim_tol_mm} mm"
                                ),
                                formats=[kind_a, kind_b],
                                paths=[str(bundle[kind_a]), str(bundle[kind_b])],
                                delta_width_mm=round(dw, 3),
                                delta_height_mm=round(dh, 3),
                                dim_tol_mm=dim_tol_mm,
                            )
                        )
                else:
                    asp_a = info_a.get("aspect")
                    asp_b = info_b.get("aspect")
                    if asp_a is not None and asp_b is not None and max(asp_a, asp_b) > 0.0:
                        rel_diff = abs(asp_a - asp_b) / max(asp_a, asp_b)
                        if rel_diff > 0.02:
                            findings.append(
                                _finding(
                                    "warning",
                                    "parity_dimension_mismatch",
                                    (
                                        f"aspect ratio mismatch between {kind_a} ({asp_a:.3f}) "
                                        f"and {kind_b} ({asp_b:.3f})"
                                    ),
                                    formats=[kind_a, kind_b],
                                    paths=[str(bundle[kind_a]), str(bundle[kind_b])],
                                    aspect_a=round(asp_a, 4),
                                    aspect_b=round(asp_b, 4),
                                    relative_aspect_diff=round(rel_diff, 4),
                                )
                            )

        # 2. SVG vs PDF text token recall & outlined-text detection
        group_recall: float | None = None
        if "svg" in meta and "pdf" in meta:
            svg_tokens = _tokenize_text("\n".join(meta["svg"]["texts"]))
            pdf_tokens = _tokenize_text(meta["pdf"]["text"])
            svg_total = sum(svg_tokens.values())
            pdf_total = sum(pdf_tokens.values())
            if svg_total > 0:
                if pdf_total == 0:
                    group_recall = 0.0
                    findings.append(
                        _finding(
                            "warning",
                            "parity_text_outlined",
                            "SVG contains extractable text, but sibling PDF has zero extractable text (likely outlined or rasterized)",
                            svg_path=str(bundle["svg"]),
                            pdf_path=str(bundle["pdf"]),
                            svg_token_count=svg_total,
                            pdf_token_count=0,
                            text_recall=0.0,
                        )
                    )
                else:
                    matched = sum((svg_tokens & pdf_tokens).values())
                    group_recall = matched / svg_total
                    if group_recall < min_text_recall:
                        missing = sorted((svg_tokens - pdf_tokens).elements())[:20]
                        findings.append(
                            _finding(
                                "warning",
                                "parity_text_loss",
                                (
                                    f"PDF text token recall vs SVG is {group_recall:.3f} "
                                    f"(below required {min_text_recall:.2f})"
                                ),
                                svg_path=str(bundle["svg"]),
                                pdf_path=str(bundle["pdf"]),
                                text_recall=round(group_recall, 4),
                                min_text_recall=min_text_recall,
                                svg_token_count=svg_total,
                                pdf_token_count=pdf_total,
                                missing_tokens=missing,
                            )
                        )
            if overall_text_recall is None or (group_recall is not None and group_recall < overall_text_recall):
                overall_text_recall = group_recall

        # 3. PyMuPDF PDF raster vs sibling PNG RGB MAE visual parity
        group_mae: float | None = None
        group_diff_frac: float | None = None
        if "pdf" in bundle and "raster" in bundle:
            mae, diff_frac = _compare_pdf_and_raster_pixels(bundle["pdf"], bundle["raster"])
            group_mae = round(mae, 4)
            group_diff_frac = round(diff_frac, 4)
            if mae > max_pixel_mae or diff_frac > max_diff_pixel_frac:
                findings.append(
                    _finding(
                        "warning",
                        "parity_visual_divergence",
                        (
                            f"PDF vs raster visual divergence exceeds limits "
                            f"(RGB MAE={mae:.2f} [max {max_pixel_mae}], "
                            f"diff_frac={diff_frac:.4f} [max {max_diff_pixel_frac}])"
                        ),
                        pdf_path=str(bundle["pdf"]),
                        raster_path=str(bundle["raster"]),
                        pixel_mae=group_mae,
                        max_pixel_mae=max_pixel_mae,
                        diff_pixel_frac=group_diff_frac,
                        max_diff_pixel_frac=max_diff_pixel_frac,
                    )
                )
            if overall_pixel_mae is None or group_mae > overall_pixel_mae:
                overall_pixel_mae = group_mae
            if overall_diff_frac is None or group_diff_frac > overall_diff_frac:
                overall_diff_frac = group_diff_frac

        comparisons.append(
            {
                "paths": {k: str(v) for k, v in bundle.items()},
                "text_recall": round(group_recall, 4) if group_recall is not None else None,
                "pixel_mae": group_mae,
                "diff_pixel_frac": group_diff_frac,
            }
        )

    return {
        "kind": "format_parity",
        "paths": [str(p) for p in norm_paths],
        "dimensions_mm": dimensions_mm,
        "text_recall": round(overall_text_recall, 4) if overall_text_recall is not None else None,
        "pixel_mae": overall_pixel_mae,
        "diff_pixel_frac": overall_diff_frac,
        "comparisons": comparisons,
        "findings": findings,
    }
