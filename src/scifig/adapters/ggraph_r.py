"""Network, pathway, and computational DAG R adapter via `ggraph` + `tidygraph`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .ggplot2_r import _infer_delimiter, _prepare_r_context, _r_save_plot_lines
from .r_utils import r_literal, r_require


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate a reproducible ggraph + tidygraph network/DAG script with fixed random seed."""
    figure_type = str(spec["figure_type"])
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    edges_path = inputs.get("edges") or inputs.get("data")
    if not edges_path:
        raise ValueError("ggraph-r render requires inputs.edges (or inputs.data)")
    nodes_path = inputs.get("nodes")

    layout = str(options.get("layout", "stress"))
    seed = int(options.get("seed", 42))
    directed = bool(options.get("directed", figure_type in {"computational-dag", "dag", "neural-dag"}))
    title = options.get("title")
    delim = _infer_delimiter(edges_path, options)

    ctx = _prepare_r_context(spec, out_dir, default_width_mm=160.0, default_height_mm=110.0)

    node_lines: list[str]
    if nodes_path:
        node_delim = _infer_delimiter(nodes_path, options)
        node_lines = [
            f"nodes_df <- utils::read.delim({json.dumps(str(nodes_path))}, sep = {json.dumps(node_delim)}, check.names = FALSE, stringsAsFactors = FALSE)",
            f"graph_obj <- tidygraph::tbl_graph(nodes = nodes_df, edges = edges_df, directed = {'TRUE' if directed else 'FALSE'})",
        ]
    else:
        node_lines = [
            f"graph_obj <- tidygraph::tbl_graph(edges = edges_df, directed = {'TRUE' if directed else 'FALSE'})",
        ]

    edge_geom = (
        "ggraph::geom_edge_link(arrow = grid::arrow(length = grid::unit(2.0, 'mm'), type = 'closed'), "
        "end_cap = ggraph::circle(3.0, 'mm'), colour = scifig_color('slate_mid', tokens), alpha = 0.75)"
        if directed
        else "ggraph::geom_edge_link(colour = scifig_color('hairline', tokens), alpha = 0.8)"
    )

    lines = [
        r_require("ggplot2"),
        r_require("ggraph"),
        r_require("tidygraph"),
        *ctx["prelude_lines"],
        f"set.seed({seed})",
        f"edges_df <- utils::read.delim({json.dumps(str(edges_path))}, sep = {json.dumps(delim)}, check.names = FALSE, stringsAsFactors = FALSE)",
        *node_lines,
        f"p <- ggraph::ggraph(graph_obj, layout = {json.dumps(layout)}) +",
        f"  {edge_geom} +",
        "  ggraph::geom_node_point(size = 4.0, colour = scifig_color('primary', tokens), fill = scifig_color('bg_tint', tokens)) +",
        "  ggraph::geom_node_text(ggplot2::aes(label = name), repel = TRUE, size = scifig_pt(6.5), family = scifig_font_family(tokens), colour = scifig_color('ink', tokens)) +",
        f"  ggplot2::labs(title = {r_literal(title)}) +",
        "  theme_scifig_void(tokens)",
        *_r_save_plot_lines("p", ctx),
    ]

    script_path = Path(ctx["out_root"]) / "render_ggraph.R"
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return adapter_plan(
        renderer_id="ggraph-r",
        figure_type=figure_type,
        output_path=ctx["output_path"],
        command=["Rscript", str(script_path)],
        generated_files=[*ctx["generated_files"], script_path],
        dependencies=[
            {"kind": "executable", "name": "Rscript"},
            {"kind": "r-package", "name": "ggraph"},
            {"kind": "r-package", "name": "tidygraph"},
            {"kind": "r-package", "name": "svglite"},
        ],
        notes=[
            f"Deterministic ggraph layout ({layout!r}) locked with set.seed({seed}).",
        ],
    )
