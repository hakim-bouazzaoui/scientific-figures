"""Mass-conserving laminar alluvial/Sankey R adapter with ggalluvial and pure-ggplot2 bezier fallback."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .ggplot2_r import _infer_delimiter, _prepare_r_context, _r_save_plot_lines
from .r_utils import r_literal, r_require


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate a mass-conserving alluvial/Sankey R script with runtime stopifnot() validation."""
    figure_type = str(spec["figure_type"])
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    data_path = inputs.get("data")
    if not data_path:
        raise ValueError("ggalluvial-r render requires inputs.data")

    axes = options.get("axes")
    if not isinstance(axes, list) or len(axes) < 2:
        raise ValueError("ggalluvial-r options.axes must be a list of at least two stage columns")
    axes_cols = [str(col) for col in axes]
    weight_col = str(options.get("weight", "n"))
    fill_col = str(options.get("fill", axes_cols[-1]))
    expected_total = options.get("expected_total")
    alpha = float(options.get("alpha", 0.78))
    stratum_width = float(options.get("stratum_width", 1.0 / 6.0))
    delim = _infer_delimiter(data_path, options)

    ctx = _prepare_r_context(spec, out_dir, default_width_mm=160.0, default_height_mm=80.0)

    axis_aes = ", ".join(
        f"axis{i + 1} = .data[[{json.dumps(col)}]]"
        for i, col in enumerate(axes_cols)
    )
    conservation_lines = [
        f"weight_vals <- as.numeric(df[[{json.dumps(weight_col)}]])",
        "stopifnot(all(is.finite(weight_vals)), all(weight_vals >= 0))",
        "total_mass <- sum(weight_vals)",
        "stopifnot(total_mass > 0)",
    ]
    if expected_total is not None:
        exp_num = float(expected_total)
        conservation_lines.append(
            f"stopifnot(abs(total_mass - {exp_num!r}) < 1e-6)"
        )

    lines = [
        r_require("ggplot2"),
        *ctx["prelude_lines"],
        f"input_file <- {json.dumps(str(data_path))}",
        f"df <- utils::read.delim(input_file, sep = {json.dumps(delim)}, check.names = FALSE, stringsAsFactors = FALSE)",
        f"axes_cols <- {r_literal(axes_cols)}",
        f"weight_col <- {json.dumps(weight_col)}",
        f"fill_col <- {json.dumps(fill_col)}",
        "needed_cols <- unique(c(axes_cols, weight_col, fill_col))",
        "missing_cols <- setdiff(needed_cols, colnames(df))",
        'if (length(missing_cols) > 0) stop(paste("Missing alluvial columns:", paste(missing_cols, collapse = ", ")))',
        *conservation_lines,
        "",
        "if (requireNamespace('ggalluvial', quietly = TRUE)) {",
        "  suppressPackageStartupMessages(library(ggalluvial))",
        f"  p <- ggplot2::ggplot(df, ggplot2::aes({axis_aes}, y = .data[[weight_col]])) +",
        f"    ggalluvial::geom_alluvium(ggplot2::aes(fill = factor(.data[[fill_col]])), width = {stratum_width}, alpha = {alpha}) +",
        f"    ggalluvial::geom_stratum(width = {stratum_width}, fill = scifig_color('bg_tint', tokens), color = scifig_color('slate_dark', tokens), linewidth = scifig_lwd(0.55)) +",
        "    ggplot2::geom_text(stat = 'stratum', ggplot2::aes(label = ggplot2::after_stat(stratum)), size = scifig_pt(6.8), family = scifig_font_family(tokens), color = scifig_color('ink', tokens)) +",
        "    scale_fill_scifig(tokens = tokens) +",
        "    theme_scifig_void(tokens) +",
        "    ggplot2::theme(legend.position = 'none')",
        "} else {",
        "  # Pure-ggplot2 cubic bezier ribbon fallback conserving exact stage mass",
        "  cubic_bezier_ribbon <- function(x0, x1, y0_lo, y0_hi, y1_lo, y1_hi, n_pts = 32L) {",
        "    t <- seq(0, 1, length.out = n_pts)",
        "    mx <- 0.5 * (x0 + x1)",
        "    bx <- (1 - t)^3 * x0 + 3 * (1 - t)^2 * t * mx + 3 * (1 - t) * t^2 * mx + t^3 * x1",
        "    by_hi <- (1 - t)^3 * y0_hi + 3 * (1 - t)^2 * t * y0_hi + 3 * (1 - t) * t^2 * y1_hi + t^3 * y1_hi",
        "    by_lo <- (1 - t)^3 * y0_lo + 3 * (1 - t)^2 * t * y0_lo + 3 * (1 - t) * t^2 * y1_lo + t^3 * y1_lo",
        "    data.frame(x = c(bx, rev(bx)), y = c(by_hi, rev(by_lo)))",
        "  }",
        "  poly_list <- list()",
        "  pid <- 1L",
        "  for (s_idx in seq_len(length(axes_cols) - 1L)) {",
        "    agg <- stats::aggregate(df[[weight_col]], by = list(src = df[[axes_cols[s_idx]]], dst = df[[axes_cols[s_idx + 1L]]], grp = df[[fill_col]]), FUN = sum)",
        "    agg$y0_hi <- cumsum(agg$x); agg$y0_lo <- agg$y0_hi - agg$x",
        "    agg$y1_hi <- cumsum(agg$x); agg$y1_lo <- agg$y1_hi - agg$x",
        "    for (r_i in seq_len(nrow(agg))) {",
        "      poly <- cubic_bezier_ribbon(s_idx + 0.08, s_idx + 0.92, agg$y0_lo[r_i], agg$y0_hi[r_i], agg$y1_lo[r_i], agg$y1_hi[r_i])",
        "      poly$poly_id <- pid; poly$grp <- as.character(agg$grp[r_i])",
        "      poly_list[[pid]] <- poly; pid <- pid + 1L",
        "    }",
        "  }",
        "  poly_df <- do.call(rbind, poly_list)",
        "  p <- ggplot2::ggplot(poly_df, ggplot2::aes(x = x, y = y, group = poly_id, fill = factor(grp))) +",
        f"    ggplot2::geom_polygon(alpha = {alpha}, color = NA) +",
        "    scale_fill_scifig(tokens = tokens) +",
        "    theme_scifig_void(tokens) +",
        "    ggplot2::theme(legend.position = 'none')",
        "}",
        *_r_save_plot_lines("p", ctx),
    ]

    script_path = Path(ctx["out_root"]) / "render_ggalluvial.R"
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return adapter_plan(
        renderer_id="ggalluvial-r",
        figure_type=figure_type,
        output_path=ctx["output_path"],
        command=["Rscript", str(script_path)],
        generated_files=[*ctx["generated_files"], script_path],
        dependencies=[
            {"kind": "executable", "name": "Rscript"},
            {"kind": "r-package", "name": "ggplot2"},
            {"kind": "r-package", "name": "ggalluvial"},
            {"kind": "r-package", "name": "svglite"},
        ],
        notes=[
            "Enforces runtime mass conservation via stopifnot() and provides pure-ggplot2 cubic bezier fallback.",
        ],
    )
