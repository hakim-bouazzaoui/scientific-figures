"""Derive medium-specific contracts/render specs without changing scientific content."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from .contract import load_contract, save_contract
from .render_spec import load_render_spec, save_render_spec
from .resource_loader import resource_yaml


def _profile(purpose: str) -> dict[str, Any]:
    if purpose not in {"manuscript", "slides", "poster", "web"}:
        raise ValueError(f"unsupported derivative purpose: {purpose}")
    return resource_yaml(f"medium/{purpose}.yaml")


def derive_medium(
    contract_path: str | Path,
    render_spec_path: str | Path,
    out_dir: str | Path,
    *,
    purpose: str,
    width_in: float | None = None,
    height_in: float | None = None,
) -> dict[str, str]:
    contract = deepcopy(load_contract(contract_path))
    spec = deepcopy(load_render_spec(render_spec_path))
    profile = _profile(purpose)
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    contract["purpose"] = purpose
    style = contract.setdefault("style", {})
    style["medium_profile"] = profile.get("profile_id")
    provenance = contract.setdefault("provenance", {})
    provenance["derived_from_contract"] = str(contract_path)
    provenance["derivative_policy"] = "same scientific content; medium-specific presentation"
    output = spec.setdefault("output", {})
    original_width = float(output.get("width_in") or 6.0)
    original_height = float(output.get("height_in") or 4.0)
    aspect = original_width / original_height if original_height > 0 else 1.5
    if width_in is None and purpose == "slides":
        width_in = 10.5
    if height_in is None and width_in is not None:
        height_in = width_in / aspect
    if height_in is not None and purpose == "slides" and height_in > 5.8:
        height_in = 5.8
        width_in = height_in * aspect
    if width_in is not None:
        output["width_in"] = float(width_in)
    if height_in is not None:
        output["height_in"] = float(height_in)
    options = spec.setdefault("options", {})
    options["medium_profile"] = profile.get("profile_id")
    typography = profile.get("typography") or {}
    if purpose == "slides" and typography.get("base_pt_hint"):
        options["font_size"] = float(typography["base_pt_hint"])
    elif purpose == "web":
        options.setdefault("font_size", 14.0)
    if purpose == "slides":
        output["path"] = str(root / "figure.svg")
        options["transparent"] = True
    elif purpose == "web":
        output["path"] = str(root / "figure.svg")
    else:
        output["path"] = str(root / "figure.pdf")
    derived_contract = save_contract(contract, root / "contract.yaml")
    derived_spec = save_render_spec(spec, root / "render.yaml")
    return {"contract": str(derived_contract), "render_spec": str(derived_spec), "purpose": purpose}


def derive_powerpoint_bundle(
    contract_path: str | Path,
    render_spec_path: str | Path,
    out_dir: str | Path,
    *,
    width_in: float = 10.5,
) -> dict[str, str]:
    """Create SVG and transparent-PNG slide derivatives from one scientific spec."""
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    base = derive_medium(contract_path, render_spec_path, root, purpose="slides", width_in=width_in)
    spec = load_render_spec(base["render_spec"])
    options = spec.setdefault("options", {})
    options["transparent"] = True
    svg_spec = deepcopy(spec)
    svg_spec["output"]["path"] = str(root / "figure.svg")
    svg_path = save_render_spec(svg_spec, root / "render-svg.yaml")
    png_spec = deepcopy(spec)
    png_spec["output"]["path"] = str(root / "figure.png")
    png_spec["output"]["dpi"] = int((resource_yaml("medium/slides.yaml").get("export") or {}).get("raster_dpi_default", 200))
    png_path = save_render_spec(png_spec, root / "render-png.yaml")
    return {"contract": base["contract"], "svg_render_spec": str(svg_path), "png_render_spec": str(png_path), "purpose": "slides/powerpoint"}
