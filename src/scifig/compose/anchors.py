"""Anchor resolution for slot manifests, nf-metro stations, and text edges."""

from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..export import DEFAULT_ARIAL_TTFS
from ..fontmetrics import load_ttf_metrics
from .adapters import NfMetroPanelAdapter, PreparedPanel
from .svg_dom import local_tag, parse_svg_root, parse_viewbox

_TRANSLATE_RE = re.compile(r"translate\(\s*([^,\s)]+)(?:[\s,]+([^)]+))?\s*\)")
_NUM_RE = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))")


@dataclass(frozen=True)
class AnchorRect:
    """Axis-aligned rectangle in SVG user units or composite canvas points."""

    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    @property
    def cx(self) -> float:
        return self.x + self.width / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.height / 2.0

    @property
    def center(self) -> tuple[float, float]:
        return (self.cx, self.cy)

    def to_dict(self) -> dict[str, float]:
        return {
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "cx": self.cx,
            "cy": self.cy,
        }


@dataclass(frozen=True)
class TextEdgePoint:
    """Measured anchor point along an SVG <text> element's bounding edge."""

    x: float
    y: float
    text: str
    edge: str
    measured_by: str
    bbox: AnchorRect


def map_rect_to_panel(
    rect: AnchorRect,
    source_viewbox: tuple[float, float, float, float],
    panel_rect: tuple[float, float, float, float],
    *,
    preserve_aspect_ratio: bool = True,
) -> AnchorRect:
    """Map an AnchorRect from source SVG viewBox space into a placed canvas panel_rect."""
    vx, vy, vw, vh = source_viewbox
    px, py, pw, ph = panel_rect
    if vw <= 0 or vh <= 0:
        raise ValueError(f"Invalid source viewBox dimensions: {source_viewbox}")
    if preserve_aspect_ratio:
        scale = min(pw / vw, ph / vh)
        ox = px + (pw - vw * scale) / 2.0
        oy = py + (ph - vh * scale) / 2.0
        return AnchorRect(
            x=ox + (rect.x - vx) * scale,
            y=oy + (rect.y - vy) * scale,
            width=rect.width * scale,
            height=rect.height * scale,
        )
    sx = pw / vw
    sy = ph / vh
    return AnchorRect(
        x=px + (rect.x - vx) * sx,
        y=py + (rect.y - vy) * sy,
        width=rect.width * sx,
        height=rect.height * sy,
    )


def _load_manifest_dict(manifest_source: str | Path | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(manifest_source, Mapping):
        return dict(manifest_source)
    path = Path(manifest_source)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Slot manifest must be a JSON object: {path}")
    return payload


def _rect_from_entry(entry: Mapping[str, Any]) -> AnchorRect:
    if all(k in entry for k in ("x", "y", "width", "height")):
        return AnchorRect(
            x=float(entry["x"]),
            y=float(entry["y"]),
            width=float(entry["width"]),
            height=float(entry["height"]),
        )
    if "cx" in entry and "cy" in entry:
        cx = float(entry["cx"])
        cy = float(entry["cy"])
        w = float(entry.get("width", entry.get("size", 0.0)))
        h = float(entry.get("height", entry.get("size", 0.0)))
        return AnchorRect(x=cx - w / 2.0, y=cy - h / 2.0, width=w, height=h)
    raise ValueError(f"Unsupported anchor record shape: {dict(entry)!r}")


def resolve_slot_manifest(
    manifest_source: str | Path | Mapping[str, Any],
    anchor_id: str,
) -> AnchorRect:
    """Resolve an anchor ID from a slot-manifest JSON file or dict in native coordinates."""
    payload = _load_manifest_dict(manifest_source)
    anchors = payload.get("anchors")
    if not isinstance(anchors, Mapping) or anchor_id not in anchors:
        raise KeyError(f"Anchor {anchor_id!r} not found in slot manifest")
    return _rect_from_entry(anchors[anchor_id])


def slot_manifest(
    manifest_source: str | Path | Mapping[str, Any],
    anchor_id: str,
    *,
    panel_rect: tuple[float, float, float, float] | None = None,
) -> AnchorRect:
    """Resolve a slot-manifest anchor and optionally map it into canvas ``panel_rect``."""
    payload = _load_manifest_dict(manifest_source)
    native = resolve_slot_manifest(payload, anchor_id)
    if panel_rect is None:
        return native
    w_pt = float(payload.get("width_pt") or 100.0)
    h_pt = float(payload.get("height_pt") or 100.0)
    return map_rect_to_panel(native, (0.0, 0.0, w_pt, h_pt), panel_rect)


def station_snap(
    panel: PreparedPanel | str | Path,
    station_id: str,
    *,
    panel_rect: tuple[float, float, float, float] | None = None,
) -> AnchorRect:
    """Resolve an ``nf-metro`` station anchor by ID and optionally map into canvas ``panel_rect``."""
    prepared = (
        panel
        if isinstance(panel, PreparedPanel)
        else NfMetroPanelAdapter().prepare(panel, panel_id="metro")
    )
    if station_id not in prepared.anchors:
        available = ", ".join(sorted(prepared.anchors))
        raise KeyError(f"Station {station_id!r} not found in panel {prepared.panel_id!r}; available: {available}")
    native = _rect_from_entry(prepared.anchors[station_id])
    if panel_rect is None:
        return native
    return map_rect_to_panel(native, prepared.viewbox, panel_rect)


def metro_station_placement(
    station: AnchorRect,
    *,
    size: float,
    placement: str = "above",
    gap: float = 6.0,
    dx: float = 0.0,
    dy: float = 0.0,
) -> dict[str, float]:
    """Compute non-overlapping icon box & optical center adjacent to a metro station."""
    if placement not in ("above", "below", "left", "right"):
        raise ValueError(
            f"Unsupported metro station placement {placement!r}; expected 'above', 'below', 'left', or 'right'"
        )
    sz = float(size)
    g = float(gap)
    if placement == "above":
        cx = station.cx + dx
        y = station.y - g - sz + dy
        x = cx - sz / 2.0
        cy = y + sz / 2.0
    elif placement == "below":
        cx = station.cx + dx
        y = station.bottom + g + dy
        x = cx - sz / 2.0
        cy = y + sz / 2.0
    elif placement == "left":
        cy = station.cy + dy
        x = station.x - g - sz + dx
        y = cy - sz / 2.0
        cx = x + sz / 2.0
    else:  # right
        cy = station.cy + dy
        x = station.right + g + dx
        y = cy - sz / 2.0
        cx = x + sz / 2.0
    return {"x": x, "y": y, "cx": cx, "cy": cy, "size": sz}


metro_station = metro_station_placement


def _parse_style(style_str: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for part in style_str.split(";"):
        if ":" not in part:
            continue
        k, v = part.split(":", 1)
        result[k.strip().lower()] = v.strip()
    return result


def _parse_user_number(raw: str | None, default: float = 0.0) -> float:
    if not raw:
        return default
    m = _NUM_RE.match(raw)
    return float(m.group(1)) if m else default


def _resolve_ttf_path(font_weight: str = "400", font_path: str | Path | None = None) -> Path | None:
    if font_path is not None:
        candidate = Path(font_path)
        return candidate if candidate.is_file() else None
    is_bold = font_weight.lower() == "bold" or (font_weight.isdigit() and int(font_weight) >= 600)
    key = 700 if is_bold else 400
    for cand in DEFAULT_ARIAL_TTFS.get(key, []):
        if os.path.exists(cand):
            return Path(cand)
    for cand in DEFAULT_ARIAL_TTFS.get(400, []):
        if os.path.exists(cand):
            return Path(cand)
    return None


def text_edge(
    source: PreparedPanel | str | Path,
    needle: str,
    *,
    edge: str = "right",
    exact: bool = False,
    panel_rect: tuple[float, float, float, float] | None = None,
    font_path: str | Path | None = None,
) -> TextEdgePoint:
    """Locate an SVG ``<text>`` element and measure its edge using ``textLength`` or TTFMetrics."""
    if edge not in ("left", "right", "center", "top", "bottom"):
        raise ValueError(f"Unsupported text edge {edge!r}; expected left/right/center/top/bottom")

    if isinstance(source, PreparedPanel):
        raw_svg = source.raw_svg or f'<svg xmlns="http://www.w3.org/2000/svg">{source.inner_xml}</svg>'
        viewbox = source.viewbox
    elif isinstance(source, Path) or (isinstance(source, str) and not source.lstrip().startswith("<")):
        raw_svg = Path(source).read_text(encoding="utf-8")
        viewbox = parse_viewbox(parse_svg_root(raw_svg))
    else:
        raw_svg = str(source)
        viewbox = parse_viewbox(parse_svg_root(raw_svg))

    root = parse_svg_root(raw_svg)

    matched: tuple[ET.Element, float, float, str] | None = None

    def _walk(el: ET.Element, ox: float, oy: float) -> None:
        nonlocal matched
        if matched is not None:
            return
        tr = el.attrib.get("transform") or ""
        m = _TRANSLATE_RE.search(tr)
        dx = float(m.group(1)) if m else 0.0
        dy = float(m.group(2)) if (m and m.group(2) is not None) else 0.0
        cx, cy = ox + dx, oy + dy
        if local_tag(el.tag) == "text":
            txt = "".join(el.itertext()).strip()
            if (txt == needle) if exact else (needle in txt):
                matched = (el, cx, cy, txt)
                return
        for child in el:
            _walk(child, cx, cy)

    _walk(root, 0.0, 0.0)
    if matched is None:
        raise KeyError(f"Text {needle!r} not found in SVG source")

    el, ox, oy, txt = matched
    style = _parse_style(el.attrib.get("style", ""))
    tx = ox + _parse_user_number(el.attrib.get("x"), 0.0)
    ty = oy + _parse_user_number(el.attrib.get("y"), 0.0)
    font_size = _parse_user_number(style.get("font-size") or el.attrib.get("font-size"), 10.0)
    anchor = (style.get("text-anchor") or el.attrib.get("text-anchor") or "start").strip().lower()
    weight = (style.get("font-weight") or el.attrib.get("font-weight") or "400").strip()

    tl_raw = el.attrib.get("textLength")
    if tl_raw:
        width = _parse_user_number(tl_raw, 0.0)
        measured_by = "textLength"
    else:
        ttf = _resolve_ttf_path(font_weight=weight, font_path=font_path)
        if ttf is not None:
            try:
                width = load_ttf_metrics(str(ttf)).text_width(txt, font_size)
                measured_by = "ttf_metrics"
            except Exception:  # noqa: BLE001
                width = len(txt) * font_size * 0.56
                measured_by = "heuristic"
        else:
            width = len(txt) * font_size * 0.56
            measured_by = "heuristic"

    if anchor == "middle":
        x0 = tx - width / 2.0
    elif anchor == "end":
        x0 = tx - width
    else:
        x0 = tx
    y0 = ty - 0.8 * font_size
    bbox = AnchorRect(x=x0, y=y0, width=width, height=font_size)
    baseline_y = ty

    if panel_rect is not None:
        bbox = map_rect_to_panel(bbox, viewbox, panel_rect)
        baseline_box = map_rect_to_panel(AnchorRect(tx, ty, 0.0, 0.0), viewbox, panel_rect)
        baseline_y = baseline_box.y

    if edge == "left":
        px, py = bbox.x, baseline_y
    elif edge == "right":
        px, py = bbox.right, baseline_y
    elif edge == "center":
        px, py = bbox.cx, bbox.cy
    elif edge == "top":
        px, py = bbox.cx, bbox.y
    else:  # bottom
        px, py = bbox.cx, bbox.bottom

    return TextEdgePoint(
        x=px,
        y=py,
        text=txt,
        edge=edge,
        measured_by=measured_by,
        bbox=bbox,
    )


__all__ = [
    "AnchorRect",
    "TextEdgePoint",
    "map_rect_to_panel",
    "metro_station",
    "metro_station_placement",
    "resolve_slot_manifest",
    "slot_manifest",
    "station_snap",
    "text_edge",
]
