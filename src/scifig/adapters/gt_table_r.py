"""Publication table R adapter (`gt` + `gtsummary` + `gtExtras`) for Table 1, regression, and sparklines."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .ggplot2_r import _infer_delimiter, _prepare_r_context
from .r_utils import r_literal, r_require


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate a publication-grade gt / gtsummary / gtExtras table script."""
    figure_type = str(spec["figure_type"])
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    data_path = inputs.get("data")
    if not data_path:
        raise ValueError("gt-table-r render requires inputs.data")

    by_col = options.get("by")
    include_cols = options.get("include")
    sparkline_col = options.get("sparkline_column")
    title = options.get("title")
    subtitle = options.get("subtitle")
    delim = _infer_delimiter(data_path, options)

    ctx = _prepare_r_context(spec, out_dir, default_width_mm=170.0, default_height_mm=100.0)
    use_gtsummary = figure_type in {"table1-demographics", "clinical-table1", "regression-table"} or bool(by_col)

    r_pkgs = ["gt"]
    if use_gtsummary:
        r_pkgs.append("gtsummary")
    if sparkline_col:
        r_pkgs.append("gtExtras")

    lines = [
        r_require("gt"),
        *([r_require("gtsummary")] if use_gtsummary else []),
        *([r_require("gtExtras")] if sparkline_col else []),
        *ctx["prelude_lines"],
        f"input_file <- {json.dumps(str(data_path))}",
        f"df <- utils::read.delim(input_file, sep = {json.dumps(delim)}, check.names = FALSE, stringsAsFactors = FALSE)",
    ]

    if use_gtsummary:
        by_arg = f", by = {json.dumps(str(by_col))}" if by_col else ""
        inc_arg = f", include = {r_literal([str(c) for c in include_cols])}" if include_cols else ""
        lines.extend(
            [
                f"summary_tbl <- gtsummary::tbl_summary(df{by_arg}{inc_arg}, missing_text = 'Missing')",
                "if (!is.null(summary_tbl$table_body) && !is.null(summary_tbl$by)) {",
                "  summary_tbl <- tryCatch(gtsummary::add_p(summary_tbl), error = function(e) summary_tbl)",
                "}",
                "tbl <- gtsummary::as_gt(summary_tbl)",
            ]
        )
    else:
        lines.append("tbl <- gt::gt(df)")

    if sparkline_col:
        lines.extend(
            [
                f"if ({json.dumps(str(sparkline_col))} %in% colnames(df)) {{",
                "  tbl <- tryCatch(",
                f"    gtExtras::gt_plt_sparkline(tbl, column = {json.dumps(str(sparkline_col))}),",
                "    error = function(e) tbl",
                "  )",
                "}",
            ]
        )

    if title or subtitle:
        lines.append(
            f"tbl <- gt::tab_header(tbl, title = {r_literal(title)}, subtitle = {r_literal(subtitle)})"
        )

    lines.extend(
        [
            "tbl <- gt::tab_options(",
            "  tbl,",
            "  table.font.names = scifig_font_family(tokens),",
            "  table.font.size = gt::px(11),",
            "  table.border.top.color = scifig_color('ink', tokens),",
            "  table.border.bottom.color = scifig_color('ink', tokens),",
            "  column_labels.border.bottom.color = scifig_color('slate_dark', tokens),",
            "  data_row.padding = gt::px(4)",
            ")",
            "gt::gtsave(tbl, filename = out_file)",
        ]
    )

    script_path = Path(ctx["out_root"]) / "render_gt_table.R"
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    deps = [{"kind": "executable", "name": "Rscript"}]
    for pkg in dict.fromkeys(r_pkgs):
        deps.append({"kind": "r-package", "name": pkg})

    return adapter_plan(
        renderer_id="gt-table-r",
        figure_type=figure_type,
        output_path=ctx["output_path"],
        command=["Rscript", str(script_path)],
        generated_files=[*ctx["generated_files"], script_path],
        dependencies=deps,
        notes=[
            "Generates publication tables via gt / gtsummary / gtExtras with crisp booktabs-inspired borders.",
        ],
    )
