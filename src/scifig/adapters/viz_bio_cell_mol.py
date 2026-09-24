"""Generate a provider-neutral handoff for the external viz-bio-cell-mol workflow."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .base import adapter_plan


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    options = spec.get("options") or {}
    inputs = spec.get("inputs") or {}
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    handoff_path = out_root / "viz-bio-cell-mol-handoff.yaml"
    classification = options.get("classification") or {}
    handoff = {
        "schema_version": 1,
        "target_repository": "hakim-bouazzaoui/viz-bio-cell-mol",
        "figure_type": spec["figure_type"],
        "scientific_goal": options.get("scientific_goal") or options.get("scene_goal"),
        "privacy": {
            "identifiable_patient_data_allowed": False,
            "note": "Keep this workflow isolated from identifiable patient data.",
        },
        "classification": {
            "DATA": classification.get("DATA", []),
            "MODEL": classification.get("MODEL", []),
            "ILLUSTRATION": classification.get("ILLUSTRATION", []),
        },
        "inputs": inputs,
        "output": spec["output"],
        "notes": spec.get("notes", []),
        "workflow": [
            "Validate scientific content before scene construction.",
            "Use Blender/Molecular Nodes/CellBlender only as appropriate to the declared content class.",
            "Keep DATA, MODEL, and ILLUSTRATION visually and procedurally distinguishable.",
            "Export static and/or animation derivatives from the validated scene.",
        ],
    }
    handoff_path.write_text(yaml.safe_dump(handoff, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return adapter_plan(
        renderer_id="blender-biomedical",
        figure_type=str(spec["figure_type"]),
        output_path=spec["output"]["path"],
        command=None,
        generated_files=[handoff_path],
        dependencies=[],
        notes=["Handoff-only adapter: execute in the external viz-bio-cell-mol project, not inside scientific-figures."],
    )
