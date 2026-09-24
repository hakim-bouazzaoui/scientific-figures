"""Generate ComplexUpset R scripts for set-intersection figures."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .r_utils import r_device_open, r_literal, r_require


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    inputs = spec.get("inputs") or {}
    data_path = inputs.get("data")
    if not data_path:
        raise ValueError("ComplexUpset render requires inputs.data")
    options = spec.get("options") or {}
    sets = options.get("sets")
    if not isinstance(sets, list) or len(sets) < 2:
        raise ValueError("ComplexUpset options.sets must contain at least two column names")
    delimiter = options.get("delimiter", "\t")
    min_size = int(options.get("min_size", 0))
    output = Path(spec["output"]["path"])
    width = float(spec["output"].get("width_in") or 8.0)
    height = float(spec["output"].get("height_in") or 5.5)
    dpi = int(spec["output"].get("dpi") or 300)
    code = f'''{r_require("ComplexUpset")}\n{r_require("ggplot2")}\ninput_file <- {json.dumps(str(data_path))}\nout_file <- {json.dumps(str(output))}\ndir.create(dirname(out_file), recursive=TRUE, showWarnings=FALSE)\ndf <- read.delim(input_file, sep={json.dumps(str(delimiter))}, check.names=FALSE, stringsAsFactors=FALSE)\nsets <- {r_literal([str(item) for item in sets])}\nmissing <- setdiff(sets, colnames(df))\nif (length(missing) > 0) stop(paste('Missing set columns:', paste(missing, collapse=', ')))\nfor (s in sets) df[[s]] <- as.logical(df[[s]])\np <- ComplexUpset::upset(df, intersect=sets, min_size={min_size})\n{r_device_open(output, width_in=width, height_in=height, dpi=dpi)}\nprint(p)\ndev.off()\n'''
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    script = out_root / "render_complexupset.R"
    script.write_text(code, encoding="utf-8")
    return adapter_plan(
        renderer_id="complexupset",
        figure_type=str(spec["figure_type"]),
        output_path=output,
        command=["Rscript", str(script)],
        generated_files=[script],
        dependencies=[
            {"kind": "executable", "name": "Rscript"},
            {"kind": "r-package", "name": "ComplexUpset"},
            {"kind": "r-package", "name": "ggplot2"},
        ],
        notes=["Set membership columns are coerced to logical explicitly before plotting."],
    )
