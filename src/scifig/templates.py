"""Reusable scientific-figure template catalog and scaffolding."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from .contract import new_contract, save_contract
from .resource_loader import resource_json
from .render_spec import save_render_spec


def load_template_catalog() -> dict[str, Any]:
    payload = resource_json("template_catalog.json")
    if payload.get("schema_version") != 1 or not isinstance(payload.get("templates"), list):
        raise ValueError("unsupported template catalog")
    return payload


def list_templates(*, category: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    items = load_template_catalog()["templates"]
    if category:
        items = [item for item in items if item.get("category") == category]
    if status:
        items = [item for item in items if item.get("status") == status]
    return [deepcopy(item) for item in items]


def get_template(template_id: str) -> dict[str, Any]:
    matches = [item for item in load_template_catalog()["templates"] if item.get("id") == template_id]
    if len(matches) != 1:
        raise KeyError(f"unknown or ambiguous template: {template_id}")
    return deepcopy(matches[0])


def _placeholder_inputs(template: dict[str, Any], data: str | None) -> dict[str, Any]:
    renderer = template["renderer_id"]
    tid = template["id"]
    if renderer == "matplotlib":
        return {"data": data or "REPLACE_WITH_DATA.tsv"}
    if tid in {"heatmap", "multiomics-heatmap", "oncoprint"}:
        return {"matrix": data or "REPLACE_WITH_MATRIX.tsv"}
    if renderer == "drawio-vector":
        return {
            "nodes": data or "REPLACE_WITH_NODES.tsv",
            "edges": "REPLACE_WITH_EDGES.tsv",
        }
    if tid == "genomic-tracks":
        return {
            "tracks": [
                {
                    "section": "genes",
                    "file": data or "REPLACE_WITH_TRACK_FILE",
                    "title": "Genes",
                }
            ]
        }
    if tid == "circos-sv":
        return {
            "sectors": data or "REPLACE_WITH_SECTORS.tsv",
            "links": "REPLACE_WITH_LINKS.tsv",
        }
    if tid == "upset":
        return {"data": data or "REPLACE_WITH_DATA.tsv"}
    if tid.startswith("maf-"):
        return {"maf": data or "REPLACE_WITH_COHORT.maf"}
    if renderer == "fignimble":
        return {"figure": data or "fig.py"}
    return {"data": data or "REPLACE_WITH_DATA"}


def _default_options(template: dict[str, Any]) -> dict[str, Any]:
    tid = template["id"]
    renderer = template["renderer_id"]
    if renderer == "matplotlib":
        return {"template_id": tid, "delimiter": "\t"}
    if renderer == "fignimble":
        return {"strict_preflight": False}
    if tid == "genomic-tracks":
        return {"region": "REPLACE_WITH_chr:start-end"}
    if tid == "upset":
        return {"sets": ["SET_A", "SET_B"]}
    if tid == "oncoprint":
        return {
            "alteration_colors": {
                "SNV": "#0F4D92",
                "AMP": "#B64342",
                "DEL": "#3775BA",
            }
        }
    if tid.startswith("maf-"):
        return {"args": {}}
    if renderer == "drawio-vector":
        return {
            "delimiter": "\t",
            "orientation": "vertical" if tid == "cohort-flow" else "horizontal",
        }
    return {}


def _write_fignimble_scaffold(root: Path, figure_id: str) -> tuple[Path, list[Path]]:
    panels_dir = root / "panels"
    panels_dir.mkdir(parents=True, exist_ok=True)
    panel_a = panels_dir / "panel_a.py"
    panel_b = panels_dir / "panel_b.py"
    fig_py = root / "fig.py"

    panel_a.write_text(
        '"""Panel A scaffold — replace synthetic series with verified analysis outputs."""\n\n'
        "def draw(fig):\n"
        "    ax = fig.add_subplot()\n"
        "    x = [0, 1, 2, 3, 4]\n"
        "    ax.plot(x, [0.15, 0.35, 0.62, 0.78, 0.91], marker='o', label='Cohort A')\n"
        "    ax.plot(x, [0.10, 0.24, 0.41, 0.56, 0.69], marker='s', label='Cohort B')\n"
        "    ax.set(xlabel='Synthetic timepoint', ylabel='Synthetic metric')\n"
        "    ax.legend()\n",
        encoding="utf-8",
    )
    panel_b.write_text(
        '"""Panel B scaffold — replace synthetic summary with verified analysis outputs."""\n\n'
        "def draw(fig):\n"
        "    ax = fig.add_subplot()\n"
        "    groups = ['Ctrl', 'Arm 1', 'Arm 2']\n"
        "    values = [0.42, 0.68, 0.84]\n"
        "    ax.bar(groups, values)\n"
        "    ax.set(ylabel='Synthetic score')\n",
        encoding="utf-8",
    )
    fig_py.write_text(
        f'"""Double-column (180 mm) Fignimble multipanel scaffold for {figure_id}."""\n\n'
        "from fignimble import Figure, Labels, Panel, Row, Style\n\n"
        "fig = Figure(\n"
        "    width=180,\n"
        "    height=90,\n"
        "    style=Style(\n"
        '        font="DejaVu Sans",\n'
        "        size=8,\n"
        "        linewidth=0.8,\n"
        '        labels=Labels(format="{})"),\n'
        "    ),\n"
        ")\n"
        "fig.layout(\n"
        "    Row(\n"
        '        Panel("panels/panel_a.py"),\n'
        '        Panel("panels/panel_b.py"),\n'
        "    ),\n"
        "    x=5,\n"
        "    y=6,\n"
        "    w=170,\n"
        "    h=78,\n"
        "    gap=8,\n"
        ")\n",
        encoding="utf-8",
    )
    return fig_py, [panel_a, panel_b]


def init_template(
    template_id: str,
    figure_id: str,
    out_dir: str | Path,
    *,
    purpose: str = "manuscript",
    claim: str = "REPLACE_WITH_MAIN_SCIENTIFIC_CLAIM",
    results_question: str | None = None,
    data: str | None = None,
) -> dict[str, Any]:
    template = get_template(template_id)
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    defaults = template.get("default_output") or {}
    renderer = template["renderer_id"]
    output_path = root / ("diagram.drawio" if renderer == "drawio-vector" else "output.pdf")

    if renderer == "matplotlib":
        contract_outputs = ["pdf", "svg", "png"]
    elif renderer == "drawio-vector":
        contract_outputs = ["drawio", "svg"]
    else:
        contract_outputs = ["pdf"]

    contract = new_contract(
        figure_id,
        purpose=purpose,
        claim=claim,
        outputs=contract_outputs,
        figure_type=template["figure_type"],
        qc_level="draft",
    )
    if results_question:
        contract["claim"]["results_question"] = results_question
    contract["renderer"]["preferred"] = renderer
    contract["renderer"]["selected"] = renderer
    contract["renderer"]["selection_reason"] = f"template {template_id} default renderer"
    contract.setdefault("provenance", {})["template_id"] = template_id
    contract_path = save_contract(contract, root / "contract.yaml")

    inputs = _placeholder_inputs(template, data)
    extra_result: dict[str, Any] = {}
    if renderer == "fignimble":
        fig_py, panel_paths = _write_fignimble_scaffold(root, figure_id)
        inputs = {"figure": str(fig_py)}
        extra_result["figure"] = str(fig_py)
        extra_result["panels"] = [str(p) for p in panel_paths]

    render_spec = {
        "schema_version": 1,
        "renderer_id": renderer,
        "figure_type": template["figure_type"],
        "inputs": inputs,
        "output": {
            "path": str(output_path),
            "width_in": defaults.get("width_in"),
            "height_in": defaults.get("height_in"),
            "dpi": defaults.get("dpi", 300),
        },
        "options": _default_options(template),
        "provenance": {"template_id": template_id},
        "notes": [
            "Template values are scaffolding only; verify scientific variables, exclusions, transformations, labels and statistics before rendering."
        ],
    }
    render_path = save_render_spec(render_spec, root / "render.yaml")

    metadata_path = root / "template.json"
    metadata_path.write_text(
        json.dumps(
            {"schema_version": 1, "template": template, "figure_id": figure_id},
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    required = template.get("required_columns") or template.get("required_input") or []
    optional = template.get("optional_columns") or template.get("optional_input") or []
    readme = root / "README.md"
    readme.write_text(
        f"# {figure_id}: {template_id}\n\n{template['description']}\n\n"
        f"- Category: `{template['category']}`\n"
        f"- Renderer: `{renderer}`\n"
        f"- Status: `{template['status']}`\n"
        f"- Required input/columns: `{required}`\n"
        f"- Optional input/columns: `{optional}`\n\n"
        "Edit `contract.yaml` and `render.yaml` before rendering. Placeholders beginning with `REPLACE_WITH_` are intentionally invalid until resolved.\n",
        encoding="utf-8",
    )
    return {
        "template_id": template_id,
        "contract": str(contract_path),
        "render_spec": str(render_path),
        "metadata": str(metadata_path),
        "readme": str(readme),
        **extra_result,
    }
