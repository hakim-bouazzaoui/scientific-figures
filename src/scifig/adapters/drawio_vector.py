"""Editable diagrams.net/Draw.io adapter for scientific vector diagrams.

The adapter generates an uncompressed ``.drawio`` source as the canonical
editable artifact and an SVG preview for inspection. Export to PDF/SVG/PNG can
optionally be delegated to a locally installed diagrams.net CLI; it is never
installed or invoked during planning unless execution is explicitly requested.
"""

from __future__ import annotations

import csv
import html
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from .base import adapter_plan


_KIND_STYLE: dict[str, tuple[str, str, bool]] = {
    "DATA": ("#DDF3DE", "#4D4D4D", False),
    "MODEL": ("#E8F0FA", "#0F4D92", False),
    "ILLUSTRATION": ("#F2F2F2", "#767676", True),
    "INCLUDED": ("#EAF6E9", "#5A8B5A", False),
    "EXCLUDED": ("#FBE7E5", "#B64342", False),
}


def _read_table(path: str | Path, *, delimiter: str) -> list[dict[str, str]]:
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(target)
    with target.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter=delimiter))
    if not rows:
        raise ValueError(f"input table is empty: {target}")
    return rows


def _required(rows: list[dict[str, str]], fields: tuple[str, ...], *, table: str) -> None:
    missing = [field for field in fields if field not in rows[0]]
    if missing:
        raise ValueError(f"{table} is missing required column(s): {', '.join(missing)}")


def _as_float(raw: str | None, default: float) -> float:
    if raw is None or not str(raw).strip():
        return default
    return float(raw)


def _layout_nodes(
    nodes: list[dict[str, str]],
    edges: list[dict[str, str]],
    *,
    orientation: str,
    margin: float,
    major_spacing: float,
    minor_spacing: float,
    default_width: float,
    default_height: float,
) -> list[dict[str, Any]]:
    """Return deterministic geometry, respecting complete explicit x/y geometry."""

    ids = [str(node["id"]).strip() for node in nodes]
    if any(not node_id for node_id in ids):
        raise ValueError("node ids must be non-empty")
    if len(ids) != len(set(ids)):
        duplicates = sorted({node_id for node_id in ids if ids.count(node_id) > 1})
        raise ValueError("duplicate node id(s): " + ", ".join(duplicates))

    known = set(ids)
    for edge in edges:
        source = str(edge["source"]).strip()
        target = str(edge["target"]).strip()
        if source not in known or target not in known:
            raise ValueError(f"edge references unknown node: {source!r} -> {target!r}")

    explicit = all(str(node.get("x") or "").strip() and str(node.get("y") or "").strip() for node in nodes)
    geometry: dict[str, tuple[float, float]] = {}

    if explicit:
        for node in nodes:
            geometry[str(node["id"]).strip()] = (float(node["x"]), float(node["y"]))
    else:
        adjacency: dict[str, list[str]] = defaultdict(list)
        indegree = {node_id: 0 for node_id in ids}
        for edge in edges:
            source = str(edge["source"]).strip()
            target = str(edge["target"]).strip()
            adjacency[source].append(target)
            indegree[target] += 1

        level = {node_id: 0 for node_id in ids}
        queue = deque(node_id for node_id in ids if indegree[node_id] == 0)
        visited: list[str] = []
        while queue:
            source = queue.popleft()
            visited.append(source)
            for target in adjacency[source]:
                level[target] = max(level[target], level[source] + 1)
                indegree[target] -= 1
                if indegree[target] == 0:
                    queue.append(target)

        if len(visited) != len(ids):
            fallback_level = max(level.values(), default=0) + 1
            for node_id in ids:
                if node_id not in visited:
                    level[node_id] = fallback_level

        by_level: dict[int, list[str]] = defaultdict(list)
        for node_id in ids:
            by_level[level[node_id]].append(node_id)

        max_members = max((len(members) for members in by_level.values()), default=1)
        max_minor_span = (max_members - 1) * minor_spacing
        for rank in sorted(by_level):
            members = by_level[rank]
            rank_span = (len(members) - 1) * minor_spacing
            offset = (max_minor_span - rank_span) / 2
            for index, node_id in enumerate(members):
                if orientation == "vertical":
                    x = margin + offset + index * minor_spacing
                    y = margin + rank * major_spacing
                else:
                    x = margin + rank * major_spacing
                    y = margin + offset + index * minor_spacing
                geometry[node_id] = (x, y)

    result: list[dict[str, Any]] = []
    for node in nodes:
        node_id = str(node["id"]).strip()
        x, y = geometry[node_id]
        item = dict(node)
        item.update(
            {
                "id": node_id,
                "label": str(node.get("label") or node_id),
                "x": x,
                "y": y,
                "width": _as_float(node.get("width"), default_width),
                "height": _as_float(node.get("height"), default_height),
            }
        )
        result.append(item)
    return result


def _style_for(node: dict[str, Any]) -> tuple[str, str, bool]:
    token = str(node.get("kind") or node.get("status") or "").strip().upper()
    return _KIND_STYLE.get(token, ("#FFFFFF", "#4D4D4D", False))


def _drawio_style(node: dict[str, Any]) -> str:
    fill, stroke, dashed = _style_for(node)
    shape = str(node.get("shape") or "rounded").strip().casefold()
    if shape in {"ellipse", "oval"}:
        shape_bits = "ellipse;"
    elif shape in {"diamond", "rhombus"}:
        shape_bits = "rhombus;"
    else:
        shape_bits = "rounded=1;arcSize=12;"
    dash = "dashed=1;dashPattern=6 4;" if dashed else ""
    return (
        f"{shape_bits}whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};"
        f"strokeWidth=1.5;fontFamily=Arial;fontSize=14;fontColor=#272727;{dash}"
    )


def _drawio_xml(nodes: list[dict[str, Any]], edges: list[dict[str, str]]) -> str:
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<mxfile host="app.diagrams.net" compressed="false">',
        '<diagram id="scifig" name="Page-1">',
        '<mxGraphModel dx="1000" dy="700" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1169" pageHeight="827" math="0" shadow="0">',
        '<root><mxCell id="0"/><mxCell id="1" parent="0"/>',
    ]
    for node in nodes:
        node_id = html.escape(str(node["id"]), quote=True)
        label = html.escape(str(node["label"]), quote=True)
        style = html.escape(_drawio_style(node), quote=True)
        parts.append(
            f'<mxCell id="{node_id}" value="{label}" style="{style}" vertex="1" parent="1">'
            f'<mxGeometry x="{node["x"]:.2f}" y="{node["y"]:.2f}" width="{node["width"]:.2f}" height="{node["height"]:.2f}" as="geometry"/>'
            '</mxCell>'
        )
    for index, edge in enumerate(edges, start=1):
        source = html.escape(str(edge["source"]).strip(), quote=True)
        target = html.escape(str(edge["target"]).strip(), quote=True)
        label = html.escape(str(edge.get("label") or ""), quote=True)
        edge_id = html.escape(str(edge.get("id") or f"edge_{index}"), quote=True)
        style = "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;endArrow=block;endFill=1;strokeColor=#4D4D4D;strokeWidth=1.4;fontFamily=Arial;fontSize=12;"
        parts.append(
            f'<mxCell id="{edge_id}" value="{label}" style="{style}" edge="1" parent="1" source="{source}" target="{target}">'
            '<mxGeometry relative="1" as="geometry"/></mxCell>'
        )
    parts.extend(['</root></mxGraphModel>', '</diagram>', '</mxfile>'])
    return "\n".join(parts) + "\n"


def _wrapped_lines(label: str, limit: int = 22) -> list[str]:
    words = label.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if len(candidate) <= limit:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _svg_preview(nodes: list[dict[str, Any]], edges: list[dict[str, str]]) -> str:
    lookup = {str(node["id"]): node for node in nodes}
    max_x = max(float(node["x"]) + float(node["width"]) for node in nodes) + 50
    max_y = max(float(node["y"]) + float(node["height"]) for node in nodes) + 50
    pieces = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{max_x:.0f}" height="{max_y:.0f}" viewBox="0 0 {max_x:.0f} {max_y:.0f}">',
        '<defs><marker id="arrow" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto"><polygon points="0 0, 10 3.5, 0 7" fill="#4D4D4D"/></marker></defs>',
        '<rect width="100%" height="100%" fill="white"/>',
    ]
    for edge in edges:
        source = lookup[str(edge["source"]).strip()]
        target = lookup[str(edge["target"]).strip()]
        x1 = float(source["x"]) + float(source["width"]) / 2
        y1 = float(source["y"]) + float(source["height"]) / 2
        x2 = float(target["x"]) + float(target["width"]) / 2
        y2 = float(target["y"]) + float(target["height"]) / 2
        if abs(x2 - x1) >= abs(y2 - y1):
            mid = (x1 + x2) / 2
            points = f"{x1:.2f},{y1:.2f} {mid:.2f},{y1:.2f} {mid:.2f},{y2:.2f} {x2:.2f},{y2:.2f}"
            label_x, label_y = mid, (y1 + y2) / 2 - 6
        else:
            mid = (y1 + y2) / 2
            points = f"{x1:.2f},{y1:.2f} {x1:.2f},{mid:.2f} {x2:.2f},{mid:.2f} {x2:.2f},{y2:.2f}"
            label_x, label_y = (x1 + x2) / 2, mid - 6
        pieces.append(
            f'<polyline points="{points}" fill="none" stroke="#4D4D4D" stroke-width="1.5" marker-end="url(#arrow)"/>'
        )
        if edge.get("label"):
            edge_label = html.escape(str(edge["label"]))
            common = f'x="{label_x:.2f}" y="{label_y:.2f}" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="12"'
            pieces.append(f'<text {common} fill="white" stroke="white" stroke-width="4" stroke-linejoin="round">{edge_label}</text>')
            pieces.append(f'<text {common} fill="#272727">{edge_label}</text>')
    for node in nodes:
        x, y = float(node["x"]), float(node["y"])
        width, height = float(node["width"]), float(node["height"])
        fill, stroke, dashed = _style_for(node)
        dash = ' stroke-dasharray="6 4"' if dashed else ""
        shape = str(node.get("shape") or "rounded").strip().casefold()
        if shape in {"ellipse", "oval"}:
            pieces.append(
                f'<ellipse cx="{x+width/2:.2f}" cy="{y+height/2:.2f}" rx="{width/2:.2f}" ry="{height/2:.2f}" fill="{fill}" stroke="{stroke}" stroke-width="1.5"{dash}/>'
            )
        elif shape in {"diamond", "rhombus"}:
            points = f"{x+width/2:.2f},{y:.2f} {x+width:.2f},{y+height/2:.2f} {x+width/2:.2f},{y+height:.2f} {x:.2f},{y+height/2:.2f}"
            pieces.append(f'<polygon points="{points}" fill="{fill}" stroke="{stroke}" stroke-width="1.5"{dash}/>')
        else:
            pieces.append(
                f'<rect x="{x:.2f}" y="{y:.2f}" width="{width:.2f}" height="{height:.2f}" rx="10" ry="10" fill="{fill}" stroke="{stroke}" stroke-width="1.5"{dash}/>'
            )
        lines = _wrapped_lines(str(node["label"]))
        baseline = y + height / 2 - (len(lines) - 1) * 8
        pieces.append(
            f'<text x="{x+width/2:.2f}" y="{baseline:.2f}" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="14" fill="#272727">'
        )
        for index, line in enumerate(lines):
            dy = "0" if index == 0 else "16"
            pieces.append(f'<tspan x="{x+width/2:.2f}" dy="{dy}">{html.escape(line)}</tspan>')
        pieces.append('</text>')
    pieces.append('</svg>')
    return "\n".join(pieces) + "\n"


def plan(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    figure_type = str(spec["figure_type"])
    if figure_type not in {"workflow", "architecture", "mechanism", "graphical-abstract", "concept-schematic"}:
        raise NotImplementedError(f"Draw.io vector adapter does not implement {figure_type!r}")

    inputs = spec.get("inputs") or {}
    nodes_path = inputs.get("nodes")
    edges_path = inputs.get("edges")
    if not nodes_path or not edges_path:
        raise ValueError("drawio-vector requires inputs.nodes and inputs.edges")
    options = spec.get("options") or {}
    delimiter = str(options.get("delimiter", "\t"))
    if delimiter == "\\t":
        delimiter = "\t"

    nodes = _read_table(nodes_path, delimiter=delimiter)
    edges = _read_table(edges_path, delimiter=delimiter)
    _required(nodes, ("id", "label"), table="nodes")
    _required(edges, ("source", "target"), table="edges")

    orientation = str(options.get("orientation") or ("vertical" if figure_type == "workflow" else "horizontal")).casefold()
    if orientation not in {"vertical", "horizontal"}:
        raise ValueError("options.orientation must be vertical or horizontal")
    laid_out = _layout_nodes(
        nodes,
        edges,
        orientation=orientation,
        margin=float(options.get("margin", 50)),
        major_spacing=float(options.get("major_spacing", 230 if orientation == "horizontal" else 140)),
        minor_spacing=float(options.get("minor_spacing", 120 if orientation == "horizontal" else 220)),
        default_width=float(options.get("node_width", 170)),
        default_height=float(options.get("node_height", 68)),
    )

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    output = Path(spec["output"]["path"])
    suffix = output.suffix.lower()
    if suffix not in {".drawio", ".svg", ".pdf", ".png"}:
        raise ValueError("drawio-vector output must be .drawio, .svg, .pdf, or .png")

    source = output if suffix == ".drawio" else out_root / "diagram.drawio"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(_drawio_xml(laid_out, edges), encoding="utf-8")
    preview = out_root / "preview.svg"
    preview.write_text(_svg_preview(laid_out, edges), encoding="utf-8")

    command: list[str] | None = None
    dependencies: list[dict[str, str]] = []
    if suffix != ".drawio":
        executable = str(options.get("executable") or "drawio")
        command = [
            executable,
            "--export",
            "--format",
            suffix.lstrip("."),
            "--output",
            str(output),
            str(source),
        ]
        dependencies = [{"kind": "executable", "name": executable}]

    return adapter_plan(
        renderer_id="drawio-vector",
        figure_type=figure_type,
        output_path=output,
        command=command,
        generated_files=[source, preview],
        dependencies=dependencies,
        notes=[
            "The .drawio source is the editable source of truth.",
            "preview.svg is generated for review; PDF/SVG/PNG final export may use the optional diagrams.net CLI.",
            "Node positions are deterministic; complete explicit x/y coordinates override auto-layout.",
        ],
        analysis={
            "node_count": len(laid_out),
            "edge_count": len(edges),
            "orientation": orientation,
            "source_drawio": str(source),
            "preview_svg": str(preview),
        },
    )
