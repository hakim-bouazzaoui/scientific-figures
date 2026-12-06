"""Deterministic static-figure export, PNG physical DPI, and embedded-font SVG->PDF helpers."""

from __future__ import annotations

import os
import re
import struct
import warnings
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

from matplotlib.figure import Figure

SUPPORTED_FORMATS = {"pdf", "svg", "png", "tif", "tiff", "jpg", "jpeg", "eps"}
VECTOR_FORMATS = {"pdf", "svg", "eps"}
PNG_SIG = b"\x89PNG\r\n\x1a\n"
_LIGHT_DARK_RE = re.compile(r"light-dark\s*\(", re.IGNORECASE)
_SVG_LEN_RE = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-zA-Z%]*)\s*$")
_UNIT_TO_PT: dict[str, float] = {
    "pt": 1.0,
    "px": 72.0 / 96.0,
    "in": 72.0,
    "cm": 72.0 / 2.54,
    "mm": 72.0 / 25.4,
    "pc": 12.0,
}

DEFAULT_ARIAL_TTFS: dict[int | str, list[str]] = {
    400: [
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
        "/usr/share/fonts/truetype/msttcorefonts/Arial.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ],
    700: [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/Library/Fonts/Arial Bold.ttf",
        "/usr/share/fonts/truetype/msttcorefonts/Arial_Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ],
    "i": [
        "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
        "/Library/Fonts/Arial Italic.ttf",
        "/usr/share/fonts/truetype/msttcorefonts/Arial_Italic.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
    ],
}


def set_png_dpi(path: str | Path, dpi: int | float) -> None:
    """Write or replace the PNG pHYs chunk so automated journal preflights read exact DPI."""
    if dpi <= 0:
        raise ValueError("dpi must be positive")
    target = Path(path)
    data = target.read_bytes()
    if data[:8] != PNG_SIG:
        raise ValueError(f"Not a valid PNG file: {target}")
    ppm = round(float(dpi) / 0.0254)
    phys = struct.pack(">IIB", ppm, ppm, 1)
    phys_chunk = (
        struct.pack(">I", 9)
        + b"pHYs"
        + phys
        + struct.pack(">I", zlib.crc32(b"pHYs" + phys) & 0xFFFFFFFF)
    )
    out = [data[:8]]
    pos = 8
    while pos < len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        chunk_type = data[pos + 4 : pos + 8]
        whole = data[pos : pos + 12 + length]
        pos += 12 + length
        if chunk_type == b"pHYs":
            continue
        out.append(whole)
        if chunk_type == b"IHDR":
            out.append(phys_chunk)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(b"".join(out))
    os.replace(tmp, target)


def read_png_dpi(path: str | Path) -> tuple[float, float]:
    """Read physical (dpi_x, dpi_y) from the PNG pHYs chunk; returns (0.0, 0.0) when absent."""
    data = Path(path).read_bytes()
    if data[:8] != PNG_SIG:
        return (0.0, 0.0)
    pos = 8
    while pos + 12 <= len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        chunk_type = data[pos + 4 : pos + 8]
        payload = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if chunk_type == b"pHYs" and length == 9:
            px_x, px_y, unit = struct.unpack(">IIB", payload)
            if unit == 1:
                return (px_x * 0.0254, px_y * 0.0254)
    return (0.0, 0.0)


def _resolve_default_fonts(
    overrides: dict[int | str, str] | None = None,
) -> dict[int | str, str]:
    if overrides:
        return {k: v for k, v in overrides.items() if os.path.exists(v)}
    resolved: dict[int | str, str] = {}
    for key, candidates in DEFAULT_ARIAL_TTFS.items():
        for cand in candidates:
            if os.path.exists(cand):
                resolved[key] = cand
                break
    return resolved


def _parse_svg_len(raw: str | None) -> tuple[float, str] | None:
    if raw is None:
        return None
    m = _SVG_LEN_RE.match(raw)
    if not m:
        return None
    return float(m.group(1)), m.group(2).lower()


def _parse_viewbox(raw: str | None) -> tuple[float, float, float, float] | None:
    if not raw:
        return None
    parts = [p for p in re.split(r"[\s,]+", raw.strip()) if p]
    if len(parts) != 4:
        return None
    vals = tuple(float(p) for p in parts)
    if vals[2] <= 0 or vals[3] <= 0:
        return None
    return vals  # type: ignore[return-value]


def _parse_inline_style(style_str: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if not style_str:
        return out
    for decl in style_str.split(";"):
        if ":" not in decl:
            continue
        k, v = decl.split(":", 1)
        k = k.strip().lower()
        v = v.strip()
        if k and v:
            out[k] = v
    return out


def _length_in_parent_units(raw: str | None, scale_pt: float, default: float = 0.0) -> float:
    parsed = _parse_svg_len(raw)
    if parsed is None:
        return default
    num, unit = parsed
    if unit in ("", "px"):
        return num
    if unit in _UNIT_TO_PT and scale_pt > 0:
        return (num * _UNIT_TO_PT[unit]) / scale_pt
    return num


def svg_to_embedded_pdf(
    svg_path: str | Path,
    pdf_path: str | Path,
    *,
    units_per_mm: float = 10.0,
    font_files: dict[int | str, str] | None = None,
    resolve_light_dark: bool = False,
) -> Path:
    """Convert an SVG master to a vector PDF with embedded TrueType text.

    Avoids MuPDF's silent SVG <text> -> unembedded Helvetica substitution while
    preserving nested ``translate(dx, dy)``/``scale(...)`` groups, nested
    ``<svg x y width height viewBox>`` viewports, ``text-anchor``, and ``<tspan>`` runs.
    Rejects unsupported CSS Color 5 ``light-dark()`` syntax unless ``resolve_light_dark=True``.
    """
    import pymupdf

    src_svg = Path(svg_path)
    out_target = Path(pdf_path)
    svg_text = src_svg.read_text(encoding="utf-8")

    if _LIGHT_DARK_RE.search(svg_text):
        if not resolve_light_dark:
            raise ValueError(
                "SVG contains CSS Color 5 light-dark() syntax which MuPDF cannot render reliably; "
                "normalize via scifig.compose.resolve_css_light_dark() or pass resolve_light_dark=True."
            )
        warnings.warn(
            "SVG contains CSS Color 5 light-dark(); resolving to light mode via "
            "scifig.compose.resolve_css_light_dark() before PDF conversion.",
            UserWarning,
            stacklevel=2,
        )
        from .compose.svg_dom import resolve_css_light_dark

        svg_text = resolve_css_light_dark(svg_text, mode="light")

    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError:
        from .compose.svg_dom import parse_svg_root

        root = parse_svg_root(svg_text)

    default_scale_pt = 72.0 / 25.4 / units_per_mm
    root_vb = _parse_viewbox(root.attrib.get("viewBox"))
    w_parsed = _parse_svg_len(root.attrib.get("width"))
    h_parsed = _parse_svg_len(root.attrib.get("height"))

    if w_parsed and h_parsed and w_parsed[1] in _UNIT_TO_PT and h_parsed[1] in _UNIT_TO_PT:
        page_w_pt = w_parsed[0] * _UNIT_TO_PT[w_parsed[1]]
        page_h_pt = h_parsed[0] * _UNIT_TO_PT[h_parsed[1]]
        if root_vb is not None:
            vb_x, vb_y, vb_w, vb_h = root_vb
            root_sx_pt = page_w_pt / vb_w
            root_sy_pt = page_h_pt / vb_h
            root_tx_pt = -vb_x * root_sx_pt
            root_ty_pt = -vb_y * root_sy_pt
        else:
            root_sx_pt = default_scale_pt
            root_sy_pt = default_scale_pt
            root_tx_pt = 0.0
            root_ty_pt = 0.0
    elif root_vb is not None:
        vb_x, vb_y, vb_w, vb_h = root_vb
        page_w_pt = vb_w * default_scale_pt
        page_h_pt = vb_h * default_scale_pt
        root_sx_pt = default_scale_pt
        root_sy_pt = default_scale_pt
        root_tx_pt = -vb_x * root_sx_pt
        root_ty_pt = -vb_y * root_sy_pt
    else:
        w_mm = float(root.attrib["width"].removesuffix("mm"))
        h_mm = float(root.attrib["height"].removesuffix("mm"))
        page_w_pt = w_mm * 72.0 / 25.4
        page_h_pt = h_mm * 72.0 / 25.4
        root_sx_pt = default_scale_pt
        root_sy_pt = default_scale_pt
        root_tx_pt = 0.0
        root_ty_pt = 0.0

    shapes_svg = re.sub(r"<text\b[^>]*>.*?</text>", "", svg_text, flags=re.S)
    shapes_svg = re.sub(r"<text\b[^>]*/>", "", shapes_svg)
    shapes_pdf = pymupdf.open(
        "pdf", pymupdf.open("svg", shapes_svg.encode("utf-8")).convert_to_pdf()
    )
    out = pymupdf.open()
    page = out.new_page(width=page_w_pt, height=page_h_pt)
    page.show_pdf_page(page.rect, shapes_pdf, 0)

    ttfs = _resolve_default_fonts(font_files)
    fonts = {k: pymupdf.Font(fontfile=fp) for k, fp in ttfs.items()}
    fallback_fonts = {
        400: pymupdf.Font("helv"),
        700: pymupdf.Font("hebo"),
        "i": pymupdf.Font("heit"),
    }
    names = {400: "ArialMT", 700: "Arial-BoldMT", "i": "Arial-ItalicMT"}
    fallback_names = {400: "helv", 700: "hebo", "i": "heit"}

    def _tag(el: ET.Element) -> str:
        return el.tag.split("}", 1)[-1]

    def _apply_transform(
        tr: str | None,
        tx_pt: float,
        ty_pt: float,
        sx_pt: float,
        sy_pt: float,
    ) -> tuple[float, float, float, float]:
        if not tr:
            return tx_pt, ty_pt, sx_pt, sy_pt
        for kind, arg_str in re.findall(r"(translate|scale)\s*\(([^)]*)\)", tr):
            nums = [float(v) for v in re.split(r"[\s,]+", arg_str.strip()) if v]
            if not nums:
                continue
            if kind == "translate":
                dx = nums[0]
                dy = nums[1] if len(nums) > 1 else 0.0
                tx_pt += dx * sx_pt
                ty_pt += dy * sy_pt
            elif kind == "scale":
                kx = nums[0]
                ky = nums[1] if len(nums) > 1 else kx
                sx_pt *= kx
                sy_pt *= ky
        return tx_pt, ty_pt, sx_pt, sy_pt

    def _hex_to_rgb(col: str) -> tuple[float, float, float]:
        c = col.strip().lstrip("#")
        if len(c) == 3:
            c = "".join(ch * 2 for ch in c)
        if len(c) != 6:
            return (0.07, 0.09, 0.15)
        try:
            return (int(c[0:2], 16) / 255.0, int(c[2:4], 16) / 255.0, int(c[4:6], 16) / 255.0)
        except ValueError:
            return (0.07, 0.09, 0.15)

    def _walk(
        el: ET.Element,
        tx_pt: float,
        ty_pt: float,
        sx_pt: float,
        sy_pt: float,
        *,
        is_root: bool = False,
    ) -> None:
        tx_pt, ty_pt, sx_pt, sy_pt = _apply_transform(
            el.attrib.get("transform"), tx_pt, ty_pt, sx_pt, sy_pt
        )
        tag = _tag(el)

        if tag == "svg" and not is_root:
            nx = _length_in_parent_units(el.attrib.get("x"), sx_pt, default=0.0)
            ny = _length_in_parent_units(el.attrib.get("y"), sy_pt, default=0.0)
            tx_pt += nx * sx_pt
            ty_pt += ny * sy_pt

            child_vb = _parse_viewbox(el.attrib.get("viewBox"))
            nw = _length_in_parent_units(el.attrib.get("width"), sx_pt, default=0.0)
            nh = _length_in_parent_units(el.attrib.get("height"), sy_pt, default=0.0)
            if child_vb is not None and nw > 0 and nh > 0:
                cvx, cvy, cvw, cvh = child_vb
                par = (el.attrib.get("preserveAspectRatio") or "xMidYMid meet").strip()
                par_parts = par.split()
                align = par_parts[0] if par_parts else "xMidYMid"
                meet_or_slice = par_parts[1] if len(par_parts) > 1 else "meet"
                if align == "none":
                    lsx, lsy = nw / cvw, nh / cvh
                    off_x, off_y = 0.0, 0.0
                else:
                    s = max(nw / cvw, nh / cvh) if meet_or_slice == "slice" else min(nw / cvw, nh / cvh)
                    lsx = lsy = s
                    if "xMin" in align:
                        off_x = 0.0
                    elif "xMax" in align:
                        off_x = nw - cvw * s
                    else:
                        off_x = (nw - cvw * s) / 2.0
                    if "YMin" in align:
                        off_y = 0.0
                    elif "YMax" in align:
                        off_y = nh - cvh * s
                    else:
                        off_y = (nh - cvh * s) / 2.0
                tx_pt = tx_pt + (off_x - cvx * lsx) * sx_pt
                ty_pt = ty_pt + (off_y - cvy * lsy) * sy_pt
                sx_pt *= lsx
                sy_pt *= lsy

        if tag == "text":
            style_map = _parse_inline_style(el.attrib.get("style"))
            raw_sz = (
                el.attrib.get("font-size")
                or style_map.get("font-size")
                or "10"
            ).strip().removesuffix("px").removesuffix("pt")
            size = float(raw_sz) * abs(sy_pt)
            raw_wt = (el.attrib.get("font-weight") or style_map.get("font-weight") or "400").strip()
            base_wt = 700 if (raw_wt == "bold" or (raw_wt.isdigit() and int(raw_wt) >= 600)) else 400
            base_fill = el.attrib.get("fill") or style_map.get("fill") or "#111827"
            base_italic = (el.attrib.get("font-style") or style_map.get("font-style")) == "italic"
            runs: list[tuple[str, int | str, str]] = []
            tspans = [ch for ch in el if _tag(ch) == "tspan"]
            if tspans:
                for ts in tspans:
                    ts_style = _parse_inline_style(ts.attrib.get("style"))
                    txt = ts.text or ""
                    ts_wt = (ts.attrib.get("font-weight") or ts_style.get("font-weight") or str(base_wt)).strip()
                    wt = 700 if (ts_wt == "bold" or (ts_wt.isdigit() and int(ts_wt) >= 600)) else 400
                    ts_italic = (ts.attrib.get("font-style") or ts_style.get("font-style")) == "italic"
                    fk: int | str = "i" if ts_italic else wt
                    runs.append((txt, fk, ts.attrib.get("fill") or ts_style.get("fill") or base_fill))
            else:
                fk = "i" if base_italic else base_wt
                runs.append((el.text or "", fk, base_fill))

            def _font_obj(k: int | str):
                return fonts.get(k) or fonts.get(400) or fallback_fonts.get(k, fallback_fonts[400])

            total_w = sum(_font_obj(fk).text_length(s, fontsize=size) for s, fk, _ in runs)
            anchor = (el.attrib.get("text-anchor") or style_map.get("text-anchor") or "start").strip()
            x_user = _length_in_parent_units(el.attrib.get("x"), sx_pt, default=0.0)
            y_user = _length_in_parent_units(el.attrib.get("y"), sy_pt, default=0.0)
            x = tx_pt + x_user * sx_pt - {
                "start": 0.0,
                "middle": total_w / 2.0,
                "end": total_w,
            }.get(anchor, 0.0)
            y = ty_pt + y_user * sy_pt
            for s, fk, fill in runs:
                if not s:
                    continue
                rgb = _hex_to_rgb(fill)
                if fk in ttfs:
                    page.insert_text(
                        (x, y), s, fontsize=size, fontname=names[fk], fontfile=ttfs[fk], color=rgb
                    )
                elif 400 in ttfs:
                    page.insert_text(
                        (x, y), s, fontsize=size, fontname=names[400], fontfile=ttfs[400], color=rgb
                    )
                else:
                    page.insert_text(
                        (x, y), s, fontsize=size, fontname=fallback_names.get(fk, "helv"), color=rgb
                    )
                x += _font_obj(fk).text_length(s, fontsize=size)
            return
        for ch in el:
            _walk(ch, tx_pt, ty_pt, sx_pt, sy_pt, is_root=False)

    _walk(root, root_tx_pt, root_ty_pt, root_sx_pt, root_sy_pt, is_root=True)
    try:
        out.subset_fonts()
    except Exception:  # noqa: BLE001
        pass
    out_target.parent.mkdir(parents=True, exist_ok=True)
    tmp_pdf = out_target.with_suffix(out_target.suffix + ".tmp")
    out.save(tmp_pdf)
    out.close()
    shapes_pdf.close()
    os.replace(tmp_pdf, out_target)
    return out_target


def finalize_figure(
    fig: Figure,
    out_path: str | Path,
    *,
    formats: tuple[str, ...] | list[str] | None = None,
    dpi: int = 300,
    close: bool = True,
    bbox_inches: str | None = None,
    pad_inches: float = 0.05,
    facecolor: str = "white",
    transparent: bool = False,
) -> list[Path]:
    """Export one figure to stable vector/raster targets with verified PNG pHYs DPI."""
    import matplotlib.pyplot as plt

    path = Path(out_path)
    if formats is None:
        if path.suffix:
            formats = [path.suffix.lstrip(".").lower()]
            stem = path.with_suffix("")
        else:
            formats = ["pdf", "svg", "png"]
            stem = path
    else:
        stem = path.with_suffix("") if path.suffix else path
        formats = [fmt.lower().lstrip(".") for fmt in formats]

    invalid = sorted(set(formats) - SUPPORTED_FORMATS)
    if invalid:
        raise ValueError(f"Unsupported figure format(s): {', '.join(invalid)}")
    if dpi <= 0:
        raise ValueError("dpi must be positive")

    stem.parent.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    for fmt in formats:
        target = stem.with_suffix(f".{fmt}")
        kwargs: dict[str, object] = {
            "format": fmt,
            "facecolor": "none" if transparent else facecolor,
            "transparent": transparent,
        }
        if bbox_inches is not None:
            kwargs["bbox_inches"] = bbox_inches
            kwargs["pad_inches"] = pad_inches
        if fmt not in VECTOR_FORMATS:
            kwargs["dpi"] = dpi
        fig.savefig(target, **kwargs)
        if fmt == "png":
            set_png_dpi(target, dpi)
        saved.append(target)

    if close:
        plt.close(fig)
    return saved
