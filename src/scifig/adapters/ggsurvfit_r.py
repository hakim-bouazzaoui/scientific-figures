"""Modern MIT `ggsurvfit` Kaplan-Meier + competing risks (`ggcuminc`) + aligned risk table adapter."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .ggplot2_r import _infer_delimiter, _prepare_r_context, _r_save_plot_lines
from .r_utils import r_literal, r_require

_FORBIDDEN_STAR_STYLES = frozenset({"stars", "star", "asterisks"})


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate a modern MIT ggsurvfit Kaplan-Meier or competing-risks script."""
    figure_type = str(spec["figure_type"])
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    data_path = inputs.get("data")
    if not data_path:
        raise ValueError("ggsurvfit-r render requires inputs.data")

    # SII-06: Survival and oncology figures strictly forbid star-only p-value notation.
    for style_key in ("pvalue_style", "annotation_style", "star_style"):
        val = options.get(style_key)
        if val is not None and str(val).strip().lower() in _FORBIDDEN_STAR_STYLES:
            raise ValueError(
                "Survival and oncology figures require explicit p-values; star-only notation is forbidden (SII-06)."
            )

    time_col = str(options.get("time", "time"))
    status_col = str(options.get("status", "status"))
    group_col = options.get("group")
    show_ci = bool(options.get("show_ci", True))
    show_censor = bool(options.get("show_censor", True))
    show_risktable = bool(options.get("show_risktable", True))
    show_pvalue = bool(options.get("show_pvalue", False))
    is_competing = figure_type == "competing-risks" or bool(options.get("competing_risks", False))
    xlab = str(options.get("xlabel", "Time"))
    ylab = str(options.get("ylabel", "Cumulative incidence" if is_competing else "Survival probability"))
    title = options.get("title")
    delim = _infer_delimiter(data_path, options)

    ctx = _prepare_r_context(spec, out_dir, default_width_mm=150.0, default_height_mm=115.0)
    req_cols = [time_col, status_col] + ([str(group_col)] if group_col else [])

    r_pkgs = ["ggplot2", "survival", "ggsurvfit", "svglite"]
    if is_competing:
        r_pkgs.append("tidycmprsk")

    lines = [
        r_require("ggplot2"),
        r_require("survival"),
        r_require("ggsurvfit"),
        *([r_require("tidycmprsk")] if is_competing else []),
        *ctx["prelude_lines"],
        f"input_file <- {json.dumps(str(data_path))}",
        f"df <- utils::read.delim(input_file, sep = {json.dumps(delim)}, check.names = FALSE, stringsAsFactors = FALSE)",
        f"needed_cols <- {r_literal(req_cols)}",
        "missing_cols <- setdiff(needed_cols, colnames(df))",
        'if (length(missing_cols) > 0) stop(paste("Missing survival columns:", paste(missing_cols, collapse = ", ")))',
        f"df$.time <- as.numeric(df[[{json.dumps(time_col)}]])",
    ]

    if group_col:
        lines.append(f"df$.group <- factor(df[[{json.dumps(str(group_col))}]])")
    rhs = ".group" if group_col else "1"

    if is_competing:
        lines.extend(
            [
                f"df$.status <- factor(df[[{json.dumps(status_col)}]])",
                f"fit <- tidycmprsk::cuminc(survival::Surv(.time, .status) ~ {rhs}, data = df)",
                "p <- ggsurvfit::ggcuminc(fit) +",
                *(["  ggsurvfit::add_confidence_interval() +"] if show_ci else []),
                *(["  ggsurvfit::add_risktable() +"] if show_risktable else []),
                *(["  ggsurvfit::add_pvalue(location = 'annotation') +"] if (show_pvalue and group_col) else []),
                "  scale_color_scifig(tokens = tokens) + scale_fill_scifig(tokens = tokens) +",
                f"  ggplot2::labs(x = {r_literal(xlab)}, y = {r_literal(ylab)}, title = {r_literal(title)}) +",
                "  theme_scifig(tokens)",
                "built_plot <- ggsurvfit::ggsurvfit_build(p)",
            ]
        )
    else:
        lines.extend(
            [
                f"df$.status <- as.integer(df[[{json.dumps(status_col)}]])",
                f"fit <- ggsurvfit::survfit2(survival::Surv(.time, .status) ~ {rhs}, data = df)",
                "p <- ggsurvfit::ggsurvfit(fit, linewidth = scifig_lwd(0.95)) +",
                *(["  ggsurvfit::add_confidence_interval() +"] if show_ci else []),
                *(["  ggsurvfit::add_censor_mark(size = 1.6) +"] if show_censor else []),
                *(["  ggsurvfit::add_risktable() +"] if show_risktable else []),
                *(["  ggsurvfit::add_pvalue(location = 'annotation') +"] if (show_pvalue and group_col) else []),
                "  scale_color_scifig(tokens = tokens) + scale_fill_scifig(tokens = tokens) +",
                f"  ggplot2::labs(x = {r_literal(xlab)}, y = {r_literal(ylab)}, title = {r_literal(title)}) +",
                "  theme_scifig(tokens)",
                "built_plot <- ggsurvfit::ggsurvfit_build(p)",
            ]
        )

    lines.extend(_r_save_plot_lines("built_plot", ctx))
    script_path = Path(ctx["out_root"]) / "render_ggsurvfit.R"
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    deps = [{"kind": "executable", "name": "Rscript"}]
    for pkg in dict.fromkeys(r_pkgs):
        deps.append({"kind": "r-package", "name": pkg})

    return adapter_plan(
        renderer_id="ggsurvfit-r",
        figure_type=figure_type,
        output_path=ctx["output_path"],
        command=["Rscript", str(script_path)],
        generated_files=[*ctx["generated_files"], script_path],
        dependencies=deps,
        notes=[
            "MIT-licensed ggsurvfit Kaplan-Meier / competing risks with aligned risk tables and explicit p-value enforcement (SII-06).",
        ],
    )
