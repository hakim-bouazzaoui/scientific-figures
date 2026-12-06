"""Multi-format SVG -> PDF/PNG export with lazy optional backends, pHYs DPI, and QC integration."""

from __future__ import annotations

import inspect
import json
import shutil
import subprocess
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ..export import set_png_dpi
from .canvas import CompositeCanvas

_DEFAULT_FONT_DIR_CANDIDATES: tuple[str, ...] = (
    "/usr/share/fonts/truetype/liberation",
    "/usr/share/fonts/truetype/msttcorefonts",
    "/usr/share/fonts/truetype/dejavu",
    "/usr/local/share/fonts",
    "/Library/Fonts",
    "/System/Library/Fonts/Supplemental",
)


def _discover_font_dirs(extra_font_dirs: Iterable[str | Path] | None = None) -> list[str]:
    dirs: list[str] = []
    seen: set[str] = set()
    for raw in (*(extra_font_dirs or ()), *_DEFAULT_FONT_DIR_CANDIDATES):
        p = Path(raw)
        if p.is_dir():
            resolved = str(p)
            if resolved not in seen:
                seen.add(resolved)
                dirs.append(resolved)
    return dirs


def _render_pdf_from_svg(svg_path: Path, pdf_path: Path) -> str:
    """Convert SVG to vector PDF via cairosvg -> rsvg-convert -> pymupdf fallback chain."""
    try:
        import cairosvg

        cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path))
        return "cairosvg"
    except ImportError:
        pass

    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        proc = subprocess.run(
            [rsvg, "-f", "pdf", "-o", str(pdf_path), str(svg_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"rsvg-convert PDF export failed ({proc.returncode}): {proc.stderr.strip()}")
        return "rsvg-convert"

    try:
        import pymupdf

        svg_bytes = svg_path.read_bytes()
        pdf_bytes = pymupdf.open("svg", svg_bytes).convert_to_pdf()
        pdf_path.write_bytes(pdf_bytes)
        return "pymupdf"
    except ImportError as exc:
        raise RuntimeError(
            "PDF export from SVG requires cairosvg, rsvg-convert, or pymupdf. "
            "Install one explicitly before requesting PDF output."
        ) from exc


def _render_png_from_svg(
    svg_str: str,
    svg_path: Path,
    png_path: Path,
    *,
    width_mm: float,
    dpi: int,
    font_dirs: list[str],
) -> str:
    """Convert SVG to crisp high-DPI PNG via resvg_py -> rsvg-convert -> cairosvg + pHYs DPI."""
    target_px_w = max(1, int(round(float(width_mm) / 25.4 * int(dpi))))

    backend_used: str | None = None
    try:
        import resvg_py

        png_bytes = resvg_py.svg_to_bytes(
            svg_string=svg_str,
            width=target_px_w,
            font_dirs=font_dirs,
        )
        png_path.write_bytes(png_bytes)
        backend_used = "resvg_py"
    except ImportError:
        pass

    if backend_used is None:
        rsvg = shutil.which("rsvg-convert")
        if rsvg:
            proc = subprocess.run(
                [rsvg, "-f", "png", "-w", str(target_px_w), "-o", str(png_path), str(svg_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"rsvg-convert PNG export failed ({proc.returncode}): {proc.stderr.strip()}")
            backend_used = "rsvg-convert"

    if backend_used is None:
        try:
            import cairosvg

            cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), output_width=target_px_w)
            backend_used = "cairosvg"
        except ImportError as exc:
            raise RuntimeError(
                "PNG export from SVG requires resvg_py, rsvg-convert, or cairosvg. "
                "Install one explicitly before requesting PNG output."
            ) from exc

    # Mandatory physical pHYs DPI tag so journal preflight audits read exact DPI.
    set_png_dpi(png_path, dpi)
    return backend_used


def _call_with_optional_editorial(func: Any, path: Path, editorial: bool) -> dict[str, Any]:
    sig = inspect.signature(func)
    if "editorial" in sig.parameters:
        return func(path, editorial=editorial)
    return func(path)


def export_svg_bundle(
    svg_str: str,
    out_stem: str | Path,
    *,
    width_mm: float,
    formats: Iterable[str] = ("svg", "pdf", "png"),
    dpi: int = 300,
    font_dirs: Iterable[str | Path] | None = None,
    run_qc: bool = False,
    editorial_qc: bool = False,
    check_parity: bool = False,
) -> dict[str, Any]:
    """Export an SVG string into any combination of SVG, vector PDF, and pHYs-tagged PNG."""
    fmt_list = [str(f).strip().lower().lstrip(".") for f in formats]
    invalid = sorted(set(fmt_list) - {"svg", "pdf", "png"})
    if invalid:
        raise ValueError(f"Unsupported composite export format(s): {', '.join(invalid)}")
    if dpi <= 0:
        raise ValueError(f"dpi must be positive, got {dpi}")

    stem = Path(out_stem)
    if stem.suffix.lower() in {".svg", ".pdf", ".png"}:
        stem = stem.with_suffix("")
    stem.parent.mkdir(parents=True, exist_ok=True)

    result: dict[str, Any] = {
        "stem": str(stem),
        "width_mm": round(float(width_mm), 2),
        "dpi": int(dpi),
        "formats": fmt_list,
    }

    temp_svg_dir: tempfile.TemporaryDirectory[str] | None = None
    try:
        if "svg" in fmt_list:
            svg_path = stem.with_suffix(".svg")
            svg_path.write_text(svg_str, encoding="utf-8")
            result["svg"] = str(svg_path)
        else:
            temp_svg_dir = tempfile.TemporaryDirectory()
            svg_path = Path(temp_svg_dir.name) / f"{stem.name}.svg"
            svg_path.write_text(svg_str, encoding="utf-8")

        if "pdf" in fmt_list:
            pdf_path = stem.with_suffix(".pdf")
            result["pdf_backend"] = _render_pdf_from_svg(svg_path, pdf_path)
            result["pdf"] = str(pdf_path)

        if "png" in fmt_list:
            png_path = stem.with_suffix(".png")
            resolved_fonts = _discover_font_dirs(font_dirs)
            result["png_backend"] = _render_png_from_svg(
                svg_str,
                svg_path,
                png_path,
                width_mm=width_mm,
                dpi=dpi,
                font_dirs=resolved_fonts,
            )
            result["png"] = str(png_path)

        if run_qc:
            from .. import qc as scifig_qc

            findings_count = 0
            written_paths: list[str] = []
            if "svg" in result:
                svg_audit = _call_with_optional_editorial(scifig_qc.audit_svg, Path(result["svg"]), editorial_qc)
                result["svg_audit"] = svg_audit
                findings_count += len(svg_audit.get("findings") or [])
                written_paths.append(result["svg"])
            if "png" in result:
                png_audit = scifig_qc.audit_raster(Path(result["png"]), min_dpi=dpi)
                result["png_audit"] = png_audit
                findings_count += len(png_audit.get("findings") or [])
                written_paths.append(result["png"])
            if "pdf" in result:
                pdf_audit = _call_with_optional_editorial(scifig_qc.audit_pdf, Path(result["pdf"]), editorial_qc)
                result["pdf_audit"] = pdf_audit
                findings_count += len(pdf_audit.get("findings") or [])
                written_paths.append(result["pdf"])
            if check_parity and hasattr(scifig_qc, "audit_format_parity") and len(written_paths) >= 2:
                parity_audit = scifig_qc.audit_format_parity(written_paths)
                result["parity_audit"] = parity_audit
                findings_count += len(parity_audit.get("findings") or [])
            result["qc_findings_count"] = findings_count
    finally:
        if temp_svg_dir is not None:
            temp_svg_dir.cleanup()

    return result


def export_composite_project(
    canvas: CompositeCanvas,
    out_dir: str | Path,
    *,
    stem: str | None = None,
    formats: Iterable[str] = ("svg", "pdf", "png"),
    dpi: int = 300,
    export_modules: bool = True,
    run_qc: bool = False,
    editorial_qc: bool = False,
    check_parity: bool = False,
    font_dirs: Iterable[str | Path] | None = None,
    write_geometry: bool = True,
    alignment_groups: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Export composite plate, standalone constitutive modules, geometry manifest, and optional QC."""
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    dims = canvas.canvas_dimensions()
    comp_stem = out_root / (stem or canvas.figure_id)

    comp_svg = canvas.to_svg()
    comp_res = export_svg_bundle(
        comp_svg,
        comp_stem,
        width_mm=dims["width_mm"],
        formats=formats,
        dpi=dpi,
        font_dirs=font_dirs,
        run_qc=run_qc,
        editorial_qc=editorial_qc,
        check_parity=check_parity,
    )

    modules_res: dict[str, dict[str, Any]] = {}
    if export_modules:
        modules_dir = out_root / "modules"
        for panel in canvas.panels:
            if not panel.export_module:
                continue
            mod_name = panel.module_name or f"module_{panel.prepared.panel_id}"
            mod_svg, mod_w_mm, mod_h_mm = canvas.export_module_svg(panel.prepared.panel_id)
            mod_bundle = export_svg_bundle(
                mod_svg,
                modules_dir / mod_name,
                width_mm=mod_w_mm,
                formats=formats,
                dpi=dpi,
                font_dirs=font_dirs,
                run_qc=run_qc,
                editorial_qc=editorial_qc,
                check_parity=check_parity,
            )
            mod_bundle["height_mm"] = mod_h_mm
            modules_res[panel.prepared.panel_id] = mod_bundle

    geom_path: Path | None = None
    if write_geometry:
        geom_path = out_root / "geometry.json"
        manifest = canvas.geometry_manifest(alignment_groups=alignment_groups)
        geom_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    total_qc = int(comp_res.get("qc_findings_count", 0))
    for mod in modules_res.values():
        total_qc += int(mod.get("qc_findings_count", 0))

    return {
        "figure_id": canvas.figure_id,
        "dimensions": dims,
        "composite": comp_res,
        "modules": modules_res,
        "geometry_manifest": str(geom_path) if geom_path is not None else None,
        "qc_findings_count": total_qc,
    }


__all__ = ["export_composite_project", "export_svg_bundle"]
