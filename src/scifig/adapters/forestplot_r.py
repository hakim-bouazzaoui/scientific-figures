"""Generate advanced R forestplot scripts from tidy effect-size tables."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .r_utils import r_device_open, r_require


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    inputs = spec.get("inputs") or {}
    data_path = inputs.get("data")
    if not data_path:
        raise ValueError("forestplot-r render requires inputs.data")
    options = spec.get("options") or {}
    columns = options.get("columns") or {}
    label = str(columns.get("label", "label"))
    mean = str(columns.get("mean", "mean"))
    lower = str(columns.get("lower", "lower"))
    upper = str(columns.get("upper", "upper"))
    delimiter = options.get("delimiter", "\t")
    zero = float(options.get("zero", 1.0))
    xlog = bool(options.get("xlog", False))
    output = Path(spec["output"]["path"])
    width = float(spec["output"].get("width_in") or 7.5)
    height = float(spec["output"].get("height_in") or 6.0)
    dpi = int(spec["output"].get("dpi") or 300)
    code = f'''{r_require("forestplot")}\ninput_file <- {json.dumps(str(data_path))}\nout_file <- {json.dumps(str(output))}\ndir.create(dirname(out_file), recursive=TRUE, showWarnings=FALSE)\ndf <- read.delim(input_file, sep={json.dumps(str(delimiter))}, check.names=FALSE, stringsAsFactors=FALSE)\nneeded <- c({json.dumps(label)}, {json.dumps(mean)}, {json.dumps(lower)}, {json.dumps(upper)})\nmissing <- setdiff(needed, colnames(df))\nif (length(missing) > 0) stop(paste('Missing forest columns:', paste(missing, collapse=', ')))\n{r_device_open(output, width_in=width, height_in=height, dpi=dpi)}\nforestplot::forestplot(labeltext=df[[{json.dumps(label)}]], mean=df[[{json.dumps(mean)}]], lower=df[[{json.dumps(lower)}]], upper=df[[{json.dumps(upper)}]], zero={zero}, xlog={'TRUE' if xlog else 'FALSE'}, new_page=TRUE)\ndev.off()\n'''
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    script = out_root / "render_forestplot.R"
    script.write_text(code, encoding="utf-8")
    return adapter_plan(
        renderer_id="forestplot-r",
        figure_type=str(spec["figure_type"]),
        output_path=output,
        command=["Rscript", str(script)],
        generated_files=[script],
        dependencies=[
            {"kind": "executable", "name": "Rscript"},
            {"kind": "r-package", "name": "forestplot"},
        ],
        notes=["Use the core Matplotlib forest helper for simple panels; this adapter targets table-integrated/advanced forest plots."],
    )
