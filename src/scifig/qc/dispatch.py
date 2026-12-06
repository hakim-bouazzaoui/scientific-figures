"""Output-file QC dispatcher."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from .parity import audit_format_parity
from .pdf import audit_pdf
from .raster import audit_raster
from .svg import audit_svg


def audit_outputs(
    paths: Iterable[str | Path],
    *,
    qa_dir: str | Path | None = None,
    min_dpi: float | None = None,
    editorial: bool = False,
    check_parity: bool = False,
) -> dict[str, Any]:
    """Dispatch file-level audits by output type with optional editorial and parity checks."""

    path_list = [Path(raw_path) for raw_path in paths]
    reports: list[dict[str, Any]] = []
    unsupported: list[str] = []
    qa_root = Path(qa_dir) if qa_dir else None
    for path in path_list:
        suffix = path.suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
            reports.append(audit_raster(path, min_dpi=min_dpi))
        elif suffix == ".pdf":
            overlay = (
                qa_root / f"{path.stem}.qa-collisions.pdf"
                if qa_root
                else None
            )
            reports.append(audit_pdf(path, qa_overlay_path=overlay, editorial=editorial))
        elif suffix == ".svg":
            reports.append(audit_svg(path, editorial=editorial))
        else:
            unsupported.append(str(path))

    result: dict[str, Any] = {"reports": reports, "unsupported": unsupported}
    if check_parity:
        parity_report = audit_format_parity(path_list)
        reports.append(parity_report)
        result["parity"] = parity_report
    return result
