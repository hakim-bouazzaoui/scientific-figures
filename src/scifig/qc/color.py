"""Color contrast and CIELAB perceptual-separation QC primitives."""

from __future__ import annotations

import math
from typing import Any, Mapping

from .common import _finding


def _srgb_channel(value: float) -> float:
    return (
        value / 12.92
        if value <= 0.04045
        else ((value + 0.055) / 1.055) ** 2.4
    )


def _hex_rgb(color: str) -> tuple[float, float, float]:
    value = color.lstrip("#")
    if len(value) != 6:
        raise ValueError(f"Expected #RRGGBB color, got {color!r}")
    return tuple(
        int(value[index : index + 2], 16) / 255.0
        for index in (0, 2, 4)
    )  # type: ignore[return-value]


def relative_luminance(color: str) -> float:
    red, green, blue = (
        _srgb_channel(channel) for channel in _hex_rgb(color)
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first: str, second: str) -> float:
    high, low = sorted(
        (relative_luminance(first), relative_luminance(second)),
        reverse=True,
    )
    return (high + 0.05) / (low + 0.05)


def _rgb_to_lab(color: str) -> tuple[float, float, float]:
    r, g, b = (_srgb_channel(channel) for channel in _hex_rgb(color))
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = (0.2126729 * r + 0.7151522 * g + 0.0721750 * b) / 1.00000
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883

    delta = 6 / 29

    def f(value: float) -> float:
        return (
            value ** (1 / 3)
            if value > delta**3
            else value / (3 * delta**2) + 4 / 29
        )

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e76(first: str, second: str) -> float:
    a = _rgb_to_lab(first)
    b = _rgb_to_lab(second)
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def audit_color_set(
    colors: Mapping[str, str],
    *,
    background: str = "#FFFFFF",
    min_contrast: float = 3.0,
    min_delta_e: float = 12.0,
) -> dict[str, Any]:
    """Check contrast and basic perceptual separation.

    Delta-E is a general perceptual-distance screen, not a color-vision-
    deficiency simulation. Figures encoding categories by color alone still
    need redundant markers, line styles, labels, or hatching when appropriate.
    """

    findings: list[dict[str, Any]] = []
    items = [
        (str(name), str(color).upper())
        for name, color in colors.items()
    ]
    for name, color in items:
        ratio = contrast_ratio(color, background)
        if ratio < min_contrast:
            findings.append(
                _finding(
                    "warning",
                    "low_background_contrast",
                    f"{name!r} has contrast {ratio:.2f}:1 against {background}",
                    role=name,
                    color=color,
                    contrast=round(ratio, 3),
                )
            )
    for index, (name_a, color_a) in enumerate(items):
        for name_b, color_b in items[index + 1 :]:
            distance = delta_e76(color_a, color_b)
            if distance < min_delta_e:
                findings.append(
                    _finding(
                        "warning",
                        "low_color_separation",
                        (
                            f"{name_a!r} and {name_b!r} are close in CIELAB "
                            f"(ΔE76={distance:.1f})"
                        ),
                        roles=[name_a, name_b],
                        delta_e76=round(distance, 3),
                    )
                )
    return {
        "background": background,
        "min_contrast": min_contrast,
        "min_delta_e76": min_delta_e,
        "findings": findings,
    }
