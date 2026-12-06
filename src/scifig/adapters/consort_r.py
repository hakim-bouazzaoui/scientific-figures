"""Native R `consort` cohort flowchart adapter enforcing svglite-open-first measurement."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .ggplot2_r import _infer_delimiter, _prepare_r_context
from .r_utils import r_literal, r_require


def _build_steps_lines(steps: list[dict[str, Any]]) -> list[str]:
    if not steps:
        raise ValueError("consort-r options.steps must be a non-empty list")
    lines: list[str] = []
    for idx, step in enumerate(steps):
        kind = str(step.get("kind", "box")).strip().lower()
        if idx == 0:
            if kind != "box":
                raise ValueError("First consort step must have kind='box'")
            lines.append(f"g <- consort::add_box(txt = {json.dumps(str(step['text']))})")
            continue
        if kind == "box":
            lines.append(f"g <- consort::add_box(g, txt = {json.dumps(str(step['text']))})")
        elif kind == "side_box":
            side = str(step.get("side", "right"))
            lines.append(
                f"g <- consort::add_side_box(g, txt = {json.dumps(str(step['text']))}, side = {json.dumps(side)})"
            )
        elif kind == "split":
            texts = step.get("texts") or step.get("text")
            if not isinstance(texts, list) or len(texts) < 2:
                raise ValueError("consort 'split' step requires 'texts' list with >=2 entries")
            lines.append(f"g <- consort::add_split(g, txt = {r_literal([str(t) for t in texts])})")
        elif kind == "combine":
            lines.append(f"g <- consort::add_box(g, txt = {json.dumps(str(step['text']))})")
        else:
            raise ValueError(f"Unsupported consort step kind: {kind!r}")
    return lines


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate a native R `consort` script opening svglite BEFORE build_grid()."""
    figure_type = str(spec["figure_type"])
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    ctx = _prepare_r_context(spec, out_dir, default_width_mm=160.0, default_height_mm=85.0)

    font_pt = float(options.get("font_pt", 7.0))
    pad_u = float(options.get("pad_u", 1.8))
    stroke_linejoin = str(options.get("stroke_linejoin", "miter"))

    steps = options.get("steps")
    data_path = inputs.get("data")
    if steps:
        build_lines = _build_steps_lines(steps)
    elif data_path:
        delim = _infer_delimiter(data_path, options)
        orders = options.get("orders") or {}
        side_box = options.get("side_box") or []
        allocation = options.get("allocation")
        build_lines = [
            f"df <- utils::read.delim({json.dumps(str(data_path))}, sep = {json.dumps(delim)}, check.names = FALSE, stringsAsFactors = FALSE)",
            f"g <- consort::consort_plot(data = df, orders = {r_literal(orders)}, side_box = {r_literal(list(side_box))}, allocation = {r_literal(allocation)})",
        ]
    else:
        raise ValueError("consort-r render requires either options.steps or inputs.data")

    indented_build = "\n".join(f"    {ln}" for ln in build_lines)
    w_mm, h_mm = ctx["width_mm"], ctx["height_mm"]
    bg = json.dumps(str(ctx["bg"]))

    code_lines = [
        r_require("consort"),
        r_require("grid"),
        *ctx["prelude_lines"],
        "# svglite-open-first invariant: open target vector device before grid layout measurement",
        "# so grid::convertWidth() measures exact target font metrics.",
        "scifig_with_svg_device(",
        "  out_file,",
        f"  width_mm = {w_mm},",
        f"  height_mm = {h_mm},",
        "  tokens = tokens,",
        f"  bg = {bg},",
        f"  stroke_linejoin = {json.dumps(stroke_linejoin)},",
        "  expr = {",
        f"    scifig_set_consort_defaults(tokens = tokens, font_pt = {font_pt}, pad_u = {pad_u})",
        indented_build,
        "    grid::grid.newpage()",
        "    grid::grid.draw(consort::build_grid(g))",
        "  }",
        ")",
    ]

    script_path = Path(ctx["out_root"]) / "render_consort.R"
    script_path.write_text("\n".join(code_lines) + "\n", encoding="utf-8")

    return adapter_plan(
        renderer_id="consort-r",
        figure_type=figure_type,
        output_path=ctx["output_path"],
        command=["Rscript", str(script_path)],
        generated_files=[*ctx["generated_files"], script_path],
        dependencies=[
            {"kind": "executable", "name": "Rscript"},
            {"kind": "r-package", "name": "consort"},
            {"kind": "r-package", "name": "svglite"},
        ],
        notes=[
            "Opens svglite device before consort::build_grid() for metric-exact box sizing with miter joins.",
        ],
    )
