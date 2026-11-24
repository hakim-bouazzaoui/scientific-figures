"""Plan executable scripts for core Matplotlib templates."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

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
    delimiter = options.get("delimiter", "\t")
    font_size = options.get("font_size")
    transparent = bool(options.get("transparent", False))
    extra = {
        key: value
        for key, value in options.items()
        if key
        not in {
            "template_id",
            "delimiter",
            "font_size",
            "transparent",
            "medium_profile",
        }
    }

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
        "_original_apply_style = _tp.apply_publication_style\n"
        "_original_save = _tp._save\n\n"
        "def _apply_medium_style(style=None):\n"
        "    if _font_size is None:\n"
        "        return _original_apply_style(style)\n"
        "    return _original_apply_style(_FigureStyle(font_size=_font_size))\n\n"
        "def _save_medium(fig, output, dpi):\n"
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
        "    if _font_size is not None:\n"
        "        scale = float(_font_size) / 16.0\n"
        "        for artist in fig.findobj(match=Text):\n"
        "            size = float(artist.get_fontsize())\n"
        "            if size < float(_font_size):\n"
        "                artist.set_fontsize(size * scale)\n"
        "    fig.tight_layout(pad=1.2)\n"
        "    return [str(path) for path in _finalize_figure(\n"
        "        fig, output, dpi=dpi, close=True, transparent=_transparent\n"
        "    )]\n\n"
        "_tp.apply_publication_style = _apply_medium_style\n"
        "_tp._save = _save_medium\n"
        "try:\n"
        f"    _tp.render_template({str(template_id)!r}, {str(data)!r}, {str(output)!r}, "
        f"delimiter={str(delimiter)!r}, dpi={dpi}, options={extra!r})\n"
        "finally:\n"
        "    _tp.apply_publication_style = _original_apply_style\n"
        "    _tp._save = _original_save\n",
        encoding="utf-8",
    )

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
    )
