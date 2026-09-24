"""Generate maftools R scripts while preserving analytical provenance."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import adapter_plan
from .r_utils import r_device_open, r_literal, r_require


_FUNCTIONS = {
    "maf-summary": "plotmafSummary",
    "oncoplot-maf": "oncoplot",
    "lollipop-maf": "lollipopPlot",
    "rainfall": "rainfallPlot",
    "somatic-interactions": "somaticInteractions",
}


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    figure_type = str(spec["figure_type"])
    if figure_type not in _FUNCTIONS:
        raise NotImplementedError(
            f"maftools adapter currently supports {sorted(_FUNCTIONS)}, not {figure_type!r}"
        )
    inputs = spec.get("inputs") or {}
    maf_path = inputs.get("maf")
    if not maf_path:
        raise ValueError("maftools render requires inputs.maf")
    options = spec.get("options") or {}
    function = _FUNCTIONS[figure_type]
    args = options.get("args") or {}
    if not isinstance(args, dict):
        raise ValueError("maftools options.args must be a mapping")
    output = Path(spec["output"]["path"])
    width = float(spec["output"].get("width_in") or 8.0)
    height = float(spec["output"].get("height_in") or 6.0)
    dpi = int(spec["output"].get("dpi") or 300)

    arg_text = ", ".join(f"{key}={r_literal(value)}" for key, value in args.items())
    if arg_text:
        arg_text = ", " + arg_text
    code = f'''{r_require("maftools")}\nmaf_file <- {json.dumps(str(maf_path))}\nout_file <- {json.dumps(str(output))}\ndir.create(dirname(out_file), recursive=TRUE, showWarnings=FALSE)\nmaf <- maftools::read.maf(maf=maf_file)\n{r_device_open(output, width_in=width, height_in=height, dpi=dpi)}\nmaftools::{function}(maf=maf{arg_text})\ndev.off()\n'''
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    script = out_root / "render_maftools.R"
    script.write_text(code, encoding="utf-8")
    return adapter_plan(
        renderer_id="maftools",
        figure_type=figure_type,
        output_path=output,
        command=["Rscript", str(script)],
        generated_files=[script],
        dependencies=[
            {"kind": "executable", "name": "Rscript"},
            {"kind": "r-package", "name": "maftools"},
        ],
        analysis={"function": function, "arguments": args, "maf": str(maf_path)},
        notes=["maftools may perform analysis as well as plotting; function and arguments are recorded in the adapter plan."],
    )
