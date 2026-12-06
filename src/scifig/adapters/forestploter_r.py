"""Modern MIT `forestploter` multi-column table-integrated forest plot R adapter."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .ggplot2_r import _infer_delimiter, _prepare_r_context, _r_save_plot_lines
from .r_utils import r_literal, r_require


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate a modern MIT forestploter R script with multi-column table layout."""
    figure_type = str(spec["figure_type"])
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    data_path = inputs.get("data")
    if not data_path:
        raise ValueError("forestploter-r render requires inputs.data")

    cols = options.get("columns") or {}
    est_col = str(cols.get("est", options.get("est", "est")))
    lower_col = str(cols.get("lower", options.get("lower", "lower")))
    upper_col = str(cols.get("upper", options.get("upper", "upper")))
    table_columns = options.get("table_columns") or ["Subgroup", "HR (95% CI)"]
    ci_column = int(options.get("ci_column", 2))
    ref_line = float(options.get("ref_line", 1.0))
    x_trans = str(options.get("x_trans", "none"))
    xlim = options.get("xlim")
    xlab = str(options.get("xlabel", "Effect size (95% CI)"))
    delim = _infer_delimiter(data_path, options)

    ctx = _prepare_r_context(spec, out_dir, default_width_mm=170.0, default_height_mm=110.0)
    req_cols = [est_col, lower_col, upper_col]

    lines = [
        r_require("forestploter"),
        r_require("grid"),
        *ctx["prelude_lines"],
        f"input_file <- {json.dumps(str(data_path))}",
        f"df <- utils::read.delim(input_file, sep = {json.dumps(delim)}, check.names = FALSE, stringsAsFactors = FALSE)",
        f"needed_cols <- {r_literal(req_cols)}",
        "missing_cols <- setdiff(needed_cols, colnames(df))",
        'if (length(missing_cols) > 0) stop(paste("Missing forestploter columns:", paste(missing_cols, collapse = ", ")))',
        f"table_cols <- intersect({r_literal([str(c) for c in table_columns])}, colnames(df))",
        "if (length(table_cols) == 0L) table_cols <- setdiff(colnames(df), needed_cols)",
        "disp_df <- df[, table_cols, drop = FALSE]",
        "disp_df$` ` <- paste(rep(' ', 22L), collapse = '')",
        f"ci_col_idx <- min({ci_column}L, ncol(disp_df))",
        "tm <- forestploter::forest_theme(",
        "  base_size = tokens$typography$axis_text_pt %||% 7.0,",
        "  base_family = scifig_font_family(tokens),",
        "  ci_pch = 15L,",
        "  ci_col = scifig_color('primary', tokens),",
        "  refline_gp = grid::gpar(lty = 'dashed', col = scifig_color('slate_muted', tokens), lwd = 0.8)",
        ")",
        "p <- forestploter::forest(",
        "  data = disp_df,",
        f"  est = as.numeric(df[[{json.dumps(est_col)}]]),",
        f"  lower = as.numeric(df[[{json.dumps(lower_col)}]]),",
        f"  upper = as.numeric(df[[{json.dumps(upper_col)}]]),",
        "  ci_column = ci_col_idx,",
        f"  ref_line = {ref_line!r},",
        f"  x_trans = {json.dumps(x_trans)},",
        f"  xlim = {r_literal(xlim) if xlim is not None else 'NULL'},",
        f"  xlab = {json.dumps(xlab)},",
        "  theme = tm",
        ")",
        "wh <- tryCatch(forestploter::get_wh(p, unit = 'mm'), error = function(e) c(width = tokens$geometry$width_mm, height = tokens$geometry$height_mm))",
        "measured_w_mm <- max(as.numeric(wh[1]), tokens$geometry$width_mm)",
        "measured_h_mm <- max(as.numeric(wh[2]), tokens$geometry$height_mm)",
        *_r_save_plot_lines("p", ctx),
    ]

    script_path = Path(ctx["out_root"]) / "render_forestploter.R"
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return adapter_plan(
        renderer_id="forestploter-r",
        figure_type=figure_type,
        output_path=ctx["output_path"],
        command=["Rscript", str(script_path)],
        generated_files=[*ctx["generated_files"], script_path],
        dependencies=[
            {"kind": "executable", "name": "Rscript"},
            {"kind": "r-package", "name": "forestploter"},
            {"kind": "r-package", "name": "svglite"},
        ],
        notes=[
            "MIT-licensed forestploter table-integrated forest plot with physical get_wh() sizing.",
        ],
    )
