"""Paper/presentation-level figure-set manifests and advisory consistency audits."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable

from .contract import load_contract

_SUBSET_PREFIX = re.compile(r"^[A-Z]{6}\+")


def _clean_font(name: str) -> str:
    return _SUBSET_PREFIX.sub("", name or "").strip()


def build_figure_set(
    set_id: str,
    contracts: Iterable[str | Path],
    *,
    purpose: str | None = None,
    outputs: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    figures: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in contracts:
        path = Path(raw)
        contract = load_contract(path)
        figure_id = str(contract["figure_id"])
        if figure_id in seen:
            raise ValueError(f"duplicate figure_id in set: {figure_id}")
        seen.add(figure_id)
        figures.append(
            {
                "figure_id": figure_id,
                "contract": str(path),
                "purpose": contract.get("purpose"),
                "paper_palette_id": (contract.get("style") or {}).get("paper_palette_id"),
                "paper_palette_sha256": (contract.get("style") or {}).get("paper_palette_sha256"),
                "outputs": list((outputs or {}).get(figure_id, [])),
            }
        )
    return {"schema_version": 1, "set_id": set_id, "purpose": purpose, "figures": figures}


def validate_figure_set(payload: dict[str, Any]) -> None:
    if payload.get("schema_version") != 1:
        raise ValueError("figure-set schema_version must be 1")
    if not isinstance(payload.get("set_id"), str) or not payload["set_id"].strip():
        raise ValueError("figure-set set_id must be non-empty text")
    figures = payload.get("figures")
    if not isinstance(figures, list) or not figures:
        raise ValueError("figure-set figures must be a non-empty list")
    ids: list[str] = []
    for item in figures:
        if not isinstance(item, dict):
            raise ValueError("figure-set entries must be objects")
        for key in ("figure_id", "contract"):
            if not isinstance(item.get(key), str) or not item[key].strip():
                raise ValueError(f"figure-set entry {key} must be non-empty text")
        ids.append(item["figure_id"])
    if len(ids) != len(set(ids)):
        raise ValueError("figure-set contains duplicate figure_id values")


def write_figure_set(payload: dict[str, Any], path: str | Path) -> Path:
    validate_figure_set(payload)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def load_figure_set(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("figure-set root must be an object")
    validate_figure_set(payload)
    return payload


def _pdf_typography(path: Path) -> dict[str, Any]:
    try:
        import pymupdf
    except ImportError as exc:
        raise RuntimeError("PyMuPDF is required for rendered typography audit") from exc
    doc = pymupdf.open(path)
    fonts: set[str] = set()
    sizes: list[float] = []
    for page in doc:
        text = page.get_text("dict")
        for block in text.get("blocks", []):
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    if str(span.get("text", "")).strip():
                        fonts.add(_clean_font(str(span.get("font", ""))))
                        size = span.get("size")
                        if isinstance(size, (int, float)) and size > 0:
                            sizes.append(float(size))
    doc.close()
    return {
        "fonts": sorted(font for font in fonts if font),
        "font_sizes_pt": sorted({round(value, 1) for value in sizes}),
        "median_font_size_pt": round(sorted(sizes)[len(sizes) // 2], 1) if sizes else None,
    }


def audit_figure_set(
    payload: dict[str, Any],
    *,
    root: str | Path = ".",
    font_size_tolerance_pt: float = 1.0,
) -> dict[str, Any]:
    """Audit cross-figure consistency without making visual preferences hard gates."""

    validate_figure_set(payload)
    base = Path(root)
    findings: list[dict[str, Any]] = []
    typography: dict[str, Any] = {}
    palette_pairs: dict[str, tuple[Any, Any]] = {}

    for item in payload["figures"]:
        figure_id = item["figure_id"]
        contract_path = Path(item["contract"])
        if not contract_path.is_absolute():
            contract_path = base / contract_path
        if not contract_path.is_file():
            findings.append({"severity": "error", "figure_id": figure_id, "code": "contract_missing", "message": f"contract missing: {contract_path}"})
            continue
        contract = load_contract(contract_path)
        style = contract.get("style") or {}
        palette_pairs[figure_id] = (style.get("paper_palette_id"), style.get("paper_palette_sha256"))
        for raw_output in item.get("outputs") or []:
            output = Path(raw_output)
            if not output.is_absolute():
                output = base / output
            if output.suffix.lower() == ".pdf" and output.is_file():
                typography[figure_id] = _pdf_typography(output)
                break

    bound = {value for value in palette_pairs.values() if value != (None, None)}
    if len(bound) > 1:
        findings.append({"severity": "warning", "code": "palette_snapshot_drift", "message": "figures are bound to different paper-palette snapshots", "values": sorted(str(value) for value in bound)})

    groups: dict[str, list[str]] = {}
    for item in payload["figures"]:
        groups.setdefault(str(item.get("purpose") or "unknown"), []).append(item["figure_id"])
    for purpose, figure_ids in groups.items():
        available = [fid for fid in figure_ids if fid in typography]
        if len(available) < 2:
            continue
        medians = [typography[fid]["median_font_size_pt"] for fid in available if typography[fid]["median_font_size_pt"] is not None]
        if medians and max(medians) - min(medians) > font_size_tolerance_pt:
            findings.append({"severity": "warning", "code": "font_size_drift", "purpose": purpose, "message": f"median rendered font size differs by {max(medians)-min(medians):.1f} pt across comparable figures", "figures": available})
        families = {tuple(typography[fid]["fonts"]) for fid in available}
        if len(families) > 1:
            findings.append({"severity": "warning", "code": "font_family_drift", "purpose": purpose, "message": "rendered font families differ across comparable figures", "figures": available})

    return {"set_id": payload["set_id"], "typography": typography, "findings": findings}
