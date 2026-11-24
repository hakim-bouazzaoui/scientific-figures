"""Conservative literal-geometry derivative of a native Fignimble figure.

No execution of project code. Unsupported dynamic layouts are refused rather
than silently reinterpreted. Only physical coordinates change; text/line pt,
data, crop fractions, scales and scientific labels remain unchanged.
"""
from __future__ import annotations

import ast
import math
from pathlib import Path


# Positional argument order, physical keys, required explicit keys.
_METHODS = {
    "panel": (("source", "x", "y", "w", "h"), {"x", "y", "w", "h"}, {"x", "y", "w", "h"}),
    "image": (("source", "x", "y", "w", "h"), {"x", "y", "w", "h"}, {"x", "y", "w"}),
    "layout": (("node", "x", "y", "w", "h"), {"x", "y", "w", "h", "gap"}, {"x", "y", "w", "h"}),
    "text": (("text", "x", "y"), {"x", "y", "width"}, {"x", "y"}),
    "line": (("x1", "y1", "x2", "y2"), {"x1", "y1", "x2", "y2"}, {"x1", "y1", "x2", "y2"}),
    "arrow": (("x1", "y1", "x2", "y2"), {"x1", "y1", "x2", "y2"}, {"x1", "y1", "x2", "y2"}),
    "rect": (("x", "y", "w", "h"), {"x", "y", "w", "h"}, {"x", "y", "w", "h"}),
    "ellipse": (("x", "y", "w", "h"), {"x", "y", "w", "h"}, {"x", "y", "w", "h"}),
    "bracket": (("x1", "x2", "y"), {"x1", "x2", "y", "tick"}, {"x1", "x2", "y"}),
    "legend": (("entries", "x", "y"), {"x", "y"}, {"x", "y"}),
    "guide": (("x", "y"), {"x", "y"}, set()),
    # inset/zoom fractions and real scale bar lengths are not physical coordinates.
    "inset": ((), set(), set()),
    "zoom": ((), set(), set()),
    "scalebar": ((), set(), set()),
    "caption": ((), set(), set()),
}


def _number(node):
    try:
        value = ast.literal_eval(node)
    except (ValueError, TypeError):
        raise ValueError("Geometry must use literal numeric values; edit dynamic layout manually") from None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("Geometry must use finite literal numbers")
    return float(value)


def resize_literal_source(source: str, width_mm: float, max_height_mm: float | None = None):
    if not math.isfinite(width_mm) or width_mm <= 0 or (max_height_mm is not None and
            (not math.isfinite(max_height_mm) or max_height_mm <= 0)):
        raise ValueError("Target dimensions must be positive finite millimeters")
    tree = ast.parse(source)
    constructors = [n for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1 and
                    isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Call) and
                    isinstance(n.value.func, ast.Name) and n.value.func.id == "Figure"]
    if len(constructors) != 1:
        raise ValueError("Expected exactly one top-level named Figure(width=..., height=...)")
    ctor = constructors[0]
    fig_name = ctor.targets[0].id
    if ctor.value.args or any(k.arg is None for k in ctor.value.keywords):
        raise ValueError("Figure constructor must use explicit keyword dimensions")
    dims = {k.arg: k.value for k in ctor.value.keywords}
    if not {"width", "height"} <= dims.keys():
        raise ValueError("Figure needs literal width and height")
    w, h = _number(dims["width"]), _number(dims["height"])
    if w <= 0 or h <= 0:
        raise ValueError("Original dimensions must be positive")
    scale = width_mm / w
    if max_height_mm is not None:
        scale = min(scale, max_height_mm / h)
    if math.isclose(scale, 1, abs_tol=1e-9):
        return source, {"scale": 1, "original_mm": [w, h], "derived_mm": [w, h]}
    replacements = []
    # AST offsets are UTF-8 byte offsets, not Unicode character offsets.
    raw = source.encode("utf-8")
    starts = [0]
    for line in raw.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))

    def replace(node):
        v = _number(node) * scale
        replacements.append((starts[node.lineno-1]+node.col_offset,
                             starts[node.end_lineno-1]+node.end_col_offset,
                             f"{v:.8f}".rstrip("0").rstrip(".").encode()))

    replace(dims["width"])
    replace(dims["height"])
    top_calls = {id(n.value) for n in tree.body if isinstance(n, (ast.Expr, ast.Assign)) and isinstance(n.value, ast.Call)}
    allowed_receivers = {id(n.func.value) for n in ast.walk(tree) if isinstance(n, ast.Call) and
                         isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and
                         n.func.value.id == fig_name and id(n) in top_calls}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == fig_name and id(node) not in allowed_receivers and node is not ctor.targets[0]:
            raise ValueError("Indirect figure mutation or reference; resize this source manually")
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and isinstance(n.func.value, ast.Name) and n.func.value.id == fig_name):
            continue
        method = n.func.attr
        if method not in _METHODS or id(n) not in top_calls:
            raise ValueError(f"Unsupported dynamic or complex figure operation {method!r}; revise the editable derivative manually")
        order, physical, required = _METHODS[method]
        if not physical:
            continue
        if len(n.args) > len(order) or any(isinstance(v, ast.Starred) for v in n.args) or any(k.arg is None for k in n.keywords):
            raise ValueError(f"Use explicit keyword arguments for {method}")
        args = dict(zip(order, n.args))
        args.update({k.arg: k.value for k in n.keywords})
        if not required <= args.keys():
            raise ValueError(f"{method} requires explicit geometry {sorted(required)}")
        for key in physical | {"label_dx", "label_dy", "label_x", "label_y"}:
            if key not in args or (isinstance(args[key], ast.Constant) and args[key].value is None):
                continue
            replace(args[key])
    for start, end, value in sorted(replacements, reverse=True):
        raw = raw[:start] + value + raw[end:]
    result = raw.decode("utf-8")
    ast.parse(result)
    return result, {"scale": scale, "original_mm": [w, h], "derived_mm": [w*scale, h*scale],
                    "limitations": "Native plot sizes rerender; imported artwork and fixed-size annotations require visual/technical QC. Nested layout spacing defaults are not rewritten."}


def write_resized_source(source, output, width_mm, max_height_mm=None, *, allow_different_dir: bool = False):
    src, dst = Path(source).resolve(), Path(output).resolve()
    if src.suffix != ".py" or dst.suffix != ".py" or (not allow_different_dir and src.parent != dst.parent):
        raise ValueError("Use a new sibling .py file to retain the native project and its relative data/assets")
    if dst.exists():
        raise FileExistsError(f"Refusing to overwrite {dst}")
    if allow_different_dir:
        dst.parent.mkdir(parents=True, exist_ok=True)
    text, report = resize_literal_source(src.read_text(encoding="utf-8"), width_mm, max_height_mm)
    with dst.open("x", encoding="utf-8") as handle:
        handle.write(text)
    return {**report, "source": str(src), "derivative": str(dst), "visual_review_required": True}
