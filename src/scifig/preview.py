"""Headless-safe figure inspection: ANSI half-block terminal previews and offline HTML5 QC viewer."""

from __future__ import annotations

import base64
import html
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .contract import load_contract, resolve_contract_stats_file
from .export import read_png_dpi, set_png_dpi, svg_to_embedded_pdf
from .qc import (
    audit_accessibility_contract,
    audit_outputs,
    audit_statistics_contract,
    findings_summary,
)
from .render_spec import load_render_spec
from .stats.schema import StatsValidationError, load_stats_result

__all__ = ["build_figure_preview", "render_ansi_preview"]

_SUPPORTED_FIGURE_SUFFIXES: frozenset[str] = frozenset(
    {".pdf", ".svg", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
)
_SPEC_SUFFIXES: frozenset[str] = frozenset({".yaml", ".yml", ".json"})
_SIBLING_FORMAT_ORDER: tuple[str, ...] = ("pdf", "svg", "png", "tif", "tiff", "jpg", "jpeg")
_OPEN_VIEWER_MODES: frozenset[str] = frozenset({"auto", "always", "never"})


def _is_preview_helper_file(path: Path) -> bool:
    name = path.name.lower()
    return name.endswith(".preview.png") or ".qa-collisions." in name


def _even_terminal_pixel_height(src_w: int, src_h: int, width: int) -> int:
    # Terminal cells have ~2:1 height:width aspect; each half-block row packs 2 pixel rows,
    # so pixel height = 2 * round((width * src_h / src_w) / 2) preserves physical aspect.
    char_rows = max(1, round((width * src_h / src_w) / 2.0))
    return char_rows * 2


def _choose_transparent_backdrop(rgba_bytes: bytes) -> tuple[int, int, int]:
    """Choose dark slate if opaque foreground pixels are mostly white/light; else white."""

    luma_sum = 0.0
    opaque_count = 0
    for idx in range(0, len(rgba_bytes), 4):
        alpha = rgba_bytes[idx + 3]
        if alpha >= 128:
            r, g, b = rgba_bytes[idx], rgba_bytes[idx + 1], rgba_bytes[idx + 2]
            luma_sum += 0.2126 * r + 0.7152 * g + 0.0722 * b
            opaque_count += 1
    if opaque_count > 0 and (luma_sum / opaque_count) > 215.0:
        return (30, 41, 59)
    return (255, 255, 255)


def _load_rgb_pixels_for_ansi(png_path: Path, width: int) -> tuple[int, int, bytes]:
    if width <= 0:
        raise ValueError(f"width must be positive, got {width}")
    if not png_path.is_file():
        raise FileNotFoundError(f"Preview image not found: {png_path}")

    try:
        from PIL import Image
    except ImportError:
        Image = None  # type: ignore[assignment]

    if Image is not None:
        resampling_ns = getattr(Image, "Resampling", Image)
        with Image.open(png_path) as image:
            src_w, src_h = image.size
            if src_w <= 0 or src_h <= 0:
                raise ValueError(f"Invalid image dimensions {src_w}x{src_h} for {png_path}")
            target_h = _even_terminal_pixel_height(src_w, src_h, width)
            has_alpha = image.mode in ("RGBA", "LA") or (
                image.mode == "P" and "transparency" in image.info
            )
            if has_alpha:
                rgba = image.convert("RGBA")
                sample = rgba.resize(
                    (min(src_w, 256), min(src_h, 256)),
                    resample=resampling_ns.NEAREST,
                )
                bg_rgb = _choose_transparent_backdrop(sample.tobytes())
                canvas = Image.new("RGBA", rgba.size, (*bg_rgb, 255))
                rgb = Image.alpha_composite(canvas, rgba).convert("RGB")
            else:
                rgb = image.convert("RGB")
            resized = rgb.resize((width, target_h), resample=resampling_ns.LANCZOS)
            return width, target_h, resized.tobytes()

    try:
        import pymupdf
    except ImportError as exc:
        raise RuntimeError(
            "ANSI preview requires Pillow or PyMuPDF; install scientific-figures[qc]"
        ) from exc

    pm = pymupdf.Pixmap(str(png_path))
    if pm.width <= 0 or pm.height <= 0:
        raise ValueError(f"Invalid image dimensions {pm.width}x{pm.height} for {png_path}")
    target_h = _even_terminal_pixel_height(pm.width, pm.height, width)
    if pm.colorspace is None or pm.colorspace.n != 3:
        pm = pymupdf.Pixmap(pymupdf.csRGB, pm)
    scaled = pymupdf.Pixmap(pm, width, target_h)
    if not scaled.alpha:
        return width, target_h, bytes(scaled.samples)

    raw = bytes(scaled.samples)
    bg_r, bg_g, bg_b = _choose_transparent_backdrop(raw)
    out = bytearray(width * target_h * 3)
    for px_idx in range(width * target_h):
        src_off = px_idx * 4
        dst_off = px_idx * 3
        alpha = raw[src_off + 3] / 255.0
        inv = 1.0 - alpha
        out[dst_off] = round(raw[src_off] * alpha + bg_r * inv)
        out[dst_off + 1] = round(raw[src_off + 1] * alpha + bg_g * inv)
        out[dst_off + 2] = round(raw[src_off + 2] * alpha + bg_b * inv)
    return width, target_h, bytes(out)


def render_ansi_preview(png_path: str | Path, *, width: int = 72) -> str:
    """Render a PNG as 24-bit ANSI truecolor half-block art (U+2580) for terminal preview."""

    target_w, target_h, rgb_bytes = _load_rgb_pixels_for_ansi(Path(png_path), int(width))
    stride = target_w * 3
    lines: list[str] = []
    for y in range(0, target_h, 2):
        top_row = y * stride
        bot_row = (y + 1) * stride
        cells: list[str] = []
        for x in range(target_w):
            t_off = top_row + x * 3
            b_off = bot_row + x * 3
            r1, g1, b1 = rgb_bytes[t_off], rgb_bytes[t_off + 1], rgb_bytes[t_off + 2]
            r2, g2, b2 = rgb_bytes[b_off], rgb_bytes[b_off + 1], rgb_bytes[b_off + 2]
            cells.append(f"\x1b[38;2;{r1};{g1};{b1}m\x1b[48;2;{r2};{g2};{b2}m\u2580")
        cells.append("\x1b[0m")
        lines.append("".join(cells))
    return "\n".join(lines)


def _dedupe_paths(paths: Iterable[Path]) -> list[Path]:
    seen: set[Path] = set()
    ordered: list[Path] = []
    for path in paths:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            ordered.append(path)
    return ordered


def _collect_siblings(base_file: Path, *, extra_formats: Iterable[str] = ()) -> list[Path]:
    stem = base_file.with_suffix("")
    exts: list[str] = []
    if base_file.suffix:
        exts.append(base_file.suffix.lstrip(".").lower())
    for fmt in extra_formats:
        clean = str(fmt).strip().lstrip(".").lower()
        if clean and clean not in exts:
            exts.append(clean)
    for fmt in _SIBLING_FORMAT_ORDER:
        if fmt not in exts:
            exts.append(fmt)

    found: list[Path] = []
    if base_file.is_file() and base_file.suffix.lower() in _SUPPORTED_FIGURE_SUFFIXES:
        found.append(base_file)
    for ext in exts:
        if f".{ext}" not in _SUPPORTED_FIGURE_SUFFIXES:
            continue
        candidate = stem.with_suffix(f".{ext}")
        if candidate.is_file() and not _is_preview_helper_file(candidate):
            found.append(candidate)
    return _dedupe_paths(found)


def _search_roots(anchor: Path) -> list[Path]:
    resolved_anchor = anchor.resolve()
    bases = [anchor, Path("."), *list(resolved_anchor.parents)[:4]]
    return _dedupe_paths(bases)


def _resolve_render_spec_outputs(spec: Mapping[str, Any], spec_path: Path) -> list[Path]:
    output_cfg = spec.get("output") or {}
    if not isinstance(output_cfg, Mapping):
        return []
    raw_out = str(output_cfg.get("path") or "").strip()
    if not raw_out:
        return []

    raw_formats = output_cfg.get("formats")
    extra_exts: list[str] = []
    if isinstance(raw_formats, str):
        extra_exts = [raw_formats]
    elif isinstance(raw_formats, Iterable):
        extra_exts = [str(item) for item in raw_formats if item]

    rel_out = Path(raw_out)
    candidates = [rel_out] if rel_out.is_absolute() else [base / rel_out for base in _search_roots(spec_path.parent)]
    for cand in candidates:
        siblings = _collect_siblings(cand, extra_formats=extra_exts)
        if siblings:
            return siblings

    if spec.get("renderer_id") == "drawio-vector":
        for base in _search_roots(spec_path.parent):
            preview_svg = base / "preview.svg"
            if preview_svg.is_file():
                return [preview_svg]
    return []


def _find_nearby_contract(search_dirs: Iterable[Path]) -> Path | None:
    for directory in _dedupe_paths(search_dirs):
        for name in ("contract.yaml", "contract.yml", "contract.json"):
            candidate = directory / name
            if candidate.is_file():
                return candidate
    return None


def _resolve_relative_candidate(raw_ref: str | Path, anchor_dirs: Iterable[Path]) -> Path | None:
    ref = Path(raw_ref)
    if ref.is_absolute():
        return ref if ref.is_file() else None
    for base in _dedupe_paths(anchor_dirs):
        candidate = base / ref
        if candidate.is_file():
            return candidate
    return None


def _find_nearby_stats(
    search_dirs: Iterable[Path],
    *,
    contract_payload: Mapping[str, Any] | None = None,
    contract_path: Path | None = None,
    spec_payload: Mapping[str, Any] | None = None,
    spec_path: Path | None = None,
) -> Path | None:
    dirs = _dedupe_paths(search_dirs)
    for directory in dirs:
        candidate = directory / "stats.json"
        if candidate.is_file():
            return candidate

    if contract_payload is not None and contract_path is not None:
        stats_ref = resolve_contract_stats_file(dict(contract_payload))
        if stats_ref:
            found = _resolve_relative_candidate(
                stats_ref, [contract_path.parent, *_search_roots(contract_path.parent)]
            )
            if found is not None:
                return found

    if spec_payload is not None and spec_path is not None:
        inputs = spec_payload.get("inputs") or {}
        options = spec_payload.get("options") or {}
        spec_stats = (
            inputs.get("stats") if isinstance(inputs, Mapping) else None
        ) or (options.get("stats") if isinstance(options, Mapping) else None)
        if isinstance(spec_stats, str) and spec_stats.strip():
            found = _resolve_relative_candidate(
                spec_stats.strip(), [spec_path.parent, *_search_roots(spec_path.parent)]
            )
            if found is not None:
                return found
    return None


def _resolve_preview_inputs(
    target: str | Path,
    *,
    contract: str | Path | None = None,
    stats: str | Path | None = None,
) -> dict[str, Any]:
    target_path = Path(target)
    if not target_path.exists():
        raise FileNotFoundError(f"Preview target not found: {target_path}")

    if contract is not None and not Path(contract).is_file():
        raise FileNotFoundError(f"Contract file not found: {contract}")
    if stats is not None and not Path(stats).is_file():
        raise FileNotFoundError(f"Stats file not found: {stats}")

    spec_path: Path | None = None
    spec_payload: dict[str, Any] | None = None
    rendered_files: list[Path] = []
    search_dirs: list[Path] = []

    if target_path.is_dir():
        search_dirs.append(target_path)
        for spec_name in ("render.yaml", "render.yml", "render.json"):
            cand_spec = target_path / spec_name
            if cand_spec.is_file():
                spec_path = cand_spec
                spec_payload = load_render_spec(cand_spec)
                rendered_files.extend(_resolve_render_spec_outputs(spec_payload, cand_spec))
                break
        for stem_name in ("output", "figure"):
            for ext in _SIBLING_FORMAT_ORDER:
                cand_out = target_path / f"{stem_name}.{ext}"
                if cand_out.is_file():
                    rendered_files.extend(_collect_siblings(cand_out))
                    break
        rendered_files = _dedupe_paths(rendered_files)
        if not rendered_files:
            raise FileNotFoundError(
                f"No rendered figure found in directory: {target_path} "
                "(expected output.{png,pdf,svg}, figure.{png,pdf,svg}, or rendered render.yaml outputs)"
            )
        search_dirs.extend(path.parent for path in rendered_files)
    elif target_path.suffix.lower() in _SPEC_SUFFIXES:
        spec_path = target_path
        spec_payload = load_render_spec(target_path)
        rendered_files = _resolve_render_spec_outputs(spec_payload, target_path)
        if not rendered_files:
            expected = (spec_payload.get("output") or {}).get("path")
            raise FileNotFoundError(
                f"No rendered figure exists yet for render spec {target_path} (expected {expected!r})"
            )
        search_dirs.extend([target_path.parent, *(path.parent for path in rendered_files)])
    elif target_path.suffix.lower() in _SUPPORTED_FIGURE_SUFFIXES:
        if not target_path.is_file():
            raise FileNotFoundError(f"Figure file not found: {target_path}")
        rendered_files = _collect_siblings(target_path)
        search_dirs.append(target_path.parent)
        for spec_name in ("render.yaml", "render.yml", "render.json"):
            cand_spec = target_path.parent / spec_name
            if cand_spec.is_file():
                spec_path = cand_spec
                try:
                    spec_payload = load_render_spec(cand_spec)
                except ValueError:
                    spec_payload = None
                break
    else:
        raise ValueError(
            f"Unsupported preview target {target_path!s}; "
            "expected a figure file (.pdf/.svg/.png/.jpg/.tif), render spec (.yaml/.json), or directory"
        )

    contract_path: Path | None = Path(contract) if contract is not None else _find_nearby_contract(search_dirs)
    contract_payload: dict[str, Any] | None = (
        load_contract(contract_path) if contract_path is not None else None
    )

    stats_path: Path | None = (
        Path(stats)
        if stats is not None
        else _find_nearby_stats(
            search_dirs,
            contract_payload=contract_payload,
            contract_path=contract_path,
            spec_payload=spec_payload,
            spec_path=spec_path,
        )
    )

    return {
        "target_path": target_path,
        "rendered_files": rendered_files,
        "render_spec_path": spec_path,
        "render_spec": spec_payload,
        "contract_path": contract_path,
        "contract": contract_payload,
        "stats_path": stats_path,
    }


def _inspect_png(path: Path) -> tuple[int, int, float, float] | None:
    if not path.is_file() or path.stat().st_size == 0:
        return None
    dx, dy = read_png_dpi(path)
    try:
        from PIL import Image
    except ImportError:
        Image = None  # type: ignore[assignment]

    if Image is not None:
        try:
            with Image.open(path) as img:
                img.verify()
            with Image.open(path) as img:
                w, h = img.size
                if (dx <= 0.0 or dy <= 0.0) and isinstance(img.info.get("dpi"), (tuple, list)):
                    raw_dpi = img.info["dpi"]
                    if len(raw_dpi) >= 2:
                        dx, dy = float(raw_dpi[0]), float(raw_dpi[1])
                if w > 0 and h > 0:
                    return int(w), int(h), float(dx), float(dy)
        except (OSError, ValueError, TypeError, SyntaxError):
            return None
        return None

    try:
        import pymupdf

        pm = pymupdf.Pixmap(str(path))
        if pm.width > 0 and pm.height > 0:
            return int(pm.width), int(pm.height), float(dx), float(dy)
    except (OSError, ValueError, RuntimeError):
        return None
    return None


def _rasterize_pdf_page0(pdf_path: Path, out_png: Path, dpi: int, *, annots: bool = False) -> Path:
    try:
        import pymupdf
    except ImportError as exc:
        raise RuntimeError(
            "PDF rasterization requires PyMuPDF; install scientific-figures[qc]"
        ) from exc

    with pymupdf.open(pdf_path) as doc:
        if len(doc) == 0:
            raise ValueError(f"PDF has no pages: {pdf_path}")
        out_png.parent.mkdir(parents=True, exist_ok=True)
        doc[0].get_pixmap(dpi=dpi, alpha=False, annots=annots).save(out_png)
    set_png_dpi(out_png, dpi)
    return out_png


def _should_use_svg_to_embedded_pdf(svg_text: str) -> tuple[bool, float]:
    """Use svg_to_embedded_pdf when the SVG specifies physical mm dimensions."""

    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError:
        return (False, 10.0)
    w_attr = str(root.attrib.get("width") or "").strip()
    h_attr = str(root.attrib.get("height") or "").strip()
    if not (w_attr.endswith("mm") and h_attr.endswith("mm")):
        return (False, 10.0)
    # Matplotlib SVGs use CSS font styles or matrix/scale transforms on <text>; let PyMuPDF handle them.
    for el in root.iter():
        if el.tag.split("}", 1)[-1] == "text":
            tr = el.attrib.get("transform", "")
            if any(fn in tr for fn in ("matrix(", "scale(", "rotate(")):
                return (False, 10.0)
            if "style" in el.attrib and "font" in el.attrib["style"]:
                return (False, 10.0)
    try:
        w_mm = float(w_attr.removesuffix("mm"))
    except ValueError:
        return (False, 10.0)
    if w_mm <= 0:
        return (False, 10.0)
    vb = root.attrib.get("viewBox")
    if vb:
        parts = vb.replace(",", " ").split()
        if len(parts) == 4:
            try:
                vb_w = float(parts[2])
                if vb_w > 0:
                    return (True, vb_w / w_mm)
            except ValueError:
                return (False, 10.0)
    return (True, 10.0)


def _rasterize_svg(svg_path: Path, out_png: Path, dpi: int) -> Path:
    try:
        import pymupdf
    except ImportError as exc:
        raise RuntimeError(
            "SVG rasterization requires PyMuPDF; install scientific-figures[qc]"
        ) from exc

    svg_text = svg_path.read_text(encoding="utf-8", errors="replace")
    use_embedded, units_per_mm = _should_use_svg_to_embedded_pdf(svg_text)
    if use_embedded:
        try:
            with tempfile.TemporaryDirectory(prefix="scifig-svg-preview-") as tmpdir:
                tmp_pdf = Path(tmpdir) / f"{svg_path.stem}.pdf"
                svg_to_embedded_pdf(svg_path, tmp_pdf, units_per_mm=units_per_mm)
                return _rasterize_pdf_page0(tmp_pdf, out_png, dpi)
        except (OSError, ValueError, RuntimeError, ET.ParseError, KeyError):
            # Fall back to direct PyMuPDF SVG rasterization if embedded-TTF path fails.
            pass

    svg_bytes = svg_text.encode("utf-8")
    with pymupdf.open("svg", svg_bytes) as doc:
        if len(doc) == 0:
            raise ValueError(f"SVG produced no renderable pages: {svg_path}")
        out_png.parent.mkdir(parents=True, exist_ok=True)
        doc[0].get_pixmap(dpi=dpi, alpha=False).save(out_png)
    set_png_dpi(out_png, dpi)
    return out_png


def _convert_raster_to_png(src_path: Path, out_png: Path, fallback_dpi: int) -> Path:
    dx, dy = 0.0, 0.0
    try:
        from PIL import Image
    except ImportError:
        Image = None  # type: ignore[assignment]

    if Image is not None:
        with Image.open(src_path) as image:
            raw_dpi = image.info.get("dpi")
            if isinstance(raw_dpi, (tuple, list)) and len(raw_dpi) >= 2:
                try:
                    dx, dy = float(raw_dpi[0]), float(raw_dpi[1])
                except (TypeError, ValueError):
                    dx, dy = 0.0, 0.0
            out_png.parent.mkdir(parents=True, exist_ok=True)
            image.save(out_png, format="PNG")
    else:
        import pymupdf

        pm = pymupdf.Pixmap(str(src_path))
        out_png.parent.mkdir(parents=True, exist_ok=True)
        pm.save(out_png)
    target_dpi = dx if dx > 0.0 and dy > 0.0 else float(fallback_dpi)
    set_png_dpi(out_png, target_dpi)
    return out_png


def _ensure_preview_png(
    rendered_files: list[Path],
    *,
    dpi: int,
) -> tuple[Path, bool, Path, dict[str, Path]]:
    by_role: dict[str, Path] = {}
    for path in rendered_files:
        ext = path.suffix.lower().lstrip(".")
        if ext == "pdf" and "pdf" not in by_role:
            by_role["pdf"] = path
        elif ext == "svg" and "svg" not in by_role:
            by_role["svg"] = path
        elif ext == "png" and "png" not in by_role:
            by_role["png"] = path
        elif "other_raster" not in by_role:
            by_role["other_raster"] = path

    primary = by_role.get("pdf") or by_role.get("svg") or by_role.get("png") or by_role["other_raster"]
    stem_path = primary.with_suffix("")
    preview_target = stem_path.with_name(f"{stem_path.name}.preview.png")

    png_path = by_role.get("png")
    if png_path is not None:
        info = _inspect_png(png_path)
        has_vector = ("pdf" in by_role) or ("svg" in by_role)
        if info is not None:
            _, _, dx, dy = info
            if not (has_vector and (dx < 149.5 or dy < 149.5)):
                return png_path, False, stem_path, by_role
        elif not has_vector:
            raise ValueError(f"Existing PNG image is unreadable or empty: {png_path}")

    if "pdf" in by_role:
        return _rasterize_pdf_page0(by_role["pdf"], preview_target, dpi), True, stem_path, by_role
    if "svg" in by_role:
        return _rasterize_svg(by_role["svg"], preview_target, dpi), True, stem_path, by_role
    return _convert_raster_to_png(by_role["other_raster"], preview_target, dpi), True, stem_path, by_role


def _inspect_pdf_fonts_with_types(pdf_paths: Iterable[Path]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    try:
        import pymupdf
    except ImportError:
        return [], []

    records: dict[tuple[int, str], dict[str, Any]] = {}
    extra_findings: list[dict[str, Any]] = []
    seen_type3: set[tuple[str, str]] = set()

    for pdf_path in pdf_paths:
        if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
            continue
        with pymupdf.open(pdf_path) as doc:
            for page_index, page in enumerate(doc):
                for font in page.get_fonts(full=True):
                    xref = int(font[0])
                    font_type = str(font[2]) if len(font) > 2 else "unknown"
                    basefont = str(font[3]) if len(font) > 3 else "unknown"
                    is_type3 = font_type.casefold() == "type3"
                    key = (xref, basefont)
                    if key not in records:
                        embedded = False
                        if xref > 0:
                            try:
                                extracted = doc.extract_font(xref)
                                embedded = bool(
                                    extracted and len(extracted) >= 4 and extracted[3]
                                )
                            except (RuntimeError, ValueError, OSError):
                                embedded = False
                        records[key] = {
                            "xref": xref,
                            "basefont": basefont,
                            "type": font_type,
                            "embedded": embedded,
                            "is_type3": is_type3,
                        }
                    if is_type3 and (str(pdf_path), basefont) not in seen_type3:
                        seen_type3.add((str(pdf_path), basefont))
                        extra_findings.append(
                            {
                                "severity": "warning",
                                "code": "type3_font_detected",
                                "message": (
                                    f"font {basefont!r} uses Type3 glyphs; prefer TrueType/OpenType "
                                    "(pdf.fonttype=42) for editable manuscript text"
                                ),
                                "path": str(pdf_path),
                                "page": page_index + 1,
                                "font": basefont,
                            }
                        )
    sorted_fonts = sorted(records.values(), key=lambda item: (item["basefont"], item["xref"]))
    return sorted_fonts, extra_findings


def _resolve_contract_project_root(contract: Mapping[str, Any], contract_path: Path) -> Path:
    stats_ref = resolve_contract_stats_file(dict(contract))
    if stats_ref:
        ref = Path(stats_ref)
        if not ref.is_absolute():
            for base in _search_roots(contract_path.parent):
                if (base / ref).is_file():
                    return base
    return contract_path.parent


def _extract_svg_mm(svg_path: Path) -> tuple[float, float] | None:
    try:
        import pymupdf
    except ImportError:
        return None
    try:
        with pymupdf.open("svg", svg_path.read_bytes()) as doc:
            if len(doc) == 0:
                return None
            rect = doc[0].rect
            if rect.width > 0 and rect.height > 0:
                return (
                    round(float(rect.width) * 25.4 / 72.0, 2),
                    round(float(rect.height) * 25.4 / 72.0, 2),
                )
    except (OSError, ValueError, RuntimeError):
        return None
    return None


def _compute_dimensions(
    preview_png: Path,
    reports: list[dict[str, Any]],
    by_role: Mapping[str, Path],
) -> dict[str, Any]:
    png_info = _inspect_png(preview_png)
    w_px, h_px, dx, dy = png_info if png_info is not None else (0, 0, 0.0, 0.0)

    source_dpi = [round(dx, 1), round(dy, 1)] if (dx > 0.0 and dy > 0.0) else [0.0, 0.0]
    for report in reports:
        if report.get("kind") == "raster" and Path(str(report.get("path", ""))) == by_role.get("png"):
            rep_dpi = report.get("dpi")
            if isinstance(rep_dpi, list) and len(rep_dpi) >= 2 and rep_dpi[0] > 0 and rep_dpi[1] > 0:
                source_dpi = [float(rep_dpi[0]), float(rep_dpi[1])]
                break

    width_mm: float | None = None
    height_mm: float | None = None
    for report in reports:
        if report.get("kind") == "pdf" and report.get("width_mm") and report.get("height_mm"):
            width_mm = float(report["width_mm"])
            height_mm = float(report["height_mm"])
            break

    if (width_mm is None or height_mm is None) and "svg" in by_role:
        svg_dims = _extract_svg_mm(by_role["svg"])
        if svg_dims is not None:
            width_mm, height_mm = svg_dims

    if (width_mm is None or height_mm is None) and w_px > 0 and h_px > 0 and dx > 0.0 and dy > 0.0:
        width_mm = round((w_px / dx) * 25.4, 2)
        height_mm = round((h_px / dy) * 25.4, 2)

    width_in = round(width_mm / 25.4, 2) if width_mm is not None else None
    height_in = round(height_mm / 25.4, 2) if height_mm is not None else None

    return {
        "width_mm": width_mm,
        "height_mm": height_mm,
        "width_in": width_in,
        "height_in": height_in,
        "width_px": w_px,
        "height_px": h_px,
        "dpi": source_dpi,
    }


def _fmt_num(val: Any, *, digits: int = 3) -> str:
    if val is None or isinstance(val, bool):
        return "—"
    try:
        fval = float(val)
    except (TypeError, ValueError):
        return str(val)
    if not math.isfinite(fval):
        return "—"
    if abs(fval) >= 1000 or (0 < abs(fval) < 0.001):
        return f"{fval:.3g}"
    return f"{fval:.{digits}f}".rstrip("0").rstrip(".")


def _fmt_pval(val: Any) -> str:
    if val is None or isinstance(val, bool):
        return "—"
    try:
        p = float(val)
    except (TypeError, ValueError):
        return str(val)
    if not math.isfinite(p):
        return "—"
    if p < 0.0001:
        return f"{p:.2e}"
    if p < 0.001:
        return f"{p:.4f}"
    return f"{p:.4f}".rstrip("0").rstrip(".")


def _build_stats_rows(stats_payload: Mapping[str, Any]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    top_method = str(stats_payload.get("method") or "—")
    ss = stats_payload.get("sample_sizes") or {}
    total_n = ss.get("evaluable_n") if ss.get("evaluable_n") is not None else ss.get("total_n")

    comparisons = stats_payload.get("comparisons") or []
    for comp in comparisons:
        if not isinstance(comp, Mapping):
            continue
        g1 = str(comp.get("group1") or "?")
        g2 = str(comp.get("group2") or "?")
        n1, n2 = comp.get("n1"), comp.get("n2")
        n_text = f"{n1} vs {n2}" if (n1 is not None and n2 is not None) else (str(total_n) if total_n is not None else "—")
        es_val = _fmt_num(comp.get("effect_size"))
        es_name = str(comp.get("effect_size_name") or "").strip()
        ci_lo, ci_hi = comp.get("ci_lower"), comp.get("ci_upper")
        ci_part = f" [{_fmt_num(ci_lo)}, {_fmt_num(ci_hi)}]" if (ci_lo is not None and ci_hi is not None) else ""
        es_text = f"{es_name}={es_val}{ci_part}".strip("=") if es_name and es_val != "—" else (f"{es_val}{ci_part}" if es_val != "—" else "—")
        adj_method = str(comp.get("adjustment_method") or "").strip()
        p_adj = _fmt_pval(comp.get("p_adjusted"))
        if adj_method and adj_method.casefold() != "none" and p_adj != "—":
            p_adj = f"{p_adj} ({adj_method})"
        rows.append(
            {
                "comparison": f"{g1} vs {g2}",
                "method": str(comp.get("method") or top_method),
                "n": n_text,
                "p_raw": _fmt_pval(comp.get("p_raw")),
                "p_adjusted": p_adj,
                "effect_size": es_text,
            }
        )

    omnibus = stats_payload.get("omnibus")
    if isinstance(omnibus, Mapping):
        es_val = _fmt_num(omnibus.get("effect_size"))
        es_name = str(omnibus.get("effect_size_name") or "").strip()
        es_text = f"{es_name}={es_val}" if es_name and es_val != "—" else es_val
        rows.append(
            {
                "comparison": "Omnibus test",
                "method": str(omnibus.get("method") or top_method),
                "n": str(total_n) if total_n is not None else "—",
                "p_raw": _fmt_pval(omnibus.get("p_raw")),
                "p_adjusted": "—",
                "effect_size": es_text,
            }
        )

    survival = stats_payload.get("survival")
    if isinstance(survival, Mapping):
        logrank = survival.get("logrank")
        if isinstance(logrank, Mapping) and not comparisons:
            rows.append(
                {
                    "comparison": "Survival log-rank",
                    "method": str(logrank.get("method") or top_method),
                    "n": str(total_n) if total_n is not None else "—",
                    "p_raw": _fmt_pval(logrank.get("p_raw")),
                    "p_adjusted": "—",
                    "effect_size": f"stat={_fmt_num(logrank.get('statistic'))}",
                }
            )
        for grp in survival.get("groups") or []:
            if not isinstance(grp, Mapping):
                continue
            rows.append(
                {
                    "comparison": f"Arm: {grp.get('group', '?')}",
                    "method": top_method,
                    "n": f"{grp.get('n', '—')} ({grp.get('events', '—')} evt)",
                    "p_raw": "—",
                    "p_adjusted": "—",
                    "effect_size": f"median={_fmt_num(grp.get('median_survival'))}",
                }
            )

    model = stats_payload.get("model")
    if isinstance(model, Mapping):
        model_type = str(model.get("model_type") or top_method)
        if model.get("ic50") is not None or model.get("ec50") is not None:
            ic_label = "IC50" if model.get("ic50") is not None else "EC50"
            ic_val = model.get("ic50") if model.get("ic50") is not None else model.get("ec50")
            rows.append(
                {
                    "comparison": f"{ic_label} fit",
                    "method": model_type,
                    "n": str(total_n) if total_n is not None else "—",
                    "p_raw": "—",
                    "p_adjusted": "—",
                    "effect_size": f"{ic_label}={_fmt_num(ic_val)}, R\u00b2={_fmt_num(model.get('r_squared'))}",
                }
            )
        for coef in model.get("coefficients") or []:
            if not isinstance(coef, Mapping):
                continue
            est_name = "HR" if coef.get("hazard_ratio") is not None else ("OR" if coef.get("odds_ratio") is not None else "beta")
            est_val = coef.get("hazard_ratio") if coef.get("hazard_ratio") is not None else (
                coef.get("odds_ratio") if coef.get("odds_ratio") is not None else coef.get("estimate")
            )
            rows.append(
                {
                    "comparison": f"Term: {coef.get('term', '?')}",
                    "method": model_type,
                    "n": str(total_n) if total_n is not None else "—",
                    "p_raw": _fmt_pval(coef.get("p_raw")),
                    "p_adjusted": _fmt_pval(coef.get("p_adjusted")),
                    "effect_size": f"{est_name}={_fmt_num(est_val)}",
                }
            )

    agreement = stats_payload.get("agreement")
    if isinstance(agreement, Mapping):
        metric_label = "ICC" if agreement.get("icc") is not None else ("Kappa" if agreement.get("kappa") is not None else "Bias")
        metric_val = agreement.get("icc") if agreement.get("icc") is not None else (
            agreement.get("kappa") if agreement.get("kappa") is not None else agreement.get("bias")
        )
        rows.append(
            {
                "comparison": str(agreement.get("icc_model") or metric_label),
                "method": str(agreement.get("method") or top_method),
                "n": str(total_n) if total_n is not None else "—",
                "p_raw": _fmt_pval(agreement.get("p_raw")),
                "p_adjusted": "—",
                "effect_size": f"{metric_label}={_fmt_num(metric_val)}",
            }
        )

    if not rows:
        for desc in stats_payload.get("descriptives") or []:
            if not isinstance(desc, Mapping):
                continue
            summary_val = (
                f"mean={_fmt_num(desc.get('mean'))}, SD={_fmt_num(desc.get('sd'))}"
                if desc.get("mean") is not None
                else (
                    f"prop={_fmt_num(desc.get('proportion'))} ({desc.get('events')}/{desc.get('total')})"
                    if desc.get("proportion") is not None
                    else "—"
                )
            )
            rows.append(
                {
                    "comparison": f"Group: {desc.get('group', '?')}",
                    "method": top_method,
                    "n": str(desc.get("n", "—")),
                    "p_raw": "—",
                    "p_adjusted": "—",
                    "effect_size": summary_val,
                }
            )
    return rows


def _render_html_inspector(
    *,
    title: str,
    preview_png: Path,
    qa_overlay_png: Path | None,
    dimensions: Mapping[str, Any],
    fonts: list[dict[str, Any]],
    has_pdf: bool,
    sibling_entries: list[dict[str, str]],
    contract: Mapping[str, Any] | None,
    qc_status: str,
    qc_summary: Mapping[str, int],
    findings: list[dict[str, Any]],
    stats_payload: Mapping[str, Any] | None,
) -> str:
    def esc(value: Any) -> str:
        return html.escape(str(value), quote=True)

    normal_b64 = base64.b64encode(preview_png.read_bytes()).decode("ascii")
    normal_uri = f"data:image/png;base64,{normal_b64}"
    overlay_uri = ""
    if qa_overlay_png is not None and qa_overlay_png.is_file():
        overlay_b64 = base64.b64encode(qa_overlay_png.read_bytes()).decode("ascii")
        overlay_uri = f"data:image/png;base64,{overlay_b64}"

    width_mm = dimensions.get("width_mm")
    height_mm = dimensions.get("height_mm")
    width_in = dimensions.get("width_in")
    height_in = dimensions.get("height_in")
    width_px = dimensions.get("width_px")
    height_px = dimensions.get("height_px")
    dpi_pair = dimensions.get("dpi") or [0.0, 0.0]

    dim_mm_str = f"{width_mm} \u00d7 {height_mm} mm" if (width_mm and height_mm) else "—"
    dim_in_str = f"{width_in} \u00d7 {height_in} in" if (width_in and height_in) else "—"
    dim_px_str = f"{width_px} \u00d7 {height_px} px" if (width_px and height_px) else "—"
    dpi_str = (
        f"{dpi_pair[0]} \u00d7 {dpi_pair[1]} dpi"
        if len(dpi_pair) >= 2 and dpi_pair[0] > 0 and dpi_pair[1] > 0
        else "unspecified"
    )
    if width_mm:
        physical_mm_attr = f"{float(width_mm):.2f}"
    elif width_px:
        physical_mm_attr = f"{float(width_px) * 25.4 / 96.0:.2f}"
    else:
        physical_mm_attr = "140.00"

    status_class = {"PASS": "badge-pass", "WARN": "badge-warn", "FAIL": "badge-fail"}.get(
        qc_status, "badge-warn"
    )
    collision_count = sum(1 for item in findings if item.get("code") == "text_collision")

    # Fonts section
    if not has_pdf:
        fonts_html = '<p class="muted">No PDF output discovered; embedded font inspection applies to PDF outputs.</p>'
    elif not fonts:
        fonts_html = '<p class="muted">No PDF font objects reported (text may be outlined or image-only).</p>'
    else:
        font_rows = []
        for font in fonts:
            embedded = bool(font.get("embedded"))
            is_type3 = bool(font.get("is_type3"))
            font_type = str(font.get("type") or "—")
            badges = []
            if is_type3:
                badges.append('<span class="pill pill-warn">Type3 warning</span>')
            if not embedded:
                badges.append('<span class="pill pill-warn">Unembedded warning</span>')
            if embedded and not is_type3:
                badges.append('<span class="pill pill-ok">Embedded</span>')
            row_cls = ' class="row-warn"' if (is_type3 or not embedded) else ""
            font_rows.append(
                f"<tr{row_cls}>"
                f"<td class=\"mono\">{esc(font.get('basefont', 'unknown'))}</td>"
                f"<td class=\"mono\">{esc(font_type)}</td>"
                f"<td>{''.join(badges)}</td>"
                "</tr>"
            )
        fonts_html = (
            '<table class="compact-table"><thead><tr><th>Font</th><th>Type</th><th>Status</th></tr></thead>'
            f"<tbody>{''.join(font_rows)}</tbody></table>"
        )

    # Contract section
    if contract is not None:
        claim_obj = contract.get("claim") or {}
        target_obj = contract.get("target") or {}
        renderer_obj = contract.get("renderer") or {}
        stats_cfg = contract.get("statistics") or {}
        rq_html = (
            f"<div class=\"kv\"><span class=\"k\">Question</span><span class=\"v\">{esc(claim_obj['results_question'])}</span></div>"
            if claim_obj.get("results_question")
            else ""
        )
        contract_html = (
            f"<div class=\"kv\"><span class=\"k\">Figure ID</span><span class=\"v mono\">{esc(contract.get('figure_id', '—'))}</span></div>"
            f"<div class=\"kv\"><span class=\"k\">Purpose / QC</span><span class=\"v\">{esc(contract.get('purpose', '—'))} / {esc(contract.get('qc_level', '—'))}</span></div>"
            f"<div class=\"kv\"><span class=\"k\">Claim</span><span class=\"v\">{esc(claim_obj.get('main', '—'))}</span></div>"
            f"{rq_html}"
            f"<div class=\"kv\"><span class=\"k\">Renderer</span><span class=\"v mono\">{esc(renderer_obj.get('selected') or renderer_obj.get('figure_type') or '—')}</span></div>"
            f"<div class=\"kv\"><span class=\"k\">Journal Target</span><span class=\"v\">{esc(target_obj.get('journal') or 'unspecified')}</span></div>"
            f"<div class=\"kv\"><span class=\"k\">Error Bar Type</span><span class=\"v\">{esc(stats_cfg.get('error_bar_type') or 'unspecified')}</span></div>"
        )
    else:
        contract_html = '<p class="muted">No contract.yaml discovered alongside this figure.</p>'

    # Findings section
    if not findings:
        findings_html = '<p class="ok-note">No QC issues detected (0 errors, 0 warnings).</p>'
    else:
        items_html = []
        for item in findings:
            sev = str(item.get("severity") or "info").upper()
            sev_cls = {"ERROR": "pill-fail", "WARNING": "pill-warn", "INFO": "pill-info"}.get(sev, "pill-info")
            code = esc(item.get("code") or "finding")
            msg = esc(item.get("message") or "")
            path_note = f' <span class="mono muted">({esc(Path(str(item["path"])).name)})</span>' if item.get("path") else ""
            items_html.append(
                f'<li><span class="pill {sev_cls}">{esc(sev)}</span> '
                f'<span class="mono code-tag">{code}</span> {msg}{path_note}</li>'
            )
        findings_html = f'<ul class="findings-list">{"".join(items_html)}</ul>'

    # Stats section
    if stats_payload is not None:
        ss = stats_payload.get("sample_sizes") or {}
        n_total = ss.get("total_n")
        n_eval = ss.get("evaluable_n")
        n_summary = f"{n_eval}/{n_total}" if (n_eval is not None and n_total is not None) else str(n_total or "—")
        engine_obj = stats_payload.get("engine") or {}
        engine_str = f"{engine_obj.get('name', '—')} {engine_obj.get('version') or ''}".strip()
        stat_rows = _build_stats_rows(stats_payload)
        row_html = "".join(
            "<tr>"
            f"<td>{esc(r['comparison'])}</td>"
            f"<td class=\"mono\">{esc(r['method'])}</td>"
            f"<td class=\"mono\">{esc(r['n'])}</td>"
            f"<td class=\"mono\">{esc(r['p_raw'])}</td>"
            f"<td class=\"mono\">{esc(r['p_adjusted'])}</td>"
            f"<td class=\"mono\">{esc(r['effect_size'])}</td>"
            "</tr>"
            for r in stat_rows
        )
        if not row_html:
            row_html = '<tr><td colspan="6" class="muted">No comparison or summary rows in stats.json.</td></tr>'
        stats_html = (
            f"<div class=\"stats-meta\">"
            f"<span><strong>Analysis:</strong> <span class=\"mono\">{esc(stats_payload.get('analysis_id', '—'))}</span></span>"
            f"<span><strong>Method:</strong> <span class=\"mono\">{esc(stats_payload.get('method', '—'))}</span></span>"
            f"<span><strong>n:</strong> <span class=\"mono\">{esc(n_summary)}</span></span>"
            f"<span><strong>Engine:</strong> <span class=\"mono\">{esc(engine_str)}</span></span>"
            f"</div>"
            '<div class="table-scroll"><table class="compact-table">'
            "<thead><tr><th>Comparisons</th><th>Method</th><th>n</th><th>p_raw</th><th>p_adjusted</th><th>Effect Size</th></tr></thead>"
            f"<tbody>{row_html}</tbody></table></div>"
        )
    else:
        stats_html = '<p class="muted">No stats.json linked or discovered.</p>'

    # Sibling files section
    sibling_rows = "".join(
        f'<tr><td class="mono">{esc(item["role"])}</td><td class="mono path-cell">{esc(item["path"])}</td></tr>'
        for item in sibling_entries
    )
    siblings_html = (
        '<table class="compact-table"><thead><tr><th>Role</th><th>Path</th></tr></thead>'
        f"<tbody>{sibling_rows}</tbody></table>"
    )

    overlay_controls = ""
    if overlay_uri:
        overlay_controls = (
            '<div class="btn-group" role="group" aria-label="Overlay Toggle">'
            '<button type="button" id="btn-normal" class="btn active" data-overlay="normal">Normal Preview</button>'
            f'<button type="button" id="btn-collision" class="btn btn-alert" data-overlay="collision">QC Collision Overlay ({collision_count})</button>'
            "</div>"
        )

    payload_json = json.dumps(
        {
            "normalSrc": normal_uri,
            "overlaySrc": overlay_uri,
            "physicalWidthMm": float(width_mm) if width_mm else None,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>scifig preview — {esc(title)}</title>
<style>
  :root {{
    --bg: #f1f5f9;
    --panel: #ffffff;
    --ink: #0f172a;
    --muted: #475569;
    --border: #cbd5e1;
    --accent: #0f4d92;
    --accent-soft: #e0ecff;
    --pass-bg: #dcfce7;
    --pass-ink: #166534;
    --warn-bg: #fef3c7;
    --warn-ink: #92400e;
    --fail-bg: #fee2e2;
    --fail-ink: #991b1b;
    --info-bg: #e0f2fe;
    --info-ink: #075985;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Liberation Sans", Arial, sans-serif;
    background: var(--bg);
    color: var(--ink);
    line-height: 1.45;
  }}
  .mono {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
    font-size: 0.9em;
  }}
  .topbar {{
    position: sticky;
    top: 0;
    z-index: 20;
    background: #ffffff;
    border-bottom: 1px solid var(--border);
    padding: 10px 18px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }}
  .brand {{
    display: flex;
    align-items: center;
    gap: 10px;
    font-weight: 700;
    font-size: 15px;
  }}
  .toolbar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }}
  .btn-group {{
    display: inline-flex;
    flex-wrap: wrap;
    gap: 4px;
    background: #f8fafc;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 3px;
  }}
  .btn {{
    appearance: none;
    border: 1px solid transparent;
    background: transparent;
    color: var(--ink);
    padding: 6px 10px;
    font-size: 12px;
    font-weight: 600;
    border-radius: 6px;
    cursor: pointer;
    transition: background 0.12s ease, color 0.12s ease, border-color 0.12s ease;
  }}
  .btn:hover {{
    background: #e2e8f0;
  }}
  .btn.active {{
    background: var(--accent);
    color: #ffffff;
  }}
  .btn.btn-alert.active {{
    background: #b91c1c;
    color: #ffffff;
  }}
  .badge {{
    display: inline-flex;
    align-items: center;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.03em;
  }}
  .badge-pass {{ background: var(--pass-bg); color: var(--pass-ink); }}
  .badge-warn {{ background: var(--warn-bg); color: var(--warn-ink); }}
  .badge-fail {{ background: var(--fail-bg); color: var(--fail-ink); }}
  .readout {{
    font-size: 12px;
    color: var(--muted);
    padding: 4px 8px;
    background: #f8fafc;
    border: 1px solid var(--border);
    border-radius: 6px;
  }}
  .workspace {{
    display: grid;
    grid-template-columns: minmax(320px, 1.45fr) minmax(320px, 1fr);
    gap: 16px;
    padding: 16px;
    align-items: start;
  }}
  @media (max-width: 1080px) {{
    .workspace {{
      grid-template-columns: 1fr;
    }}
  }}
  .stage-card {{
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    overflow: hidden;
  }}
  .stage-viewport {{
    padding: 20px;
    overflow: auto;
    min-height: 360px;
    max-height: calc(100vh - 115px);
    display: flex;
    justify-content: center;
    align-items: flex-start;
    background: #ffffff;
    transition: background 0.15s ease;
  }}
  .stage-viewport.canvas-dark {{
    background:
      linear-gradient(45deg, #1e293b 25%, transparent 25%),
      linear-gradient(-45deg, #1e293b 25%, transparent 25%),
      linear-gradient(45deg, transparent 75%, #1e293b 75%),
      linear-gradient(-45deg, transparent 75%, #1e293b 75%);
    background-size: 20px 20px;
    background-position: 0 0, 0 10px, 10px -10px, -10px 0;
    background-color: #0f172a;
  }}
  #preview-img {{
    display: block;
    width: 100%;
    max-width: 100%;
    height: auto;
    box-shadow: 0 2px 12px rgba(15, 23, 42, 0.10);
    background: transparent;
  }}
  .sidebar {{
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  .card {{
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 16px;
  }}
  .card h2 {{
    margin: 0 0 10px 0;
    font-size: 13px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .dim-grid {{
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }}
  .dim-box {{
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 8px 10px;
  }}
  .dim-label {{ font-size: 11px; color: var(--muted); text-transform: uppercase; }}
  .dim-val {{ font-size: 13px; font-weight: 700; margin-top: 2px; }}
  .kv {{
    display: grid;
    grid-template-columns: 112px 1fr;
    gap: 8px;
    padding: 4px 0;
    border-bottom: 1px solid #f1f5f9;
    font-size: 13px;
  }}
  .kv:last-child {{ border-bottom: none; }}
  .kv .k {{ color: var(--muted); font-weight: 600; }}
  .kv .v {{ word-break: break-word; }}
  .compact-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
  }}
  .compact-table th, .compact-table td {{
    text-align: left;
    padding: 6px 8px;
    border-bottom: 1px solid #e2e8f0;
    vertical-align: top;
  }}
  .compact-table th {{
    font-weight: 700;
    color: var(--muted);
    background: #f8fafc;
  }}
  .row-warn {{ background: #fffbeb; }}
  .table-scroll {{ overflow-x: auto; }}
  .path-cell {{ word-break: break-all; }}
  .pill {{
    display: inline-block;
    padding: 1px 7px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
    margin-right: 4px;
  }}
  .pill-ok {{ background: var(--pass-bg); color: var(--pass-ink); }}
  .pill-warn {{ background: var(--warn-bg); color: var(--warn-ink); }}
  .pill-fail {{ background: var(--fail-bg); color: var(--fail-ink); }}
  .pill-info {{ background: var(--info-bg); color: var(--info-ink); }}
  .findings-list {{
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 12.5px;
  }}
  .findings-list li {{
    padding: 6px 8px;
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
  }}
  .code-tag {{ color: var(--ink); font-weight: 700; }}
  .stats-meta {{
    display: flex;
    flex-wrap: wrap;
    gap: 10px 16px;
    font-size: 12px;
    margin-bottom: 10px;
    padding: 6px 10px;
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
  }}
  .muted {{ color: var(--muted); font-size: 12.5px; margin: 0; }}
  .ok-note {{ color: var(--pass-ink); font-size: 12.5px; font-weight: 600; margin: 0; }}
</style>
</head>
<body>
<header class="topbar">
  <div class="brand">
    <span>scifig inspector</span>
    <span class="mono">{esc(title)}</span>
    <span class="badge {status_class}">QC {esc(qc_status)}</span>
  </div>
  <div class="toolbar">
    <div class="btn-group" role="group" aria-label="Scale Presets">
      <button type="button" class="btn active" data-scale="fit">Fit Width</button>
      <button type="button" class="btn" data-scale="physical" data-width-mm="{esc(physical_mm_attr)}">1:1 Physical Size (mm)</button>
      <button type="button" class="btn" data-scale="single" data-width-mm="89">89 mm Single Column</button>
      <button type="button" class="btn" data-scale="double" data-width-mm="180">180 mm Double Column</button>
    </div>
    <button type="button" id="btn-canvas" class="btn" style="border: 1px solid var(--border); background: #fff;">White / Dark Canvas Toggle</button>
    {overlay_controls}
    <span id="view-readout" class="readout">Fit Width \u00b7 White Canvas</span>
  </div>
</header>

<main class="workspace">
  <section class="stage-card">
    <div id="stage-viewport" class="stage-viewport">
      <img id="preview-img" src="{normal_uri}" alt="Figure preview for {esc(title)}" />
    </div>
  </section>

  <aside class="sidebar">
    <section class="card">
      <h2>
        <span>QC Status</span>
        <span class="badge {status_class}">{esc(qc_status)}</span>
      </h2>
      <p class="muted" style="margin-bottom: 10px;">
        {qc_summary.get('error', 0)} error(s) \u00b7 {qc_summary.get('warning', 0)} warning(s) \u00b7 {qc_summary.get('info', 0)} info
      </p>
      {findings_html}
    </section>

    <section class="card">
      <h2>Dimensions &amp; Resolution</h2>
      <div class="dim-grid">
        <div class="dim-box"><div class="dim-label">Physical (mm)</div><div class="dim-val mono">{esc(dim_mm_str)}</div></div>
        <div class="dim-box"><div class="dim-label">Physical (in)</div><div class="dim-val mono">{esc(dim_in_str)}</div></div>
        <div class="dim-box"><div class="dim-label">Pixels (px)</div><div class="dim-val mono">{esc(dim_px_str)}</div></div>
        <div class="dim-box"><div class="dim-label">DPI</div><div class="dim-val mono">{esc(dpi_str)}</div></div>
      </div>
    </section>

    <section class="card">
      <h2>Contract &amp; Claim</h2>
      {contract_html}
    </section>

    <section class="card">
      <h2>Embedded Fonts</h2>
      {fonts_html}
    </section>

    <section class="card">
      <h2>Statistics Summary (stats.json)</h2>
      {stats_html}
    </section>

    <section class="card">
      <h2>Sibling &amp; Provenance Files</h2>
      {siblings_html}
    </section>
  </aside>
</main>

<script>
(function() {{
  const cfg = {payload_json};
  const img = document.getElementById("preview-img");
  const viewport = document.getElementById("stage-viewport");
  const readout = document.getElementById("view-readout");
  const canvasBtn = document.getElementById("btn-canvas");
  const scaleButtons = Array.from(document.querySelectorAll("[data-scale]"));
  const overlayButtons = Array.from(document.querySelectorAll("[data-overlay]"));

  let currentScaleLabel = "Fit Width";
  let darkCanvas = false;
  let currentOverlayLabel = "";

  function updateReadout() {{
    const canvasLabel = darkCanvas ? "Dark Canvas" : "White Canvas";
    readout.textContent = currentOverlayLabel
      ? `${{currentScaleLabel}} \u00b7 ${{canvasLabel}} \u00b7 ${{currentOverlayLabel}}`
      : `${{currentScaleLabel}} \u00b7 ${{canvasLabel}}`;
  }}

  scaleButtons.forEach((btn) => {{
    btn.addEventListener("click", () => {{
      scaleButtons.forEach((other) => other.classList.remove("active"));
      btn.classList.add("active");
      const mode = btn.getAttribute("data-scale");
      if (mode === "fit") {{
        img.style.width = "100%";
        img.style.maxWidth = "100%";
        currentScaleLabel = "Fit Width";
      }} else {{
        const mm = btn.getAttribute("data-width-mm");
        img.style.maxWidth = "none";
        img.style.width = `${{mm}}mm`;
        currentScaleLabel = mode === "physical" ? `1:1 (${{mm}} mm)` : `${{mm}} mm`;
      }}
      updateReadout();
    }});
  }});

  canvasBtn.addEventListener("click", () => {{
    darkCanvas = !darkCanvas;
    viewport.classList.toggle("canvas-dark", darkCanvas);
    canvasBtn.classList.toggle("active", darkCanvas);
    updateReadout();
  }});

  overlayButtons.forEach((btn) => {{
    btn.addEventListener("click", () => {{
      overlayButtons.forEach((other) => other.classList.remove("active"));
      btn.classList.add("active");
      const mode = btn.getAttribute("data-overlay");
      if (mode === "collision" && cfg.overlaySrc) {{
        img.src = cfg.overlaySrc;
        currentOverlayLabel = "QC Collision Overlay";
      }} else {{
        img.src = cfg.normalSrc;
        currentOverlayLabel = "";
      }}
      updateReadout();
    }});
  }});
}})();
</script>
</body>
</html>
"""


def _open_in_viewer(html_path: Path, open_viewer: str) -> tuple[bool, str]:
    if open_viewer == "never":
        return False, "viewer disabled (--no-open)"

    if (
        open_viewer == "auto"
        and sys.platform.startswith("linux")
        and not (
            os.environ.get("WAYLAND_DISPLAY")
            or os.environ.get("XDG_CURRENT_DESKTOP")
            or os.environ.get("DESKTOP_SESSION")
        )
    ):
        return (
            False,
            "no desktop session detected (headless); inspect preview_png or preview_html directly",
        )

    try:
        if sys.platform == "darwin":
            opener = shutil.which("open")
            if not opener:
                return False, "no 'open' executable found"
            subprocess.Popen(
                [opener, str(html_path)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True, f"launched {opener}"

        if os.name == "nt" or sys.platform.startswith("win"):
            startfile = getattr(os, "startfile", None)
            if startfile is None:
                return False, "os.startfile unavailable"
            startfile(str(html_path))
            return True, "launched os.startfile"

        opener = shutil.which("xdg-open")
        if not opener:
            return False, "no 'xdg-open' executable found"
        subprocess.Popen(
            [opener, str(html_path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True, f"launched {opener}"
    except OSError as exc:
        return False, f"failed to launch viewer: {exc}"


def build_figure_preview(
    target: str | Path,
    *,
    contract: str | Path | None = None,
    stats: str | Path | None = None,
    html_out: str | Path | None = None,
    dpi: int = 220,
    open_viewer: str = "auto",
    ansi: bool = False,
    ansi_width: int = 72,
) -> dict[str, Any]:
    """Build a self-contained offline HTML5 QC inspector, raster preview, and optional ANSI preview."""

    if dpi <= 0:
        raise ValueError(f"dpi must be positive, got {dpi}")
    if open_viewer not in _OPEN_VIEWER_MODES:
        raise ValueError(
            f"open_viewer must be one of {sorted(_OPEN_VIEWER_MODES)}, got {open_viewer!r}"
        )
    if ansi_width <= 0:
        raise ValueError(f"ansi_width must be positive, got {ansi_width}")

    resolved = _resolve_preview_inputs(target, contract=contract, stats=stats)
    rendered_files: list[Path] = resolved["rendered_files"]
    contract_path: Path | None = resolved["contract_path"]
    contract_payload: dict[str, Any] | None = resolved["contract"]
    stats_path: Path | None = resolved["stats_path"]
    spec_path: Path | None = resolved["render_spec_path"]

    preview_png, preview_generated, stem_path, by_role = _ensure_preview_png(
        rendered_files, dpi=int(dpi)
    )
    figure_dir = preview_png.parent

    stats_payload: dict[str, Any] | None = None
    stats_findings: list[dict[str, Any]] = []
    if stats_path is not None:
        try:
            stats_payload = load_stats_result(stats_path)
        except (StatsValidationError, OSError, ValueError) as exc:
            stats_findings.append(
                {
                    "severity": "error",
                    "code": "invalid_stats_file",
                    "message": f"Stats file failed schema validation: {exc}",
                    "path": str(stats_path),
                }
            )

    audit_report = audit_outputs(
        rendered_files,
        qa_dir=stem_path.parent,
        min_dpi=150,
    )
    all_findings: list[dict[str, Any]] = []
    for item in audit_report.get("reports", []):
        all_findings.extend(item.get("findings", []))

    pdf_paths = [p for p in rendered_files if p.suffix.lower() == ".pdf"]
    fonts, font_findings = _inspect_pdf_fonts_with_types(pdf_paths)
    all_findings.extend(font_findings)

    if contract_payload is not None and contract_path is not None:
        acc_audit = audit_accessibility_contract(contract_payload)
        audit_report["contract_accessibility"] = acc_audit
        all_findings.extend(acc_audit.get("findings", []))

        proj_root = _resolve_contract_project_root(contract_payload, contract_path)
        stats_audit = audit_statistics_contract(
            contract_payload,
            project_root=proj_root,
            stats_payload=stats_payload,
        )
        audit_report["contract_statistics"] = stats_audit
        all_findings.extend(stats_audit.get("findings", []))
        if not any(f.get("code") == "invalid_stats_file" for f in stats_audit.get("findings", [])):
            all_findings.extend(stats_findings)
    else:
        all_findings.extend(stats_findings)

    qa_overlay_pdf: Path | None = None
    qa_overlay_png: Path | None = None
    for report in audit_report.get("reports", []):
        if report.get("kind") == "pdf" and report.get("qa_overlay"):
            candidate_pdf = Path(str(report["qa_overlay"]))
            if candidate_pdf.is_file():
                qa_overlay_pdf = candidate_pdf
                qa_overlay_png = stem_path.with_name(f"{stem_path.name}.qa-collisions.png")
                _rasterize_pdf_page0(candidate_pdf, qa_overlay_png, int(dpi), annots=True)
                break

    qc_summary = findings_summary([{"findings": all_findings}])
    if qc_summary.get("error", 0) > 0:
        qc_status = "FAIL"
    elif qc_summary.get("warning", 0) > 0:
        qc_status = "WARN"
    else:
        qc_status = "PASS"

    audit_report["summary"] = qc_summary
    audit_report["qc_status"] = qc_status

    dimensions = _compute_dimensions(preview_png, audit_report.get("reports", []), by_role)

    sibling_entries: list[dict[str, str]] = [
        {"role": p.suffix.lstrip(".").lower() or "output", "path": str(p)} for p in rendered_files
    ]
    if preview_generated:
        sibling_entries.append({"role": "preview.png", "path": str(preview_png)})
    if qa_overlay_pdf is not None:
        sibling_entries.append({"role": "qa-collisions.pdf", "path": str(qa_overlay_pdf)})
    if qa_overlay_png is not None:
        sibling_entries.append({"role": "qa-collisions.png", "path": str(qa_overlay_png)})
    if contract_path is not None:
        sibling_entries.append({"role": "contract", "path": str(contract_path)})
    if stats_path is not None:
        sibling_entries.append({"role": "stats", "path": str(stats_path)})
    if spec_path is not None:
        sibling_entries.append({"role": "render_spec", "path": str(spec_path)})

    title = (
        str(contract_payload.get("figure_id"))
        if contract_payload is not None and contract_payload.get("figure_id")
        else stem_path.name
    )

    html_target = Path(html_out) if html_out is not None else (figure_dir / "preview.html")
    html_target.parent.mkdir(parents=True, exist_ok=True)
    html_text = _render_html_inspector(
        title=title,
        preview_png=preview_png,
        qa_overlay_png=qa_overlay_png,
        dimensions=dimensions,
        fonts=fonts,
        has_pdf=bool(pdf_paths),
        sibling_entries=sibling_entries,
        contract=contract_payload,
        qc_status=qc_status,
        qc_summary=qc_summary,
        findings=all_findings,
        stats_payload=stats_payload,
    )
    html_target.write_text(html_text, encoding="utf-8")

    opened_viewer, viewer_note = _open_in_viewer(html_target, open_viewer)
    ansi_preview = render_ansi_preview(preview_png, width=int(ansi_width)) if ansi else None

    return {
        "target": str(resolved["target_path"]),
        "figure_dir": str(figure_dir),
        "outputs": [str(p) for p in rendered_files],
        "preview_png": str(preview_png),
        "preview_png_generated": preview_generated,
        "preview_html": str(html_target),
        "qa_overlay_pdf": str(qa_overlay_pdf) if qa_overlay_pdf is not None else None,
        "qa_overlay_png": str(qa_overlay_png) if qa_overlay_png is not None else None,
        "contract": str(contract_path) if contract_path is not None else None,
        "stats": str(stats_path) if stats_path is not None else None,
        "render_spec": str(spec_path) if spec_path is not None else None,
        "dimensions": dimensions,
        "fonts": fonts,
        "qc_status": qc_status,
        "qc_summary": qc_summary,
        "findings": all_findings,
        "audit": audit_report,
        "opened_viewer": opened_viewer,
        "viewer_note": viewer_note,
        "ansi_preview": ansi_preview,
    }
