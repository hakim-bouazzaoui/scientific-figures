"""R-script generation helpers used by Bioconductor/CRAN adapters."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def r_literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if value is True:
        return "TRUE"
    if value is False:
        return "FALSE"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, (list, tuple)):
        return "c(" + ", ".join(r_literal(item) for item in value) + ")"
    if isinstance(value, dict):
        return "list(" + ", ".join(f"{name}={r_literal(item)}" for name, item in value.items()) + ")"
    raise TypeError(f"Unsupported R literal type: {type(value).__name__}")


def r_named_vector(mapping: dict[str, Any]) -> str:
    if not mapping:
        return "character(0)"
    return "c(" + ", ".join(f"{json.dumps(str(k))}={r_literal(v)}" for k, v in mapping.items()) + ")"


def r_device_open(output: str | Path, *, width_in: float, height_in: float, dpi: int) -> str:
    target = str(output)
    suffix = Path(target).suffix.lower()
    q = json.dumps(target)
    if suffix == ".pdf":
        return f"pdf({q}, width={width_in}, height={height_in}, useDingbats=FALSE)"
    if suffix == ".svg":
        return f"svg({q}, width={width_in}, height={height_in})"
    if suffix in {".png", ".tif", ".tiff"}:
        device = "png" if suffix == ".png" else "tiff"
        return f"{device}({q}, width={width_in}, height={height_in}, units='in', res={dpi})"
    raise ValueError("R adapters support PDF, SVG, PNG, TIF/TIFF outputs")


def r_require(package: str) -> str:
    return (
        f"if (!requireNamespace({json.dumps(package)}, quietly=TRUE)) "
        f"stop('Missing R package: {package}. Install it explicitly before execution.')"
    )
