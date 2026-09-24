"""Generate ComplexHeatmap R scripts for annotated heatmaps and oncoprints."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .r_utils import r_device_open, r_named_vector, r_require


def _common(spec: dict[str, Any]) -> tuple[Path, float, float, int, dict[str, Any], dict[str, Any]]:
    output = spec["output"]
    return (
        Path(output["path"]),
        float(output.get("width_in") or 7.0),
        float(output.get("height_in") or 6.0),
        int(output.get("dpi") or 300),
        spec.get("inputs") or {},
        spec.get("options") or {},
    )


def _heatmap_script(spec: dict[str, Any]) -> str:
    output, width, height, dpi, inputs, options = _common(spec)
    matrix = inputs.get("matrix")
    if not matrix:
        raise ValueError("ComplexHeatmap heatmap render requires inputs.matrix")
    name = str(options.get("name", "value"))
    cluster_rows = bool(options.get("cluster_rows", True))
    cluster_columns = bool(options.get("cluster_columns", True))
    show_row_names = bool(options.get("show_row_names", True))
    show_column_names = bool(options.get("show_column_names", True))
    row_split = options.get("row_split")
    col_split = options.get("column_split")
    args = [
        "mat",
        f"name={json.dumps(name)}",
        f"cluster_rows={'TRUE' if cluster_rows else 'FALSE'}",
        f"cluster_columns={'TRUE' if cluster_columns else 'FALSE'}",
        f"show_row_names={'TRUE' if show_row_names else 'FALSE'}",
        f"show_column_names={'TRUE' if show_column_names else 'FALSE'}",
    ]
    if row_split is not None:
        args.append(f"row_split={int(row_split)}")
    if col_split is not None:
        args.append(f"column_split={int(col_split)}")
    return f'''{r_require("ComplexHeatmap")}\ninput_file <- {json.dumps(str(matrix))}\nout_file <- {json.dumps(str(output))}\ndir.create(dirname(out_file), recursive=TRUE, showWarnings=FALSE)\ndf <- read.delim(input_file, row.names=1, check.names=FALSE, stringsAsFactors=FALSE)\nmat <- data.matrix(df)\nht <- ComplexHeatmap::Heatmap({", ".join(args)})\n{r_device_open(output, width_in=width, height_in=height, dpi=dpi)}\nComplexHeatmap::draw(ht, heatmap_legend_side="right", annotation_legend_side="right")\ndev.off()\n'''


def _oncoprint_script(spec: dict[str, Any]) -> str:
    output, width, height, dpi, inputs, options = _common(spec)
    matrix = inputs.get("matrix")
    if not matrix:
        raise ValueError("ComplexHeatmap oncoprint render requires inputs.matrix")
    colors = options.get("alteration_colors") or {
        "SNV": "#0F4D92",
        "AMP": "#B64342",
        "DEL": "#3775BA",
    }
    if not isinstance(colors, dict) or not colors:
        raise ValueError("options.alteration_colors must be a non-empty mapping")
    color_vec = r_named_vector({str(k): str(v) for k, v in colors.items()})
    alter_lines = [
        'alter_fun <- list(background=function(x,y,w,h) grid::grid.rect(x,y,w*0.98,h*0.98, gp=grid::gpar(fill="#F2F2F2", col=NA)))'
    ]
    for key, color in colors.items():
        alter_lines.append(
            f'alter_fun[[{json.dumps(str(key))}]] <- function(x,y,w,h) grid::grid.rect(x,y,w*0.92,h*0.92, gp=grid::gpar(fill={json.dumps(str(color))}, col=NA))'
        )
    show_pct = bool(options.get("show_pct", True))
    remove_empty_columns = bool(options.get("remove_empty_columns", True))
    remove_empty_rows = bool(options.get("remove_empty_rows", True))
    return f'''{r_require("ComplexHeatmap")}\ninput_file <- {json.dumps(str(matrix))}\nout_file <- {json.dumps(str(output))}\ndir.create(dirname(out_file), recursive=TRUE, showWarnings=FALSE)\nmat <- as.matrix(read.delim(input_file, row.names=1, check.names=FALSE, stringsAsFactors=FALSE))\nalter_col <- {color_vec}\n{chr(10).join(alter_lines)}\nget_type <- function(x) {{ if (is.na(x) || x == "") return(character(0)); trimws(strsplit(x, ";", fixed=TRUE)[[1]]) }}\nht <- ComplexHeatmap::oncoPrint(mat, get_type=get_type, alter_fun=alter_fun, col=alter_col,\n  show_pct={'TRUE' if show_pct else 'FALSE'}, remove_empty_columns={'TRUE' if remove_empty_columns else 'FALSE'},\n  remove_empty_rows={'TRUE' if remove_empty_rows else 'FALSE'})\n{r_device_open(output, width_in=width, height_in=height, dpi=dpi)}\nComplexHeatmap::draw(ht, heatmap_legend_side="right", annotation_legend_side="right")\ndev.off()\n'''


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    figure_type = str(spec["figure_type"])
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    script = out_root / "render_complexheatmap.R"
    if figure_type in {"complex-heatmap", "annotated-heatmap", "heatmap"}:
        code = _heatmap_script(spec)
    elif figure_type == "oncoprint":
        code = _oncoprint_script(spec)
    else:
        raise NotImplementedError(f"ComplexHeatmap adapter does not yet implement {figure_type!r}")
    script.write_text(code, encoding="utf-8")
    output = Path(spec["output"]["path"])
    return adapter_plan(
        renderer_id="complexheatmap",
        figure_type=figure_type,
        output_path=output,
        command=["Rscript", str(script)],
        generated_files=[script],
        dependencies=[
            {"kind": "executable", "name": "Rscript"},
            {"kind": "r-package", "name": "ComplexHeatmap"},
        ],
        notes=["Generated R script remains editable and records all adapter options."],
    )
