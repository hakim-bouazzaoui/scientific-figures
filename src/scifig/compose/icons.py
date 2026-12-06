"""Unified 2D orthographic scientific vector icons with optical ink-box centering and asset bridge."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .svg_dom import normalize_svg_fragment

_SAFE_PREFIX_RE = re.compile(r"[^A-Za-z0-9_]+")


@dataclass(frozen=True)
class VectorIconSpec:
    """Declarative pure-vector icon with normalized viewBox and optical ink bounding box."""

    icon_id: str
    viewbox: tuple[float, float, float, float]
    ink_bbox: tuple[float, float, float, float]
    renderer: Callable[..., str]
    license_id: str = "MIT"
    origin: str = "scifig-builtin"
    default_accent: str = "#0F4D92"
    description: str = ""


def _render_brain_cns(stroke: str = "#1E293B", accent: str = "#475569") -> str:
    return (
        f'<path d="M19.5 7.5 C12.8 7.5 7.8 11.6 7.5 17.4 C5.7 19.0 5.4 22.0 7.1 24.3 '
        f"C7.7 27.4 10.6 29.5 14.0 29.2 C15.4 30.8 18.4 31.1 20.6 29.8 "
        f"C21.7 32.3 22.8 34.1 25.0 34.7 C26.3 35.0 27.1 33.8 26.6 32.5 "
        f"C25.7 30.6 25.5 29.2 26.0 28.2 C30.3 28.0 33.6 24.6 33.8 20.2 "
        f'C34.0 14.2 29.4 7.5 19.5 7.5 Z" '
        f'fill="#F8FAFC" stroke="{stroke}" stroke-width="1.55" stroke-linejoin="round"/>'
        f'<path d="M13.5 13.8 C16.3 12.4 19.4 12.9 21.4 14.6 M10.8 20.4 C13.6 19.2 16.4 20.2 18.2 22.0 '
        f'M24.2 18.0 C26.6 17.7 28.8 19.0 29.6 21.0 M16.4 25.4 C19.2 24.8 21.8 25.4 23.8 26.4" '
        f'fill="none" stroke="{stroke}" stroke-width="1.15" stroke-linecap="round" opacity="0.55"/>'
        f'<circle cx="24.2" cy="14.6" r="3.4" fill="{accent}" fill-opacity="0.22" '
        f'stroke="{accent}" stroke-width="1.35"/>'
        f'<circle cx="24.2" cy="14.6" r="1.25" fill="{accent}"/>'
    )


def _render_ffpe_cassette_2d(stroke: str = "#1E293B", accent: str = "#475569") -> str:
    return (
        f'<rect x="6" y="7" width="28" height="26" rx="2.0" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.55"/>'
        f'<rect x="9.5" y="10.5" width="21" height="14.5" rx="1.2" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.2"/>'
        f'<path d="M14.5 18.0 C14.5 14.8 18.2 13.6 21.4 14.6 C24.6 15.6 26.0 18.5 23.8 20.8 '
        f'C21.8 22.8 17.0 22.2 15.2 20.4 C14.7 19.8 14.5 18.9 14.5 18.0 Z" '
        f'fill="{accent}" fill-opacity="0.22" stroke="{accent}" stroke-width="1.25" stroke-linejoin="round"/>'
        f'<line x1="11" y1="28.8" x2="17" y2="28.8" stroke="{stroke}" stroke-width="1.25" stroke-linecap="round" opacity="0.65"/>'
        f'<line x1="20" y1="28.8" x2="29" y2="28.8" stroke="{stroke}" stroke-width="1.25" stroke-linecap="round" opacity="0.65"/>'
    )


def _render_dna_tube(stroke: str = "#1E293B", accent: str = "#1E293B") -> str:
    return (
        f'<rect x="12" y="5.5" width="16" height="4.0" rx="1.0" fill="#E2E8F0" stroke="{stroke}" stroke-width="1.5"/>'
        f'<path d="M13.6 9.5 L13.6 24.4 L18.3 33.8 C19.1 35.2 20.9 35.2 21.7 33.8 L26.4 24.4 L26.4 9.5 Z" '
        f'fill="#F8FAFC" stroke="{stroke}" stroke-width="1.55" stroke-linejoin="round"/>'
        f'<path d="M14.5 22.2 L25.5 22.2 L21.4 33.0 C20.7 34.1 19.3 34.1 18.6 33.0 Z" '
        f'fill="{accent}" fill-opacity="0.14"/>'
        f'<path d="M16.6 13.0 C23.4 15.0 16.6 18.4 23.4 20.4 M23.4 13.0 C16.6 15.0 23.4 18.4 16.6 20.4" '
        f'fill="none" stroke="{accent}" stroke-width="1.3" stroke-linecap="round"/>'
    )


def _render_acgh_slide(stroke: str = "#1E293B", accent: str = "#5B4B8A") -> str:
    dots = []
    for row in range(3):
        for col in range(4):
            cx = 12.2 + col * 4.2
            cy = 15.8 + row * 4.2
            fill = accent if (row + col) % 2 == 0 else "#CBD5E1"
            op = "0.88" if (row + col) % 3 == 0 else "0.55"
            dots.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="1.3" fill="{fill}" opacity="{op}"/>')
    return (
        f'<rect x="4.5" y="10.5" width="31" height="19" rx="1.8" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.55"/>'
        f'<rect x="4.5" y="10.5" width="4.8" height="19" rx="1.0" fill="{accent}" fill-opacity="0.18" stroke="{stroke}" stroke-width="1.35"/>'
        f'<rect x="9.6" y="13.0" width="22.8" height="14.0" rx="0.8" fill="#F8FAFC" stroke="{accent}" stroke-width="1.05"/>'
        + "".join(dots)
    )


def _render_sequencer(stroke: str = "#1E293B", accent: str = "#0F6E6E") -> str:
    return (
        f'<rect x="4.5" y="8.5" width="31" height="23" rx="2.2" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.55"/>'
        f'<rect x="8.0" y="11.8" width="15.0" height="10.2" rx="1.0" fill="#FFFFFF" stroke="{accent}" stroke-width="1.25"/>'
        f'<polyline points="9.5,19.0 12.0,15.8 14.5,18.0 17.0,13.8 19.5,17.0 21.5,15.8" '
        f'fill="none" stroke="{accent}" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<rect x="25.5" y="11.8" width="6.5" height="16.4" rx="1.0" fill="{accent}" fill-opacity="0.15" stroke="{stroke}" stroke-width="1.15"/>'
        f'<line x1="27.2" y1="15.2" x2="30.3" y2="15.2" stroke="{accent}" stroke-width="1.35" stroke-linecap="round"/>'
        f'<line x1="27.2" y1="18.6" x2="30.3" y2="18.6" stroke="{accent}" stroke-width="1.35" stroke-linecap="round"/>'
        f'<circle cx="10.5" cy="26.4" r="1.5" fill="{accent}"/>'
        f'<line x1="14.2" y1="26.4" x2="22.0" y2="26.4" stroke="{stroke}" stroke-width="1.35" stroke-linecap="round"/>'
    )


def _render_who_report(stroke: str = "#1E293B", accent: str = "#0F6E6E") -> str:
    return (
        f'<path d="M9 5.5 L24.5 5.5 L31 12 L31 34.5 L9 34.5 Z" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.55" stroke-linejoin="round"/>'
        f'<polyline points="24.5,5.5 24.5,12 31,12" fill="#F1F5F9" stroke="{stroke}" stroke-width="1.35" stroke-linejoin="round"/>'
        f'<line x1="12.5" y1="13.2" x2="21.5" y2="13.2" stroke="{accent}" stroke-width="1.6" stroke-linecap="round"/>'
        f'<rect x="12.5" y="17.2" width="15.0" height="8.2" rx="0.8" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="0.95"/>'
        f'<line x1="13.5" y1="21.3" x2="26.5" y2="21.3" stroke="#94A3B8" stroke-width="0.85" stroke-dasharray="1.5,1"/>'
        f'<polyline points="14.0,21.3 16.8,21.3 17.4,18.8 20.5,18.8 21.1,23.8 25.8,23.8" '
        f'fill="none" stroke="{accent}" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<line x1="12.5" y1="29.4" x2="24.0" y2="29.4" stroke="{stroke}" stroke-width="1.2" stroke-linecap="round" opacity="0.7"/>'
        f'<line x1="12.5" y1="32.0" x2="20.0" y2="32.0" stroke="{stroke}" stroke-width="1.2" stroke-linecap="round" opacity="0.5"/>'
    )


def _render_biologist_review(stroke: str = "#1E293B", accent: str = "#B84A39") -> str:
    return (
        f'<circle cx="13.5" cy="12.5" r="4.2" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.55"/>'
        f'<path d="M6.5 27.5 C6.5 22.0 9.6 19.2 13.5 19.2 C17.4 19.2 20.5 22.0 20.5 27.5" '
        f'fill="#F8FAFC" stroke="{stroke}" stroke-width="1.55" stroke-linecap="round"/>'
        f'<line x1="23.5" y1="12.0" x2="34.5" y2="12.0" stroke="{stroke}" stroke-width="1.4" stroke-linecap="round" opacity="0.65"/>'
        f'<circle cx="30.5" cy="12.0" r="2.3" fill="{accent}" stroke="{stroke}" stroke-width="1.2"/>'
        f'<line x1="23.5" y1="19.5" x2="34.5" y2="19.5" stroke="{stroke}" stroke-width="1.4" stroke-linecap="round" opacity="0.65"/>'
        f'<circle cx="26.5" cy="19.5" r="2.3" fill="#FFFFFF" stroke="{accent}" stroke-width="1.4"/>'
        f'<line x1="23.5" y1="27.0" x2="34.5" y2="27.0" stroke="{stroke}" stroke-width="1.4" stroke-linecap="round" opacity="0.65"/>'
        f'<circle cx="31.5" cy="27.0" r="2.3" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.3"/>'
    )


def _render_neural_net(stroke: str = "#1E293B", accent: str = "#0F4D92") -> str:
    l1 = [(8.5, 11.0), (8.5, 20.0), (8.5, 29.0)]
    l2 = [(20.0, 8.5), (20.0, 16.2), (20.0, 23.8), (20.0, 31.5)]
    l3 = [(31.5, 14.5), (31.5, 25.5)]
    edges = []
    for x1, y1 in l1:
        for x2, y2 in l2:
            edges.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" stroke-width="1.0" opacity="0.45"/>')
    for x1, y1 in l2:
        for x2, y2 in l3:
            edges.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{accent}" stroke-width="1.05" opacity="0.6"/>')
    nodes = []
    for cx, cy in l1:
        nodes.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.7" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.45"/>')
    for cx, cy in l2:
        nodes.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.6" fill="#FFFFFF" stroke="{accent}" stroke-width="1.45"/>')
    for cx, cy in l3:
        nodes.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.8" fill="{accent}" fill-opacity="0.22" stroke="{accent}" stroke-width="1.5"/>')
    return "".join(edges + nodes)


def _render_flask_assay(stroke: str = "#1E293B", accent: str = "#1F7A8C") -> str:
    return (
        f'<line x1="14.5" y1="6.5" x2="25.5" y2="6.5" stroke="{stroke}" stroke-width="1.55" stroke-linecap="round"/>'
        f'<path d="M16.5 6.5 L16.5 15.0 L8.5 30.8 C7.8 32.2 8.8 33.8 10.4 33.8 L29.6 33.8 '
        f'C31.2 33.8 32.2 32.2 31.5 30.8 L23.5 15.0 L23.5 6.5" '
        f'fill="#F8FAFC" stroke="{stroke}" stroke-width="1.55" stroke-linejoin="round"/>'
        f'<path d="M12.2 24.0 L27.8 24.0 L30.8 30.4 C31.2 31.4 30.5 32.6 29.4 32.6 L10.6 32.6 '
        f'C9.5 32.6 8.8 31.4 9.2 30.4 Z" fill="{accent}" fill-opacity="0.20" stroke="none"/>'
        f'<line x1="12.4" y1="24.0" x2="27.6" y2="24.0" stroke="{accent}" stroke-width="1.35" stroke-linecap="round"/>'
        f'<circle cx="17.2" cy="28.6" r="1.3" fill="{accent}"/>'
        f'<circle cx="22.8" cy="27.2" r="1.0" fill="{accent}" opacity="0.75"/>'
    )


def _render_vector_plus(stroke: str = "#1E293B", accent: str = "#475569") -> str:
    del accent
    return (
        f'<line x1="20.0" y1="10.0" x2="20.0" y2="30.0" stroke="{stroke}" stroke-width="2.2" stroke-linecap="round"/>'
        f'<line x1="10.0" y1="20.0" x2="30.0" y2="20.0" stroke="{stroke}" stroke-width="2.2" stroke-linecap="round"/>'
    )


def _render_chevron_right(stroke: str = "#1E293B", accent: str = "#475569") -> str:
    del accent
    return (
        f'<polyline points="14.0,9.5 26.0,20.0 14.0,30.5" '
        f'fill="none" stroke="{stroke}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    )


def _render_thin_arrow(stroke: str = "#1E293B", accent: str = "#475569") -> str:
    del accent
    return (
        f'<line x1="6.5" y1="20.0" x2="31.5" y2="20.0" stroke="{stroke}" stroke-width="1.8" stroke-linecap="round"/>'
        f'<polyline points="24.5,13.5 32.5,20.0 24.5,26.5" '
        f'fill="none" stroke="{stroke}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
    )


BUILTIN_ICONS: dict[str, VectorIconSpec] = {
    "brain_cns": VectorIconSpec(
        icon_id="brain_cns",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(5.5, 7.0, 34.5, 35.2),
        renderer=_render_brain_cns,
        default_accent="#475569",
        description="2D sagittal brain silhouette with focal CNS lesion.",
    ),
    "ffpe_cassette_2d": VectorIconSpec(
        icon_id="ffpe_cassette_2d",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(5.2, 6.2, 34.8, 33.8),
        renderer=_render_ffpe_cassette_2d,
        default_accent="#475569",
        description="Flat 2D top-down histology FFPE paraffin cassette.",
    ),
    "dna_tube": VectorIconSpec(
        icon_id="dna_tube",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(11.2, 4.8, 28.8, 35.4),
        renderer=_render_dna_tube,
        default_accent="#1E293B",
        description="Flat 2D microcentrifuge tube with DNA double-helix motif.",
    ),
    "acgh_slide": VectorIconSpec(
        icon_id="acgh_slide",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(3.7, 9.7, 36.3, 30.3),
        renderer=_render_acgh_slide,
        default_accent="#5B4B8A",
        description="Flat 2D microarray glass slide with probe grid.",
    ),
    "sequencer": VectorIconSpec(
        icon_id="sequencer",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(3.7, 7.7, 36.3, 32.3),
        renderer=_render_sequencer,
        default_accent="#0F6E6E",
        description="Flat 2D benchtop NGS sequencer with flow-cell signal.",
    ),
    "who_report": VectorIconSpec(
        icon_id="who_report",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(8.2, 4.7, 31.8, 35.3),
        renderer=_render_who_report,
        default_accent="#0F6E6E",
        description="Flat 2D clinical diagnostic report page with CNV trace.",
    ),
    "biologist_review": VectorIconSpec(
        icon_id="biologist_review",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(5.7, 7.5, 35.3, 30.1),
        renderer=_render_biologist_review,
        default_accent="#B84A39",
        description="Flat 2D human reviewer silhouette with parameter sliders.",
    ),
    "neural_net": VectorIconSpec(
        icon_id="neural_net",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(5.0, 5.2, 35.0, 34.8),
        renderer=_render_neural_net,
        default_accent="#0F4D92",
        description="Flat 2D three-layer feed-forward neural network graph.",
    ),
    "flask_assay": VectorIconSpec(
        icon_id="flask_assay",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(7.5, 5.7, 32.5, 34.6),
        renderer=_render_flask_assay,
        default_accent="#1F7A8C",
        description="Flat 2D Erlenmeyer experimental assay flask.",
    ),
    "vector_plus": VectorIconSpec(
        icon_id="vector_plus",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(8.9, 8.9, 31.1, 31.1),
        renderer=_render_vector_plus,
        default_accent="#475569",
        description="Geometric orthographic plus connector symbol.",
    ),
    "chevron_right": VectorIconSpec(
        icon_id="chevron_right",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(12.9, 8.4, 27.1, 31.6),
        renderer=_render_chevron_right,
        default_accent="#475569",
        description="Geometric right-pointing chevron vector glyph.",
    ),
    "thin_arrow": VectorIconSpec(
        icon_id="thin_arrow",
        viewbox=(0.0, 0.0, 40.0, 40.0),
        ink_bbox=(5.6, 12.6, 33.4, 27.4),
        renderer=_render_thin_arrow,
        default_accent="#475569",
        description="Geometric thin horizontal vector arrow.",
    ),
}


def list_builtin_icons() -> list[str]:
    """Return sorted list of built-in 2D orthographic icon identifiers."""
    return list(BUILTIN_ICONS.keys())


def get_icon_spec(icon_id: str) -> VectorIconSpec:
    """Look up a built-in VectorIconSpec by identifier."""
    if icon_id not in BUILTIN_ICONS:
        raise KeyError(f"Unknown built-in icon {icon_id!r}; available: {', '.join(BUILTIN_ICONS)}")
    return BUILTIN_ICONS[icon_id]


def compute_icon_transform(
    spec: VectorIconSpec,
    *,
    cx: float,
    cy: float,
    size: float,
    fit: str = "ink",
) -> dict[str, float]:
    """Compute exact translate/scale aligning the icon's optical ink center onto (cx, cy)."""
    if size <= 0:
        raise ValueError(f"Icon size must be positive, got {size}")
    if fit not in ("ink", "viewbox"):
        raise ValueError(f"Unsupported fit mode {fit!r}; expected 'ink' or 'viewbox'")

    vx, vy, vw, vh = spec.viewbox
    ix0, iy0, ix1, iy1 = spec.ink_bbox
    if fit == "ink":
        ref_x0, ref_y0, ref_x1, ref_y1 = ix0, iy0, ix1, iy1
    else:
        ref_x0, ref_y0, ref_x1, ref_y1 = vx, vy, vx + vw, vy + vh

    ref_w = max(1e-6, ref_x1 - ref_x0)
    ref_h = max(1e-6, ref_y1 - ref_y0)
    scale = float(size) / max(ref_w, ref_h)
    ref_cx = 0.5 * (ref_x0 + ref_x1)
    ref_cy = 0.5 * (ref_y0 + ref_y1)

    tx = float(cx) - ref_cx * scale
    ty = float(cy) - ref_cy * scale

    rendered_x0 = tx + ix0 * scale
    rendered_x1 = tx + ix1 * scale
    rendered_y0 = ty + iy0 * scale
    rendered_y1 = ty + iy1 * scale
    return {
        "tx": tx,
        "ty": ty,
        "scale": scale,
        "rendered_x0": rendered_x0,
        "rendered_y0": rendered_y0,
        "rendered_x1": rendered_x1,
        "rendered_y1": rendered_y1,
        "rendered_cx": 0.5 * (rendered_x0 + rendered_x1),
        "rendered_cy": 0.5 * (rendered_y0 + rendered_y1),
        "rendered_width": rendered_x1 - rendered_x0,
        "rendered_height": rendered_y1 - rendered_y0,
    }


def render_icon(
    icon: str | VectorIconSpec,
    *,
    cx: float,
    cy: float,
    size: float = 18.0,
    stroke: str = "#1E293B",
    accent: str | None = None,
    opacity: float = 1.0,
    fit: str = "ink",
    attrs: Mapping[str, str] | None = None,
) -> str:
    """Render a VectorIconSpec (or built-in icon ID) optically centered at ``(cx, cy)``."""
    spec = get_icon_spec(icon) if isinstance(icon, str) else icon
    tr = compute_icon_transform(spec, cx=cx, cy=cy, size=size, fit=fit)
    chosen_accent = spec.default_accent if accent is None else accent
    inner = spec.renderer(stroke=stroke, accent=chosen_accent)

    extra_parts = [f'data-icon-id="{spec.icon_id}"']
    if opacity < 1.0:
        extra_parts.append(f'opacity="{opacity:.2f}"')
    if attrs:
        for k, v in attrs.items():
            extra_parts.append(f'{k}="{v}"')
    extra_str = (" " + " ".join(extra_parts)) if extra_parts else ""
    return (
        f'<g transform="translate({tr["tx"]:.2f},{tr["ty"]:.2f}) scale({tr["scale"]:.4f})"{extra_str}>'
        f"{inner}</g>"
    )


def load_registered_asset_icon(
    icon_id: str,
    *,
    assets_dir: str | Path = ".scifig/assets",
    prefix: str | None = None,
) -> VectorIconSpec:
    """Load an SVG icon registered in ``.scifig/assets/*.json`` with namespaced IDs."""
    base = Path(assets_dir)
    if not base.exists():
        raise KeyError(f"Asset directory does not exist: {base}")

    matched_record: dict[str, Any] | None = None
    matched_manifest: Path | None = None
    for manifest_path in sorted(base.glob("*.json")):
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict) or not isinstance(payload.get("assets"), list):
            continue
        for item in payload["assets"]:
            if not isinstance(item, dict):
                continue
            if str(item.get("id")) == icon_id or str(item.get("catalog_id")) == icon_id:
                matched_record = item
                matched_manifest = manifest_path
                break
        if matched_record is not None:
            break

    if matched_record is None:
        raise KeyError(f"Registered asset icon {icon_id!r} not found in {base}")

    local_raw = matched_record.get("local_file")
    if not local_raw:
        raise FileNotFoundError(f"Registered asset {icon_id!r} has no local_file recorded")
    local_path = Path(str(local_raw))
    if not local_path.is_file():
        candidate = base.parent.parent / local_path
        if candidate.is_file():
            local_path = candidate
        else:
            raise FileNotFoundError(f"Local asset SVG not found for {icon_id!r}: {local_path}")
    if local_path.suffix.lower() != ".svg":
        raise ValueError(f"Registered asset {icon_id!r} must be an .svg file for vector composition, got {local_path}")

    safe_pfx = prefix or f"asset_{_SAFE_PREFIX_RE.sub('_', icon_id).strip('_')}_"
    norm = normalize_svg_fragment(
        local_path,
        prefix=safe_pfx,
        scope_class=f"scifig_{safe_pfx.rstrip('_')}",
        strip_background=True,
    )
    vx, vy, vw, vh = norm["viewbox"]
    inner_fragment = norm["inner_xml"]

    def _asset_renderer(stroke: str = "#1E293B", accent: str = "#0F4D92") -> str:
        del stroke, accent
        return inner_fragment

    return VectorIconSpec(
        icon_id=icon_id,
        viewbox=(vx, vy, vw, vh),
        ink_bbox=(vx, vy, vx + vw, vy + vh),
        renderer=_asset_renderer,
        license_id=str(matched_record.get("license") or "UNKNOWN"),
        origin=str(matched_record.get("source") or matched_manifest or local_path),
        description=str(matched_record.get("name") or icon_id),
    )


__all__ = [
    "BUILTIN_ICONS",
    "VectorIconSpec",
    "compute_icon_transform",
    "get_icon_spec",
    "list_builtin_icons",
    "load_registered_asset_icon",
    "render_icon",
]
