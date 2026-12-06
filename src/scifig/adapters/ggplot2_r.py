"""Universal ggplot2 + extensions R adapter (custom script mode + 10 declarative templates)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ..resource_loader import resource_text
from .base import adapter_plan
from .r_utils import r_literal, r_require

_DEFAULT_TOKENS: dict[str, Any] = {
    "schema_version": 1,
    "geometry": {
        "width_mm": 170.0,
        "height_mm": 110.0,
    },
    "typography": {
        "resolved_family": "Liberation Sans",
        "preferred_stack": ["Arial", "Liberation Sans", "Helvetica", "DejaVu Sans"],
        "base_pt": 7.5,
        "title_pt": 8.5,
        "subtitle_pt": 7.2,
        "axis_title_pt": 7.2,
        "axis_text_pt": 6.8,
        "annotation_pt": 6.5,
        "legend_pt": 6.8,
        "panel_label_pt": 11.0,
        "min_font_pt": 5.5,
    },
    "colors": {
        "neutrals": {
            "ink": "#111827",
            "slate_dark": "#1E293B",
            "slate_mid": "#475569",
            "slate_muted": "#64748B",
            "hairline": "#CBD5E1",
            "grid": "#F1F5F9",
            "bg_tint": "#F8FAFC",
            "white": "#FFFFFF",
        },
        "semantic": {
            "primary": "#0F4D92",
            "secondary": "#B64342",
            "accent": "#1F7A8C",
            "neutral": "#64748B",
        },
        "discrete_cycle": ["#0F4D92", "#B64342", "#1F7A8C", "#5B4B8A", "#B57614", "#475569"],
    },
    "export": {
        "transparent": True,
        "background": "transparent",
        "dpi": 300,
    },
}


def _deep_merge(base: dict[str, Any], updates: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, val in updates.items():
        if isinstance(val, Mapping) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], val)
        else:
            out[key] = val
    return out


def _load_theme_r_source() -> str:
    try:
        return resource_text("r/scifig_theme.R")
    except Exception:  # noqa: BLE001
        repo_path = Path(__file__).resolve().parents[3] / "r" / "scifig_theme.R"
        return repo_path.read_text(encoding="utf-8")


def _infer_delimiter(data_path: str | Path | None, options: Mapping[str, Any]) -> str:
    if "delimiter" in options and options["delimiter"] is not None:
        return str(options["delimiter"])
    if data_path and str(data_path).lower().endswith(".csv"):
        return ","
    return "\t"


def _prepare_r_context(
    spec: Mapping[str, Any],
    out_dir: str | Path,
    *,
    default_width_mm: float = 160.0,
    default_height_mm: float = 100.0,
) -> dict[str, Any]:
    """Materialize scifig_theme.R + tokens.json and resolve dimensions/formats for R adapters."""
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    output_cfg = spec.get("output") or {}
    options = spec.get("options") or {}

    output_path = Path(output_cfg["path"])
    if output_cfg.get("width_mm") is not None:
        width_mm = float(output_cfg["width_mm"])
    elif output_cfg.get("width_in") is not None:
        width_mm = float(output_cfg["width_in"]) * 25.4
    else:
        width_mm = float(default_width_mm)

    if output_cfg.get("height_mm") is not None:
        height_mm = float(output_cfg["height_mm"])
    elif output_cfg.get("height_in") is not None:
        height_mm = float(output_cfg["height_in"]) * 25.4
    else:
        height_mm = float(default_height_mm)

    dpi = int(output_cfg.get("dpi") or 300)
    transparent = bool(options.get("transparent", True))

    raw_formats = options.get("formats")
    if isinstance(raw_formats, (list, tuple)) and raw_formats:
        formats = [str(f).strip().lower().lstrip(".") for f in raw_formats if str(f).strip()]
    else:
        suffix = output_path.suffix.lstrip(".").lower()
        formats = [suffix or "svg"]

    tokens_payload = json.loads(json.dumps(_DEFAULT_TOKENS))
    user_tokens = options.get("tokens")
    if user_tokens is not None:
        if isinstance(user_tokens, Mapping):
            tokens_payload = _deep_merge(tokens_payload, user_tokens)
        elif hasattr(user_tokens, "to_dict") and callable(user_tokens.to_dict):
            tokens_payload = _deep_merge(tokens_payload, user_tokens.to_dict())

    palette = options.get("palette")
    if isinstance(palette, Mapping):
        tokens_payload["colors"]["semantic"].update({str(k): str(v) for k, v in palette.items()})
        custom_vals = [str(v) for v in palette.values()]
        if custom_vals:
            existing = [c for c in tokens_payload["colors"]["discrete_cycle"] if c not in custom_vals]
            tokens_payload["colors"]["discrete_cycle"] = custom_vals + existing
    elif isinstance(palette, (list, tuple)) and palette:
        tokens_payload["colors"]["discrete_cycle"] = [str(v) for v in palette]

    tokens_payload["geometry"].update(
        {
            "width_mm": round(width_mm, 3),
            "height_mm": round(height_mm, 3),
            "width_in": round(width_mm / 25.4, 5),
            "height_in": round(height_mm / 25.4, 5),
            "width_pt": round(width_mm * 72.0 / 25.4, 3),
            "height_pt": round(height_mm * 72.0 / 25.4, 3),
        }
    )
    tokens_payload["export"].update(
        {
            "transparent": transparent,
            "background": "transparent" if transparent else "#FFFFFF",
            "dpi": dpi,
        }
    )

    theme_r_path = out_root / "scifig_theme.R"
    theme_r_path.write_text(_load_theme_r_source(), encoding="utf-8")

    tokens_json_path = out_root / "tokens.json"
    tokens_json_path.write_text(json.dumps(tokens_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    out_stem = output_path.with_suffix("") if output_path.suffix else output_path
    prelude_lines = [
        f"Sys.setenv(SCIFIG_TOKENS_PATH = {json.dumps(str(tokens_json_path))})",
        f"source({json.dumps(str(theme_r_path))})",
        f"tokens <- scifig_load_tokens({json.dumps(str(tokens_json_path))})",
        f"out_file <- {json.dumps(str(output_path))}",
        f"out_stem <- {json.dumps(str(out_stem))}",
        "dir.create(dirname(out_file), recursive = TRUE, showWarnings = FALSE)",
    ]

    return {
        "out_root": out_root,
        "theme_r_path": theme_r_path,
        "tokens_json_path": tokens_json_path,
        "output_path": output_path,
        "out_stem": out_stem,
        "width_mm": round(width_mm, 3),
        "height_mm": round(height_mm, 3),
        "width_in": round(width_mm / 25.4, 5),
        "height_in": round(height_mm / 25.4, 5),
        "dpi": dpi,
        "formats": formats,
        "transparent": transparent,
        "bg": "transparent" if transparent else "#FFFFFF",
        "prelude_lines": prelude_lines,
        "generated_files": [theme_r_path, tokens_json_path],
    }


def _r_save_plot_lines(
    plot_var: str,
    ctx: Mapping[str, Any],
    *,
    stroke_linejoin: str = "round",
) -> list[str]:
    formats = list(ctx["formats"])
    w_mm = ctx["width_mm"]
    h_mm = ctx["height_mm"]
    dpi = ctx["dpi"]
    bg = json.dumps(str(ctx["bg"]))
    if formats == ["svg"] and Path(ctx["output_path"]).suffix.lower() == ".svg":
        return [
            f"scifig_save_svg({plot_var}, out_file, width_mm = {w_mm}, height_mm = {h_mm}, "
            f"tokens = tokens, bg = {bg}, stroke_linejoin = {json.dumps(stroke_linejoin)})"
        ]
    return [
        f"scifig_save_multiformat({plot_var}, out_stem, formats = {r_literal(formats)}, "
        f"width_mm = {w_mm}, height_mm = {h_mm}, dpi = {dpi}L, tokens = tokens, bg = {bg})"
    ]


def _template_script(
    figure_type: str,
    inputs: Mapping[str, Any],
    options: Mapping[str, Any],
    ctx: Mapping[str, Any],
) -> tuple[str, list[str]]:
    cols = options.get("columns") or {}
    data_path = inputs.get("data")
    delim = _infer_delimiter(data_path, options)
    title = options.get("title")
    xlab = options.get("xlabel")
    ylab = options.get("ylabel")
    extra_r_pkgs: list[str] = ["ggplot2", "svglite"]

    def _read_data_lines(required_cols: list[str]) -> list[str]:
        if not data_path:
            raise ValueError(f"ggplot2-r template {figure_type!r} requires inputs.data")
        return [
            f"input_file <- {json.dumps(str(data_path))}",
            f"df <- utils::read.delim(input_file, sep = {json.dumps(delim)}, check.names = FALSE, stringsAsFactors = FALSE)",
            f"needed_cols <- {r_literal(required_cols)}",
            "missing_cols <- setdiff(needed_cols, colnames(df))",
            'if (length(missing_cols) > 0) stop(paste("Missing required columns:", paste(missing_cols, collapse = ", ")))',
        ]

    lines: list[str] = [r_require("ggplot2"), *ctx["prelude_lines"]]

    if figure_type == "lollipop-dumbbell":
        cat_col = str(cols.get("category", "category"))
        val_col = str(cols.get("value", "value"))
        val2_col = cols.get("value2")
        req = [cat_col, val_col] + ([str(val2_col)] if val2_col else [])
        lines.extend(_read_data_lines(req))
        lines.extend(
            [
                f"cat_col <- {json.dumps(cat_col)}",
                f"val_col <- {json.dumps(val_col)}",
                "df <- df[!is.na(df[[val_col]]), , drop = FALSE]",
                "df$.cat <- stats::reorder(as.character(df[[cat_col]]), as.numeric(df[[val_col]]))",
                "primary_col <- scifig_color('primary', tokens)",
                "secondary_col <- scifig_color('secondary', tokens)",
                "hairline_col <- scifig_color('hairline', tokens)",
            ]
        )
        if val2_col:
            lines.extend(
                [
                    f"val2_col <- {json.dumps(str(val2_col))}",
                    "p <- ggplot2::ggplot(df, ggplot2::aes(y = .cat)) +",
                    "  ggplot2::geom_segment(ggplot2::aes(x = .data[[val_col]], xend = .data[[val2_col]], yend = .cat), color = hairline_col, linewidth = scifig_lwd(1.1)) +",
                    "  ggplot2::geom_point(ggplot2::aes(x = .data[[val_col]]), color = primary_col, size = 2.6) +",
                    "  ggplot2::geom_point(ggplot2::aes(x = .data[[val2_col]]), color = secondary_col, size = 2.6) +",
                    f"  ggplot2::labs(x = {r_literal(xlab or val_col)}, y = {r_literal(ylab or '')}, title = {r_literal(title)}) +",
                    "  theme_scifig(tokens, grid = 'x')",
                ]
            )
        else:
            lines.extend(
                [
                    "p <- ggplot2::ggplot(df, ggplot2::aes(x = as.numeric(.data[[val_col]]), y = .cat)) +",
                    "  ggplot2::geom_segment(ggplot2::aes(x = 0, xend = as.numeric(.data[[val_col]]), y = .cat, yend = .cat), color = hairline_col, linewidth = scifig_lwd(1.0)) +",
                    "  ggplot2::geom_point(color = primary_col, size = 2.8) +",
                    f"  ggplot2::labs(x = {r_literal(xlab or val_col)}, y = {r_literal(ylab or '')}, title = {r_literal(title)}) +",
                    "  theme_scifig(tokens, grid = 'x')",
                ]
            )

    elif figure_type == "raincloud":
        extra_r_pkgs.append("ggdist")
        grp_col = str(cols.get("group", "group"))
        val_col = str(cols.get("value", "value"))
        lines.insert(1, r_require("ggdist"))
        lines.extend(_read_data_lines([grp_col, val_col]))
        lines.extend(
            [
                f"grp_col <- {json.dumps(grp_col)}",
                f"val_col <- {json.dumps(val_col)}",
                "df <- df[!is.na(df[[val_col]]), , drop = FALSE]",
                "p <- ggplot2::ggplot(df, ggplot2::aes(x = factor(.data[[grp_col]]), y = as.numeric(.data[[val_col]]), fill = factor(.data[[grp_col]]), color = factor(.data[[grp_col]]))) +",
                "  ggdist::stat_halfeye(adjust = 0.6, width = 0.55, .width = 0, justification = -0.25, point_colour = NA, alpha = 0.55) +",
                "  ggplot2::geom_boxplot(width = 0.14, outlier.shape = NA, alpha = 0.45, color = scifig_color('ink', tokens)) +",
                "  ggplot2::geom_jitter(width = 0.08, size = 1.2, alpha = 0.7) +",
                "  scale_fill_scifig(tokens = tokens) + scale_color_scifig(tokens = tokens) +",
                f"  ggplot2::labs(x = {r_literal(xlab or grp_col)}, y = {r_literal(ylab or val_col)}, title = {r_literal(title)}) +",
                "  theme_scifig(tokens, grid = 'y') + ggplot2::theme(legend.position = 'none')",
            ]
        )

    elif figure_type == "ridgeline":
        extra_r_pkgs.append("ggridges")
        grp_col = str(cols.get("group", "group"))
        val_col = str(cols.get("value", "value"))
        lines.insert(1, r_require("ggridges"))
        lines.extend(_read_data_lines([grp_col, val_col]))
        lines.extend(
            [
                f"grp_col <- {json.dumps(grp_col)}",
                f"val_col <- {json.dumps(val_col)}",
                "df <- df[!is.na(df[[val_col]]), , drop = FALSE]",
                "p <- ggplot2::ggplot(df, ggplot2::aes(x = as.numeric(.data[[val_col]]), y = factor(.data[[grp_col]]), fill = factor(.data[[grp_col]]))) +",
                "  ggridges::geom_density_ridges(alpha = 0.72, scale = 1.2, color = scifig_color('slate_dark', tokens), linewidth = scifig_lwd(0.55)) +",
                "  scale_fill_scifig(tokens = tokens) +",
                f"  ggplot2::labs(x = {r_literal(xlab or val_col)}, y = {r_literal(ylab or grp_col)}, title = {r_literal(title)}) +",
                "  theme_scifig(tokens, grid = 'x') + ggplot2::theme(legend.position = 'none')",
            ]
        )

    elif figure_type == "calibration-curve":
        prob_col = str(cols.get("prob", "prob"))
        outcome_col = str(cols.get("outcome", "outcome"))
        bins = int(options.get("bins", 10))
        lines.extend(_read_data_lines([prob_col, outcome_col]))
        lines.extend(
            [
                f"prob_col <- {json.dumps(prob_col)}",
                f"outcome_col <- {json.dumps(outcome_col)}",
                "df <- df[!is.na(df[[prob_col]]) & !is.na(df[[outcome_col]]), , drop = FALSE]",
                "df$.prob <- as.numeric(df[[prob_col]])",
                "df$.obs <- as.numeric(df[[outcome_col]])",
                "if (requireNamespace('probably', quietly = TRUE)) {",
                "  df$.truth <- factor(df$.obs, levels = c(1, 0))",
                f"  p <- probably::cal_plot_breaks(df, truth = .truth, estimate = .prob, num_breaks = {bins}L) +",
                "    ggplot2::geom_abline(slope = 1, intercept = 0, linetype = 'dashed', color = scifig_color('slate_muted', tokens)) +",
                "    theme_scifig(tokens, grid = 'both')",
                "} else {",
                f"  df$.bin <- cut(df$.prob, breaks = seq(0, 1, length.out = {bins + 1}L), include.lowest = TRUE)",
                "  cal_df <- stats::aggregate(cbind(.prob, .obs) ~ .bin, data = df, FUN = mean)",
                "  p <- ggplot2::ggplot(cal_df, ggplot2::aes(x = .prob, y = .obs)) +",
                "    ggplot2::geom_abline(slope = 1, intercept = 0, linetype = 'dashed', color = scifig_color('slate_muted', tokens)) +",
                "    ggplot2::geom_line(color = scifig_color('primary', tokens), linewidth = scifig_lwd(0.95)) +",
                "    ggplot2::geom_point(color = scifig_color('primary', tokens), size = 2.4) +",
                "    ggplot2::coord_equal(xlim = c(0, 1), ylim = c(0, 1)) +",
                f"    ggplot2::labs(x = {r_literal(xlab or 'Predicted probability')}, y = {r_literal(ylab or 'Observed proportion')}, title = {r_literal(title)}) +",
                "    theme_scifig(tokens, grid = 'both')",
                "}",
            ]
        )

    elif figure_type == "causal-dag":
        extra_r_pkgs.append("ggdag")
        edges = options.get("edges") or []
        if not isinstance(edges, list) or not edges:
            raise ValueError("ggplot2-r 'causal-dag' requires non-empty options.edges list of {from, to}")
        seed = int(options.get("seed", 42))
        edge_specs = [f"{e['from']} -> {e['to']}" for e in edges]
        dag_expr = "dag { " + " ; ".join(edge_specs) + " }"
        lines.insert(1, r_require("ggdag"))
        lines.extend(
            [
                f"set.seed({seed}L)",
                f"dag_obj <- ggdag::tidy_dagitty(dagitty::dagitty({json.dumps(dag_expr)}))",
                "p <- ggdag::ggdag(dag_obj, text_col = scifig_color('ink', tokens)) +",
                "  theme_scifig_void(tokens)",
            ]
        )

    elif figure_type == "contour-field":
        extra_r_pkgs.append("metR")
        x_col = str(cols.get("x", "x"))
        y_col = str(cols.get("y", "y"))
        z_col = str(cols.get("z", "z"))
        lines.insert(1, r_require("metR"))
        lines.extend(_read_data_lines([x_col, y_col, z_col]))
        lines.extend(
            [
                f"x_col <- {json.dumps(x_col)}",
                f"y_col <- {json.dumps(y_col)}",
                f"z_col <- {json.dumps(z_col)}",
                "p <- ggplot2::ggplot(df, ggplot2::aes(x = as.numeric(.data[[x_col]]), y = as.numeric(.data[[y_col]]), z = as.numeric(.data[[z_col]]))) +",
                "  ggplot2::geom_contour_filled(alpha = 0.85) +",
                "  metR::geom_text_contour(stroke = 0.15, size = scifig_pt(6.2), family = scifig_font_family(tokens)) +",
                f"  ggplot2::labs(x = {r_literal(xlab or x_col)}, y = {r_literal(ylab or y_col)}, title = {r_literal(title)}) +",
                "  theme_scifig(tokens)",
            ]
        )

    elif figure_type == "volcano-r":
        gene_col = str(cols.get("gene", "gene"))
        fc_col = str(cols.get("log2fc", "log2FoldChange"))
        padj_col = str(cols.get("padj", "padj"))
        p_zero_cap = float(options.get("p_zero_cap", 1e-300))
        fc_thresh = float(options.get("fc_threshold", 1.0))
        p_thresh = float(options.get("padj_threshold", 0.05))
        top_n = int(options.get("label_top_n", 10))
        lines.extend(_read_data_lines([gene_col, fc_col, padj_col]))
        lines.extend(
            [
                f"gene_col <- {json.dumps(gene_col)}",
                f"fc_col <- {json.dumps(fc_col)}",
                f"padj_col <- {json.dumps(padj_col)}",
                f"p_zero_cap <- {p_zero_cap!r}",
                "valid_mask <- !is.na(df[[fc_col]]) & !is.na(df[[padj_col]]) & is.finite(as.numeric(df[[fc_col]])) & is.finite(as.numeric(df[[padj_col]]))",
                "na_excluded_n <- sum(!valid_mask)",
                "df <- df[valid_mask, , drop = FALSE]",
                "df$.fc <- as.numeric(df[[fc_col]])",
                "raw_p <- as.numeric(df[[padj_col]])",
                "df$.capped <- raw_p == 0",
                "df$.padj <- ifelse(df$.capped, p_zero_cap, raw_p)",
                "df$.neglog10p <- -log10(df$.padj)",
                f"df$.direction <- ifelse(df$.padj <= {p_thresh} & df$.fc >= {fc_thresh}, 'Up', ifelse(df$.padj <= {p_thresh} & df$.fc <= -{fc_thresh}, 'Down', 'NS'))",
                "p <- ggplot2::ggplot(df, ggplot2::aes(x = .fc, y = .neglog10p, color = .direction, shape = .capped)) +",
                "  ggplot2::geom_point(size = 1.6, alpha = 0.75) +",
                f"  ggplot2::geom_vline(xintercept = c(-{fc_thresh}, {fc_thresh}), linetype = 'dashed', color = scifig_color('hairline', tokens)) +",
                f"  ggplot2::geom_hline(yintercept = -log10({p_thresh}), linetype = 'dashed', color = scifig_color('hairline', tokens)) +",
                "  ggplot2::scale_color_manual(values = c('Up' = scifig_color('secondary', tokens), 'Down' = scifig_color('primary', tokens), 'NS' = scifig_color('slate_muted', tokens))) +",
                "  ggplot2::scale_shape_manual(values = c('FALSE' = 16, 'TRUE' = 17), guide = 'none') +",
                f"  ggplot2::labs(x = {r_literal(xlab or 'log2 fold change')}, y = {r_literal(ylab or '-log10(adjusted p)')}, title = {r_literal(title)}, color = NULL) +",
                "  theme_scifig(tokens)",
                f"if (requireNamespace('ggrepel', quietly = TRUE) && {top_n}L > 0L) {{",
                f"  top_df <- utils::head(df[order(df$.padj), , drop = FALSE], {top_n}L)",
                "  p <- p + ggrepel::geom_text_repel(data = top_df, ggplot2::aes(label = .data[[gene_col]]), size = scifig_pt(6.0), family = scifig_font_family(tokens), show.legend = FALSE)",
                "}",
            ]
        )

    elif figure_type == "decision-curve-analysis":
        extra_r_pkgs.append("dcurves")
        formula = str(options.get("formula", "outcome ~ risk_score"))
        lines.insert(1, r_require("dcurves"))
        lines.extend(_read_data_lines([]))
        lines.extend(
            [
                f"dca_fit <- dcurves::dca(stats::as.formula({json.dumps(formula)}), data = df)",
                "p <- plot(dca_fit, smooth = TRUE) +",
                "  scale_color_scifig(tokens = tokens) +",
                f"  ggplot2::labs(title = {r_literal(title)}) +",
                "  theme_scifig(tokens, grid = 'y')",
            ]
        )

    elif figure_type == "single-cell-umap":
        extra_r_pkgs.append("ggrastr")
        x_col = str(cols.get("x", "UMAP_1"))
        y_col = str(cols.get("y", "UMAP_2"))
        cluster_col = str(cols.get("cluster", "cluster"))
        pt_dpi = int(options.get("raster_dpi", ctx["dpi"]))
        lines.insert(1, r_require("ggrastr"))
        lines.extend(_read_data_lines([x_col, y_col, cluster_col]))
        lines.extend(
            [
                f"x_col <- {json.dumps(x_col)}",
                f"y_col <- {json.dumps(y_col)}",
                f"cluster_col <- {json.dumps(cluster_col)}",
                "p <- ggplot2::ggplot(df, ggplot2::aes(x = as.numeric(.data[[x_col]]), y = as.numeric(.data[[y_col]]), color = factor(.data[[cluster_col]]))) +",
                f"  ggrastr::geom_point_rast(size = 0.6, alpha = 0.75, raster.dpi = {pt_dpi}L) +",
                "  scale_color_scifig(tokens = tokens) +",
                f"  ggplot2::labs(x = {r_literal(xlab or x_col)}, y = {r_literal(ylab or y_col)}, color = {r_literal(cluster_col)}, title = {r_literal(title)}) +",
                "  theme_scifig(tokens)",
            ]
        )

    elif figure_type == "scaling-law":
        x_col = str(cols.get("x", "x"))
        y_col = str(cols.get("y", "y"))
        grp_col = cols.get("group")
        req = [x_col, y_col] + ([str(grp_col)] if grp_col else [])
        lines.extend(_read_data_lines(req))
        lines.extend(
            [
                f"x_col <- {json.dumps(x_col)}",
                f"y_col <- {json.dumps(y_col)}",
                "df <- df[!is.na(df[[x_col]]) & !is.na(df[[y_col]]) & as.numeric(df[[x_col]]) > 0 & as.numeric(df[[y_col]]) > 0, , drop = FALSE]",
            ]
        )
        if grp_col:
            lines.extend(
                [
                    f"grp_col <- {json.dumps(str(grp_col))}",
                    "p <- ggplot2::ggplot(df, ggplot2::aes(x = as.numeric(.data[[x_col]]), y = as.numeric(.data[[y_col]]), color = factor(.data[[grp_col]]))) +",
                    "  ggplot2::geom_point(size = 2.0, alpha = 0.85) +",
                    "  ggplot2::geom_smooth(method = 'lm', se = TRUE, linewidth = scifig_lwd(0.85)) +",
                    "  scale_color_scifig(tokens = tokens) +",
                ]
            )
        else:
            lines.extend(
                [
                    "p <- ggplot2::ggplot(df, ggplot2::aes(x = as.numeric(.data[[x_col]]), y = as.numeric(.data[[y_col]]))) +",
                    "  ggplot2::geom_point(color = scifig_color('primary', tokens), size = 2.0, alpha = 0.85) +",
                    "  ggplot2::geom_smooth(method = 'lm', se = TRUE, color = scifig_color('accent', tokens), linewidth = scifig_lwd(0.85)) +",
                ]
            )
        lines.extend(
            [
                "  ggplot2::scale_x_log10() +",
                "  ggplot2::scale_y_log10() +",
                f"  ggplot2::labs(x = {r_literal(xlab or x_col)}, y = {r_literal(ylab or y_col)}, title = {r_literal(title)}) +",
                "  theme_scifig(tokens, grid = 'both')",
            ]
        )
    else:
        raise ValueError(
            f"Unsupported ggplot2-r figure_type {figure_type!r}; provide inputs.script for custom R scripts "
            "or choose one of the 10 built-in declarative templates."
        )

    lines.extend(_r_save_plot_lines("p", ctx))
    return "\n".join(lines) + "\n", extra_r_pkgs


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate a reproducible ggplot2-r execution plan (custom script or declarative template)."""
    figure_type = str(spec["figure_type"])
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    ctx = _prepare_r_context(spec, out_dir)

    custom_script = inputs.get("script")
    r_packages: list[str]
    if custom_script:
        r_packages = ["ggplot2", "svglite"]
        script_lines = [
            r_require("ggplot2"),
            *ctx["prelude_lines"],
            f"Sys.setenv(SCIFIG_OUT_FILE = {json.dumps(str(ctx['output_path']))})",
            f"Sys.setenv(SCIFIG_WIDTH_MM = {json.dumps(str(ctx['width_mm']))})",
            f"Sys.setenv(SCIFIG_HEIGHT_MM = {json.dumps(str(ctx['height_mm']))})",
            f"Sys.setenv(SCIFIG_DPI = {json.dumps(str(ctx['dpi']))})",
            f"source({json.dumps(str(custom_script))})",
        ]
        code = "\n".join(script_lines) + "\n"
    else:
        code, r_packages = _template_script(figure_type, inputs, options, ctx)

    script_path = Path(ctx["out_root"]) / "render_ggplot2.R"
    script_path.write_text(code, encoding="utf-8")

    deps = [{"kind": "executable", "name": "Rscript"}]
    for pkg in dict.fromkeys(r_packages):
        deps.append({"kind": "r-package", "name": pkg})

    return adapter_plan(
        renderer_id="ggplot2-r",
        figure_type=figure_type,
        output_path=ctx["output_path"],
        command=["Rscript", str(script_path)],
        generated_files=[*ctx["generated_files"], script_path],
        dependencies=deps,
        notes=[
            "Uses packaged scifig_theme.R and StyleTokens JSON bridge (zero silent installs, zero rpy2).",
        ],
    )
