"""Specialized renderer adapter registry."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from .base import dependency_findings, execute_adapter_plan, write_adapter_plan
from . import (
    complexheatmap,
    complexupset,
    drawio_vector,
    forestplot_r,
    fignimble,
    maftools,
    matplotlib_template,
    manimble_slides,
    pycirclize,
    pygenometracks,
    viz_bio_cell_mol,
)

Planner = Callable[[dict[str, Any], str | Path], dict[str, Any]]

PLANNERS: dict[str, Planner] = {
    "matplotlib": matplotlib_template.plan,
    "fignimble": fignimble.plan,
    "manimble": manimble_slides.plan,
    "pycirclize": pycirclize.plan,
    "pygenometracks": pygenometracks.plan,
    "complexheatmap": complexheatmap.plan,
    "maftools": maftools.plan,
    "complexupset": complexupset.plan,
    "forestplot-r": forestplot_r.plan,
    "drawio-vector": drawio_vector.plan,
    "blender-biomedical": viz_bio_cell_mol.plan,
}


def plan_adapter(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    renderer_id = str(spec.get("renderer_id"))
    try:
        planner = PLANNERS[renderer_id]
    except KeyError as exc:
        raise KeyError(f"No executable/planning adapter registered for {renderer_id!r}") from exc
    plan = planner(spec, out_dir)
    plan["dependency_findings"] = dependency_findings(plan)
    return plan


__all__ = [
    "PLANNERS",
    "dependency_findings",
    "execute_adapter_plan",
    "plan_adapter",
    "write_adapter_plan",
]
