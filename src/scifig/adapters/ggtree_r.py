"""Phylogenetic tree and multi-ring omics annotation R adapter (`ggtree` + `ggtreeExtra`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .ggplot2_r import _infer_delimiter, _prepare_r_context, _r_save_plot_lines
from .r_utils import r_literal, r_require


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate a ggtree + optional ggtreeExtra multi-ring phylogeny R script."""
    figure_type = str(spec["figure_type"])
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    tree_path = inputs.get("tree")
    if not tree_path:
        raise ValueError("ggtree-r render requires inputs.tree (Newick/Nexus file)")
    annotations_path = inputs.get("annotations")
    rings = options.get("rings") or []
    layout = str(options.get("layout", "circular" if rings else "rectangular"))
    tip_id_col = str(options.get("tip_id_column", "id"))
    show_tiplab = bool(options.get("show_tiplab", True))
    title = options.get("title")

    ctx = _prepare_r_context(spec, out_dir, default_width_mm=160.0, default_height_mm=150.0)
    use_rings = bool(annotations_path and rings)

    r_pkgs = ["ggplot2", "ape", "ggtree", "svglite"]
    if use_rings:
        r_pkgs.extend(["ggtreeExtra", "ggnewscale"])

    lines = [
        r_require("ggplot2"),
        r_require("ape"),
        r_require("ggtree"),
        *([r_require("ggtreeExtra"), r_require("ggnewscale")] if use_rings else []),
        *ctx["prelude_lines"],
        f"tree_obj <- ape::read.tree({json.dumps(str(tree_path))})",
        f"p <- ggtree::ggtree(tree_obj, layout = {json.dumps(layout)}, size = scifig_lwd(0.6), colour = scifig_color('slate_dark', tokens))",
    ]
    if show_tiplab:
        lines.append(
            "p <- p + ggtree::geom_tiplab(size = scifig_pt(6.2), family = scifig_font_family(tokens), color = scifig_color('ink', tokens))"
        )

    if use_rings:
        delim = _infer_delimiter(annotations_path, options)
        lines.append(
            f"ann_df <- utils::read.delim({json.dumps(str(annotations_path))}, sep = {json.dumps(delim)}, check.names = FALSE, stringsAsFactors = FALSE)"
        )
        lines.append(f"tip_col <- {json.dumps(tip_id_col)}")
        lines.append("if (!(tip_col %in% colnames(ann_df))) tip_col <- colnames(ann_df)[1]")
        for idx, ring in enumerate(rings):
            col = str(ring.get("column", "value"))
            geom = str(ring.get("geom", "tile")).strip().lower()
            pwidth = float(ring.get("pwidth", 0.12))
            offset = float(ring.get("offset", 0.04))
            lines.append("p <- p + ggnewscale::new_scale_fill()")
            if geom == "bar":
                lines.append(
                    f"p <- p + ggtreeExtra::geom_fruit(data = ann_df, geom = ggplot2::geom_col, "
                    f"mapping = ggplot2::aes(y = .data[[tip_col]], x = as.numeric(.data[[{json.dumps(col)}]]), fill = factor(.data[[{json.dumps(col)}]])), "
                    f"pwidth = {pwidth}, offset = {offset}, orientation = 'y')"
                )
            else:
                lines.append(
                    f"p <- p + ggtreeExtra::geom_fruit(data = ann_df, geom = ggplot2::geom_tile, "
                    f"mapping = ggplot2::aes(y = .data[[tip_col]], fill = factor(.data[[{json.dumps(col)}]])), "
                    f"pwidth = {pwidth}, offset = {offset}, color = '#FFFFFF', linewidth = 0.2)"
                )
            lines.append(f"p <- p + scale_fill_scifig(tokens = tokens, name = {json.dumps(col)})")
            if idx == 0:
                lines.append("# First omics ring attached via ggtreeExtra::geom_fruit")

    if title:
        lines.append(f"p <- p + ggplot2::labs(title = {r_literal(title)})")
    lines.append("p <- p + theme_scifig_void(tokens)")
    lines.extend(_r_save_plot_lines("p", ctx))

    script_path = Path(ctx["out_root"]) / "render_ggtree.R"
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    deps = [{"kind": "executable", "name": "Rscript"}]
    for pkg in dict.fromkeys(r_pkgs):
        deps.append({"kind": "r-package", "name": pkg})

    return adapter_plan(
        renderer_id="ggtree-r",
        figure_type=figure_type,
        output_path=ctx["output_path"],
        command=["Rscript", str(script_path)],
        generated_files=[*ctx["generated_files"], script_path],
        dependencies=deps,
        notes=[
            "Supports circular/rectangular phylogenetic trees and ggtreeExtra multi-ring annotations with ggnewscale.",
        ],
    )
