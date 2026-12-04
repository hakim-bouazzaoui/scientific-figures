"""Plan executable scripts for core Matplotlib templates."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from ..resource_loader import load_domain_profile
from .base import adapter_plan


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    options = spec.get("options") or {}
    template_id = options.get("template_id")
    if not template_id:
        raise ValueError("Matplotlib template render requires options.template_id")
    data = (spec.get("inputs") or {}).get("data")
    if not data:
        raise ValueError("Matplotlib template render requires inputs.data")

    output_spec = spec["output"]
    output = Path(output_spec["path"])
    dpi = int(output_spec.get("dpi") or 300)
    width_in = output_spec.get("width_in")
    height_in = output_spec.get("height_in")
    raw_delimiter = options.get("delimiter", "\t")
    if raw_delimiter in {"\\t", "tab"}:
        delimiter = "\t"
    elif raw_delimiter == "comma":
        delimiter = ","
    else:
        delimiter = str(raw_delimiter)
    font_size = options.get("font_size")
    axes_linewidth = options.get("axes_linewidth")
    line_width = options.get("line_width")
    transparent = bool(options.get("transparent", False))
    domain_profile = options.get("domain_profile")
    domain_literal: str | None = None
    if domain_profile is not None:
        load_domain_profile(domain_profile)
        domain_literal = domain_profile.strip()
    stats = options.get("stats")
    if stats is None:
        stats = (spec.get("inputs") or {}).get("stats")
    if isinstance(stats, Path):
        stats = str(stats)

    formats_raw = options.get("formats")
    if formats_raw is None:
        formats_raw = output_spec.get("formats")
    if isinstance(formats_raw, str):
        formats: list[str] | None = [
            fmt.strip().lower().lstrip(".")
            for fmt in formats_raw.split(",")
            if fmt.strip()
        ] or None
    elif formats_raw is not None:
        formats = [
            str(fmt).strip().lower().lstrip(".")
            for fmt in formats_raw
            if str(fmt).strip()
        ] or None
    else:
        formats = None

    extra: dict[str, Any] = {}
    for key, value in options.items():
        if key in {
            "template_id",
            "delimiter",
            "font_size",
            "axes_linewidth",
            "line_width",
            "formats",
            "transparent",
            "medium_profile",
            "domain_profile",
            "stats",
        }:
            continue
        extra[key] = str(value) if isinstance(value, Path) else value

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    script = root / "render_matplotlib_template.py"

    script.write_text(
        "from matplotlib.text import Text\n"
        "from scifig import template_plots as _tp\n"
        "from scifig.export import finalize_figure as _finalize_figure\n"
        "from scifig.style import FigureStyle as _FigureStyle\n\n"
        f"_width_in = {None if width_in is None else float(width_in)!r}\n"
        f"_height_in = {None if height_in is None else float(height_in)!r}\n"
        f"_font_size = {None if font_size is None else float(font_size)!r}\n"
        f"_transparent = {transparent!r}\n"
        f"_domain_profile = {domain_literal!r}\n"
        f"_stats = {stats!r}\n"
        f"_formats = {formats!r}\n"
        f"_axes_linewidth = {None if axes_linewidth is None else float(axes_linewidth)!r}\n"
        f"_line_width = {None if line_width is None else float(line_width)!r}\n"
        "_original_apply_style = _tp.apply_publication_style\n"
        "_original_save = _tp._save\n\n"
        "def _apply_medium_style(style=None, *, domain_profile=None):\n"
        "    active_domain = domain_profile if domain_profile is not None else _domain_profile\n"
        "    if _font_size is None and _axes_linewidth is None and _line_width is None:\n"
        "        if active_domain is None:\n"
        "            return _original_apply_style(style)\n"
        "        return _original_apply_style(style, domain_profile=active_domain)\n"
        "    fs = float(_font_size) if _font_size is not None else 16.0\n"
        "    if _axes_linewidth is not None:\n"
        "        axes_lw = float(_axes_linewidth)\n"
        "    elif _font_size is not None and fs <= 13.0:\n"
        "        axes_lw = 1.0\n"
        "    else:\n"
        "        axes_lw = 2.5\n"
        "    if _line_width is not None:\n"
        "        line_w = float(_line_width)\n"
        "    elif _font_size is not None and fs <= 13.0:\n"
        "        line_w = 1.6\n"
        "    else:\n"
        "        line_w = 2.4\n"
        "    target_style = _FigureStyle(font_size=fs, axes_linewidth=axes_lw, line_width=line_w)\n"
        "    if active_domain is None:\n"
        "        return _original_apply_style(target_style)\n"
        "    return _original_apply_style(\n"
        "        target_style,\n"
        "        domain_profile=active_domain,\n"
        "    )\n\n"
        "def _save_medium(fig, output, dpi, *, formats=None):\n"
        "    current_width, current_height = map(float, fig.get_size_inches())\n"
        "    width = _width_in\n"
        "    height = _height_in\n"
        "    if width is not None or height is not None:\n"
        "        aspect = current_width / current_height if current_height > 0 else 1.5\n"
        "        if width is None:\n"
        "            width = float(height) * aspect\n"
        "        if height is None:\n"
        "            height = float(width) / aspect\n"
        "        fig.set_size_inches(float(width), float(height), forward=True)\n"
        "    if _font_size is not None and float(_font_size) > 16.0:\n"
        "        scale = float(_font_size) / 16.0\n"
        "        for artist in fig.findobj(match=Text):\n"
        "            size = float(artist.get_fontsize())\n"
        "            if size < float(_font_size):\n"
        "                artist.set_fontsize(size * scale)\n"
        "    fig.tight_layout(pad=1.2)\n"
        "    target_formats = formats if formats is not None else _formats\n"
        "    if target_formats:\n"
        "        return [str(path) for path in _finalize_figure(\n"
        "            fig, output, formats=target_formats, dpi=dpi, close=True, transparent=_transparent\n"
        "        )]\n"
        "    return [str(path) for path in _finalize_figure(\n"
        "        fig, output, dpi=dpi, close=True, transparent=_transparent\n"
        "    )]\n\n"
        f"_render_options = {extra!r}\n"
        "if _stats is not None:\n"
        "    _render_options = {**_render_options, 'stats': _stats}\n"
        "_tp.apply_publication_style = _apply_medium_style\n"
        "_tp._save = _save_medium\n"
        "try:\n"
        f"    _tp.render_template({str(template_id)!r}, {str(data)!r}, {str(output)!r}, "
        f"delimiter={str(delimiter)!r}, dpi={dpi}, options=_render_options)\n"
        "except (ValueError, KeyError, FileNotFoundError) as _exc:\n"
        "    raise SystemExit(f'scifig render error: {_exc}')\n"
        "finally:\n"
        "    _tp.apply_publication_style = _original_apply_style\n"
        "    _tp._save = _original_save\n",
        encoding="utf-8",
    )

    analysis = {"domain_profile": domain_literal} if domain_literal is not None else None
    return adapter_plan(
        renderer_id="matplotlib",
        figure_type=str(spec["figure_type"]),
        output_path=output,
        command=[sys.executable, str(script)],
        generated_files=[script],
        dependencies=[],
        notes=[
            "Core template render; no external scientific renderer dependency.",
            "Medium-specific canvas, typography, and transparency are applied at render time without changing scientific data/options.",
        ],
        analysis=analysis,
    )
