"""Mermaid `.mmd` multi-track bioinformatics pipeline adapter (`nf-metro`)."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from .base import adapter_plan


def _build_editorial_theme(options: Mapping[str, Any]) -> dict[str, Any]:
    tokens = options.get("tokens")
    tok_dict: dict[str, Any] = {}
    if isinstance(tokens, Mapping):
        tok_dict = dict(tokens)
    elif hasattr(tokens, "to_dict") and callable(tokens.to_dict):
        tok_dict = dict(tokens.to_dict())

    typo = tok_dict.get("typography") if isinstance(tok_dict.get("typography"), Mapping) else {}
    colors = tok_dict.get("colors") if isinstance(tok_dict.get("colors"), Mapping) else {}
    neutrals = colors.get("neutrals") if isinstance(colors.get("neutrals"), Mapping) else {}

    font_family = str(typo.get("resolved_family") or "Liberation Sans")
    ink = str(neutrals.get("ink") or "#111827")
    slate_mid = str(neutrals.get("slate_mid") or "#334155")

    theme: dict[str, Any] = {
        "name": "scifig-editorial",
        "station_glyph": str(options.get("station_glyph", "dot")),
        "dot_ring": str(options.get("dot_ring", "line")),
        "station_fill": "#ffffff",
        "station_stroke": ink,
        "label_font_family": f"'{font_family}', Arial, Helvetica, sans-serif",
        "label_font_size": float(options.get("label_font_size", 13.0)),
        "section_stroke_width": 0,
        "light": {
            "background_fill": "#ffffff",
            "label_color": ink,
            "section_fill": "none",
            "section_stroke": "none",
            "legend_fill": "none",
            "legend_text_color": slate_mid,
        },
    }
    overrides = options.get("theme_overrides")
    if isinstance(overrides, Mapping):
        for k, v in overrides.items():
            if k == "light" and isinstance(v, Mapping):
                theme["light"].update(dict(v))
            else:
                theme[k] = v
    return theme


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate an nf-metro rendering plan with unboxed editorial YAML theme and optional PDF/PNG export."""
    figure_type = str(spec["figure_type"])
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    output_cfg = spec.get("output") or {}

    mmd_path = inputs.get("mermaid") or inputs.get("mmd") or inputs.get("source")
    if not mmd_path:
        raise ValueError("nf-metro render requires inputs.mermaid (path to .mmd diagram)")

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    output_path = Path(output_cfg["path"])
    output_path.parent.mkdir(parents=True, exist_ok=True)

    dpi = int(output_cfg.get("dpi") or 300)
    if output_cfg.get("width_mm") is not None:
        width_mm = float(output_cfg["width_mm"])
    elif output_cfg.get("width_in") is not None:
        width_mm = float(output_cfg["width_in"]) * 25.4
    else:
        width_mm = 170.0

    raw_formats = options.get("formats")
    if isinstance(raw_formats, (list, tuple)) and raw_formats:
        formats = [str(f).strip().lower().lstrip(".") for f in raw_formats if str(f).strip()]
    else:
        suffix = output_path.suffix.lstrip(".").lower()
        formats = [suffix or "svg"]

    custom_theme = inputs.get("theme") or options.get("theme")
    generated_files: list[Path] = []
    if custom_theme:
        theme_path = Path(str(custom_theme))
    else:
        theme_path = out_root / "nf_metro_theme.yaml"
        theme_data = _build_editorial_theme(options)
        theme_path.write_text(yaml.safe_dump(theme_data, sort_keys=False), encoding="utf-8")
        generated_files.append(theme_path)

    deps = [{"kind": "executable", "name": "nf-metro"}]

    # Direct single-SVG invocation when only SVG output is requested.
    if formats == ["svg"] and output_path.suffix.lower() == ".svg":
        cmd = ["nf-metro", "render", str(mmd_path), "--theme", str(theme_path), "-o", str(output_path)]
        return adapter_plan(
            renderer_id="nf-metro",
            figure_type=figure_type,
            output_path=output_path,
            command=cmd,
            generated_files=generated_files,
            dependencies=deps,
            notes=[
                "Renders Mermaid metro pipeline with unboxed editorial YAML theme via nf-metro CLI.",
            ],
        )

    # Multi-format SVG + PDF/PNG wrapper using scifig.compose normalization & export.
    out_stem = output_path.with_suffix("") if output_path.suffix else output_path
    raw_svg_path = out_root / f"{out_stem.name}_raw.svg"
    wrapper_path = out_root / "render_nf_metro.py"
    wrapper_code = f"""\"\"\"Generated nf-metro multi-format export wrapper.\"\"\"

from __future__ import annotations

import subprocess
from pathlib import Path

from scifig.compose import CompositeCanvas, export_svg_bundle

MMD = Path({json.dumps(str(mmd_path))})
THEME = Path({json.dumps(str(theme_path))})
RAW_SVG = Path({json.dumps(str(raw_svg_path))})
OUT_STEM = Path({json.dumps(str(out_stem))})
FORMATS = {formats!r}
WIDTH_MM = {width_mm!r}
DPI = {dpi!r}


def main() -> None:
    RAW_SVG.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["nf-metro", "render", str(MMD), "--theme", str(THEME), "-o", str(RAW_SVG)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"nf-metro render failed ({{proc.returncode}}):\\n{{proc.stderr}}")
    canvas = CompositeCanvas(width_mm=WIDTH_MM, margin_mm=(2.0, 2.0, 2.0, 2.0), figure_id=OUT_STEM.name)
    canvas.add_panel(RAW_SVG, backend="nf-metro", panel_id="metro")
    export_svg_bundle(canvas.to_svg(), OUT_STEM, width_mm=WIDTH_MM, formats=FORMATS, dpi=DPI)


if __name__ == "__main__":
    main()
"""
    wrapper_path.write_text(wrapper_code, encoding="utf-8")
    generated_files.append(wrapper_path)

    return adapter_plan(
        renderer_id="nf-metro",
        figure_type=figure_type,
        output_path=output_path,
        command=[sys.executable, str(wrapper_path)],
        generated_files=generated_files,
        dependencies=deps,
        notes=[
            "Renders nf-metro SVG then normalizes light-dark/var CSS and watermarks for PDF/PNG export.",
        ],
    )
