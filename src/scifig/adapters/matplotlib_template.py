"""Plan executable scripts for core Matplotlib templates."""

from __future__ import annotations

import json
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
    output = Path(spec["output"]["path"])
    dpi = int(spec["output"].get("dpi") or 300)
    delimiter = options.get("delimiter", "\t")
    extra = {key: value for key, value in options.items() if key not in {"template_id", "delimiter"}}
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    script = root / "render_matplotlib_template.py"
    script.write_text(
        "from scifig.template_plots import render_template\n"
        f"render_template({json.dumps(str(template_id))}, {json.dumps(str(data))}, {json.dumps(str(output))}, "
        f"delimiter={json.dumps(str(delimiter))}, dpi={dpi}, options={json.dumps(extra)})\n",
        encoding="utf-8",
    )
    return adapter_plan(
        renderer_id="matplotlib",
        figure_type=str(spec["figure_type"]),
        output_path=output,
        command=["python", str(script)],
        generated_files=[script],
        dependencies=[],
        notes=["Core template render; no external scientific renderer dependency."],
    )
