"""Specialized renderer adapter registry."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from .base import dependency_findings, execute_adapter_plan, write_adapter_plan
from . import (
    complexheatmap,
    complexupset,
    consort_r,
    drawio_vector,
    fignimble,
    forestplot_r,
    forestploter_r,
    ggalluvial_r,
    ggplot2_r,
    ggraph_r,
    ggsurvfit_r,
    ggtree_r,
    gt_table_r,
    maftools,
    manimble_slides,
    matplotlib_template,
    nf_metro,
    plotgardener_r,
    pycirclize,
    pygenometracks,
    shapviz_r,
    svg_compose,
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
    "ggplot2-r": ggplot2_r.plan,
    "consort-r": consort_r.plan,
    "ggalluvial-r": ggalluvial_r.plan,
    "ggsurvfit-r": ggsurvfit_r.plan,
    "forestploter-r": forestploter_r.plan,
    "ggraph-r": ggraph_r.plan,
    "shapviz-r": shapviz_r.plan,
    "ggtree-r": ggtree_r.plan,
    "plotgardener-r": plotgardener_r.plan,
    "gt-table-r": gt_table_r.plan,
    "nf-metro": nf_metro.plan,
    "svg-compose": svg_compose.plan,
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
