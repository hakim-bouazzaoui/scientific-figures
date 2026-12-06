"""Adapter hooking ``scifig.compose`` pure-vector multi-backend composition into ``scifig render``."""

from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any

import yaml

from ..compose.spec import load_compose_spec, validate_compose_spec
from .base import adapter_plan


def _rebase_path(raw: Any, base_dir: Path, *, only_if_file: bool = False) -> Any:
    if not isinstance(raw, str) or not raw.strip():
        return raw
    p = Path(raw)
    if p.is_absolute():
        return raw
    candidate = (base_dir / p).resolve()
    if only_if_file and not (
        candidate.exists()
        or "/" in raw
        or "\\" in raw
        or p.suffix.lower() in {".yaml", ".yml", ".json"}
    ):
        return raw
    return str(candidate)


def _rebase_compose_spec_paths(payload: dict[str, Any], base_dir: Path) -> dict[str, Any]:
    """Resolve relative filesystem paths in an external compose.yaml against base_dir."""
    rebased = copy.deepcopy(payload)
    if "assets_dir" in rebased:
        rebased["assets_dir"] = _rebase_path(rebased["assets_dir"], base_dir)
    if isinstance(rebased.get("palette"), str):
        rebased["palette"] = _rebase_path(rebased["palette"], base_dir, only_if_file=True)
    if isinstance(rebased.get("journal"), str):
        rebased["journal"] = _rebase_path(rebased["journal"], base_dir, only_if_file=True)

    for panel in rebased.get("panels") or []:
        if not isinstance(panel, dict):
            continue
        for key in ("svg", "source", "script", "theme", "anchors"):
            if key in panel:
                panel[key] = _rebase_path(panel[key], base_dir)
        for overlay in panel.get("overlays") or []:
            if not isinstance(overlay, dict):
                continue
            anchor = overlay.get("anchor")
            if isinstance(anchor, dict) and isinstance(anchor.get("manifest"), str):
                anchor["manifest"] = _rebase_path(anchor["manifest"], base_dir)
    return rebased


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate a validated compose.yaml plan executed via ``python -m scifig.compose.cli``."""
    figure_type = str(spec["figure_type"])
    inputs = spec.get("inputs") or {}
    options = spec.get("options") or {}
    output_cfg = spec.get("output") or {}

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    output_path = Path(output_cfg["path"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    stem = output_path.stem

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

    compose_spec_in = inputs.get("compose_spec") or inputs.get("spec")
    if compose_spec_in:
        spec_path = Path(str(compose_spec_in)).resolve()
        compose_payload = _rebase_compose_spec_paths(
            load_compose_spec(spec_path),
            spec_path.parent,
        )
    else:
        panels = options.get("panels")
        if not isinstance(panels, list) or not panels:
            raise ValueError("svg-compose render requires inputs.compose_spec or non-empty options.panels")
        layout = dict(options.get("layout") or {})
        layout.setdefault("mode", "vertical_stack")
        layout.setdefault("width_mm", width_mm)
        layout.setdefault("gap_mm", float(options.get("gap_mm", 6.0)))
        layout.setdefault("margin_mm", list(options.get("margin_mm", [3.0, 3.0, 3.0, 3.0])))

        compose_payload = {
            "schema_version": 1,
            "figure_id": str(options.get("figure_id") or stem),
            "purpose": str(options.get("purpose", "manuscript")),
            "layout": layout,
            "panels": panels,
            "export": {
                "formats": formats,
                "dpi": dpi,
                "export_modules": bool(options.get("export_modules", True)),
                "strict_qc": bool(options.get("strict_qc", False)),
                "editorial_qc": bool(options.get("editorial_qc", False)),
                "check_parity": bool(options.get("check_parity", False)),
            },
        }
        if options.get("domain_profile") is not None:
            compose_payload["domain_profile"] = options["domain_profile"]
        if options.get("palette") is not None:
            compose_payload["palette"] = options["palette"]
        if options.get("journal") is not None:
            compose_payload["journal"] = options["journal"]
        compose_payload = validate_compose_spec(compose_payload)

    compose_yaml_path = out_root / "compose.yaml"
    compose_yaml_path.write_text(
        yaml.safe_dump(compose_payload, sort_keys=False),
        encoding="utf-8",
    )

    cmd = [
        sys.executable,
        "-m",
        "scifig.compose.cli",
        "build",
        str(compose_yaml_path),
        "--out-dir",
        str(output_path.parent),
        "--stem",
        stem,
        "--dpi",
        str(dpi),
    ]
    for fmt in formats:
        cmd.extend(["--format", fmt])
    if not bool(options.get("export_modules", True)):
        cmd.append("--no-modules")
    if options.get("strict_qc"):
        cmd.append("--strict-qc")
    elif options.get("run_qc"):
        cmd.append("--qc")
    if options.get("editorial_qc"):
        cmd.append("--editorial-qc")
    if options.get("check_parity"):
        cmd.append("--check-parity")

    return adapter_plan(
        renderer_id="svg-compose",
        figure_type=figure_type,
        output_path=output_path,
        command=cmd,
        generated_files=[compose_yaml_path],
        dependencies=[
            {"kind": "python-module", "name": "scifig.compose"},
        ],
        notes=[
            "Composes heterogeneous pure-vector SVG panels (R svglite, nf-metro, Matplotlib, 2D icons) via scifig.compose.",
        ],
    )
