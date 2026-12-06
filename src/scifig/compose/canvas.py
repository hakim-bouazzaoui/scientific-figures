"""Pure-vector multi-backend CompositeCanvas enforcing W3C 96-DPI px / 72-DPI pt parity."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from .adapters import (
    PreparedPanel,
    detect_svg_backend,
    get_panel_adapter,
)
from .anchors import (
    metro_station_placement,
    resolve_slot_manifest,
    station_snap,
    text_edge,
)
from .icons import (
    BUILTIN_ICONS,
    VectorIconSpec,
    load_registered_asset_icon,
    render_icon,
)
from .svg_dom import MM_TO_PT, PT_TO_PX

_SAFE_RE = re.compile(r"[^A-Za-z0-9_]+")


def _extract_tokens_dict(tokens: Mapping[str, Any] | Any | None) -> dict[str, Any]:
    """Normalize plain dict, duck-typed StyleTokens, or scifig.tokens object to a dict."""
    if tokens is None:
        return {}
    if isinstance(tokens, Mapping):
        return dict(tokens)
    if hasattr(tokens, "to_dict") and callable(tokens.to_dict):
        result = tokens.to_dict()
        if isinstance(result, Mapping):
            return dict(result)
    try:
        from ..tokens import tokens_to_dict  # lazy optional import

        result = tokens_to_dict(tokens)
        if isinstance(result, Mapping):
            return dict(result)
    except Exception:  # noqa: BLE001
        pass
    return {}


@dataclass
class PlacedPanel:
    """A prepared vector panel placed onto a CompositeCanvas with optional overlays."""

    prepared: PreparedPanel
    label: str | None = None
    x_pt: float | None = None
    y_pt: float | None = None
    width_pt: float | None = None
    height_pt: float | None = None
    export_module: bool = False
    module_name: str | None = None
    panel_overlays: list[str] = field(default_factory=list)
    computed_x_pt: float = 0.0
    computed_y_pt: float = 0.0
    computed_w_pt: float = 0.0
    computed_h_pt: float = 0.0
    label_x_pt: float | None = None
    label_y_pt: float | None = None


class CompositeCanvas:
    """Multi-backend pure-vector SVG compositor with 96-DPI px / 72-DPI pt parity."""

    def __init__(
        self,
        *,
        width_mm: float | None = None,
        gap_mm: float = 6.0,
        margin_mm: tuple[float, float, float, float] | list[float] = (3.0, 3.0, 3.0, 3.0),
        mode: str = "vertical_stack",
        background: str | None = "#FFFFFF",
        tokens: Mapping[str, Any] | Any | None = None,
        figure_id: str = "figure",
        label_gutter_pt: float = 12.0,
    ) -> None:
        if mode not in ("vertical_stack", "absolute"):
            raise ValueError(f"Unsupported canvas layout mode {mode!r}; expected 'vertical_stack' or 'absolute'")
        tok = _extract_tokens_dict(tokens)
        geom = tok.get("geometry") if isinstance(tok.get("geometry"), Mapping) else {}
        typo = tok.get("typography") if isinstance(tok.get("typography"), Mapping) else {}
        colors = tok.get("colors") if isinstance(tok.get("colors"), Mapping) else {}
        neutrals = colors.get("neutrals") if isinstance(colors.get("neutrals"), Mapping) else {}
        semantic = colors.get("semantic") if isinstance(colors.get("semantic"), Mapping) else {}

        resolved_w_mm = width_mm if width_mm is not None else float(geom.get("width_mm", 170.0))
        if resolved_w_mm <= 0:
            raise ValueError(f"width_mm must be positive, got {resolved_w_mm}")
        if len(margin_mm) != 4:
            raise ValueError("margin_mm must have 4 elements: [top, right, bottom, left]")

        self.figure_id = str(figure_id)
        self.mode = mode
        self.width_mm = float(resolved_w_mm)
        self.width_pt = round(self.width_mm * MM_TO_PT, 2)
        self.gap_mm = float(gap_mm)
        self.gap_pt = round(self.gap_mm * MM_TO_PT, 2)
        self.margin_mm = tuple(float(v) for v in margin_mm)
        self.margin_pt = tuple(round(v * MM_TO_PT, 2) for v in self.margin_mm)
        self.background = background
        self.label_gutter_pt = float(label_gutter_pt)

        self.tokens = tok
        self.font_family = str(typo.get("resolved_family") or "Liberation Sans")
        self.panel_label_pt = float(typo.get("panel_label_pt") or 11.0)
        self.ink_color = str(neutrals.get("ink") or "#111827")
        self.stroke_color = str(neutrals.get("slate_dark") or "#1E293B")
        self.accent_color = str(semantic.get("primary") or "#0F4D92")

        self.panels: list[PlacedPanel] = []
        self._panel_by_id: dict[str, PlacedPanel] = {}
        self.canvas_overlays: list[str] = []

    def add_panel(
        self,
        svg_source: str | Path | PreparedPanel,
        *,
        backend: str = "auto",
        panel_id: str | None = None,
        label: str | None = None,
        x_mm: float | None = None,
        y_mm: float | None = None,
        width_mm: float | None = None,
        height_mm: float | None = None,
        anchors_path: str | Path | None = None,
        export_module: bool = False,
        module_name: str | None = None,
        prefix: str | None = None,
        color_mode: str = "light",
    ) -> PlacedPanel:
        """Prepare and register a vector panel onto the canvas."""
        idx = len(self.panels)
        pid = panel_id or (svg_source.panel_id if isinstance(svg_source, PreparedPanel) else f"panel_{idx + 1}")
        if pid in self._panel_by_id:
            raise ValueError(f"Duplicate panel_id {pid!r} in CompositeCanvas")

        if isinstance(svg_source, PreparedPanel):
            prepared = svg_source
        else:
            resolved_backend = detect_svg_backend(svg_source) if backend == "auto" else backend
            adapter = get_panel_adapter(resolved_backend)
            safe_pid = _SAFE_RE.sub("_", pid).strip("_") or f"p{idx + 1}"
            pfx = prefix if prefix is not None else f"p{idx + 1}_{safe_pid}_"
            prepared = adapter.prepare(
                svg_source,
                panel_id=pid,
                prefix=pfx,
                anchors_path=anchors_path,
                color_mode=color_mode,
            )

        placed = PlacedPanel(
            prepared=prepared,
            label=label,
            x_pt=round(x_mm * MM_TO_PT, 2) if x_mm is not None else None,
            y_pt=round(y_mm * MM_TO_PT, 2) if y_mm is not None else None,
            width_pt=round(width_mm * MM_TO_PT, 2) if width_mm is not None else None,
            height_pt=round(height_mm * MM_TO_PT, 2) if height_mm is not None else None,
            export_module=bool(export_module),
            module_name=module_name,
        )
        self.panels.append(placed)
        self._panel_by_id[pid] = placed
        return placed

    def get_panel(self, panel_id: str) -> PlacedPanel:
        if panel_id not in self._panel_by_id:
            raise KeyError(f"Panel {panel_id!r} not found in CompositeCanvas")
        return self._panel_by_id[panel_id]

    def _resolve_icon(
        self,
        icon: str | VectorIconSpec,
        *,
        assets_dir: str | Path | None = None,
    ) -> str | VectorIconSpec:
        if isinstance(icon, VectorIconSpec) or icon in BUILTIN_ICONS:
            return icon
        search_dir = Path(assets_dir) if assets_dir is not None else Path(".scifig/assets")
        return load_registered_asset_icon(icon, assets_dir=search_dir)

    def add_icon(
        self,
        icon: str | VectorIconSpec,
        *,
        panel_id: str | None = None,
        cx: float,
        cy: float,
        size: float = 18.0,
        stroke: str | None = None,
        accent: str | None = None,
        opacity: float = 1.0,
        fit: str = "ink",
        assets_dir: str | Path | None = None,
    ) -> str:
        """Render and attach a 2D orthographic or registered vector icon to a panel or canvas."""
        resolved = self._resolve_icon(icon, assets_dir=assets_dir)
        svg_g = render_icon(
            resolved,
            cx=cx,
            cy=cy,
            size=size,
            stroke=stroke or self.stroke_color,
            accent=accent,
            opacity=opacity,
            fit=fit,
        )
        if panel_id is not None:
            self.get_panel(panel_id).panel_overlays.append(svg_g)
        else:
            self.canvas_overlays.append(svg_g)
        return svg_g

    def add_metro_station_icon(
        self,
        panel_id: str,
        station_id: str,
        icon: str | VectorIconSpec,
        *,
        placement: str = "above",
        size: float = 36.0,
        gap: float = 6.0,
        stroke: str | None = None,
        accent: str | None = None,
        opacity: float = 1.0,
        dx: float = 0.0,
        dy: float = 0.0,
        fit: str = "ink",
        assets_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        """Place a vector icon cleanly adjacent to a named nf-metro station marker."""
        placed = self.get_panel(panel_id)
        station = station_snap(placed.prepared, station_id)
        pos = metro_station_placement(station, size=size, placement=placement, gap=gap, dx=dx, dy=dy)
        svg_g = self.add_icon(
            icon,
            panel_id=panel_id,
            cx=pos["cx"],
            cy=pos["cy"],
            size=pos["size"],
            stroke=stroke,
            accent=accent,
            opacity=opacity,
            fit=fit,
            assets_dir=assets_dir,
        )
        return {"position": pos, "svg": svg_g}

    def add_overlay_from_spec(
        self,
        panel_id: str,
        overlay: Mapping[str, Any],
        *,
        assets_dir: str | Path | None = None,
    ) -> str:
        """Apply a declarative overlay dict from compose.yaml onto a panel."""
        icon_name = overlay.get("icon")
        if not icon_name:
            raise ValueError(f"Overlay on panel {panel_id!r} requires 'icon'")
        size = float(overlay.get("size", 24.0))
        stroke = overlay.get("stroke")
        accent = overlay.get("accent")
        opacity = float(overlay.get("opacity", 1.0))
        fit = str(overlay.get("fit", "ink"))
        anchor = overlay.get("anchor") or {}
        if not isinstance(anchor, Mapping):
            raise ValueError(f"Overlay anchor on panel {panel_id!r} must be a mapping")

        atype = str(anchor.get("type", "absolute")).strip().lower()
        placed = self.get_panel(panel_id)

        if atype == "metro_station":
            res = self.add_metro_station_icon(
                panel_id,
                str(anchor["station_id"]),
                str(icon_name),
                placement=str(anchor.get("placement", "above")),
                size=size,
                gap=float(anchor.get("gap", 6.0)),
                stroke=str(stroke) if stroke else None,
                accent=str(accent) if accent else None,
                opacity=opacity,
                dx=float(anchor.get("dx", 0.0)),
                dy=float(anchor.get("dy", 0.0)),
                fit=fit,
                assets_dir=assets_dir,
            )
            return res["svg"]

        if atype == "slot_manifest":
            aid = str(anchor["anchor_id"])
            manifest_src = anchor.get("manifest") or placed.prepared.metadata.get("anchors_manifest") or {"anchors": placed.prepared.anchors}
            rect = resolve_slot_manifest(manifest_src, aid)
            cx = rect.cx + float(anchor.get("dx", 0.0))
            cy = rect.cy + float(anchor.get("dy", 0.0))
            return self.add_icon(
                str(icon_name),
                panel_id=panel_id,
                cx=cx,
                cy=cy,
                size=size,
                stroke=str(stroke) if stroke else None,
                accent=str(accent) if accent else None,
                opacity=opacity,
                fit=fit,
                assets_dir=assets_dir,
            )

        if atype == "text_edge":
            pt = text_edge(
                placed.prepared,
                str(anchor["text"]),
                edge=str(anchor.get("edge", "right")),
                exact=bool(anchor.get("exact", False)),
            )
            cx = pt.x + float(anchor.get("dx", 0.0))
            cy = pt.y + float(anchor.get("dy", 0.0))
            return self.add_icon(
                str(icon_name),
                panel_id=panel_id,
                cx=cx,
                cy=cy,
                size=size,
                stroke=str(stroke) if stroke else None,
                accent=str(accent) if accent else None,
                opacity=opacity,
                fit=fit,
                assets_dir=assets_dir,
            )

        # Default: absolute panel coordinates (cx, cy)
        cx = float(anchor.get("cx", overlay.get("cx", 0.0)))
        cy = float(anchor.get("cy", overlay.get("cy", 0.0)))
        return self.add_icon(
            str(icon_name),
            panel_id=panel_id,
            cx=cx,
            cy=cy,
            size=size,
            stroke=str(stroke) if stroke else None,
            accent=str(accent) if accent else None,
            opacity=opacity,
            fit=fit,
            assets_dir=assets_dir,
        )

    def _compute_layout(self) -> float:
        """Solve panel positions in physical pt and return total canvas height in pt."""
        mt, mr, mb, ml = self.margin_pt
        has_labels = any(bool(p.label) for p in self.panels)
        gutter = self.label_gutter_pt if has_labels else 0.0
        default_panel_x = round(ml + gutter, 2)
        default_panel_w = round(max(10.0, self.width_pt - default_panel_x - mr), 2)

        if not self.panels:
            return round(mt + mb + 20.0, 2)

        if self.mode == "vertical_stack":
            cur_y = mt
            for idx, panel in enumerate(self.panels):
                _, _, vbw, vbh = panel.prepared.viewbox
                aspect = (vbh / vbw) if vbw > 0 else 0.5
                px = panel.x_pt if panel.x_pt is not None else default_panel_x
                pw = panel.width_pt if panel.width_pt is not None else default_panel_w
                ph = panel.height_pt if panel.height_pt is not None else round(pw * aspect, 2)
                py = panel.y_pt if panel.y_pt is not None else round(cur_y, 2)

                panel.computed_x_pt = px
                panel.computed_y_pt = py
                panel.computed_w_pt = pw
                panel.computed_h_pt = ph
                if panel.label:
                    panel.label_x_pt = round(max(2.0, ml), 2)
                    panel.label_y_pt = round(py + self.panel_label_pt * 0.9, 2)
                else:
                    panel.label_x_pt = None
                    panel.label_y_pt = None
                cur_y = py + ph + (self.gap_pt if idx < len(self.panels) - 1 else 0.0)
            return round(cur_y + mb, 2)

        # Absolute mode
        max_bottom = mt
        for panel in self.panels:
            _, _, vbw, vbh = panel.prepared.viewbox
            aspect = (vbh / vbw) if vbw > 0 else 0.5
            px = panel.x_pt if panel.x_pt is not None else default_panel_x
            py = panel.y_pt if panel.y_pt is not None else mt
            pw = panel.width_pt if panel.width_pt is not None else default_panel_w
            ph = panel.height_pt if panel.height_pt is not None else round(pw * aspect, 2)
            panel.computed_x_pt = px
            panel.computed_y_pt = py
            panel.computed_w_pt = pw
            panel.computed_h_pt = ph
            if panel.label:
                panel.label_x_pt = round(max(2.0, px - self.label_gutter_pt), 2)
                panel.label_y_pt = round(py + self.panel_label_pt * 0.9, 2)
            else:
                panel.label_x_pt = None
                panel.label_y_pt = None
            max_bottom = max(max_bottom, py + ph)
        return round(max_bottom + mb, 2)

    def canvas_dimensions(self) -> dict[str, float]:
        """Return exact 72-DPI pt, 96-DPI px, and mm dimensions of the composite canvas."""
        total_h_pt = self._compute_layout()
        w_pt = self.width_pt
        h_pt = round(total_h_pt, 2)
        w_px = round(w_pt * PT_TO_PX, 2)
        h_px = round(h_pt * PT_TO_PX, 2)
        return {
            "width_mm": round(self.width_mm, 2),
            "height_mm": round(h_pt / MM_TO_PT, 2),
            "width_pt": w_pt,
            "height_pt": h_pt,
            "width_px": w_px,
            "height_px": h_px,
        }

    def _render_nested_panel(self, panel: PlacedPanel, *, x_pt: float, y_pt: float, w_pt: float, h_pt: float) -> str:
        vbx, vby, vbw, vbh = panel.prepared.viewbox
        overlay_block = ""
        if panel.panel_overlays:
            overlay_block = "\n  " + "\n  ".join(panel.panel_overlays)
        return (
            f'  <svg x="{x_pt:.2f}" y="{y_pt:.2f}" width="{w_pt:.2f}" height="{h_pt:.2f}" '
            f'viewBox="{vbx:.2f} {vby:.2f} {vbw:.2f} {vbh:.2f}" preserveAspectRatio="xMidYMid meet">\n'
            f"{panel.prepared.inner_xml}{overlay_block}\n"
            f"  </svg>"
        )

    def to_svg(self) -> str:
        """Assemble the full pure-vector composite SVG string with exact 96/72 DPI parity."""
        dims = self.canvas_dimensions()
        w_pt, h_pt = dims["width_pt"], dims["height_pt"]
        w_px, h_px = dims["width_px"], dims["height_px"]

        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            (
                f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                f'width="{w_px:.2f}" height="{h_px:.2f}" viewBox="0 0 {w_pt:.2f} {h_pt:.2f}">'
            ),
        ]
        if self.background and self.background.lower() not in ("none", "transparent"):
            lines.append(
                f'  <rect x="0" y="0" width="{w_pt:.2f}" height="{h_pt:.2f}" fill="{xml_escape(self.background)}"/>'
            )

        for panel in self.panels:
            lines.append(
                self._render_nested_panel(
                    panel,
                    x_pt=panel.computed_x_pt,
                    y_pt=panel.computed_y_pt,
                    w_pt=panel.computed_w_pt,
                    h_pt=panel.computed_h_pt,
                )
            )

        for overlay_svg in self.canvas_overlays:
            lines.append(f"  {overlay_svg}")

        # Paint standalone panel letters LAST so they can never be occluded by nested SVGs.
        font_stack = f"{self.font_family}, Arial, sans-serif"
        for panel in self.panels:
            if panel.label and panel.label_x_pt is not None and panel.label_y_pt is not None:
                lines.append(
                    f'  <text x="{panel.label_x_pt:.2f}" y="{panel.label_y_pt:.2f}" '
                    f'font-family="{xml_escape(font_stack)}" '
                    f'font-size="{self.panel_label_pt:.2f}" font-weight="bold" '
                    f'fill="{xml_escape(self.ink_color)}">{xml_escape(panel.label)}</text>'
                )

        lines.append("</svg>")
        return "\n".join(lines) + "\n"

    def export_module_svg(self, panel_id: str, *, pad_pt: float = 6.0) -> tuple[str, float, float]:
        """Render a single constitutive panel (with its overlays) as a standalone full-width SVG."""
        self._compute_layout()
        panel = self.get_panel(panel_id)
        _, mr, _, ml = self.margin_pt
        inner_w_pt = round(max(10.0, self.width_pt - ml - mr), 2)
        _, _, vbw, vbh = panel.prepared.viewbox
        aspect = (vbh / vbw) if vbw > 0 else 0.5
        inner_h_pt = round(inner_w_pt * aspect, 2)

        mod_w_pt = self.width_pt
        mod_h_pt = round(inner_h_pt + 2.0 * pad_pt, 2)
        mod_w_px = round(mod_w_pt * PT_TO_PX, 2)
        mod_h_px = round(mod_h_pt * PT_TO_PX, 2)
        mod_h_mm = round(mod_h_pt / MM_TO_PT, 2)

        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            (
                f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                f'width="{mod_w_px:.2f}" height="{mod_h_px:.2f}" viewBox="0 0 {mod_w_pt:.2f} {mod_h_pt:.2f}">'
            ),
        ]
        if self.background and self.background.lower() not in ("none", "transparent"):
            lines.append(
                f'  <rect x="0" y="0" width="{mod_w_pt:.2f}" height="{mod_h_pt:.2f}" fill="{xml_escape(self.background)}"/>'
            )
        lines.append(
            self._render_nested_panel(
                panel,
                x_pt=ml,
                y_pt=pad_pt,
                w_pt=inner_w_pt,
                h_pt=inner_h_pt,
            )
        )
        lines.append("</svg>")
        return "\n".join(lines) + "\n", round(self.width_mm, 2), mod_h_mm

    def geometry_manifest(
        self,
        *,
        alignment_groups: list[dict[str, Any]] | None = None,
        exemptions: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Return a geometry manifest directly compatible with ``scifig.layout.audit_alignment_manifest``."""
        dims = self.canvas_dimensions()
        total_h = dims["height_pt"]
        boxes: dict[str, list[float]] = {}
        for panel in self.panels:
            # Bottom-up [left, bottom, right, top] in physical points matching scifig.layout.
            left = round(panel.computed_x_pt, 4)
            right = round(panel.computed_x_pt + panel.computed_w_pt, 4)
            bottom = round(total_h - (panel.computed_y_pt + panel.computed_h_pt), 4)
            top = round(total_h - panel.computed_y_pt, 4)
            boxes[panel.prepared.panel_id] = [left, bottom, right, top]

        return {
            "schema_version": 1,
            "units": "pt",
            "figure_id": self.figure_id,
            "canvas_pt": {"width": dims["width_pt"], "height": dims["height_pt"]},
            "canvas_mm": {"width": dims["width_mm"], "height": dims["height_mm"]},
            "plot_boxes_pt": boxes,
            "tight_boxes_pt": boxes,
            "alignment_groups": list(alignment_groups or []),
            "exemptions": list(exemptions or []),
        }


__all__ = ["CompositeCanvas", "PlacedPanel"]
