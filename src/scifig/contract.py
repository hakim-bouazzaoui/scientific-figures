"""Figure Contract loading, validation, creation, and hashing."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Iterable

import yaml
from jsonschema import Draft202012Validator

from .resource_loader import resource_json


class ContractValidationError(ValueError):
    """Raised when a Figure Contract violates the schema or semantic rules."""


def load_contract(path: str | Path) -> dict[str, Any]:
    contract_path = Path(path)
    raw = contract_path.read_text(encoding="utf-8")
    payload = json.loads(raw) if contract_path.suffix.lower() == ".json" else yaml.safe_load(raw)
    if not isinstance(payload, dict):
        raise ContractValidationError("Figure Contract root must be a mapping/object")
    validate_contract(payload)
    return payload


def _schema() -> dict[str, Any]:
    return resource_json("figure-contract.schema.json")


def contract_validation_errors(payload: dict[str, Any]) -> list[str]:
    validator = Draft202012Validator(_schema())
    errors: list[str] = []
    for error in sorted(validator.iter_errors(payload), key=lambda err: list(err.absolute_path)):
        location = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{location}: {error.message}")

    panel_ids = [panel.get("id") for panel in payload.get("panels", []) if isinstance(panel, dict)]
    duplicates = sorted({panel_id for panel_id in panel_ids if panel_id and panel_ids.count(panel_id) > 1})
    if duplicates:
        errors.append(f"panels: duplicate panel id(s): {', '.join(duplicates)}")

    style = payload.get("style") or {}
    if isinstance(style, dict):
        palette_hash = style.get("paper_palette_sha256")
        palette_id = style.get("paper_palette_id")
        if palette_hash and not palette_id:
            errors.append("style.paper_palette_id is required when paper_palette_sha256 is set")

    renderer = payload.get("renderer") or {}
    if isinstance(renderer, dict) and renderer.get("selected") and not renderer.get("figure_type"):
        errors.append("renderer.figure_type is required when renderer.selected is set")
    return errors


def validate_contract(payload: dict[str, Any]) -> None:
    errors = contract_validation_errors(payload)
    if errors:
        raise ContractValidationError("Invalid Figure Contract:\n- " + "\n- ".join(errors))


def contract_warnings(payload: dict[str, Any]) -> list[str]:
    """Return non-fatal scientific/workflow warnings."""

    warnings: list[str] = []
    purpose = payload.get("purpose")
    claim = payload.get("claim") or {}
    if purpose == "manuscript" and not claim.get("results_question"):
        warnings.append("manuscript contract has no claim.results_question")
    if payload.get("qc_level") == "final":
        style = payload.get("style") or {}
        if style.get("paper_palette") and not style.get("paper_palette_sha256"):
            warnings.append("final contract references a paper palette but has no frozen palette hash")
        provenance = payload.get("provenance") or {}
        if not provenance:
            warnings.append("final contract has no provenance metadata")
    return warnings


def new_contract(
    figure_id: str,
    *,
    purpose: str,
    claim: str,
    outputs: Iterable[str] = ("pdf", "svg", "png"),
    figure_type: str | None = None,
    qc_level: str = "draft",
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "figure_id": figure_id,
        "purpose": purpose,
        "claim": {"main": claim},
        "target": {
            "journal": None,
            "journal_profile_status": "none",
            "width_mm": None,
            "height_mm": None,
            "aspect_ratio": None,
        },
        "data": {"sources": [], "exclusions": [], "transformations": []},
        "panels": [],
        "renderer": {
            "figure_type": figure_type,
            "preferred": None,
            "selected": None,
            "selection_reason": None,
        },
        "style": {
            "house_profile": "figures4papers-clean-v1",
            "medium_profile": (
                f"medium-{purpose}-v1"
                if purpose in {"manuscript", "slides", "poster", "web"}
                else None
            ),
            "domain_profile": None,
            "journal_profile": None,
            "paper_palette": None,
            "paper_palette_id": None,
            "paper_palette_sha256": None,
            "semantic_colors": {},
            "exceptions": [],
        },
        "statistics": {},
        "accessibility": {
            "color_only_encoding": False,
            "redundant_encodings": [],
            "alt_text": None,
        },
        "provenance": {},
        "outputs": list(outputs),
        "qc_level": qc_level,
    }
    validate_contract(payload)
    return payload


def save_contract(payload: dict[str, Any], path: str | Path) -> Path:
    validate_contract(payload)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() == ".json":
        target.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    else:
        target.write_text(
            yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
    return target


def canonical_contract_sha256(payload: dict[str, Any]) -> str:
    validate_contract(payload)
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
