"""ML/DL SHAP interpretability adapter (`shapviz`) for beeswarm, waterfall, force, and dependence plots."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .ggplot2_r import _infer_delimiter, _prepare_r_context, _r_save_plot_lines
from .r_utils import r_literal, r_require


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate a shapviz R script from numeric SHAP and feature matrices."""
    figure_type = str(spec["figure_type"])
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    shap_path = inputs.get("shap_matrix") or inputs.get("shap")
    feat_path = inputs.get("feature_matrix") or inputs.get("features")
    if not shap_path or not feat_path:
        raise ValueError("shapviz-r render requires both inputs.shap_matrix and inputs.feature_matrix")

    delim_s = _infer_delimiter(shap_path, options)
    delim_x = _infer_delimiter(feat_path, options)
    baseline = float(options.get("baseline", 0.0))
    row_id = int(options.get("row_id", 1))
    feature = options.get("feature")
    color_var = options.get("color_var")
    max_display = int(options.get("max_display", 15))
    title = options.get("title")

    ctx = _prepare_r_context(spec, out_dir, default_width_mm=150.0, default_height_mm=105.0)

    kind_key = figure_type.lower()
    if kind_key in {"shap-beeswarm", "shap-importance", "shap-summary"}:
        plot_expr = f"shapviz::sv_importance(sv, kind = 'beeswarm', max_display = {max_display}L)"
    elif kind_key == "shap-waterfall":
        plot_expr = f"shapviz::sv_waterfall(sv, row_id = {row_id}L, max_display = {max_display}L)"
    elif kind_key == "shap-force":
        plot_expr = f"shapviz::sv_force(sv, row_id = {row_id}L, max_display = {max_display}L)"
    elif kind_key == "shap-dependence":
        feat_arg = json.dumps(str(feature)) if feature else "colnames(X)[1]"
        col_arg = f", color_var = {json.dumps(str(color_var))}" if color_var else ""
        plot_expr = f"shapviz::sv_dependence(sv, v = {feat_arg}{col_arg})"
    else:
        raise ValueError(
            f"Unsupported shapviz-r figure_type {figure_type!r}; expected shap-beeswarm, shap-waterfall, shap-force, or shap-dependence"
        )

    lines = [
        r_require("ggplot2"),
        r_require("shapviz"),
        *ctx["prelude_lines"],
        f"S_df <- utils::read.delim({json.dumps(str(shap_path))}, sep = {json.dumps(delim_s)}, check.names = FALSE, stringsAsFactors = FALSE)",
        f"X_df <- utils::read.delim({json.dumps(str(feat_path))}, sep = {json.dumps(delim_x)}, check.names = FALSE, stringsAsFactors = FALSE)",
        "S <- data.matrix(S_df)",
        "X <- X_df",
        "stopifnot(nrow(S) == nrow(X), ncol(S) == ncol(X), nrow(S) > 0L, ncol(S) > 0L)",
        f"sv <- shapviz::shapviz(S, X = X, baseline = {baseline!r})",
        f"p <- {plot_expr} +",
        f"  ggplot2::labs(title = {r_literal(title)}) +",
        "  theme_scifig(tokens)",
        *_r_save_plot_lines("p", ctx),
    ]

    script_path = Path(ctx["out_root"]) / "render_shapviz.R"
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return adapter_plan(
        renderer_id="shapviz-r",
        figure_type=figure_type,
        output_path=ctx["output_path"],
        command=["Rscript", str(script_path)],
        generated_files=[*ctx["generated_files"], script_path],
        dependencies=[
            {"kind": "executable", "name": "Rscript"},
            {"kind": "r-package", "name": "shapviz"},
            {"kind": "r-package", "name": "ggplot2"},
            {"kind": "r-package", "name": "svglite"},
        ],
        notes=[
            "Verifies exact SHAP/feature matrix dimension alignment via stopifnot() before calling shapviz.",
        ],
    )
