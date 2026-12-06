"""Shared hashing, finding, report I/O, and SVG/CSS geometry helpers for scifig.qc."""

from __future__ import annotations

import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable, Mapping

NON_RENDER_TAGS: frozenset[str] = frozenset(
    {
        "defs",
        "clipPath",
        "mask",
        "pattern",
        "marker",
        "symbol",
        "metadata",
        "title",
        "desc",
        "style",
        "script",
    }
)

_LENGTH_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-zA-Z%]*)\s*$"
)
_TRANSFORM_CALL_RE = re.compile(r"([a-zA-Z]+)\s*\(([^)]*)\)")
_NUMBER_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")

_NAMED_RGB: dict[str, tuple[int, int, int, float]] = {
    "white": (255, 255, 255, 1.0),
    "black": (0, 0, 0, 1.0),
    "gray": (128, 128, 128, 1.0),
    "grey": (128, 128, 128, 1.0),
    "lightgray": (211, 211, 211, 1.0),
    "lightgrey": (211, 211, 211, 1.0),
    "silver": (192, 192, 192, 1.0),
    "gainsboro": (220, 220, 220, 1.0),
    "whitesmoke": (245, 245, 245, 1.0),
    "snow": (255, 250, 250, 1.0),
    "ghostwhite": (248, 248, 255, 1.0),
    "aliceblue": (240, 248, 255, 1.0),
    "ivory": (255, 255, 240, 1.0),
    "beige": (245, 245, 220, 1.0),
    "darkgray": (169, 169, 169, 1.0),
    "darkgrey": (169, 169, 169, 1.0),
    "dimgray": (105, 105, 105, 1.0),
    "dimgrey": (105, 105, 105, 1.0),
    "slategray": (112, 128, 144, 1.0),
    "slategrey": (112, 128, 144, 1.0),
    "lightslategray": (119, 136, 153, 1.0),
    "lightslategrey": (119, 136, 153, 1.0),
    "red": (255, 0, 0, 1.0),
    "green": (0, 128, 0, 1.0),
    "blue": (0, 0, 255, 1.0),
    "navy": (0, 0, 128, 1.0),
    "teal": (0, 128, 128, 1.0),
    "orange": (255, 165, 0, 1.0),
    "yellow": (255, 255, 0, 1.0),
    "cyan": (0, 255, 255, 1.0),
    "magenta": (255, 0, 255, 1.0),
    "purple": (128, 0, 128, 1.0),
    "transparent": (0, 0, 0, 0.0),
}


def sha256_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def repro_lock(
    *,
    data_files: list[str | Path] | None = None,
    code_files: list[str | Path] | None = None,
    output_files: list[str | Path] | None = None,
) -> dict[str, dict[str, str]]:
    """Backward-compatible deterministic hash manifest."""

    def group(paths: list[str | Path] | None) -> dict[str, str]:
        return {str(Path(path)): sha256_file(path) for path in paths or []}

    return {
        "data_hashes": group(data_files),
        "code_hashes": group(code_files),
        "output_hashes": group(output_files),
    }


def audit_repro_lock(lock: dict[str, dict[str, str]]) -> list[str]:
    reasons: list[str] = []
    for group_name in ("data_hashes", "code_hashes", "output_hashes"):
        for raw_path, expected in lock.get(group_name, {}).items():
            path = Path(raw_path)
            if not path.is_file():
                reasons.append(f"{group_name}: missing {raw_path}")
            elif sha256_file(path) != expected:
                reasons.append(f"{group_name}: hash drift {raw_path}")
    return reasons


def _finding(
    severity: str,
    code: str,
    message: str,
    **extra: Any,
) -> dict[str, Any]:
    return {"severity": severity, "code": code, "message": message, **extra}


def findings_summary(
    reports: Iterable[dict[str, Any]],
) -> dict[str, int]:
    counts = {"error": 0, "warning": 0, "info": 0}
    for report in reports:
        for finding in report.get("findings", []):
            severity = finding.get("severity", "info")
            counts[severity] = counts.get(severity, 0) + 1
    return counts


def write_audit_report(report: dict[str, Any], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return target


# ---------------------------------------------------------------------------
# Internal SVG / CSS geometry & style helpers shared by svg.py, editorial.py, parity.py
# ---------------------------------------------------------------------------


def local_tag(element: ET.Element) -> str:
    tag = element.tag
    if not isinstance(tag, str):
        return ""
    return tag.split("}", 1)[-1]


def parse_inline_style(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    out: dict[str, str] = {}
    for decl in raw.split(";"):
        if ":" not in decl:
            continue
        key, val = decl.split(":", 1)
        k = key.strip().lower()
        v = val.strip()
        if k and v:
            out[k] = v
    return out


def parse_svg_length_parts(raw: str | None) -> tuple[float, str] | None:
    if raw is None:
        return None
    m = _LENGTH_RE.match(str(raw))
    if not m:
        return None
    val = float(m.group(1))
    if not math.isfinite(val):
        return None
    return val, m.group(2).lower()


def parse_svg_length_mm(raw: str | None) -> float | None:
    """Convert an SVG physical length attribute to mm (W3C 96 DPI for px/unitless)."""
    parts = parse_svg_length_parts(raw)
    if parts is None:
        return None
    val, unit = parts
    if unit == "%":
        return None
    if unit == "mm":
        return val
    if unit == "cm":
        return val * 10.0
    if unit == "in":
        return val * 25.4
    if unit == "pt":
        return val * 25.4 / 72.0
    if unit == "pc":
        return val * 12.0 * 25.4 / 72.0
    if unit in ("", "px"):
        return val * 25.4 / 96.0
    return None


def parse_svg_length_user(raw: str | None, *, reference: float = 0.0, default: float = 0.0) -> float:
    """Parse a length in SVG user units, resolving '%' against ``reference``."""
    parts = parse_svg_length_parts(raw)
    if parts is None:
        return default
    val, unit = parts
    if unit == "%":
        return (val / 100.0) * reference
    if unit in ("", "px"):
        return val
    if unit == "pt":
        return val * (96.0 / 72.0)
    if unit == "pc":
        return val * 16.0
    if unit == "in":
        return val * 96.0
    if unit == "mm":
        return val * (96.0 / 25.4)
    if unit == "cm":
        return val * (960.0 / 25.4)
    return val


def parse_viewbox(raw: str | None) -> tuple[float, float, float, float] | None:
    if not raw or not raw.strip():
        return None
    nums = [float(tok) for tok in _NUMBER_RE.findall(raw)]
    if len(nums) != 4:
        return None
    if not all(math.isfinite(v) for v in nums):
        return None
    if nums[2] <= 0.0 or nums[3] <= 0.0:
        return None
    return (nums[0], nums[1], nums[2], nums[3])


def parse_float_attr(raw: str | None, default: float = 0.0) -> float:
    if raw is None:
        return default
    m = _NUMBER_RE.search(str(raw))
    if not m:
        return default
    val = float(m.group(0))
    return val if math.isfinite(val) else default


def compose_matrix(
    m1: tuple[float, float, float, float, float, float],
    m2: tuple[float, float, float, float, float, float],
) -> tuple[float, float, float, float, float, float]:
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def apply_matrix(
    matrix: tuple[float, float, float, float, float, float],
    x: float,
    y: float,
) -> tuple[float, float]:
    a, b, c, d, e, f = matrix
    return (a * x + c * y + e, b * x + d * y + f)


def transform_bbox(
    matrix: tuple[float, float, float, float, float, float],
    x0: float,
    y0: float,
    x1: float,
    y1: float,
) -> tuple[float, float, float, float]:
    pts = [
        apply_matrix(matrix, x0, y0),
        apply_matrix(matrix, x1, y0),
        apply_matrix(matrix, x0, y1),
        apply_matrix(matrix, x1, y1),
    ]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def parse_transform_matrix(raw: str | None) -> tuple[float, float, float, float, float, float]:
    matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    if not raw or not raw.strip():
        return matrix
    for name, arg_str in _TRANSFORM_CALL_RE.findall(raw):
        fn = name.lower()
        nums = [float(v) for v in _NUMBER_RE.findall(arg_str)]
        step: tuple[float, float, float, float, float, float] | None = None
        if fn == "translate" and nums:
            tx = nums[0]
            ty = nums[1] if len(nums) > 1 else 0.0
            step = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif fn == "scale" and nums:
            sx = nums[0]
            sy = nums[1] if len(nums) > 1 else sx
            step = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif fn == "matrix" and len(nums) == 6:
            step = (nums[0], nums[1], nums[2], nums[3], nums[4], nums[5])
        elif fn == "rotate" and nums:
            rad = math.radians(nums[0])
            cos_a = math.cos(rad)
            sin_a = math.sin(rad)
            rot = (cos_a, sin_a, -sin_a, cos_a, 0.0, 0.0)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                step = compose_matrix(
                    compose_matrix((1.0, 0.0, 0.0, 1.0, cx, cy), rot),
                    (1.0, 0.0, 0.0, 1.0, -cx, -cy),
                )
            else:
                step = rot
        elif fn == "skewx" and nums:
            step = (1.0, 0.0, math.tan(math.radians(nums[0])), 1.0, 0.0, 0.0)
        elif fn == "skewy" and nums:
            step = (1.0, math.tan(math.radians(nums[0])), 0.0, 1.0, 0.0, 0.0)
        if step is not None:
            matrix = compose_matrix(matrix, step)
    return matrix


def matrix_y_scale(matrix: tuple[float, float, float, float, float, float]) -> float:
    _, _, c, d, _, _ = matrix
    scale = math.hypot(c, d)
    return scale if scale > 0.0 else 1.0


def parse_svg_color_rgba(raw: str | None) -> tuple[int, int, int, float] | None:
    """Parse common CSS/SVG color syntax into (r, g, b, alpha) with channels in 0..255."""
    if not raw:
        return None
    val = raw.strip().lower()
    if not val or val in ("none", "inherit", "currentcolor"):
        return None
    if val in _NAMED_RGB:
        return _NAMED_RGB[val]
    if val.startswith("#"):
        hex_part = val[1:]
        if len(hex_part) == 3:
            try:
                return (
                    int(hex_part[0] * 2, 16),
                    int(hex_part[1] * 2, 16),
                    int(hex_part[2] * 2, 16),
                    1.0,
                )
            except ValueError:
                return None
        if len(hex_part) == 4:
            try:
                return (
                    int(hex_part[0] * 2, 16),
                    int(hex_part[1] * 2, 16),
                    int(hex_part[2] * 2, 16),
                    int(hex_part[3] * 2, 16) / 255.0,
                )
            except ValueError:
                return None
        if len(hex_part) == 6:
            try:
                return (
                    int(hex_part[0:2], 16),
                    int(hex_part[2:4], 16),
                    int(hex_part[4:6], 16),
                    1.0,
                )
            except ValueError:
                return None
        if len(hex_part) == 8:
            try:
                return (
                    int(hex_part[0:2], 16),
                    int(hex_part[2:4], 16),
                    int(hex_part[4:6], 16),
                    int(hex_part[6:8], 16) / 255.0,
                )
            except ValueError:
                return None
        return None
    if val.startswith(("rgb(", "rgba(")) and val.endswith(")"):
        inner = val[val.index("(") + 1 : -1]
        tokens = [t.strip() for t in re.split(r"[,/\s]+", inner) if t.strip()]
        if len(tokens) < 3:
            return None
        channels: list[int] = []
        for tok in tokens[:3]:
            try:
                if tok.endswith("%"):
                    ch = round(float(tok[:-1]) * 2.55)
                else:
                    ch = round(float(tok))
            except ValueError:
                return None
            channels.append(max(0, min(255, ch)))
        alpha = 1.0
        if len(tokens) >= 4:
            try:
                tok_a = tokens[3]
                alpha = float(tok_a[:-1]) / 100.0 if tok_a.endswith("%") else float(tok_a)
            except ValueError:
                return None
            alpha = max(0.0, min(1.0, alpha))
        return (channels[0], channels[1], channels[2], alpha)
    return None


def parse_css_rules(root: ET.Element) -> list[tuple[str, dict[str, str]]]:
    """Extract simple ``selector { prop: val; }`` rules from all <style> elements."""
    rules: list[tuple[str, dict[str, str]]] = []
    for element in root.iter():
        if local_tag(element) != "style":
            continue
        css_text = "".join(element.itertext())
        # Strip CSS comments
        css_text = re.sub(r"/\*.*?\*/", "", css_text, flags=re.DOTALL)
        # Strip @media wrappers crudely while keeping inner rules if needed
        for match in re.finditer(r"([^{}@]+)\{([^{}]+)\}", css_text):
            sel_group = match.group(1).strip()
            decls = parse_inline_style(match.group(2))
            if not decls:
                continue
            for sel in sel_group.split(","):
                sel_clean = sel.strip()
                if sel_clean:
                    rules.append((sel_clean, decls))
    return rules


def resolve_css_props(
    element: ET.Element,
    *,
    tag: str,
    ancestor_classes: set[str],
    css_rules: list[tuple[str, dict[str, str]]],
    inherited: Mapping[str, str],
) -> dict[str, str]:
    """Compute effective style properties on an SVG element (inherited < attr < CSS < inline)."""
    props: dict[str, str] = {}
    for key in (
        "fill",
        "stroke",
        "fill-opacity",
        "stroke-opacity",
        "stroke-width",
        "font-size",
        "font-family",
        "font-weight",
        "text-anchor",
        "dominant-baseline",
        "visibility",
    ):
        if key in inherited:
            props[key] = inherited[key]

    for key in (
        "fill",
        "stroke",
        "fill-opacity",
        "stroke-opacity",
        "stroke-width",
        "opacity",
        "font-size",
        "font-family",
        "font-weight",
        "text-anchor",
        "dominant-baseline",
        "display",
        "visibility",
    ):
        raw = element.attrib.get(key)
        if raw is not None and raw.strip():
            props[key] = raw.strip()

    elem_classes = set(element.attrib.get("class", "").split())
    elem_id = element.attrib.get("id", "").strip()
    all_ancestor_classes = ancestor_classes | elem_classes

    for selector, decls in css_rules:
        parts = selector.split()
        if not parts:
            continue
        target_sel = parts[-1]
        matched_target = False
        if target_sel == tag:
            matched_target = True
        elif target_sel.startswith(".") and target_sel[1:] in elem_classes:
            matched_target = True
        elif target_sel.startswith("#") and elem_id and target_sel[1:] == elem_id:
            matched_target = True
        elif "." in target_sel:
            t_tag, t_cls = target_sel.split(".", 1)
            if (not t_tag or t_tag == tag) and t_cls in elem_classes:
                matched_target = True
        if not matched_target:
            continue

        # Check ancestor selector tokens (e.g. `.svglite rect`, `.scifig_pa .svglite line`)
        ancestors_ok = True
        for anc in parts[:-1]:
            if anc in (">", "+", "~"):
                continue
            if anc.startswith("."):
                if anc[1:] not in all_ancestor_classes:
                    ancestors_ok = False
                    break
        if ancestors_ok:
            props.update(decls)

    inline = parse_inline_style(element.attrib.get("style"))
    props.update(inline)
    return props


def rgb_relative_luminance(r: int, g: int, b: int) -> float:
    def _lin(ch: int) -> float:
        v = ch / 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def rect_overlap_metrics(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> tuple[float, float, float]:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    area = max(0.0, width) * max(0.0, height)
    return max(0.0, width), max(0.0, height), area
