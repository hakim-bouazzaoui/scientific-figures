"""Panel preparation adapters for R svglite, nf-metro, Matplotlib/plotnine, and raw SVGs."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .svg_dom import (
    local_tag,
    normalize_svg_fragment,
    parse_svg_length_pt,
    parse_svg_root,
    parse_viewbox,
    serialize_svg_children,
)

_SAFE_TOKEN_RE = re.compile(r"[^A-Za-z0-9_]+")


def _safe_id(token: str) -> str:
    cleaned = _SAFE_TOKEN_RE.sub("_", token.strip()).strip("_")
    return cleaned or "panel"


@dataclass
class PreparedPanel:
    """Normalized pure-vector SVG panel ready for embedding into a CompositeCanvas."""

    panel_id: str
    backend: str
    source_path: Path | None
    viewbox: tuple[float, float, float, float]
    width_pt: float
    height_pt: float
    inner_xml: str
    prefix: str
    scope_class: str
    anchors: dict[str, dict[str, Any]] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    id_map: dict[str, str] = field(default_factory=dict)
    raw_svg: str = ""


def _read_svg_input(svg_source: str | Path) -> tuple[str, Path | None]:
    if isinstance(svg_source, Path) or (
        isinstance(svg_source, str) and not svg_source.lstrip().startswith("<")
    ):
        path = Path(svg_source)
        return path.read_text(encoding="utf-8"), path
    return str(svg_source), None


def _load_external_anchors(anchors_path: str | Path | None) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    if not anchors_path:
        return {}, {}
    path = Path(anchors_path)
    if not path.is_file():
        raise FileNotFoundError(f"Anchors manifest not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Anchors manifest must be a JSON object: {path}")
    raw_anchors = payload.get("anchors") or {}
    anchors: dict[str, dict[str, Any]] = {}
    if isinstance(raw_anchors, dict):
        for key, val in raw_anchors.items():
            if isinstance(val, dict):
                anchors[str(key)] = dict(val)
    return anchors, {"anchors_manifest": payload}


def _extract_nf_metro_metadata_and_anchors(raw_svg: str) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Parse nf-metro <metadata id='diagram-manifest'> and data-station-id BEFORE ID prefixing."""
    root = parse_svg_root(raw_svg)
    anchors: dict[str, dict[str, Any]] = {}
    metadata: dict[str, Any] = {}

    # 1. Parse diagram-manifest JSON metadata block if present.
    for el in root.iter():
        if local_tag(el.tag) == "metadata" and el.attrib.get("id") == "diagram-manifest":
            text = (el.text or "").strip()
            if text:
                try:
                    manifest = json.loads(text)
                except json.JSONDecodeError:
                    manifest = None
                if isinstance(manifest, dict):
                    metadata["diagram_manifest"] = manifest
                    for node in manifest.get("nodes") or []:
                        if not isinstance(node, dict) or "id" not in node:
                            continue
                        nid = str(node["id"])
                        cx = float(node.get("x", 0.0))
                        cy = float(node.get("y", 0.0))
                        r_val = float(node.get("r", 5.0))
                        w = float(node.get("w", 2.0 * r_val))
                        h = float(node.get("h", 2.0 * r_val))
                        anchors[nid] = {
                            "x": cx - w / 2.0,
                            "y": cy - h / 2.0,
                            "width": w,
                            "height": h,
                            "cx": cx,
                            "cy": cy,
                            "label": str(node.get("label", "")),
                            "region": node.get("region"),
                            "groups": list(node.get("groups") or []),
                            "source": "diagram-manifest",
                        }

    # 2. Refine/populate anchors from rendered station marker geometry (data-station-id / data-node-id).
    for el in root.iter():
        tag = local_tag(el.tag)
        sid = el.attrib.get("data-station-id")
        if sid and tag == "rect":
            try:
                x = float(el.attrib["x"])
                y = float(el.attrib["y"])
                w = float(el.attrib["width"])
                h = float(el.attrib["height"])
            except (KeyError, ValueError):
                continue
            entry = dict(anchors.get(sid, {}))
            entry.update(
                {
                    "x": x,
                    "y": y,
                    "width": w,
                    "height": h,
                    "cx": x + w / 2.0,
                    "cy": y + h / 2.0,
                    "source": "data-station-id",
                }
            )
            anchors[sid] = entry
        elif sid and tag == "circle":
            try:
                cx = float(el.attrib["cx"])
                cy = float(el.attrib["cy"])
                r = float(el.attrib["r"])
            except (KeyError, ValueError):
                continue
            entry = dict(anchors.get(sid, {}))
            entry.update(
                {
                    "x": cx - r,
                    "y": cy - r,
                    "width": 2.0 * r,
                    "height": 2.0 * r,
                    "cx": cx,
                    "cy": cy,
                    "source": "data-station-id",
                }
            )
            anchors[sid] = entry
        elif tag == "g" and el.attrib.get("data-node-id") and el.attrib["data-node-id"] not in anchors:
            nid = el.attrib["data-node-id"]
            try:
                cx = float(el.attrib["data-node-cx"])
                cy = float(el.attrib["data-node-cy"])
                w = float(el.attrib.get("data-node-w", 10.0))
                h = float(el.attrib.get("data-node-h", 10.0))
            except (KeyError, ValueError):
                continue
            anchors[nid] = {
                "x": cx - w / 2.0,
                "y": cy - h / 2.0,
                "width": w,
                "height": h,
                "cx": cx,
                "cy": cy,
                "source": "data-node-id",
            }

    return anchors, metadata


def _strip_matplotlib_figure_background(raw_svg: str) -> str:
    """Remove Matplotlib's opaque full-canvas figure background patch_1 inside figure_1."""
    root = parse_svg_root(raw_svg)
    _, _, vw, vh = parse_viewbox(root)
    changed = False

    for el in root.iter():
        if local_tag(el.tag) == "g" and el.attrib.get("id") == "figure_1":
            for child in list(el):
                if local_tag(child.tag) == "g" and child.attrib.get("id") == "patch_1":
                    paths = [c for c in child if local_tag(c.tag) == "path"]
                    if len(paths) == 1:
                        style = (paths[0].attrib.get("style") or "").lower()
                        d_attr = paths[0].attrib.get("d") or ""
                        nums = [float(n) for n in re.findall(r"[+-]?\d+(?:\.\d+)?", d_attr)]
                        if (
                            ("fill: #ffffff" in style or "fill:#ffffff" in style or "fill: white" in style)
                            and "stroke:" not in style
                            and len(nums) >= 6
                        ):
                            xs = nums[0::2]
                            ys = nums[1::2]
                            if (max(xs) - min(xs)) >= 0.95 * vw and (max(ys) - min(ys)) >= 0.95 * vh:
                                el.remove(child)
                                changed = True
    if not changed:
        return raw_svg
    return ET.tostring(root, encoding="unicode")


class PanelAdapter:
    """Base adapter transforming backend-specific SVGs into PreparedPanel objects."""

    backend: str = "raw-svg"

    def prepare(
        self,
        svg_source: str | Path,
        *,
        panel_id: str,
        prefix: str | None = None,
        anchors_path: str | Path | None = None,
        color_mode: str = "light",
        **kwargs: Any,
    ) -> PreparedPanel:
        raise NotImplementedError


class RSvgLitePanelAdapter(PanelAdapter):
    """Adapter for R ``svglite`` panels (scopes ``.svglite`` CSS, fixes polylines, strips bg)."""

    backend: str = "r-svglite"

    def prepare(
        self,
        svg_source: str | Path,
        *,
        panel_id: str,
        prefix: str | None = None,
        anchors_path: str | Path | None = None,
        color_mode: str = "light",
        stroke_linejoin: str | None = "miter",
        strip_background: bool = True,
        sanitize_typography: bool = False,
        **kwargs: Any,
    ) -> PreparedPanel:
        raw_svg, src_path = _read_svg_input(svg_source)
        safe_pid = _safe_id(panel_id)
        pfx = prefix if prefix is not None else f"{safe_pid}_"
        scope_class = f"scifig_{safe_pid}"

        norm = normalize_svg_fragment(
            raw_svg,
            prefix=pfx,
            scope_class=scope_class,
            color_mode=color_mode,
            strip_background=strip_background,
            fix_polylines=True,
            stroke_linejoin=stroke_linejoin,
            preserve_svglite_class=True,
            sanitize_typography=sanitize_typography,
        )
        anchors, meta = _load_external_anchors(anchors_path)
        return PreparedPanel(
            panel_id=panel_id,
            backend=self.backend,
            source_path=src_path,
            viewbox=norm["viewbox"],
            width_pt=norm["width_pt"],
            height_pt=norm["height_pt"],
            inner_xml=norm["inner_xml"],
            prefix=pfx,
            scope_class=scope_class,
            anchors=anchors,
            metadata=meta,
            id_map=norm["id_map"],
            raw_svg=raw_svg,
        )


class NfMetroPanelAdapter(PanelAdapter):
    """Adapter for ``nf-metro`` diagrams (extracts manifest/station anchors before ID prefixing)."""

    backend: str = "nf-metro"

    def prepare(
        self,
        svg_source: str | Path,
        *,
        panel_id: str,
        prefix: str | None = None,
        anchors_path: str | Path | None = None,
        color_mode: str = "light",
        strip_background: bool = True,
        strip_watermark: bool = True,
        strip_label_halos: bool = True,
        sanitize_typography: bool = False,
        **kwargs: Any,
    ) -> PreparedPanel:
        raw_svg, src_path = _read_svg_input(svg_source)
        safe_pid = _safe_id(panel_id)
        pfx = prefix if prefix is not None else f"{safe_pid}_"
        scope_class = f"scifig_{safe_pid}"

        # CRITICAL: Parse diagram-manifest and data-station-id BEFORE ID prefixing.
        anchors, meta = _extract_nf_metro_metadata_and_anchors(raw_svg)
        ext_anchors, ext_meta = _load_external_anchors(anchors_path)
        anchors.update(ext_anchors)
        meta.update(ext_meta)

        norm = normalize_svg_fragment(
            raw_svg,
            prefix=pfx,
            scope_class=scope_class,
            color_mode=color_mode,
            strip_background=strip_background,
            strip_watermark=strip_watermark,
            strip_label_halos=strip_label_halos,
            resolve_vars=True,
            strip_css_classes=("nf-metro-bg", "nf-metro-label-halo"),
            sanitize_typography=sanitize_typography,
        )
        return PreparedPanel(
            panel_id=panel_id,
            backend=self.backend,
            source_path=src_path,
            viewbox=norm["viewbox"],
            width_pt=norm["width_pt"],
            height_pt=norm["height_pt"],
            inner_xml=norm["inner_xml"],
            prefix=pfx,
            scope_class=scope_class,
            anchors=anchors,
            metadata=meta,
            id_map=norm["id_map"],
            raw_svg=raw_svg,
        )


class MatplotlibPanelAdapter(PanelAdapter):
    """Adapter for Matplotlib / plotnine SVG outputs (namespaces glyph IDs, strips white patch)."""

    backend: str = "matplotlib"

    def prepare(
        self,
        svg_source: str | Path,
        *,
        panel_id: str,
        prefix: str | None = None,
        anchors_path: str | Path | None = None,
        color_mode: str = "light",
        strip_background: bool = True,
        sanitize_typography: bool = False,
        **kwargs: Any,
    ) -> PreparedPanel:
        raw_svg, src_path = _read_svg_input(svg_source)
        safe_pid = _safe_id(panel_id)
        pfx = prefix if prefix is not None else f"{safe_pid}_"
        scope_class = f"scifig_{safe_pid}"

        cleaned_svg = _strip_matplotlib_figure_background(raw_svg) if strip_background else raw_svg
        norm = normalize_svg_fragment(
            cleaned_svg,
            prefix=pfx,
            scope_class=scope_class,
            color_mode=color_mode,
            strip_background=strip_background,
            sanitize_typography=sanitize_typography,
        )
        anchors, meta = _load_external_anchors(anchors_path)
        return PreparedPanel(
            panel_id=panel_id,
            backend=self.backend,
            source_path=src_path,
            viewbox=norm["viewbox"],
            width_pt=norm["width_pt"],
            height_pt=norm["height_pt"],
            inner_xml=norm["inner_xml"],
            prefix=pfx,
            scope_class=scope_class,
            anchors=anchors,
            metadata=meta,
            id_map=norm["id_map"],
            raw_svg=raw_svg,
        )


class RawSvgPanelAdapter(PanelAdapter):
    """Generic pure-vector SVG adapter for arbitrary clean SVG diagrams."""

    backend: str = "raw-svg"

    def prepare(
        self,
        svg_source: str | Path,
        *,
        panel_id: str,
        prefix: str | None = None,
        anchors_path: str | Path | None = None,
        color_mode: str = "light",
        strip_background: bool = True,
        sanitize_typography: bool = False,
        **kwargs: Any,
    ) -> PreparedPanel:
        raw_svg, src_path = _read_svg_input(svg_source)
        safe_pid = _safe_id(panel_id)
        pfx = prefix if prefix is not None else f"{safe_pid}_"
        scope_class = f"scifig_{safe_pid}"

        norm = normalize_svg_fragment(
            raw_svg,
            prefix=pfx,
            scope_class=scope_class,
            color_mode=color_mode,
            strip_background=strip_background,
            sanitize_typography=sanitize_typography,
        )
        anchors, meta = _load_external_anchors(anchors_path)
        return PreparedPanel(
            panel_id=panel_id,
            backend=self.backend,
            source_path=src_path,
            viewbox=norm["viewbox"],
            width_pt=norm["width_pt"],
            height_pt=norm["height_pt"],
            inner_xml=norm["inner_xml"],
            prefix=pfx,
            scope_class=scope_class,
            anchors=anchors,
            metadata=meta,
            id_map=norm["id_map"],
            raw_svg=raw_svg,
        )


def detect_svg_backend(svg_source: str | Path) -> str:
    """Heuristically identify whether an SVG was emitted by nf-metro, svglite, matplotlib, or raw."""
    raw_svg, _ = _read_svg_input(svg_source)
    if 'id="diagram-manifest"' in raw_svg or "nf-metro-" in raw_svg or "data-station-id=" in raw_svg:
        return "nf-metro"
    if "class='svglite'" in raw_svg or 'class="svglite"' in raw_svg or ".svglite " in raw_svg:
        return "r-svglite"
    if "matplotlib" in raw_svg.lower() or 'id="figure_1"' in raw_svg:
        return "matplotlib"
    return "raw-svg"


def get_panel_adapter(backend: str) -> PanelAdapter:
    """Return the PanelAdapter implementation matching a backend name."""
    key = backend.strip().lower()
    if key == "r-svglite":
        return RSvgLitePanelAdapter()
    if key == "nf-metro":
        return NfMetroPanelAdapter()
    if key in ("matplotlib", "plotnine"):
        return MatplotlibPanelAdapter()
    if key == "raw-svg":
        return RawSvgPanelAdapter()
    raise ValueError(
        f"Unsupported panel backend {backend!r}; expected one of 'r-svglite', 'nf-metro', 'matplotlib', 'plotnine', 'raw-svg'"
    )


__all__ = [
    "MatplotlibPanelAdapter",
    "NfMetroPanelAdapter",
    "PanelAdapter",
    "PreparedPanel",
    "RSvgLitePanelAdapter",
    "RawSvgPanelAdapter",
    "detect_svg_backend",
    "get_panel_adapter",
    "parse_svg_length_pt",
    "serialize_svg_children",
]
