"""Deterministic static-figure export, PNG physical DPI, and embedded-font SVG->PDF helpers."""

from __future__ import annotations

import os
import re
import struct
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

from matplotlib.figure import Figure

SUPPORTED_FORMATS = {"pdf", "svg", "png", "tif", "tiff", "jpg", "jpeg", "eps"}
VECTOR_FORMATS = {"pdf", "svg", "eps"}
PNG_SIG = b"\x89PNG\r\n\x1a\n"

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


def svg_to_embedded_pdf(
    svg_path: str | Path,
    pdf_path: str | Path,
    *,
    units_per_mm: float = 10.0,
    font_files: dict[int | str, str] | None = None,
) -> Path:
    """Convert an SVG master to a vector PDF with embedded TrueType text.

    Avoids MuPDF's silent SVG <text> -> unembedded Helvetica substitution while
    preserving nested ``translate(dx, dy)`` groups, ``text-anchor``, and ``<tspan>`` runs.
    """
    import pymupdf

    src_svg = Path(svg_path)
    out_target = Path(pdf_path)
    svg_text = src_svg.read_text(encoding="utf-8")
    root = ET.fromstring(svg_text)

    if "viewBox" in root.attrib:
        vb = [float(v) for v in root.attrib["viewBox"].split()]
        vb_w, vb_h = vb[2], vb[3]
    else:
        w_mm = float(root.attrib["width"].removesuffix("mm"))
        h_mm = float(root.attrib["height"].removesuffix("mm"))
        vb_w, vb_h = w_mm * units_per_mm, h_mm * units_per_mm

    scale_pt = 72.0 / 25.4 / units_per_mm
    shapes_svg = re.sub(r"<text\b[^>]*>.*?</text>", "", svg_text, flags=re.S)
    shapes_pdf = pymupdf.open(
        "pdf", pymupdf.open("svg", shapes_svg.encode("utf-8")).convert_to_pdf()
    )
    out = pymupdf.open()
    page = out.new_page(width=vb_w * scale_pt, height=vb_h * scale_pt)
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

    def _parse_translate(tr: str | None) -> tuple[float, float]:
        if not tr:
            return (0.0, 0.0)
        m = re.search(r"translate\(\s*([^,\s)]+)(?:[\s,]+([^)]+))?\s*\)", tr)
        if not m:
            return (0.0, 0.0)
        return (float(m.group(1)), float(m.group(2)) if m.group(2) is not None else 0.0)

    def _hex_to_rgb(col: str) -> tuple[float, float, float]:
        c = col.strip().lstrip("#")
        if len(c) == 3:
            c = "".join(ch * 2 for ch in c)
        if len(c) != 6:
            return (0.07, 0.09, 0.15)
        return (int(c[0:2], 16) / 255.0, int(c[2:4], 16) / 255.0, int(c[4:6], 16) / 255.0)

    def _walk(el: ET.Element, ox: float, oy: float) -> None:
        dx, dy = _parse_translate(el.attrib.get("transform"))
        cx, cy = ox + dx, oy + dy
        if _tag(el) == "text":
            raw_sz = el.attrib.get("font-size", "10").removesuffix("px").removesuffix("pt")
            size = float(raw_sz) * scale_pt
            raw_wt = el.attrib.get("font-weight", "400")
            base_wt = 700 if (raw_wt == "bold" or (raw_wt.isdigit() and int(raw_wt) >= 600)) else 400
            base_fill = el.attrib.get("fill", "#111827")
            base_italic = el.attrib.get("font-style") == "italic"
            runs: list[tuple[str, int | str, str]] = []
            tspans = [ch for ch in el if _tag(ch) == "tspan"]
            if tspans:
                for ts in tspans:
                    txt = ts.text or ""
                    ts_wt = ts.attrib.get("font-weight", str(base_wt))
                    wt = 700 if (ts_wt == "bold" or (ts_wt.isdigit() and int(ts_wt) >= 600)) else 400
                    fk: int | str = "i" if ts.attrib.get("font-style") == "italic" else wt
                    runs.append((txt, fk, ts.attrib.get("fill", base_fill)))
            else:
                fk = "i" if base_italic else base_wt
                runs.append((el.text or "", fk, base_fill))

            def _font_obj(k: int | str):
                return fonts.get(k) or fonts.get(400) or fallback_fonts.get(k, fallback_fonts[400])

            total_w = sum(_font_obj(fk).text_length(s, fontsize=size) for s, fk, _ in runs)
            anchor = el.attrib.get("text-anchor", "start")
            x = (cx + float(el.attrib.get("x", "0"))) * scale_pt - {
                "start": 0.0,
                "middle": total_w / 2.0,
                "end": total_w,
            }.get(anchor, 0.0)
            y = (cy + float(el.attrib.get("y", "0"))) * scale_pt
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
            _walk(ch, cx, cy)

    _walk(root, 0.0, 0.0)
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
