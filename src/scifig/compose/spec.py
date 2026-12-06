"""Schema validation and declarative compose.yaml orchestration for scifig.compose."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from ..resource_loader import resource_json
from .canvas import CompositeCanvas
from .export import export_composite_project


def _load_compose_schema() -> dict[str, Any]:
    return resource_json("compose-spec.schema.json")


def validate_compose_spec(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a compose specification dict against packaged ``compose-spec.schema.json``."""
    if not isinstance(spec, Mapping):
        raise ValueError("Compose spec must be a YAML/JSON mapping")
    payload = dict(spec)
    schema = _load_compose_schema()
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
    if errors:
        messages = []
        for err in errors:
            loc = ".".join(str(p) for p in err.path) or "<root>"
            messages.append(f"{loc}: {err.message}")
        raise ValueError("Invalid compose spec:\n" + "\n".join(messages))
    return payload


def load_compose_spec(path: str | Path) -> dict[str, Any]:
    """Load and schema-validate a ``compose.yaml`` (or JSON) specification file."""
    target = Path(path)
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise ValueError(f"Compose spec file must contain a mapping: {target}")
    return validate_compose_spec(raw)


def _resolve_optional_tokens(spec: Mapping[str, Any], base_dir: Path) -> Any:
    """Lazily resolve StyleTokens if scifig.tokens exists; otherwise return plain dict tokens."""
    raw_tokens = spec.get("tokens")
    if isinstance(raw_tokens, Mapping):
        return dict(raw_tokens)
    try:
        from ..tokens import resolve_style_tokens

        layout = spec.get("layout") if isinstance(spec.get("layout"), Mapping) else {}
        palette = spec.get("palette")
        if isinstance(palette, str):
            p = Path(palette)
            palette = str(p if p.is_absolute() else (base_dir / p))
        journal = spec.get("journal")
        return resolve_style_tokens(
            purpose=str(spec.get("purpose", "manuscript")),
            domain_profile=spec.get("domain_profile"),
            journal=journal if isinstance(journal, str) else None,
            journal_profile=journal if isinstance(journal, Mapping) else None,
            palette=palette,
            width_mm=layout.get("width_mm"),
        )
    except Exception:  # noqa: BLE001
        return {}


def _resolve_path(raw: str | Path, base_dir: Path) -> Path:
    p = Path(raw)
    if p.is_absolute() or p.exists():
        return p
    return base_dir / p


def build_canvas_from_spec(
    spec: Mapping[str, Any],
    *,
    base_dir: str | Path | None = None,
) -> CompositeCanvas:
    """Build a populated CompositeCanvas from a validated compose specification."""
    validated = validate_compose_spec(spec)
    root_dir = Path(base_dir) if base_dir is not None else Path(".")
    layout = validated.get("layout") or {}
    tokens = _resolve_optional_tokens(validated, root_dir)

    canvas = CompositeCanvas(
        width_mm=float(layout.get("width_mm", 170.0)),
        gap_mm=float(layout.get("gap_mm", 6.0)),
        margin_mm=layout.get("margin_mm", [3.0, 3.0, 3.0, 3.0]),
        mode=str(layout.get("mode", "vertical_stack")),
        background=layout.get("background", "#FFFFFF"),
        tokens=tokens,
        figure_id=str(validated["figure_id"]),
    )

    assets_dir = validated.get("assets_dir")
    resolved_assets = _resolve_path(assets_dir, root_dir) if assets_dir else (root_dir / ".scifig" / "assets")

    for panel_cfg in validated["panels"]:
        svg_raw = panel_cfg.get("svg") or panel_cfg.get("source")
        if not svg_raw:
            raise ValueError(f"Panel {panel_cfg['id']!r} requires 'svg' (or 'source') path")
        svg_path = _resolve_path(svg_raw, root_dir)
        anchors_raw = panel_cfg.get("anchors")
        anchors_path = _resolve_path(anchors_raw, root_dir) if anchors_raw else None

        canvas.add_panel(
            svg_path,
            backend=str(panel_cfg["backend"]),
            panel_id=str(panel_cfg["id"]),
            label=panel_cfg.get("label"),
            x_mm=panel_cfg.get("x_mm"),
            y_mm=panel_cfg.get("y_mm"),
            width_mm=panel_cfg.get("width_mm"),
            height_mm=panel_cfg.get("height_mm"),
            anchors_path=anchors_path,
            export_module=bool(panel_cfg.get("export_module", False)),
            module_name=panel_cfg.get("module_name"),
        )
        for overlay in panel_cfg.get("overlays") or []:
            overlay_resolved = dict(overlay)
            anchor = overlay_resolved.get("anchor")
            if isinstance(anchor, Mapping) and isinstance(anchor.get("manifest"), str):
                anchor_copy = dict(anchor)
                anchor_copy["manifest"] = str(_resolve_path(anchor["manifest"], root_dir))
                overlay_resolved["anchor"] = anchor_copy
            canvas.add_overlay_from_spec(
                str(panel_cfg["id"]),
                overlay_resolved,
                assets_dir=resolved_assets,
            )

    return canvas


def build_composite_from_spec(
    spec_or_path: str | Path | Mapping[str, Any],
    *,
    out_dir: str | Path,
    stem: str | None = None,
    formats: Iterable[str] | None = None,
    dpi: int | None = None,
    export_modules: bool | None = None,
    run_qc: bool | None = None,
    editorial_qc: bool | None = None,
    check_parity: bool | None = None,
) -> dict[str, Any]:
    """Load/validate a compose spec, assemble the canvas, and export all requested outputs."""
    if isinstance(spec_or_path, Mapping):
        spec = validate_compose_spec(spec_or_path)
        base_dir = Path(".")
    else:
        spec_path = Path(spec_or_path)
        spec = load_compose_spec(spec_path)
        base_dir = spec_path.parent

    canvas = build_canvas_from_spec(spec, base_dir=base_dir)
    export_cfg = spec.get("export") or {}

    resolved_formats = tuple(formats) if formats is not None else tuple(export_cfg.get("formats") or ("svg", "pdf", "png"))
    resolved_dpi = int(dpi if dpi is not None else export_cfg.get("dpi", 300))
    resolved_modules = bool(
        export_modules if export_modules is not None else export_cfg.get("export_modules", True)
    )
    resolved_qc = bool(
        run_qc
        if run_qc is not None
        else (export_cfg.get("strict_qc") or export_cfg.get("editorial_qc") or export_cfg.get("check_parity") or False)
    )
    resolved_editorial = bool(
        editorial_qc if editorial_qc is not None else export_cfg.get("editorial_qc", False)
    )
    resolved_parity = bool(
        check_parity if check_parity is not None else export_cfg.get("check_parity", False)
    )

    return export_composite_project(
        canvas,
        out_dir,
        stem=stem,
        formats=resolved_formats,
        dpi=resolved_dpi,
        export_modules=resolved_modules,
        run_qc=resolved_qc,
        editorial_qc=resolved_editorial,
        check_parity=resolved_parity,
        alignment_groups=spec.get("alignment_groups"),
    )


__all__ = [
    "build_canvas_from_spec",
    "build_composite_from_spec",
    "load_compose_spec",
    "validate_compose_spec",
]
