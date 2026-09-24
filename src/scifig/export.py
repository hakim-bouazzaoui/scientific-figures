"""Deterministic static-figure export helpers."""

from __future__ import annotations

from pathlib import Path

from matplotlib.figure import Figure

SUPPORTED_FORMATS = {"pdf", "svg", "png", "tif", "tiff", "jpg", "jpeg", "eps"}
VECTOR_FORMATS = {"pdf", "svg", "eps"}


def finalize_figure(
    fig: Figure,
    out_path: str | Path,
    *,
    formats: tuple[str, ...] | list[str] | None = None,
    dpi: int = 300,
    close: bool = True,
    bbox_inches: str | None = None,
    pad_inches: float = 0.05,
    facecolor: str = "white",
    transparent: bool = False,
) -> list[Path]:
    """Export one figure to stable vector/raster targets.

    The default does not use ``bbox_inches='tight'`` because tight cropping
    changes the physical canvas size and can invalidate journal-size contracts.
    Callers may opt into tight cropping explicitly for review-only derivatives.
    """

    import matplotlib.pyplot as plt

    path = Path(out_path)
    if formats is None:
        if path.suffix:
            formats = [path.suffix.lstrip(".").lower()]
            stem = path.with_suffix("")
        else:
            formats = ["pdf", "svg", "png"]
            stem = path
    else:
        stem = path.with_suffix("") if path.suffix else path
        formats = [fmt.lower().lstrip(".") for fmt in formats]

    invalid = sorted(set(formats) - SUPPORTED_FORMATS)
    if invalid:
        raise ValueError(f"Unsupported figure format(s): {', '.join(invalid)}")
    if dpi <= 0:
        raise ValueError("dpi must be positive")

    stem.parent.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    for fmt in formats:
        target = stem.with_suffix(f".{fmt}")
        kwargs: dict[str, object] = {
            "format": fmt,
            "facecolor": "none" if transparent else facecolor,
            "transparent": transparent,
        }
        if bbox_inches is not None:
            kwargs["bbox_inches"] = bbox_inches
            kwargs["pad_inches"] = pad_inches
        if fmt not in VECTOR_FORMATS:
            kwargs["dpi"] = dpi
        fig.savefig(target, **kwargs)
        saved.append(target)

    if close:
        plt.close(fig)
    return saved
