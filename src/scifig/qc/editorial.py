"""Shared text-hygiene detectors (SVG & PDF) and opt-in editorial layout QC rules."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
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
    parse_svg_length_user,
    parse_transform_matrix,
    parse_viewbox,
    resolve_css_props,
    rgb_relative_luminance,
    transform_bbox,
)

# ---------------------------------------------------------------------------
# Single-source-of-truth always-on text hygiene rules (shared by SVG & PDF)
# ---------------------------------------------------------------------------

_ASCII_ARROW_RE = re.compile(r"<=>|<->|-->|<--|->|=>|<-")
_SPACE_MIDDOT_RE = re.compile(r"[ \t\u00a0]+\u00b7[ \t\u00a0]+")
_SPACE_PIPE_RE = re.compile(r"[ \t\u00a0]+\|[ \t\u00a0]+")
_SPACE_DOUBLE_HYPHEN_RE = re.compile(r"[ \t\u00a0]+--[ \t\u00a0]+")

_PLACEHOLDER_RE = re.compile(
    r"\b(?:TBD|TBA|TODO|FIXME|PLACEHOLDER|LOREM\s+IPSUM)\b"
    r"|\[(?:insert|todo|tbd)[^\]]*\]",
    re.IGNORECASE,
)

_TOOL_WATERMARK_RE = re.compile(
    r"\b(?:created\s+with\s+nf-metro|made\s+with\s+biorender|created\s+with\s+biorender)\b",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Opt-in editorial rules (panel title banners, divider lines, rounded cards)
# ---------------------------------------------------------------------------

_STANDALONE_PANEL_LETTER_RE = re.compile(r"^([A-Ha-h])[.)]?$")
_EXPLICIT_PANEL_BANNER_RE = re.compile(r"^(?:Panel\s+)?([A-Ha-h])[.)]\s+([A-Za-z].{2,})$")
_SPACE_PANEL_BANNER_RE = re.compile(r"^([A-Ha-h])\s+([A-Za-z][A-Za-z0-9\-/]*)(?:\s+(.*))?$")
_CONNECTOR_WORDS: frozenset[str] = frozenset(
    {
        "vs",
        "vs.",
        "and",
        "or",
        "to",
        "of",
        "in",
        "at",
        "by",
        "for",
        "with",
        "is",
        "are",
        "was",
        "were",
        "has",
        "have",
        "from",
        "on",
        "as",
        "than",
        "per",
    }
)
_ALPHA_WORD_RE = re.compile(r"[A-Za-z]{3,}")

_PLOT_GROUP_RE = re.compile(
    r"(?:axes|axis|plot|panel|svglite|nf-metro|matplotlib|legend|grid|tick|spine|chart|figure_|patch_|line2d_|colorbar)",
    re.IGNORECASE,
)
_CARD_EXEMPT_GROUP_RE = re.compile(
    r"(?:legend|badge|pill|chip|station|tick|colorbar)",
    re.IGNORECASE,
)


def find_typography_tics(text: str) -> list[str]:
    """Detect discouraged LLM typography tics while avoiding CLI/math/unit false positives."""
    tics: list[str] = []
    seen: set[str] = set()

    def _add(token: str) -> None:
        if token not in seen:
            seen.add(token)
            tics.append(token)

    if "\u2014" in text:
        _add("\u2014")
    for match in _ASCII_ARROW_RE.finditer(text):
        _add(match.group(0))
    if _SPACE_MIDDOT_RE.search(text):
        _add(" \u00b7 ")
    if _SPACE_PIPE_RE.search(text):
        _add(" | ")
    if _SPACE_DOUBLE_HYPHEN_RE.search(text):
        _add(" -- ")
    return tics


def find_placeholder_matches(text: str) -> list[str]:
    """Detect unfinished placeholder strings without false positives on chrX/XX/XY."""
    matches: list[str] = []
    seen: set[str] = set()
    for match in _PLACEHOLDER_RE.finditer(text):
        token = match.group(0)
        key = token.casefold()
        if key not in seen:
            seen.add(key)
            matches.append(token)
    return matches


def find_tool_watermarks(text: str) -> list[str]:
    """Detect tool export watermarks (nf-metro, BioRender)."""
    matches: list[str] = []
    seen: set[str] = set()
    for match in _TOOL_WATERMARK_RE.finditer(text):
        token = match.group(0)
        key = token.casefold()
        if key not in seen:
            seen.add(key)
            matches.append(token)
    return matches


def audit_text_hygiene(
    text: str,
    *,
    source: str = "svg",
    page: int | None = None,
) -> list[dict[str, Any]]:
    """Run always-on text hygiene checks (typography tics, placeholders, watermarks)."""
    stripped = text.strip()
    if not stripped:
        return []

    findings: list[dict[str, Any]] = []
    extra_base: dict[str, Any] = {}
    if page is not None:
        extra_base["page"] = page

    label_src = source.upper()
    tics = find_typography_tics(stripped)
    if tics:
        findings.append(
            _finding(
                "warning",
                "llm_typography_tic",
                f"{label_src} text contains discouraged typography ({', '.join(tics)}): {stripped!r}",
                text=stripped,
                tics=tics,
                **extra_base,
            )
        )

    placeholders = find_placeholder_matches(stripped)
    if placeholders:
        findings.append(
            _finding(
                "error",
                "placeholder_text",
                f"{label_src} text contains unfinished placeholder ({', '.join(placeholders)}): {stripped!r}",
                text=stripped,
                matches=placeholders,
                **extra_base,
            )
        )

    watermarks = find_tool_watermarks(stripped)
    if watermarks:
        findings.append(
            _finding(
                "warning",
                "tool_watermark",
                f"{label_src} text contains external tool watermark ({', '.join(watermarks)}): {stripped!r}",
                text=stripped,
                matches=watermarks,
                **extra_base,
            )
        )

    return findings


# ---------------------------------------------------------------------------
# Opt-in editorial panel-title, divider-line, and uniform-card checks
# ---------------------------------------------------------------------------


def is_panel_title_banner(text: str, *, is_bold: bool = False) -> bool:
    """Return True if ``text`` is a single-string panel-letter + title banner."""
    stripped = text.strip()
    if not stripped or len(stripped) < 5:
        return False

    if _EXPLICIT_PANEL_BANNER_RE.match(stripped):
        return True

    m = _SPACE_PANEL_BANNER_RE.match(stripped)
    if not m:
        return False
    letter = m.group(1)
    first_word = m.group(2)
    rest = (m.group(3) or "").strip()
    if first_word.casefold() in _CONNECTOR_WORDS:
        return False
    if not _ALPHA_WORD_RE.search(first_word) and not _ALPHA_WORD_RE.search(rest):
        return False
    if letter in ("A", "a"):
        # Avoid flagging ordinary prose sentences starting with article "A/a"
        if first_word[0].isupper() and len(first_word) >= 2:
            return True
        if is_bold and (rest or len(first_word) >= 4):
            return True
        return False
    return True


def is_standalone_panel_letter(text: str) -> bool:
    return bool(_STANDALONE_PANEL_LETTER_RE.match(text.strip()))


def is_adjacent_title_text(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < 4:
        return False
    if is_standalone_panel_letter(stripped):
        return False
    first_tok = stripped.split()[0].casefold()
    if first_tok in _CONNECTOR_WORDS or stripped[0] in "=+-/<>:|":
        return False
    return bool(_ALPHA_WORD_RE.search(stripped))


def _is_bold_weight(raw: str | None) -> bool:
    if not raw:
        return False
    val = raw.strip().lower()
    if val in ("bold", "bolder"):
        return True
    try:
        return float(val) >= 600.0
    except ValueError:
        return False


def _svg_root_canvas(root: ET.Element) -> tuple[float, float, float, float]:
    vb = parse_viewbox(root.attrib.get("viewBox"))
    if vb is not None:
        return vb
    w_mm = parse_svg_length_mm(root.attrib.get("width"))
    h_mm = parse_svg_length_mm(root.attrib.get("height"))
    w = (w_mm * 96.0 / 25.4) if w_mm is not None else parse_float_attr(root.attrib.get("width"), 0.0)
    h = (h_mm * 96.0 / 25.4) if h_mm is not None else parse_float_attr(root.attrib.get("height"), 0.0)
    return (0.0, 0.0, max(w, 0.0), max(h, 0.0))


def _nested_svg_ctm(
    element: ET.Element,
    parent_ctm: tuple[float, float, float, float, float, float],
    parent_vp_w: float,
    parent_vp_h: float,
) -> tuple[tuple[float, float, float, float, float, float], float, float]:
    nx = parse_svg_length_user(element.attrib.get("x"), reference=parent_vp_w, default=0.0)
    ny = parse_svg_length_user(element.attrib.get("y"), reference=parent_vp_h, default=0.0)
    nw = parse_svg_length_user(element.attrib.get("width"), reference=parent_vp_w, default=parent_vp_w)
    nh = parse_svg_length_user(element.attrib.get("height"), reference=parent_vp_h, default=parent_vp_h)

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
        local = (sx, 0.0, 0.0, sy, tx, ty)
        return compose_matrix(parent_ctm, local), vw, vh

    local = (1.0, 0.0, 0.0, 1.0, nx, ny)
    return compose_matrix(parent_ctm, local), nw, nh


def _estimate_svg_text_span(
    element: ET.Element,
    text: str,
    props: dict[str, str],
    ctm: tuple[float, float, float, float, float, float],
    vp_w: float,
    vp_h: float,
) -> tuple[float, float, float, float, bool]:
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
    rx, ry = apply_matrix(ctm, lx, ly)

    fs_local = parse_svg_length_user(props.get("font-size"), reference=12.0, default=12.0)
    fs = max(1.0, fs_local * matrix_y_scale(ctm))

    text_len_raw = element.attrib.get("textLength")
    if text_len_raw is not None:
        est_w = parse_svg_length_user(text_len_raw, reference=vp_w, default=len(text) * 0.6 * fs) * matrix_y_scale(ctm)
    else:
        est_w = max(0.6 * fs, len(text) * 0.6 * fs)

    anchor = props.get("text-anchor", "start").strip().lower()
    if anchor == "middle":
        x0, x1 = rx - est_w * 0.5, rx + est_w * 0.5
    elif anchor == "end":
        x0, x1 = rx - est_w, rx
    else:
        x0, x1 = rx, rx + est_w

    is_rotated = abs(ctm[1]) > 1e-3 or abs(ctm[2]) > 1e-3
    return x0, x1, ry, fs, is_rotated


def audit_svg_editorial_root(root: ET.Element) -> list[dict[str, Any]]:
    """Run opt-in editorial design checks on a parsed SVG root element."""
    vb_x, vb_y, canvas_w, canvas_h = _svg_root_canvas(root)
    canvas_area = canvas_w * canvas_h
    css_rules = parse_css_rules(root)

    findings: list[dict[str, Any]] = []
    text_items: list[dict[str, Any]] = []
    card_candidates: list[dict[str, Any]] = []

    def _walk(
        el: ET.Element,
        *,
        depth: int,
        ctm: tuple[float, float, float, float, float, float],
        vp_w: float,
        vp_h: float,
        ancestor_classes: set[str],
        inherited: dict[str, str],
        opacity_mult: float,
        in_plot_group: bool,
        in_card_exempt: bool,
    ) -> None:
        tag = local_tag(el)
        if tag in NON_RENDER_TAGS:
            return

        props = resolve_css_props(
            el,
            tag=tag,
            ancestor_classes=ancestor_classes,
            css_rules=css_rules,
            inherited=inherited,
        )
        if props.get("display", "").strip().lower() == "none":
            return
        if props.get("visibility", "").strip().lower() in ("hidden", "collapse"):
            return

        elem_opacity = parse_float_attr(props.get("opacity"), 1.0)
        eff_opacity = opacity_mult * max(0.0, min(1.0, elem_opacity))

        elem_ctm = compose_matrix(ctm, parse_transform_matrix(el.attrib.get("transform")))
        elem_classes = ancestor_classes | set(el.attrib.get("class", "").split())
        id_and_cls = f"{el.attrib.get('id', '')} {el.attrib.get('class', '')}"
        next_in_plot = in_plot_group or (depth >= 1) or bool(_PLOT_GROUP_RE.search(id_and_cls))
        next_in_card_exempt = in_card_exempt or bool(_CARD_EXEMPT_GROUP_RE.search(id_and_cls))

        if tag == "svg" and el is not root:
            nested_ctm, n_vp_w, n_vp_h = _nested_svg_ctm(el, elem_ctm, vp_w, vp_h)
            for child in el:
                _walk(
                    child,
                    depth=depth + 1,
                    ctm=nested_ctm,
                    vp_w=n_vp_w,
                    vp_h=n_vp_h,
                    ancestor_classes=elem_classes,
                    inherited=props,
                    opacity_mult=eff_opacity,
                    in_plot_group=True,
                    in_card_exempt=next_in_card_exempt,
                )
            return

        if tag == "text":
            full_text = "".join(el.itertext()).strip()
            if full_text:
                x0, x1, baseline_y, fs, is_rotated = _estimate_svg_text_span(
                    el, full_text, props, elem_ctm, vp_w, vp_h
                )
                is_bold = _is_bold_weight(props.get("font-weight"))
                text_items.append(
                    {
                        "text": full_text,
                        "x0": x0,
                        "x1": x1,
                        "y": baseline_y,
                        "fs": fs,
                        "is_bold": is_bold,
                        "is_rotated": is_rotated,
                        "depth": depth,
                    }
                )
            return

        if tag == "line" and depth == 0 and not in_plot_group and canvas_w > 0.0 and canvas_h > 0.0:
            stroke_rgba = parse_svg_color_rgba(props.get("stroke"))
            stroke_op = parse_float_attr(props.get("stroke-opacity"), 1.0)
            if stroke_rgba is not None:
                r, g, b, a = stroke_rgba
                eff_alpha = a * stroke_op * eff_opacity
                spread = max(r, g, b) - min(r, g, b)
                luma_255 = 0.299 * r + 0.587 * g + 0.114 * b
                is_neutral_muted = eff_alpha > 0.01 and spread <= 45 and (luma_255 >= 90.0 or eff_alpha <= 0.6)
                if is_neutral_muted:
                    lx1 = parse_svg_length_user(el.attrib.get("x1"), reference=vp_w, default=0.0)
                    ly1 = parse_svg_length_user(el.attrib.get("y1"), reference=vp_h, default=0.0)
                    lx2 = parse_svg_length_user(el.attrib.get("x2"), reference=vp_w, default=0.0)
                    ly2 = parse_svg_length_user(el.attrib.get("y2"), reference=vp_h, default=0.0)
                    gx1, gy1 = apply_matrix(elem_ctm, lx1, ly1)
                    gx2, gy2 = apply_matrix(elem_ctm, lx2, ly2)
                    dx = abs(gx2 - gx1)
                    dy = abs(gy2 - gy1)
                    mid_x = 0.5 * (gx1 + gx2) - vb_x
                    mid_y = 0.5 * (gy1 + gy2) - vb_y
                    if (
                        dy <= max(1.0, 0.005 * canvas_h)
                        and dx >= 0.55 * canvas_w
                        and 0.02 * canvas_h < mid_y < 0.98 * canvas_h
                    ):
                        span_frac = dx / canvas_w
                        findings.append(
                            _finding(
                                "warning",
                                "decorative_divider_line",
                                f"top-level neutral muted horizontal divider spans {span_frac * 100:.0f}% of canvas width",
                                orientation="horizontal",
                                span_fraction=round(span_frac, 3),
                                stroke=props.get("stroke"),
                            )
                        )
                    elif (
                        dx <= max(1.0, 0.005 * canvas_w)
                        and dy >= 0.30 * canvas_h
                        and 0.05 * canvas_w < mid_x < 0.95 * canvas_w
                    ):
                        span_frac = dy / canvas_h
                        findings.append(
                            _finding(
                                "warning",
                                "decorative_divider_line",
                                f"top-level neutral muted vertical divider spans {span_frac * 100:.0f}% of canvas height",
                                orientation="vertical",
                                span_fraction=round(span_frac, 3),
                                stroke=props.get("stroke"),
                            )
                        )

        if tag == "rect" and not next_in_card_exempt and canvas_area > 0.0:
            rx_val = parse_svg_length_user(el.attrib.get("rx"), reference=vp_w, default=0.0)
            ry_val = parse_svg_length_user(el.attrib.get("ry"), reference=vp_h, default=0.0)
            if max(rx_val, ry_val) > 0.0:
                lx = parse_svg_length_user(el.attrib.get("x"), reference=vp_w, default=0.0)
                ly = parse_svg_length_user(el.attrib.get("y"), reference=vp_h, default=0.0)
                lw = parse_svg_length_user(el.attrib.get("width"), reference=vp_w, default=0.0)
                lh = parse_svg_length_user(el.attrib.get("height"), reference=vp_h, default=0.0)
                if lw > 0.0 and lh > 0.0:
                    bx0, by0, bx1, by1 = transform_bbox(elem_ctm, lx, ly, lx + lw, ly + lh)
                    rw, rh = bx1 - bx0, by1 - by0
                    area_frac = (rw * rh) / canvas_area
                    if rw >= 0.08 * canvas_w and rh >= 0.08 * canvas_h and 0.012 <= area_frac < 0.80:
                        fill_rgba = parse_svg_color_rgba(props.get("fill"))
                        stroke_rgba = parse_svg_color_rgba(props.get("stroke"))
                        fill_op = parse_float_attr(props.get("fill-opacity"), 1.0)
                        stroke_op = parse_float_attr(props.get("stroke-opacity"), 1.0)
                        stroke_w = parse_float_attr(props.get("stroke-width"), 1.0)
                        if (
                            fill_rgba is not None
                            and stroke_rgba is not None
                            and stroke_w > 0.0
                            and fill_rgba[3] * fill_op * eff_opacity >= 0.5
                            and stroke_rgba[3] * stroke_op * eff_opacity > 0.05
                            and rgb_relative_luminance(fill_rgba[0], fill_rgba[1], fill_rgba[2]) >= 0.65
                        ):
                            card_candidates.append(
                                {
                                    "width": rw,
                                    "height": rh,
                                    "rx": max(rx_val, ry_val),
                                }
                            )

        for child in el:
            _walk(
                child,
                depth=depth,
                ctm=elem_ctm,
                vp_w=vp_w,
                vp_h=vp_h,
                ancestor_classes=elem_classes,
                inherited=props,
                opacity_mult=eff_opacity,
                in_plot_group=next_in_plot,
                in_card_exempt=next_in_card_exempt,
            )

    _walk(
        root,
        depth=0,
        ctm=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        vp_w=canvas_w,
        vp_h=canvas_h,
        ancestor_classes=set(),
        inherited={},
        opacity_mult=1.0,
        in_plot_group=False,
        in_card_exempt=False,
    )

    # Panel letter + title checks (Pattern 1: single banner; Pattern 2: adjacent on same baseline)
    flagged_indices: set[int] = set()
    for idx, item in enumerate(text_items):
        if is_panel_title_banner(item["text"], is_bold=item["is_bold"]):
            flagged_indices.add(idx)
            findings.append(
                _finding(
                    "warning",
                    "panel_letter_with_title",
                    f"panel letter paired with inline title banner: {item['text']!r}; prefer standalone panel letter",
                    text=item["text"],
                )
            )

    for idx, item in enumerate(text_items):
        if idx in flagged_indices or item["is_rotated"]:
            continue
        if not is_standalone_panel_letter(item["text"]):
            continue
        for jdx, other in enumerate(text_items):
            if jdx == idx or jdx in flagged_indices or other["is_rotated"]:
                continue
            if not is_adjacent_title_text(other["text"]):
                continue
            fs_ref = max(item["fs"], other["fs"])
            if other["fs"] < 0.65 * item["fs"]:
                continue
            if abs(other["y"] - item["y"]) > max(0.45 * fs_ref, 3.0):
                continue
            gap = other["x0"] - item["x1"]
            if other["x0"] >= item["x0"] and -0.5 * item["fs"] <= gap <= max(4.0 * fs_ref, 24.0):
                flagged_indices.add(idx)
                flagged_indices.add(jdx)
                findings.append(
                    _finding(
                        "warning",
                        "panel_letter_with_title",
                        f"standalone panel letter {item['text']!r} paired with adjacent title {other['text']!r} on same baseline",
                        panel_letter=item["text"],
                        title=other["text"],
                    )
                )
                break

    # Uniform rounded cards check (>=3 uniform light-filled stroked rounded rects)
    if len(card_candidates) >= 3:
        largest_cluster = 0
        for idx, card in enumerate(card_candidates):
            cluster = 1
            for jdx, other in enumerate(card_candidates):
                if jdx == idx:
                    continue
                w_tol = abs(card["width"] - other["width"]) / max(card["width"], other["width"])
                h_tol = abs(card["height"] - other["height"]) / max(card["height"], other["height"])
                if w_tol <= 0.12 and h_tol <= 0.12:
                    cluster += 1
            if cluster > largest_cluster:
                largest_cluster = cluster
        if largest_cluster >= 3:
            findings.append(
                _finding(
                    "warning",
                    "uniform_rounded_cards",
                    f"detected {largest_cluster} uniform light-filled stroked rounded cards; prefer whitespace or structured visual grammar",
                    card_count=largest_cluster,
                )
            )

    return findings


def audit_svg_editorial(path: str | Path) -> dict[str, Any]:
    """Run opt-in editorial SVG layout checks on an SVG file."""
    target = Path(path)
    if not target.is_file() or target.stat().st_size == 0:
        return {
            "path": str(target),
            "kind": "svg_editorial",
            "findings": [
                _finding("error", "missing_or_empty", "SVG output is missing or empty")
            ],
        }

    raw = target.read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        return {
            "path": str(target),
            "kind": "svg_editorial",
            "findings": [
                _finding("error", "missing_or_empty", "SVG output is missing or empty")
            ],
        }
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        return {
            "path": str(target),
            "kind": "svg_editorial",
            "findings": [
                _finding("error", "invalid_svg_xml", f"SVG XML could not be parsed: {exc}")
            ],
        }

    return {
        "path": str(target),
        "kind": "svg_editorial",
        "findings": audit_svg_editorial_root(root),
    }


def audit_pdf_editorial_page(
    text_dict: dict[str, Any],
    *,
    page_number: int,
) -> list[dict[str, Any]]:
    """Run opt-in editorial checks (panel letter with title) on a PyMuPDF page text dict."""
    findings: list[dict[str, Any]] = []
    spans_flat: list[dict[str, Any]] = []
    flagged_lines: set[int] = set()

    line_idx = 0
    for block in text_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            line_idx += 1
            direction = line.get("dir", (1.0, 0.0))
            if isinstance(direction, (list, tuple)) and len(direction) >= 2:
                if abs(float(direction[0])) < 0.9 or abs(float(direction[1])) > 0.15:
                    continue
            line_spans = [
                sp for sp in line.get("spans", []) if str(sp.get("text", "")).strip()
            ]
            if not line_spans:
                continue
            full_line = "".join(str(sp.get("text", "")) for sp in line_spans).strip()
            any_bold = any(bool(int(sp.get("flags", 0)) & 16) for sp in line_spans)
            if is_panel_title_banner(full_line, is_bold=any_bold):
                flagged_lines.add(line_idx)
                findings.append(
                    _finding(
                        "warning",
                        "panel_letter_with_title",
                        f"panel letter paired with inline title banner on page {page_number}: {full_line!r}",
                        page=page_number,
                        text=full_line,
                    )
                )
                continue

            for sp in line_spans:
                sp_text = str(sp.get("text", "")).strip()
                bbox = sp.get("bbox")
                origin = sp.get("origin")
                if not bbox or len(bbox) < 4:
                    continue
                y_base = float(origin[1]) if origin and len(origin) >= 2 else float(bbox[3])
                spans_flat.append(
                    {
                        "text": sp_text,
                        "x0": float(bbox[0]),
                        "x1": float(bbox[2]),
                        "y": y_base,
                        "fs": max(1.0, float(sp.get("size") or 8.0)),
                        "line_idx": line_idx,
                    }
                )

    used_spans: set[int] = set()
    for idx, first in enumerate(spans_flat):
        if idx in used_spans or first["line_idx"] in flagged_lines:
            continue
        if not is_standalone_panel_letter(first["text"]):
            continue
        for jdx, second in enumerate(spans_flat):
            if jdx == idx or jdx in used_spans or second["line_idx"] in flagged_lines:
                continue
            if not is_adjacent_title_text(second["text"]):
                continue
            fs_ref = max(first["fs"], second["fs"])
            if second["fs"] < 0.65 * first["fs"]:
                continue
            if abs(second["y"] - first["y"]) > max(0.45 * fs_ref, 3.0):
                continue
            gap = second["x0"] - first["x1"]
            if second["x0"] >= first["x0"] and -0.5 * first["fs"] <= gap <= max(4.0 * fs_ref, 24.0):
                used_spans.add(idx)
                used_spans.add(jdx)
                findings.append(
                    _finding(
                        "warning",
                        "panel_letter_with_title",
                        f"standalone panel letter {first['text']!r} paired with adjacent title {second['text']!r} on page {page_number}",
                        page=page_number,
                        panel_letter=first["text"],
                        title=second["text"],
                    )
                )
                break

    return findings
