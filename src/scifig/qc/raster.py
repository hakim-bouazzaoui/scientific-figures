"""Raster output QC primitives (lazy Pillow import)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import _finding, sha256_file


def audit_raster(
    path: str | Path,
    *,
    min_width_px: int = 64,
    min_height_px: int = 64,
    min_luma_stddev: float = 1.0,
    min_dpi: float | None = None,
) -> dict[str, Any]:
    """Detect empty, tiny, all-transparent, near-blank, or low-DPI raster outputs."""

    try:
        from PIL import Image, ImageStat
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Raster QC requires Pillow; install scientific-figures[qc]"
        ) from exc

    from ..export import read_png_dpi

    target = Path(path)
    findings: list[dict[str, Any]] = []
    if not target.is_file() or target.stat().st_size == 0:
        return {
            "path": str(target),
            "kind": "raster",
            "findings": [
                _finding(
                    "error",
                    "missing_or_empty",
                    "raster output is missing or empty",
                )
            ],
        }

    with Image.open(target) as image:
        width, height = image.size
        if target.suffix.lower() == ".png":
            dx, dy = read_png_dpi(target)
        else:
            raw_dpi = image.info.get("dpi")
            if isinstance(raw_dpi, (tuple, list)) and len(raw_dpi) >= 2:
                try:
                    dx, dy = float(raw_dpi[0]), float(raw_dpi[1])
                except (TypeError, ValueError):
                    dx, dy = 0.0, 0.0
            else:
                dx, dy = 0.0, 0.0

        dpi_pair = (
            [round(dx, 1), round(dy, 1)]
            if (dx > 0.0 and dy > 0.0)
            else [0.0, 0.0]
        )
        if min_dpi is not None and (dx < min_dpi - 0.5 or dy < min_dpi - 0.5):
            findings.append(
                _finding(
                    "warning",
                    "low_or_missing_dpi",
                    f"raster DPI ({dx:.1f}, {dy:.1f}) is below required {min_dpi}",
                    dpi=dpi_pair,
                    min_dpi=min_dpi,
                )
            )

        if width < min_width_px or height < min_height_px:
            findings.append(
                _finding(
                    "error",
                    "tiny_raster",
                    f"raster is only {width}x{height} px",
                    width_px=width,
                    height_px=height,
                )
            )

        if "A" in image.getbands():
            alpha = image.getchannel("A")
            extrema = alpha.getextrema()
            if extrema == (0, 0):
                findings.append(
                    _finding(
                        "error",
                        "fully_transparent",
                        "all raster pixels are fully transparent",
                    )
                )

        luma = image.convert("L")
        stat = ImageStat.Stat(luma)
        stddev = float(stat.stddev[0])
        mean = float(stat.mean[0])
        extrema = tuple(int(v) for v in luma.getextrema())
        if stddev < min_luma_stddev:
            findings.append(
                _finding(
                    "error",
                    "near_blank",
                    f"luminance standard deviation is only {stddev:.3f}",
                    luma_stddev=stddev,
                    luma_mean=mean,
                )
            )
        elif extrema[1] - extrema[0] < 4:
            findings.append(
                _finding(
                    "warning",
                    "low_dynamic_range",
                    f"luminance range is only {extrema[0]}..{extrema[1]}",
                    luma_range=list(extrema),
                )
            )

    return {
        "path": str(target),
        "kind": "raster",
        "sha256": sha256_file(target),
        "width_px": width,
        "height_px": height,
        "dpi": dpi_pair,
        "luma_mean": round(mean, 4),
        "luma_stddev": round(stddev, 4),
        "findings": findings,
    }
