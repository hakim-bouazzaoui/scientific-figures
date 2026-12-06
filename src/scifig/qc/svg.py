"""SVG XML, composition, CSS portability, typography, and metadata QC primitives."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

from .common import (
    NON_RENDER_TAGS,
    _finding,
    apply_matrix,
    compose_matrix,
    local_tag,
    matrix_y_scale,
    parse_css_rules,
    parse_float_attr,
    parse_svg_color_rgba,
    parse_svg_length_mm,
    parse_svg_length_parts,
    parse_svg_length_user,
    parse_transform_matrix,
    parse_viewbox,
    rect_overlap_metrics,
    resolve_css_props,
    sha256_file,
    transform_bbox,
)
from .editorial import audit_svg_editorial_root, audit_text_hygiene

_UNSUPPORTED_CSS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("light-dark(", re.compile(r"light-dark\s*\(", re.IGNORECASE)),
    ("var(--", re.compile(r"var\s*\(\s*--", re.IGNORECASE)),
    ("color-mix(", re.compile(r"color-mix\s*\(", re.IGNORECASE)),
    (
        "@media (prefers-color-scheme",
        re.compile(r"@media[^{;]*prefers-color-scheme", re.IGNORECASE),
    ),
)

_SVGLITE_SELECTOR_RE = re.compile(r"\.svglite\b")
_ROOT_PANEL_LETTER_RE = re.compile(r"^[A-Za-z][.)]?$")


def _compute_root_scale_pt_per_user(
    width_mm: float | None,
    height_mm: float | None,
    viewbox: tuple[float, float, float, float] | None,
) -> float:
    if viewbox is not None:
        _, _, vb_w, vb_h = viewbox
        if height_mm is not None and vb_h > 0.0:
            return (height_mm * 72.0 / 25.4) / vb_h
        if width_mm is not None and vb_w > 0.0:
            return (width_mm * 72.0 / 25.4) / vb_w
    return 72.0 / 96.0


def _font_size_to_pt(
    raw: str | None,
    *,
    root_pt_per_user: float,
    nested_scale: float,
) -> float | None:
    parts = parse_svg_length_parts(raw)
    if parts is None:
        return None
    val, unit = parts
    if val <= 0.0 or unit == "%":
        return None
    if unit == "pt":
        return val * nested_scale
    if unit == "pc":
        return val * 12.0 * nested_scale
    if unit == "mm":
        return val * (72.0 / 25.4) * nested_scale
    if unit == "cm":
        return val * (720.0 / 25.4) * nested_scale
    if unit == "in":
        return val * 72.0 * nested_scale
    if unit in ("", "px"):
        return val * root_pt_per_user * nested_scale
    return None


def _parse_font_families(raw: str | None) -> list[str]:
    if not raw:
        return []
    out: list[str] = []
    for part in raw.split(","):
        cleaned = part.strip().strip("\"'").strip()
        if cleaned:
            out.append(cleaned)
    return out


def _nested_svg_geometry(
    element: ET.Element,
    parent_ctm: tuple[float, float, float, float, float, float],
    parent_vp_w: float,
    parent_vp_h: float,
) -> tuple[
    tuple[float, float, float, float],
    tuple[float, float, float, float, float, float],
    tuple[float, float, float, float],
]:
    nx = parse_svg_length_user(element.attrib.get("x"), reference=parent_vp_w, default=0.0)
    ny = parse_svg_length_user(element.attrib.get("y"), reference=parent_vp_h, default=0.0)
    nw = parse_svg_length_user(element.attrib.get("width"), reference=parent_vp_w, default=parent_vp_w)
    nh = parse_svg_length_user(element.attrib.get("height"), reference=parent_vp_h, default=parent_vp_h)

    parent_bbox = transform_bbox(parent_ctm, nx, ny, nx + nw, ny + nh)
    vb = parse_viewbox(element.attrib.get("viewBox"))
    if vb is not None and nw > 0.0 and nh > 0.0:
        vx, vy, vw, vh = vb
        par = (element.attrib.get("preserveAspectRatio") or "xMidYMid meet").strip().lower()
        if par == "none":
            sx, sy = nw / vw, nh / vh
            tx, ty = nx - vx * sx, ny - vy * sy
        else:
            s = min(nw / vw, nh / vh)
            sx, sy = s, s
            tx = nx + (nw - vw * s) * 0.5 - vx * s
            ty = ny + (nh - vh * s) * 0.5 - vy * s
        nested_ctm = compose_matrix(parent_ctm, (sx, 0.0, 0.0, sy, tx, ty))
        return parent_bbox, nested_ctm, (vx, vy, vw, vh)

    nested_ctm = compose_matrix(parent_ctm, (1.0, 0.0, 0.0, 1.0, nx, ny))
    return parent_bbox, nested_ctm, (0.0, 0.0, nw, nh)


def _is_opaque_solid_rect(props: dict[str, str], opacity_mult: float) -> bool:
    fill_raw = props.get("fill")
    if fill_raw is None:
        # SVG default fill is solid black unless overridden by CSS/presentation attribute
        rgba: tuple[int, int, int, float] | None = (0, 0, 0, 1.0)
    else:
        val = fill_raw.strip().lower()
        if val in ("none", "transparent") or val.startswith("url("):
            return False
        rgba = parse_svg_color_rgba(fill_raw)
    if rgba is None:
        return False
    fill_op = parse_float_attr(props.get("fill-opacity"), 1.0)
    eff_alpha = rgba[3] * max(0.0, min(1.0, fill_op)) * opacity_mult
    return eff_alpha >= 0.85


def _estimate_root_panel_letter_bbox(
    element: ET.Element,
    label: str,
    props: dict[str, str],
    ctm: tuple[float, float, float, float, float, float],
    vp_w: float,
    vp_h: float,
) -> tuple[float, float, float, float]:
    raw_x = element.attrib.get("x")
    raw_y = element.attrib.get("y")
    if raw_x is None or raw_y is None:
        for child in element:
            if local_tag(child) == "tspan":
                if raw_x is None and child.attrib.get("x") is not None:
                    raw_x = child.attrib.get("x")
                if raw_y is None and child.attrib.get("y") is not None:
                    raw_y = child.attrib.get("y")
                break
    lx = parse_svg_length_user(raw_x, reference=vp_w, default=0.0)
    ly = parse_svg_length_user(raw_y, reference=vp_h, default=0.0)
    gx, gy = apply_matrix(ctm, lx, ly)
    fs_local = parse_svg_length_user(props.get("font-size"), reference=12.0, default=12.0)
    fs = max(1.0, fs_local * matrix_y_scale(ctm))
    est_w = max(0.6 * fs, len(label) * 0.62 * fs)

    anchor = props.get("text-anchor", "start").strip().lower()
    if anchor == "middle":
        x0, x1 = gx - est_w * 0.5, gx + est_w * 0.5
    elif anchor == "end":
        x0, x1 = gx - est_w, gx
    else:
        x0, x1 = gx, gx + est_w

    baseline = props.get("dominant-baseline", "alphabetic").strip().lower()
    if baseline in ("hanging", "text-before-edge", "top"):
        y0, y1 = gy, gy + fs
    elif baseline in ("middle", "central"):
        y0, y1 = gy - 0.5 * fs, gy + 0.5 * fs
    else:
        y0, y1 = gy - 0.85 * fs, gy + 0.2 * fs
    return (x0, y0, x1, y1)


def _subtree_has_svglite_class(node: ET.Element) -> bool:
    for elem in node.iter():
        if "svglite" in elem.attrib.get("class", "").split():
            return True
    return False


def extract_svg_summary(path: str | Path) -> dict[str, Any]:
    """Extract physical dimensions, aspect ratio, and visible text strings from an SVG."""
    target = Path(path)
    raw = target.read_text(encoding="utf-8", errors="replace")
    root = ET.fromstring(raw)
    width_mm = parse_svg_length_mm(root.attrib.get("width"))
    height_mm = parse_svg_length_mm(root.attrib.get("height"))
    vb = parse_viewbox(root.attrib.get("viewBox"))

    aspect: float | None = None
    if width_mm is not None and height_mm is not None and height_mm > 0.0:
        aspect = width_mm / height_mm
    elif vb is not None and vb[3] > 0.0:
        aspect = vb[2] / vb[3]

    texts: list[str] = []

    def _collect(el: ET.Element) -> None:
        tag = local_tag(el)
        if tag in NON_RENDER_TAGS:
            return
        style_str = (el.attrib.get("style") or "").lower()
        if "display:none" in style_str.replace(" ", "") or el.attrib.get("display", "").strip().lower() == "none":
            return
        if "visibility:hidden" in style_str.replace(" ", "") or el.attrib.get("visibility", "").strip().lower() == "hidden":
            return
        if tag == "text":
            txt = "".join(el.itertext()).strip()
            if txt:
                texts.append(txt)
            return
        for child in el:
            _collect(child)

    _collect(root)
    return {
        "width_mm": round(width_mm, 2) if width_mm is not None else None,
        "height_mm": round(height_mm, 2) if height_mm is not None else None,
        "aspect": aspect,
        "texts": texts,
    }


def audit_svg(
    path: str | Path,
    *,
    editorial: bool = False,
) -> dict[str, Any]:
    """Audit SVG XML validity, viewport geometry, CSS portability, composition, typography, and optional editorial rules."""

    target = Path(path)
    if not target.is_file() or target.stat().st_size == 0:
        return {
            "path": str(target),
            "kind": "svg",
            "findings": [
                _finding(
                    "error",
                    "missing_or_empty",
                    "SVG output is missing or empty",
                )
            ],
        }

    raw = target.read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        return {
            "path": str(target),
            "kind": "svg",
            "findings": [
                _finding(
                    "error",
                    "missing_or_empty",
                    "SVG output is missing or empty",
                )
            ],
        }

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        return {
            "path": str(target),
            "kind": "svg",
            "sha256": sha256_file(target),
            "findings": [
                _finding(
                    "error",
                    "invalid_svg_xml",
                    f"SVG XML could not be parsed: {exc}",
                )
            ],
        }

    findings: list[dict[str, Any]] = []
    root_tag = local_tag(root)
    if root_tag != "svg":
        findings.append(
            _finding(
                "error",
                "invalid_svg_root",
                f"expected <svg> root element, got <{root_tag}>",
            )
        )

    view_box = root.attrib.get("viewBox")
    parsed_vb = parse_viewbox(view_box)
    if not view_box or not view_box.strip():
        findings.append(
            _finding(
                "warning",
                "missing_viewbox",
                "SVG root element is missing a viewBox attribute",
            )
        )

    width_attr = root.attrib.get("width")
    height_attr = root.attrib.get("height")
    if not width_attr or not height_attr:
        findings.append(
            _finding(
                "warning",
                "missing_dimensions",
                "SVG root element is missing explicit width or height attributes",
                width=width_attr,
                height=height_attr,
            )
        )

    width_mm_raw = parse_svg_length_mm(width_attr)
    height_mm_raw = parse_svg_length_mm(height_attr)
    width_mm = round(width_mm_raw, 2) if width_mm_raw is not None else None
    height_mm = round(height_mm_raw, 2) if height_mm_raw is not None else None
    root_pt_per_user = _compute_root_scale_pt_per_user(width_mm_raw, height_mm_raw, parsed_vb)

    if parsed_vb is not None:
        root_vp_w, root_vp_h = parsed_vb[2], parsed_vb[3]
    else:
        root_vp_w = (width_mm_raw * 96.0 / 25.4) if width_mm_raw is not None else parse_float_attr(width_attr, 0.0)
        root_vp_h = (height_mm_raw * 96.0 / 25.4) if height_mm_raw is not None else parse_float_attr(height_attr, 0.0)

    # Duplicate SVG id detection (error)
    id_counts: Counter[str] = Counter()
    for elem in root.iter():
        elem_id = (elem.attrib.get("id") or "").strip()
        if elem_id:
            id_counts[elem_id] += 1
    dup_ids = sorted(k for k, v in id_counts.items() if v > 1)
    if dup_ids:
        preview = ", ".join(dup_ids[:8])
        suffix = f" (+{len(dup_ids) - 8} more)" if len(dup_ids) > 8 else ""
        findings.append(
            _finding(
                "error",
                "duplicate_svg_ids",
                f"SVG contains {len(dup_ids)} duplicate id attribute(s): {preview}{suffix}",
                duplicate_ids=dup_ids,
                count=len(dup_ids),
            )
        )

    # Unsupported CSS detection across <style> elements and inline style/color attributes
    css_hits: dict[tuple[str, str], int] = {}
    for elem in root.iter():
        tag = local_tag(elem)
        if tag == "style":
            css_text = "".join(elem.itertext())
            for feat_label, pattern in _UNSUPPORTED_CSS_PATTERNS:
                if pattern.search(css_text):
                    css_hits[(feat_label, "<style>")] = css_hits.get((feat_label, "<style>"), 0) + 1
        inline_style = elem.attrib.get("style", "")
        if inline_style:
            for feat_label, pattern in _UNSUPPORTED_CSS_PATTERNS:
                if pattern.search(inline_style):
                    css_hits[(feat_label, "inline style")] = css_hits.get((feat_label, "inline style"), 0) + 1
        for color_attr in ("fill", "stroke", "color", "stop-color"):
            attr_val = elem.attrib.get(color_attr, "")
            if attr_val:
                for feat_label, pattern in _UNSUPPORTED_CSS_PATTERNS:
                    if pattern.search(attr_val):
                        css_hits[(feat_label, f"{color_attr} attribute")] = (
                            css_hits.get((feat_label, f"{color_attr} attribute"), 0) + 1
                        )

    for (feat_label, source_where), hit_count in css_hits.items():
        findings.append(
            _finding(
                "warning",
                "svg_unsupported_css",
                f"SVG uses unsupported CSS feature {feat_label!r} in {source_where} ({hit_count} occurrence(s))",
                feature=feat_label,
                source=source_where,
                count=hit_count,
            )
        )

    # Tree traversal for text hygiene, external images, font metadata, unscoped svglite CSS,
    # nested opaque background rects, and panel-letter occlusion.
    css_rules = parse_css_rules(root)
    total_text_chars = 0
    saw_replacement_glyph = False
    saw_unscoped_svglite = False
    font_sizes_pt: list[float] = []
    font_families_set: set[str] = set()

    paint_order = 0
    root_panel_letters: list[tuple[int, str, tuple[float, float, float, float]]] = []
    root_occluders: list[tuple[int, str, tuple[float, float, float, float]]] = []

    def _walk(
        el: ET.Element,
        *,
        depth: int,
        scope_el: ET.Element,
        ctm: tuple[float, float, float, float, float, float],
        local_ctm: tuple[float, float, float, float, float, float],
        vp_box: tuple[float, float, float, float],
        ancestor_classes: set[str],
        inherited: dict[str, str],
        opacity_mult: float,
        in_non_render: bool,
    ) -> None:
        nonlocal total_text_chars, saw_replacement_glyph, saw_unscoped_svglite, paint_order

        tag = local_tag(el)
        elem_classes = ancestor_classes | set(el.attrib.get("class", "").split())

        if tag == "style":
            css_text = "".join(el.itertext())
            if _SVGLITE_SELECTOR_RE.search(css_text) and not saw_unscoped_svglite:
                has_svglite = ("svglite" in ancestor_classes) or _subtree_has_svglite_class(scope_el)
                if not has_svglite:
                    saw_unscoped_svglite = True
                    findings.append(
                        _finding(
                            "warning",
                            "unscoped_svglite_css",
                            "SVG <style> contains .svglite CSS selector without any svglite-classed ancestor or wrapper",
                        )
                    )
            return

        if tag in NON_RENDER_TAGS:
            next_scope = scope_el if tag == "defs" else el
            for child in el:
                _walk(
                    child,
                    depth=depth,
                    scope_el=next_scope,
                    ctm=ctm,
                    local_ctm=local_ctm,
                    vp_box=vp_box,
                    ancestor_classes=elem_classes,
                    inherited=inherited,
                    opacity_mult=opacity_mult,
                    in_non_render=True,
                )
            return

        props = resolve_css_props(
            el,
            tag=tag,
            ancestor_classes=ancestor_classes,
            css_rules=css_rules,
            inherited=inherited,
        )
        is_hidden = (
            props.get("display", "").strip().lower() == "none"
            or props.get("visibility", "").strip().lower() in ("hidden", "collapse")
        )
        elem_opacity = parse_float_attr(props.get("opacity"), 1.0)
        eff_opacity = opacity_mult * max(0.0, min(1.0, elem_opacity))
        elem_transform = parse_transform_matrix(el.attrib.get("transform"))
        elem_ctm = compose_matrix(ctm, elem_transform)
        elem_local_ctm = compose_matrix(local_ctm, elem_transform)

        vx, vy, vp_w, vp_h = vp_box

        # Nested <svg> (depth >= 1)
        if tag == "svg" and el is not root:
            parent_bbox, nested_ctm, nested_vp_box = _nested_svg_geometry(el, elem_ctm, vp_w, vp_h)
            if not in_non_render and not is_hidden and depth == 0:
                paint_order += 1
                root_occluders.append((paint_order, "nested_svg", parent_bbox))
            for child in el:
                _walk(
                    child,
                    depth=depth + 1,
                    scope_el=el,
                    ctm=nested_ctm,
                    local_ctm=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
                    vp_box=nested_vp_box,
                    ancestor_classes=elem_classes,
                    inherited=props,
                    opacity_mult=eff_opacity,
                    in_non_render=in_non_render or is_hidden,
                )
            return

        if tag == "image":
            for attr_name, attr_val in el.attrib.items():
                if attr_name.split("}", 1)[-1] == "href":
                    href = str(attr_val).strip()
                    if href.lower().startswith(("http://", "https://")):
                        findings.append(
                            _finding(
                                "warning",
                                "external_image_href",
                                f"SVG <image> references external URL: {href}",
                                href=href,
                            )
                        )
            return

        if tag == "text":
            full_text = "".join(el.itertext())
            if "\ufffd" in full_text and not saw_replacement_glyph:
                saw_replacement_glyph = True
                findings.append(
                    _finding(
                        "error",
                        "replacement_glyph",
                        "Unicode replacement glyph found in SVG text",
                    )
                )
            stripped = full_text.strip()
            if stripped and not in_non_render and not is_hidden:
                total_text_chars += len(stripped)
                findings.extend(audit_text_hygiene(stripped, source="svg"))

                nested_scale = matrix_y_scale(elem_ctm)
                fs_pt = _font_size_to_pt(
                    props.get("font-size"),
                    root_pt_per_user=root_pt_per_user,
                    nested_scale=nested_scale,
                )
                if fs_pt is not None and fs_pt > 0.0:
                    font_sizes_pt.append(fs_pt)
                for fam in _parse_font_families(props.get("font-family")):
                    font_families_set.add(fam)

                # Also inspect child <tspan> font overrides
                for child in el.iter():
                    if child is el or local_tag(child) != "tspan":
                        continue
                    if not "".join(child.itertext()).strip():
                        continue
                    c_props = resolve_css_props(
                        child,
                        tag="tspan",
                        ancestor_classes=elem_classes,
                        css_rules=css_rules,
                        inherited=props,
                    )
                    c_fs_pt = _font_size_to_pt(
                        c_props.get("font-size"),
                        root_pt_per_user=root_pt_per_user,
                        nested_scale=nested_scale,
                    )
                    if c_fs_pt is not None and c_fs_pt > 0.0:
                        font_sizes_pt.append(c_fs_pt)
                    for fam in _parse_font_families(c_props.get("font-family")):
                        font_families_set.add(fam)

                if depth == 0:
                    paint_order += 1
                    if _ROOT_PANEL_LETTER_RE.match(stripped):
                        t_bbox = _estimate_root_panel_letter_bbox(
                            el, stripped, props, elem_ctm, vp_w, vp_h
                        )
                        root_panel_letters.append((paint_order, stripped, t_bbox))
            return

        if tag == "rect" and not in_non_render and not is_hidden:
            rx_pos = parse_svg_length_user(el.attrib.get("x"), reference=vp_w, default=0.0)
            ry_pos = parse_svg_length_user(el.attrib.get("y"), reference=vp_h, default=0.0)
            rw = parse_svg_length_user(el.attrib.get("width"), reference=vp_w, default=0.0)
            rh = parse_svg_length_user(el.attrib.get("height"), reference=vp_h, default=0.0)
            if rw > 0.0 and rh > 0.0 and _is_opaque_solid_rect(props, eff_opacity):
                if depth == 0:
                    paint_order += 1
                    r_bbox = transform_bbox(elem_ctm, rx_pos, ry_pos, rx_pos + rw, ry_pos + rh)
                    root_occluders.append((paint_order, "opaque_rect", r_bbox))
                elif depth >= 1 and vp_w > 0.0 and vp_h > 0.0:
                    # Check coverage against the enclosing nested <svg>'s local viewport
                    vp_rect = (vx, vy, vx + vp_w, vy + vp_h)
                    rect_local = transform_bbox(elem_local_ctm, rx_pos, ry_pos, rx_pos + rw, ry_pos + rh)
                    _, _, covered_area = rect_overlap_metrics(vp_rect, rect_local)
                    coverage = covered_area / (vp_w * vp_h)
                    if coverage >= 0.90:
                        findings.append(
                            _finding(
                                "warning",
                                "nested_svg_opaque_bg_rect",
                                f"nested <svg> (depth {depth}) contains opaque solid <rect> covering {coverage * 100:.1f}% of its viewport",
                                depth=depth,
                                coverage=round(coverage, 3),
                                fill=props.get("fill"),
                            )
                        )

        for child in el:
            _walk(
                child,
                depth=depth,
                scope_el=el,
                ctm=elem_ctm,
                local_ctm=elem_local_ctm,
                vp_box=vp_box,
                ancestor_classes=elem_classes,
                inherited=props,
                opacity_mult=eff_opacity,
                in_non_render=in_non_render or is_hidden,
            )

    root_vp_box = parsed_vb if parsed_vb is not None else (0.0, 0.0, root_vp_w, root_vp_h)
    _walk(
        root,
        depth=0,
        scope_el=root,
        ctm=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        local_ctm=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        vp_box=root_vp_box,
        ancestor_classes=set(),
        inherited={},
        opacity_mult=1.0,
        in_non_render=False,
    )

    # Check if any root panel-letter <text> is painted before an overlapping nested <svg> / opaque <rect>
    for t_order, label, t_bbox in root_panel_letters:
        for o_order, o_kind, o_bbox in root_occluders:
            if o_order <= t_order:
                continue
            _, _, overlap_area = rect_overlap_metrics(t_bbox, o_bbox)
            if overlap_area > 0.0:
                findings.append(
                    _finding(
                        "warning",
                        "panel_letter_occluded",
                        f"root panel letter {label!r} is painted before an overlapping {o_kind} and may be occluded",
                        text=label,
                        occluder=o_kind,
                    )
                )
                break

    if editorial:
        findings.extend(audit_svg_editorial_root(root))

    return {
        "path": str(target),
        "kind": "svg",
        "sha256": sha256_file(target),
        "viewBox": view_box,
        "width": width_attr,
        "height": height_attr,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "min_font_pt": round(min(font_sizes_pt), 2) if font_sizes_pt else None,
        "max_font_pt": round(max(font_sizes_pt), 2) if font_sizes_pt else None,
        "font_families": sorted(font_families_set),
        "extractable_text_chars": total_text_chars,
        "findings": findings,
    }
