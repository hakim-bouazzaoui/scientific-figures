"""Stdlib-only SVG DOM normalization, CSS scoping, light-dark resolution, and ID namespacing."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
XML_NS = "http://www.w3.org/XML/1998/namespace"

MM_TO_PT = 72.0 / 25.4
PT_TO_PX = 96.0 / 72.0

# Register canonical SVG namespaces once so serialized fragments never emit ns0: prefixes.
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

_LENGTH_RE = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-zA-Z%]*)\s*$")
_UNIT_TO_PT: dict[str, float] = {
    "pt": 1.0,
    "px": 72.0 / 96.0,
    "": 72.0 / 96.0,
    "in": 72.0,
    "cm": 72.0 / 2.54,
    "mm": 72.0 / 25.4,
    "pc": 12.0,
    "q": 72.0 / 101.6,
}

_URL_REF_RE = re.compile(r"""url\(\s*(['"]?)#([^)'"\s]+)\1\s*\)""")
_CSS_ID_SEL_RE = re.compile(r"#([A-Za-z_][A-Za-z0-9_.:-]*)")
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_STROKE_LINEJOIN_ROUND_RE = re.compile(r"stroke-linejoin\s*:\s*round\s*;", re.IGNORECASE)
_MALFORMED_FONT_QUOTE_RE = re.compile(
    r'(font-family\s*:\s*(?:[^;<>"\']+,\s*)*)"([^"<>]+)"(?=\s*[,;])'
)


def parse_svg_root(raw_text: str) -> ET.Element:
    """Parse SVG XML, repairing unescaped nested quotes in svglite style font-family if needed."""
    try:
        return ET.fromstring(raw_text)
    except ET.ParseError:
        repaired = raw_text
        for _ in range(8):
            updated = _MALFORMED_FONT_QUOTE_RE.sub(r"\1'\2'", repaired)
            if updated == repaired:
                break
            repaired = updated
        return ET.fromstring(repaired)

_URL_ATTRS = frozenset(
    {
        "clip-path",
        "mask",
        "filter",
        "fill",
        "stroke",
        "marker-start",
        "marker-mid",
        "marker-end",
        "style",
    }
)
_SKIP_BG_ANCESTORS = frozenset({"defs", "clipPath", "mask", "pattern", "marker", "symbol"})


def local_tag(tag: str) -> str:
    """Return the unqualified XML local tag name."""
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def parse_svg_length_pt(
    value: str | float | int | None,
    *,
    default: float | None = None,
) -> float:
    """Convert an SVG/CSS length string to physical PostScript points (72 pt = 1 in = 96 CSS px)."""
    if value is None:
        if default is not None:
            return float(default)
        raise ValueError("SVG length value is None and no default was provided")
    if isinstance(value, bool):
        raise ValueError(f"Invalid SVG length value: {value!r}")
    if isinstance(value, (int, float)):
        return float(value) * _UNIT_TO_PT[""]

    raw = str(value).strip()
    if not raw:
        if default is not None:
            return float(default)
        raise ValueError("SVG length string is empty")
    match = _LENGTH_RE.match(raw)
    if not match:
        raise ValueError(f"Unsupported SVG length format: {value!r}")
    num = float(match.group(1))
    unit = match.group(2).lower()
    if unit not in _UNIT_TO_PT:
        raise ValueError(f"Unsupported SVG length unit {unit!r} in {value!r}")
    return num * _UNIT_TO_PT[unit]


def parse_viewbox(root: ET.Element) -> tuple[float, float, float, float]:
    """Extract (min_x, min_y, width, height) from root viewBox or fallback width/height."""
    vb_raw = root.attrib.get("viewBox")
    if vb_raw:
        parts = [p for p in re.split(r"[\s,]+", vb_raw.strip()) if p]
        if len(parts) == 4:
            vals = tuple(float(p) for p in parts)
            if vals[2] > 0 and vals[3] > 0:
                return vals  # type: ignore[return-value]
    w_pt = parse_svg_length_pt(root.attrib.get("width"), default=100.0)
    h_pt = parse_svg_length_pt(root.attrib.get("height"), default=100.0)
    return (0.0, 0.0, w_pt, h_pt)


def _find_matching_paren(text: str, open_idx: int) -> int:
    """Return index of ')' matching '(' at open_idx, or -1 if unbalanced."""
    depth = 0
    in_quote: str | None = None
    for idx in range(open_idx, len(text)):
        ch = text[idx]
        if in_quote:
            if ch == in_quote and (idx == 0 or text[idx - 1] != "\\"):
                in_quote = None
            continue
        if ch in ("'", '"'):
            in_quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return idx
    return -1


def _split_top_level_comma(expr: str) -> list[str]:
    """Split a CSS function argument list on top-level commas only."""
    parts: list[str] = []
    depth = 0
    in_quote: str | None = None
    start = 0
    for idx, ch in enumerate(expr):
        if in_quote:
            if ch == in_quote and (idx == 0 or expr[idx - 1] != "\\"):
                in_quote = None
            continue
        if ch in ("'", '"'):
            in_quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append(expr[start:idx].strip())
            start = idx + 1
    parts.append(expr[start:].strip())
    return parts


def resolve_css_light_dark(css: str, mode: str = "light") -> str:
    """Resolve CSS Color 5 ``light-dark(light_val, dark_val)`` calls to static colors."""
    if mode not in ("light", "dark"):
        raise ValueError(f"Unsupported light-dark mode {mode!r}; expected 'light' or 'dark'")
    pick_index = 0 if mode == "light" else 1
    result = css
    token = "light-dark("

    while True:
        lower = result.lower()
        pos = lower.find(token)
        if pos == -1:
            break
        open_idx = pos + len(token) - 1
        close_idx = _find_matching_paren(result, open_idx)
        if close_idx == -1:
            break
        inner = result[open_idx + 1 : close_idx]
        args = _split_top_level_comma(inner)
        if len(args) >= 2:
            chosen = resolve_css_light_dark(args[pick_index], mode=mode)
        else:
            chosen = args[0] if args else ""
        result = result[:pos] + chosen + result[close_idx + 1 :]
    return result


def resolve_css_vars(css: str, variables: Mapping[str, str] | None = None) -> str:
    """Resolve CSS ``var(--name, fallback)`` expressions using supplied values or fallbacks."""
    vars_map = dict(variables or {})
    result = css
    token = "var("

    while True:
        lower = result.lower()
        pos = lower.find(token)
        if pos == -1:
            break
        open_idx = pos + len(token) - 1
        close_idx = _find_matching_paren(result, open_idx)
        if close_idx == -1:
            break
        inner = result[open_idx + 1 : close_idx]
        args = _split_top_level_comma(inner)
        var_name = args[0].strip() if args else ""
        if var_name in vars_map:
            replacement = vars_map[var_name]
        elif len(args) >= 2:
            fallback = ", ".join(args[1:])
            replacement = resolve_css_vars(fallback, vars_map)
        else:
            replacement = ""
        result = result[:pos] + replacement + result[close_idx + 1 :]
    return result


def _parse_css_blocks(css: str) -> list[tuple[str, str, bool]]:
    """Parse top-level CSS blocks into (header, body, is_at_block) tuples."""
    blocks: list[tuple[str, str, bool]] = []
    cleaned = _CSS_COMMENT_RE.sub("", css)
    n = len(cleaned)
    idx = 0
    while idx < n:
        while idx < n and cleaned[idx].isspace():
            idx += 1
        if idx >= n:
            break
        start = idx
        while idx < n and cleaned[idx] not in "{;":
            idx += 1
        if idx >= n:
            break
        if cleaned[idx] == ";":
            blocks.append((cleaned[start : idx + 1].strip(), "", True))
            idx += 1
            continue
        header = cleaned[start:idx].strip()
        depth = 1
        body_start = idx + 1
        idx += 1
        while idx < n and depth > 0:
            if cleaned[idx] == "{":
                depth += 1
            elif cleaned[idx] == "}":
                depth -= 1
            idx += 1
        body = cleaned[body_start : idx - 1].strip()
        blocks.append((header, body, header.startswith("@")))
    return blocks


def _scope_single_selector(selector: str, prefix: str) -> str:
    sel = selector.strip()
    if not sel:
        return ""
    if sel == prefix or sel.startswith((f"{prefix} ", f"{prefix}.", f"{prefix}#", f"{prefix}:", f"{prefix}[", f"{prefix}>", f"{prefix}+", f"{prefix}~")):
        return sel
    if sel in (":root", "svg"):
        return prefix
    return f"{prefix} {sel}"


def scope_css_selectors(css: str, scope_class: str) -> str:
    """Prefix every CSS rule selector with ``.<scope_class>`` (idempotent, @media-aware)."""
    clean_class = scope_class.strip().lstrip(".")
    if not clean_class or not css.strip():
        return css
    prefix = f".{clean_class}"
    out_parts: list[str] = []

    for header, body, is_at in _parse_css_blocks(css):
        if is_at:
            if not body:
                out_parts.append(header)
                continue
            head_lower = header.lower()
            if head_lower.startswith(("@media", "@supports", "@layer")):
                scoped_inner = scope_css_selectors(body, clean_class)
                out_parts.append(f"{header} {{ {scoped_inner} }}")
            else:
                out_parts.append(f"{header} {{ {body} }}")
            continue

        selectors = [_scope_single_selector(s, prefix) for s in header.split(",")]
        selectors = [s for s in selectors if s]
        if selectors:
            out_parts.append(f"{', '.join(selectors)} {{ {body} }}")
    return "\n".join(out_parts)


def strip_css_rules_for_classes(css: str, class_names: Iterable[str]) -> str:
    """Remove CSS rules whose selectors target any of the given class names."""
    targets = {f".{name.lstrip('.')}" for name in class_names if name}
    if not targets or not css.strip():
        return css
    out_parts: list[str] = []
    for header, body, is_at in _parse_css_blocks(css):
        if is_at:
            if not body:
                out_parts.append(header)
            elif header.lower().startswith(("@media", "@supports", "@layer")):
                filtered = strip_css_rules_for_classes(body, class_names)
                if filtered.strip():
                    out_parts.append(f"{header} {{ {filtered} }}")
            else:
                out_parts.append(f"{header} {{ {body} }}")
            continue
        kept_selectors = []
        for sel in header.split(","):
            s = sel.strip()
            if s and not any(tok in s for tok in targets):
                kept_selectors.append(s)
        if kept_selectors:
            out_parts.append(f"{', '.join(kept_selectors)} {{ {body} }}")
    return "\n".join(out_parts)


def _rewrite_url_refs(value: str, id_map: Mapping[str, str]) -> str:
    def _repl(match: re.Match[str]) -> str:
        quote = match.group(1)
        old_id = match.group(2)
        new_id = id_map.get(old_id)
        if new_id is None:
            return match.group(0)
        return f"url({quote}#{new_id}{quote})"

    return _URL_REF_RE.sub(_repl, value)


def _rewrite_css_ids(css: str, id_map: Mapping[str, str]) -> str:
    if not css or not id_map:
        return css
    # Rewrite url(#id) everywhere in CSS first.
    rewritten = _rewrite_url_refs(css, id_map)

    # Rewrite #id tokens only in selector portions (outside {...} declaration blocks).
    blocks = _parse_css_blocks(rewritten)
    if not blocks:
        return rewritten
    out_parts: list[str] = []
    for header, body, is_at in blocks:
        if is_at:
            if not body:
                out_parts.append(header)
            elif header.lower().startswith(("@media", "@supports", "@layer")):
                out_parts.append(f"{header} {{ {_rewrite_css_ids(body, id_map)} }}")
            else:
                out_parts.append(f"{header} {{ {body} }}")
            continue

        def _sel_repl(match: re.Match[str]) -> str:
            oid = match.group(1)
            nid = id_map.get(oid)
            return f"#{nid}" if nid is not None else match.group(0)

        new_header = _CSS_ID_SEL_RE.sub(_sel_repl, header)
        out_parts.append(f"{new_header} {{ {body} }}")
    return "\n".join(out_parts)


def namespace_svg_ids(root: ET.Element, prefix: str) -> dict[str, str]:
    """Namespace every ``id`` and rewrite all SVG/CSS references without substring collisions."""
    if not prefix:
        return {}
    id_map: dict[str, str] = {}
    for el in root.iter():
        old_id = el.attrib.get("id")
        if old_id:
            new_id = old_id if old_id.startswith(prefix) else f"{prefix}{old_id}"
            id_map[old_id] = new_id
    if not id_map:
        return {}

    xlink_href_key = f"{{{XLINK_NS}}}href"
    for el in root.iter():
        if "id" in el.attrib and el.attrib["id"] in id_map:
            el.attrib["id"] = id_map[el.attrib["id"]]

        for attr_name, attr_val in list(el.attrib.items()):
            local_attr = local_tag(attr_name)
            if attr_name in ("href", xlink_href_key) or local_attr == "href":
                stripped = attr_val.strip()
                if stripped.startswith("#") and stripped[1:] in id_map:
                    el.attrib[attr_name] = f"#{id_map[stripped[1:]]}"
            elif local_attr in _URL_ATTRS or "url(#" in attr_val or "url('#" in attr_val or 'url("#' in attr_val:
                el.attrib[attr_name] = _rewrite_url_refs(attr_val, id_map)
            elif local_attr in ("aria-labelledby", "aria-describedby"):
                tokens = [id_map.get(tok, tok) for tok in attr_val.split()]
                el.attrib[attr_name] = " ".join(tokens)

        if local_tag(el.tag) == "style" and el.text:
            el.text = _rewrite_css_ids(el.text, id_map)

    return id_map


def _parse_style_dict(style_str: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in style_str.split(";"):
        if ":" not in item:
            continue
        k, v = item.split(":", 1)
        out[k.strip().lower()] = v.strip()
    return out


def _is_full_canvas_bg_rect(
    el: ET.Element,
    viewbox: tuple[float, float, float, float],
    classes: tuple[str, ...],
) -> bool:
    if local_tag(el.tag) != "rect":
        return False
    el_classes = set(el.attrib.get("class", "").split())
    if el_classes.intersection(classes):
        return True
    w_attr = (el.attrib.get("width") or "").strip()
    h_attr = (el.attrib.get("height") or "").strip()
    if w_attr == "100%" and h_attr == "100%":
        return True
    vx, vy, vw, vh = viewbox
    try:
        rx = float(el.attrib.get("x", "0"))
        ry = float(el.attrib.get("y", "0"))
        rw = float(re.sub(r"[a-zA-Z]+$", "", w_attr)) if w_attr else 0.0
        rh = float(re.sub(r"[a-zA-Z]+$", "", h_attr)) if h_attr else 0.0
    except ValueError:
        return False

    style = _parse_style_dict(el.attrib.get("style", ""))
    stroke = (style.get("stroke") or el.attrib.get("stroke") or "none").strip().lower()
    has_stroke = stroke not in ("", "none", "transparent")
    if has_stroke:
        return False
    return (
        abs(rx - vx) <= max(2.0, 0.02 * vw)
        and abs(ry - vy) <= max(2.0, 0.02 * vh)
        and rw >= 0.95 * vw
        and rh >= 0.95 * vh
    )


def strip_svg_root_background(
    root: ET.Element,
    *,
    classes: tuple[str, ...] = ("nf-metro-bg", "background"),
) -> int:
    """Remove full-canvas root background ``<rect>`` elements while preserving data/clip rects."""
    viewbox = parse_viewbox(root)
    removed = 0
    for child in list(root):
        if local_tag(child.tag) in _SKIP_BG_ANCESTORS:
            continue
        if _is_full_canvas_bg_rect(child, viewbox, classes):
            root.remove(child)
            removed += 1
    return removed


def fix_svglite_polylines(
    root: ET.Element,
    *,
    stroke_linejoin: str | None = None,
) -> int:
    """Inject explicit ``fill: none`` on ``<polyline>`` elements lacking a fill declaration."""
    fixed = 0
    for el in root.iter():
        tag = local_tag(el.tag)
        if tag == "polyline":
            style_raw = el.attrib.get("style", "")
            style_map = _parse_style_dict(style_raw)
            has_fill = ("fill" in el.attrib) or ("fill" in style_map)
            if not has_fill:
                prefix = "fill: none; " if style_raw.strip() else "fill: none;"
                el.attrib["style"] = f"{prefix}{style_raw}".strip()
                fixed += 1
            if stroke_linejoin and "stroke-linejoin" in el.attrib and el.attrib["stroke-linejoin"] == "round":
                el.attrib["stroke-linejoin"] = stroke_linejoin
        if stroke_linejoin:
            if tag == "style" and el.text:
                el.text = _STROKE_LINEJOIN_ROUND_RE.sub(
                    f"stroke-linejoin: {stroke_linejoin};",
                    el.text,
                )
            elif "style" in el.attrib and "stroke-linejoin" in el.attrib["style"].lower():
                el.attrib["style"] = _STROKE_LINEJOIN_ROUND_RE.sub(
                    f"stroke-linejoin: {stroke_linejoin};",
                    el.attrib["style"],
                )
    return fixed


def strip_nf_metro_watermark(root: ET.Element) -> int:
    """Remove ``created with nf-metro ...`` watermark text elements anywhere in the SVG tree."""
    removed = 0

    def _walk(parent: ET.Element) -> None:
        nonlocal removed
        for child in list(parent):
            if local_tag(child.tag) == "text":
                txt = "".join(child.itertext()).strip().lower()
                if "created with nf-metro" in txt or "made with nf-metro" in txt:
                    parent.remove(child)
                    removed += 1
                    continue
            _walk(child)

    _walk(root)
    return removed


def strip_nf_metro_label_halos(root: ET.Element) -> int:
    """Remove duplicate ``nf-metro-label-halo`` text elements that cause PDF text collisions."""
    removed = 0

    def _walk(parent: ET.Element) -> None:
        nonlocal removed
        for child in list(parent):
            if local_tag(child.tag) == "text":
                classes = set(child.attrib.get("class", "").split())
                if "nf-metro-label-halo" in classes:
                    parent.remove(child)
                    removed += 1
                    continue
            _walk(child)

    _walk(root)
    return removed


def _sanitize_text_nodes(root: ET.Element) -> None:
    for el in root.iter():
        if el.text:
            el.text = el.text.replace("\u2014", "\u2013")
        if el.tail:
            el.tail = el.tail.replace("\u2014", "\u2013")


def serialize_svg_children(
    root: ET.Element,
    *,
    scope_class: str | None = None,
    preserve_svglite_class: bool = False,
) -> str:
    """Serialize children of ``root`` into an embeddable SVG fragment string."""
    defs_and_styles: list[ET.Element] = []
    body_children: list[ET.Element] = []
    for child in list(root):
        tag = local_tag(child.tag)
        if tag in ("defs", "style", "metadata", "title", "desc"):
            defs_and_styles.append(child)
        else:
            body_children.append(child)

    parts = [ET.tostring(el, encoding="unicode") for el in defs_and_styles]
    body_xml = "\n".join(ET.tostring(el, encoding="unicode") for el in body_children)

    if scope_class and preserve_svglite_class:
        parts.append(f'<g class="{scope_class}"><g class="svglite">\n{body_xml}\n</g></g>')
    elif scope_class:
        parts.append(f'<g class="{scope_class}">\n{body_xml}\n</g>')
    elif preserve_svglite_class:
        parts.append(f'<g class="svglite">\n{body_xml}\n</g>')
    elif body_xml:
        parts.append(body_xml)
    return "\n".join(p for p in parts if p)


def normalize_svg_fragment(
    svg_source: str | Path,
    *,
    prefix: str = "",
    scope_class: str | None = None,
    color_mode: str = "light",
    strip_background: bool = True,
    fix_polylines: bool = False,
    stroke_linejoin: str | None = None,
    strip_watermark: bool = False,
    strip_label_halos: bool = False,
    preserve_svglite_class: bool = False,
    resolve_vars: bool = True,
    strip_css_classes: Iterable[str] = (),
    sanitize_typography: bool = False,
) -> dict[str, Any]:
    """Parse and normalize an SVG file or XML string into a collision-free embeddable fragment."""
    if isinstance(svg_source, Path) or (
        isinstance(svg_source, str) and not svg_source.lstrip().startswith("<")
    ):
        raw_text = Path(svg_source).read_text(encoding="utf-8")
    else:
        raw_text = str(svg_source)

    root = parse_svg_root(raw_text)
    viewbox = parse_viewbox(root)
    width_pt = parse_svg_length_pt(root.attrib.get("width"), default=viewbox[2])
    height_pt = parse_svg_length_pt(root.attrib.get("height"), default=viewbox[3])

    removed_watermarks = strip_nf_metro_watermark(root) if strip_watermark else 0
    removed_halos = strip_nf_metro_label_halos(root) if strip_label_halos else 0
    removed_bg = strip_svg_root_background(root) if strip_background else 0
    fixed_polys = (
        fix_svglite_polylines(root, stroke_linejoin=stroke_linejoin)
        if fix_polylines
        else 0
    )

    css_drop_classes = list(strip_css_classes)
    if strip_background and "nf-metro-bg" not in css_drop_classes:
        css_drop_classes.append("nf-metro-bg")

    for el in root.iter():
        if local_tag(el.tag) == "style" and el.text:
            css = resolve_css_light_dark(el.text, mode=color_mode)
            if resolve_vars:
                css = resolve_css_vars(css)
            if css_drop_classes:
                css = strip_css_rules_for_classes(css, css_drop_classes)
            if scope_class:
                css = scope_css_selectors(css, scope_class)
            el.text = css
        elif "style" in el.attrib and ("light-dark(" in el.attrib["style"].lower() or (resolve_vars and "var(" in el.attrib["style"].lower())):
            inline = resolve_css_light_dark(el.attrib["style"], mode=color_mode)
            if resolve_vars:
                inline = resolve_css_vars(inline)
            el.attrib["style"] = inline

    id_map = namespace_svg_ids(root, prefix) if prefix else {}
    if sanitize_typography:
        _sanitize_text_nodes(root)

    is_svglite = preserve_svglite_class or ("svglite" in root.attrib.get("class", "").split())
    inner_xml = serialize_svg_children(
        root,
        scope_class=scope_class,
        preserve_svglite_class=is_svglite,
    )
    return {
        "viewbox": viewbox,
        "width_pt": width_pt,
        "height_pt": height_pt,
        "inner_xml": inner_xml,
        "id_map": id_map,
        "scope_class": scope_class or "",
        "removed_background_count": removed_bg,
        "removed_watermark_count": removed_watermarks,
        "removed_halo_count": removed_halos,
        "fixed_polyline_count": fixed_polys,
        "raw_svg": raw_text,
    }
