"""R-script generation helpers used by Bioconductor/CRAN adapters."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_R_SYNTACTIC_NAME_RE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9._]*|\.(?:[A-Za-z._][A-Za-z0-9._]*)?)$")
_R_DOTDOT_RE = re.compile(r"^\.\.\d+$")
_R_RESERVED_WORDS: frozenset[str] = frozenset(
    {
        "if",
        "else",
        "repeat",
        "while",
        "function",
        "for",
        "in",
        "next",
        "break",
        "TRUE",
        "FALSE",
        "NULL",
        "Inf",
        "NaN",
        "NA",
        "NA_integer_",
        "NA_real_",
        "NA_complex_",
        "NA_character_",
        "...",
    }
)


def _format_r_key(name: Any) -> str:
    key = str(name)
    if (
        _R_SYNTACTIC_NAME_RE.match(key)
        and key not in _R_RESERVED_WORDS
        and not _R_DOTDOT_RE.match(key)
    ):
        return key
    escaped = key.replace("\\", "\\\\").replace("`", "\\`")
    return f"`{escaped}`"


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
        return (
            "list("
            + ", ".join(f"{_format_r_key(name)}={r_literal(item)}" for name, item in value.items())
            + ")"
        )
    raise TypeError(f"Unsupported R literal type: {type(value).__name__}")


def r_named_vector(mapping: dict[str, Any]) -> str:
    if not mapping:
        return "character(0)"
    return "c(" + ", ".join(f"{json.dumps(str(k))}={r_literal(v)}" for k, v in mapping.items()) + ")"


def r_device_open(
    output: str | Path,
    *,
    width_in: float,
    height_in: float,
    dpi: int,
    svg_device: str = "svg",
    pdf_device: str = "pdf",
    raster_device: str = "base",
    system_font: str | None = None,
    transparent: bool | None = None,
) -> str:
    """Emit R code opening a vector or raster graphics device for *output*.

    Legacy calls passing only ``(output, width_in=..., height_in=..., dpi=...)``
    emit the exact historical one-line ``pdf()``/``svg()``/``png()``/``tiff()`` calls.
    Modern device options (``svg_device="svglite"``, ``pdf_device="cairo_pdf"``,
    ``raster_device="ragg"``) emit guarded code with graceful base-R fallbacks.
    """

    if svg_device not in {"svg", "svglite"}:
        raise ValueError(f"Unsupported svg_device: {svg_device!r}; expected 'svg' or 'svglite'")
    if pdf_device not in {"pdf", "cairo_pdf"}:
        raise ValueError(f"Unsupported pdf_device: {pdf_device!r}; expected 'pdf' or 'cairo_pdf'")
    if raster_device not in {"base", "ragg"}:
        raise ValueError(f"Unsupported raster_device: {raster_device!r}; expected 'base' or 'ragg'")

    target = str(output)
    suffix = Path(target).suffix.lower()
    q = json.dumps(target)

    if suffix == ".pdf":
        if pdf_device == "pdf":
            return f"pdf({q}, width={width_in}, height={height_in}, useDingbats=FALSE)"
        bg = "transparent" if transparent is True else "white"
        fam_arg = f", family={json.dumps(system_font)}" if system_font else ""
        return (
            'if (isTRUE(capabilities("cairo"))) {\n'
            f"  grDevices::cairo_pdf({q}, width={width_in}, height={height_in}{fam_arg}, bg={json.dumps(bg)})\n"
            "} else {\n"
            f"  grDevices::pdf({q}, width={width_in}, height={height_in}, useDingbats=FALSE)\n"
            "}"
        )

    if suffix == ".svg":
        if svg_device == "svg":
            return f"svg({q}, width={width_in}, height={height_in})"
        # svglite defaults to transparent background unless transparent=False is explicitly set
        bg = "white" if transparent is False else "transparent"
        sf_arg = (
            f", system_fonts=list(sans={json.dumps(system_font)})"
            if system_font
            else ""
        )
        return (
            'if (requireNamespace("svglite", quietly=TRUE)) {\n'
            f"  svglite::svglite({q}, width={width_in}, height={height_in}, bg={json.dumps(bg)}{sf_arg})\n"
            "} else {\n"
            f"  grDevices::svg({q}, width={width_in}, height={height_in}, bg={json.dumps(bg)})\n"
            "}"
        )

    if suffix in {".png", ".tif", ".tiff"}:
        device = "png" if suffix == ".png" else "tiff"
        if raster_device == "base":
            return f"{device}({q}, width={width_in}, height={height_in}, units='in', res={dpi})"
        bg = "transparent" if transparent is True else "white"
        ragg_fn = "agg_png" if suffix == ".png" else "agg_tiff"
        return (
            'if (requireNamespace("ragg", quietly=TRUE)) {\n'
            f'  ragg::{ragg_fn}({q}, width={width_in}, height={height_in}, units="in", res={dpi}, background={json.dumps(bg)})\n'
            "} else {\n"
            f'  grDevices::{device}({q}, width={width_in}, height={height_in}, units="in", res={dpi}, bg={json.dumps(bg)})\n'
            "}"
        )

    raise ValueError("R adapters support PDF, SVG, PNG, TIF/TIFF outputs")


def r_load_scifig_theme(
    theme_path: str | Path | None = None,
    tokens_path: str | Path | None = None,
) -> str:
    """Emit R code sourcing ``scifig_theme.R`` and loading ``scifig_tokens``."""

    lines: list[str] = []
    if theme_path is not None:
        lines.append(f"source({json.dumps(str(theme_path))})")
    else:
        lines.extend(
            [
                '.scifig_theme_r <- Sys.getenv("SCIFIG_THEME_R", "")',
                "if (!nzchar(.scifig_theme_r) || !file.exists(.scifig_theme_r)) {",
                '  stop("SCIFIG_THEME_R is not set or file does not exist.")',
                "}",
                "source(.scifig_theme_r)",
            ]
        )

    if tokens_path is not None:
        lines.append(f"scifig_tokens <- scifig_load_tokens({json.dumps(str(tokens_path))})")
    else:
        lines.append('scifig_tokens <- scifig_load_tokens(Sys.getenv("SCIFIG_TOKENS_PATH", ""))')

    return "\n".join(lines)


def r_require(package: str) -> str:
    return (
        f"if (!requireNamespace({json.dumps(package)}, quietly=TRUE)) "
        f"stop('Missing R package: {package}. Install it explicitly before execution.')"
    )

