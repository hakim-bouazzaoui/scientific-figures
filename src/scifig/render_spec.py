"""Renderer-independent render-spec loading and validation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from .resource_loader import resource_json


class RenderSpecValidationError(ValueError):
    """Raised when a render spec is structurally invalid."""


def _schema() -> dict[str, Any]:
    return resource_json("render-spec.schema.json")


def render_spec_validation_errors(payload: dict[str, Any]) -> list[str]:
    validator = Draft202012Validator(_schema())
    errors: list[str] = []
    for error in sorted(validator.iter_errors(payload), key=lambda err: list(err.absolute_path)):
        location = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{location}: {error.message}")
    return errors


def validate_render_spec(payload: dict[str, Any]) -> None:
    errors = render_spec_validation_errors(payload)
    if errors:
        raise RenderSpecValidationError("Invalid render spec:\n- " + "\n- ".join(errors))


def load_render_spec(path: str | Path) -> dict[str, Any]:
    target = Path(path)
    raw = target.read_text(encoding="utf-8")
    payload = json.loads(raw) if target.suffix.lower() == ".json" else yaml.safe_load(raw)
    if not isinstance(payload, dict):
        raise RenderSpecValidationError("render spec root must be a mapping/object")
    validate_render_spec(payload)
    return payload


def save_render_spec(payload: dict[str, Any], path: str | Path) -> Path:
    validate_render_spec(payload)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() == ".json":
        target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        target.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return target


def canonical_render_spec_sha256(payload: dict[str, Any]) -> str:
    validate_render_spec(payload)
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
