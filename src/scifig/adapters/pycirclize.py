"""Plan executable pyCirclize render scripts for common circular figures."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from .base import adapter_plan


def _output(spec: dict[str, Any]) -> tuple[Path, float, float, int]:
    output = spec["output"]
    return (
        Path(output["path"]),
        float(output.get("width_in") or 7.0),
        float(output.get("height_in") or output.get("width_in") or 7.0),
        int(output.get("dpi") or 300),
    )


def _chord_script(spec: dict[str, Any], script: Path) -> None:
    inputs = spec.get("inputs") or {}
    matrix = inputs.get("matrix")
    if not matrix:
        raise ValueError("pycirclize chord render requires inputs.matrix")
    options = spec.get("options") or {}
    output, width, height, dpi = _output(spec)
    sep = options.get("delimiter", "\t")
    cmap = options.get("cmap", "tab20")
    space = float(options.get("space", 2.0))
    label_size = float(options.get("label_size", 9.0))
    text = f'''from pathlib import Path\nimport pandas as pd\nfrom pycirclize import Circos\n\nMATRIX = Path({json.dumps(str(matrix))})\nOUTPUT = Path({json.dumps(str(output))})\nOUTPUT.parent.mkdir(parents=True, exist_ok=True)\ndf = pd.read_csv(MATRIX, sep={json.dumps(str(sep))}, index_col=0)\ncircos = Circos.chord_diagram(df, space={space}, cmap={json.dumps(str(cmap))}, label_kws={{"size": {label_size}}})\nfig = circos.plotfig()\nfig.set_size_inches({width}, {height})\nfig.savefig(OUTPUT, dpi={dpi}, bbox_inches=None, facecolor="white")\n'''
    script.write_text(text, encoding="utf-8")


def _circular_links_script(spec: dict[str, Any], script: Path) -> None:
    inputs = spec.get("inputs") or {}
    sectors = inputs.get("sectors")
    if not sectors:
        raise ValueError("pycirclize circular-genome/circos render requires inputs.sectors")
    links = inputs.get("links")
    options = spec.get("options") or {}
    output, width, height, dpi = _output(spec)
    sep = options.get("delimiter", "\t")
    link_color = options.get("link_color", "#767676")
    sector_space = float(options.get("space", 2.0))
    show_axis = bool(options.get("show_axis", True))
    text = f'''from pathlib import Path\nimport pandas as pd\nfrom pycirclize import Circos\n\nSECTORS = Path({json.dumps(str(sectors))})\nLINKS = {json.dumps(str(links)) if links else 'None'}\nOUTPUT = Path({json.dumps(str(output))})\nOUTPUT.parent.mkdir(parents=True, exist_ok=True)\nsector_df = pd.read_csv(SECTORS, sep={json.dumps(str(sep))})\nrequired = {{"sector", "size"}}\nmissing = required - set(sector_df.columns)\nif missing:\n    raise ValueError(f"sector table missing columns: {{sorted(missing)}}")\nsector_map = {{str(row.sector): float(row.size) for row in sector_df.itertuples(index=False)}}\ncircos = Circos(sector_map, space={sector_space})\nfor sector in circos.sectors:\n    sector.text(sector.name, r=108, size=9)\n    if {show_axis!r}:\n        track = sector.add_track((96, 100))\n        track.axis(fc="#FFFFFF", ec="#4D4D4D", lw=0.8)\nif LINKS:\n    link_df = pd.read_csv(LINKS, sep={json.dumps(str(sep))})\n    required_link = {{"sector1", "start1", "end1", "sector2", "start2", "end2"}}\n    missing = required_link - set(link_df.columns)\n    if missing:\n        raise ValueError(f"link table missing columns: {{sorted(missing)}}")\n    for row in link_df.itertuples(index=False):\n        color = getattr(row, "color", {json.dumps(str(link_color))})\n        circos.link((str(row.sector1), float(row.start1), float(row.end1)),\n                    (str(row.sector2), float(row.start2), float(row.end2)),\n                    color=color, alpha=0.65)\nfig = circos.plotfig()\nfig.set_size_inches({width}, {height})\nfig.savefig(OUTPUT, dpi={dpi}, bbox_inches=None, facecolor="white")\n'''
    script.write_text(text, encoding="utf-8")


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    figure_type = str(spec["figure_type"])
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    script = out_root / "render_pycirclize.py"
    if figure_type == "chord":
        _chord_script(spec, script)
    elif figure_type in {"circos", "circular-genome"}:
        _circular_links_script(spec, script)
    else:
        raise NotImplementedError(
            f"pyCirclize adapter currently supports chord/circos/circular-genome, not {figure_type!r}"
        )
    output = Path(spec["output"]["path"])
    return adapter_plan(
        renderer_id="pycirclize",
        figure_type=figure_type,
        output_path=output,
        command=[sys.executable, str(script)],
        generated_files=[script],
        dependencies=[
            {"kind": "python-module", "name": "pycirclize"},
            {"kind": "python-module", "name": "pandas"},
        ],
        notes=["Generated script is editable; planning does not install or execute pyCirclize."],
    )
