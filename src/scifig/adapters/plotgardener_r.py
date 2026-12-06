"""Coordinate-based genomic tracks, Hi-C, and GWAS locus zoom R adapter (`plotgardener`)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .ggplot2_r import _infer_delimiter, _prepare_r_context
from .r_utils import r_require

_REGION_RE = re.compile(r"^([^:\s]+):(\d+)-(\d+)$")


def _parse_region(region: str) -> tuple[str, int, int]:
    cleaned = region.replace(",", "").strip()
    m = _REGION_RE.match(cleaned)
    if not m:
        raise ValueError(f"Invalid genomic region {region!r}; expected 'chrN:start-end'")
    chrom = m.group(1)
    start = int(m.group(2))
    end = int(m.group(3))
    if end <= start:
        raise ValueError(f"Genomic region end must exceed start: {region!r}")
    return chrom, start, end


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate a coordinate-based plotgardener genomic tracks / GWAS locus-zoom script."""
    figure_type = str(spec["figure_type"])
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}

    region = str(options.get("region") or "")
    if not region:
        raise ValueError("plotgardener-r render requires options.region (e.g. 'chr7:55000000-55200000')")
    chrom, chromstart, chromend = _parse_region(region)
    assembly = str(options.get("assembly", "hg38"))
    tracks = inputs.get("tracks") or options.get("tracks") or []
    if not isinstance(tracks, list) or not tracks:
        raise ValueError("plotgardener-r render requires non-empty inputs.tracks list")

    ctx = _prepare_r_context(spec, out_dir, default_width_mm=170.0, default_height_mm=110.0)
    w_in = ctx["width_in"]
    h_in = ctx["height_in"]
    out_path = Path(ctx["output_path"])
    suffix = out_path.suffix.lower()

    if suffix == ".svg":
        open_dev = f"scifig_with_svg_device(out_file, width_mm = {ctx['width_mm']}, height_mm = {ctx['height_mm']}, tokens = tokens, expr = {{"
        close_dev = "})"
    elif suffix == ".pdf":
        open_dev = (
            f"if (isTRUE(capabilities('cairo'))) grDevices::cairo_pdf(out_file, width = {w_in}, height = {h_in}, family = scifig_font_family(tokens)) "
            f"else grDevices::pdf(out_file, width = {w_in}, height = {h_in}, useDingbats = FALSE)\n"
            "on.exit(grDevices::dev.off(), add = TRUE)"
        )
        close_dev = "grDevices::dev.off()\non.exit(NULL)"
    else:
        open_dev = (
            f"if (requireNamespace('ragg', quietly = TRUE)) ragg::agg_png(out_file, width = {w_in}, height = {h_in}, units = 'in', res = {ctx['dpi']}L) "
            f"else grDevices::png(out_file, width = {w_in}, height = {h_in}, units = 'in', res = {ctx['dpi']}L)\n"
            "on.exit(grDevices::dev.off(), add = TRUE)"
        )
        close_dev = "grDevices::dev.off()\non.exit(NULL)"

    n_tracks = len(tracks)
    track_h_in = max(0.35, round((h_in - 0.85) / max(1, n_tracks) - 0.12, 3))
    track_w_in = max(1.0, round(w_in - 0.7, 3))

    body_lines: list[str] = [
        f"plotgardener::pageCreate(width = {w_in}, height = {h_in}, default.units = 'inches', showGuides = FALSE)",
        f"pg_params <- plotgardener::pgParams(chrom = {json.dumps(chrom)}, chromstart = {chromstart}L, chromend = {chromend}L, assembly = {json.dumps(assembly)}, x = 0.45, width = {track_w_in}, default.units = 'inches')",
    ]

    cur_y = 0.25
    for idx, tr in enumerate(tracks):
        t_type = str(tr.get("type", "signal")).strip().lower()
        t_file = tr.get("file")
        t_label = str(tr.get("label", f"Track {idx + 1}"))
        t_color = str(tr.get("color", ""))
        col_expr = json.dumps(t_color) if t_color else "scifig_color('primary', tokens)"
        delim = _infer_delimiter(t_file, tr)
        var = f"tr_{idx + 1}"

        if t_file:
            body_lines.append(
                f"{var}_df <- utils::read.delim({json.dumps(str(t_file))}, sep = {json.dumps(delim)}, check.names = FALSE, stringsAsFactors = FALSE)"
            )
        if t_type == "signal":
            body_lines.append(
                f"plotgardener::plotSignal(data = {var}_df, params = pg_params, y = {cur_y:.3f}, height = {track_h_in:.3f}, fill = {col_expr}, linecolor = {col_expr})"
            )
        elif t_type in ("manhattan", "gwas"):
            body_lines.append(
                f"plotgardener::plotManhattan(data = {var}_df, params = pg_params, y = {cur_y:.3f}, height = {track_h_in:.3f}, fill = {col_expr})"
            )
        elif t_type == "hic":
            body_lines.append(
                f"plotgardener::plotHicTriangle(data = {var}_df, params = pg_params, y = {cur_y:.3f}, height = {track_h_in:.3f})"
            )
        elif t_type == "genes":
            body_lines.append(
                f"plotgardener::plotGenes(params = pg_params, y = {cur_y:.3f}, height = {track_h_in:.3f})"
            )
        else:
            body_lines.append(
                f"plotgardener::plotRanges(data = {var}_df, params = pg_params, y = {cur_y:.3f}, height = {track_h_in:.3f}, fill = {col_expr})"
            )
        body_lines.append(
            f"plotgardener::plotText(label = {json.dumps(t_label)}, x = 0.48, y = {cur_y + 0.08:.3f}, just = c('left', 'top'), fontsize = 7.5, fontfamily = scifig_font_family(tokens))"
        )
        cur_y = round(cur_y + track_h_in + 0.12, 3)

    body_lines.append(
        f"plotgardener::plotGenomeLabel(params = pg_params, y = {min(cur_y, round(h_in - 0.35, 3)):.3f}, scale = 'Kb', fontsize = 7.0)"
    )

    lines = [
        r_require("plotgardener"),
        *ctx["prelude_lines"],
        open_dev,
        *body_lines,
        close_dev,
    ]

    script_path = Path(ctx["out_root"]) / "render_plotgardener.R"
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return adapter_plan(
        renderer_id="plotgardener-r",
        figure_type=figure_type,
        output_path=out_path,
        command=["Rscript", str(script_path)],
        generated_files=[*ctx["generated_files"], script_path],
        dependencies=[
            {"kind": "executable", "name": "Rscript"},
            {"kind": "r-package", "name": "plotgardener"},
        ],
        notes=[
            f"Coordinate-based plotgardener layout for {region} ({assembly}) with showGuides = FALSE.",
        ],
    )
