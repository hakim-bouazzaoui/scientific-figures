"""Derive medium-specific contracts/render specs without changing scientific content."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from .contract import load_contract, save_contract
from .fignimble_resize import write_resized_source
from .render_spec import load_render_spec, save_render_spec
from .resource_loader import resource_yaml


def _profile(purpose: str) -> dict[str, Any]:
    if purpose not in {"manuscript", "slides", "poster", "web"}:
        raise ValueError(f"unsupported derivative purpose: {purpose}")
    return resource_yaml(f"medium/{purpose}.yaml")


def _resolve_fignimble_source(raw: str | Path, render_spec_path: str | Path) -> Path:
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate
    relative_to_spec = Path(render_spec_path).resolve().parent / candidate
    if relative_to_spec.is_file():
        return relative_to_spec.resolve()
    return candidate.resolve()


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
    options = spec.setdefault("options", {})
    extra_result: dict[str, str] = {}

    is_fignimble = spec.get("renderer_id") == "fignimble"
    fignimble_resized = False
    if is_fignimble:
        inputs = spec.setdefault("inputs", {})
        source_key = "figure" if inputs.get("figure") else ("script" if inputs.get("script") else None)
        if source_key:
            source_path = _resolve_fignimble_source(inputs[source_key], render_spec_path)
            target_width_in = width_in if width_in is not None else (10.5 if purpose == "slides" else None)
            max_height_in = height_in if height_in is not None else (5.8 if purpose == "slides" else None)
            dimensions_requested = target_width_in is not None or max_height_in is not None
            if source_path.is_file() and dimensions_requested:
                target_width_mm = float(target_width_in) * 25.4 if target_width_in is not None else 1e6
                max_height_mm = float(max_height_in) * 25.4 if max_height_in is not None else None
                derived_script = root / f"{source_path.stem}_{purpose}.py"
                try:
                    resize_report = write_resized_source(
                        source_path,
                        derived_script,
                        target_width_mm,
                        max_height_mm,
                        allow_different_dir=True,
                    )
                except ValueError as exc:
                    inputs[source_key] = str(source_path)
                    spec.setdefault("notes", []).append(
                        f"manual_review: automatic Fignimble AST resize skipped ({exc}); "
                        "revise figure source geometry manually before rendering at target dimensions."
                    )
                    spec.setdefault("provenance", {})["manual_review"] = {
                        "required": True,
                        "reason": str(exc),
                    }
                    provenance["manual_review"] = str(exc)
                    extra_result["manual_review"] = str(exc)
                else:
                    inputs[source_key] = str(derived_script)
                    options.setdefault("project_dir", str(source_path.parent.resolve()))
                    derived_w_mm, derived_h_mm = resize_report["derived_mm"]
                    output["width_in"] = round(derived_w_mm / 25.4, 6)
                    output["height_in"] = round(derived_h_mm / 25.4, 6)
                    spec.setdefault("provenance", {})["resized_from"] = str(source_path)
                    spec["provenance"]["resize_scale"] = resize_report["scale"]
                    extra_result["resized_source"] = str(derived_script)
                    fignimble_resized = True
            elif source_path.is_file():
                inputs[source_key] = str(source_path)

    if not fignimble_resized:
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

    options["medium_profile"] = profile.get("profile_id")
    if style.get("domain_profile") and "domain_profile" not in options:
        options["domain_profile"] = str(style["domain_profile"])
    typography = profile.get("typography") or {}
    if purpose == "slides" and typography.get("base_pt_hint"):
        options["font_size"] = float(typography["base_pt_hint"])
    elif purpose == "web":
        options["font_size"] = float(typography.get("base_pt_hint") or 14.0)
    if purpose == "slides":
        output.pop("formats", None)
        options.pop("formats", None)
        output["path"] = str(root / "figure.svg")
        options["transparent"] = True
    elif purpose == "web":
        output.pop("formats", None)
        options.pop("formats", None)
        output["path"] = str(root / "figure.svg")
    else:
        output["path"] = str(root / "figure.pdf")
    derived_contract = save_contract(contract, root / "contract.yaml")
    derived_spec = save_render_spec(spec, root / "render.yaml")
    return {
        "contract": str(derived_contract),
        "render_spec": str(derived_spec),
        "purpose": purpose,
        **extra_result,
    }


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
    svg_spec["output"].pop("formats", None)
    svg_spec.get("options", {}).pop("formats", None)
    svg_spec["output"]["path"] = str(root / "figure.svg")
    svg_path = save_render_spec(svg_spec, root / "render-svg.yaml")
    png_spec = deepcopy(spec)
    png_spec["output"].pop("formats", None)
    png_spec.get("options", {}).pop("formats", None)
    png_spec["output"]["path"] = str(root / "figure.png")
    png_spec["output"]["dpi"] = int((resource_yaml("medium/slides.yaml").get("export") or {}).get("raster_dpi_default", 200))
    png_path = save_render_spec(png_spec, root / "render-png.yaml")
    result = {
        "contract": base["contract"],
        "svg_render_spec": str(svg_path),
        "png_render_spec": str(png_path),
        "purpose": "slides/powerpoint",
    }
    for key in ("resized_source", "manual_review"):
        if key in base:
            result[key] = base[key]
    return result
