"""Renderer-registry loading and lookup."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def default_registry_path() -> Path:
    return Path(__file__).resolve().parents[2] / "assets" / "render_registry.json"


def load_registry(path: str | Path | None = None) -> dict[str, Any]:
    registry_path = Path(path) if path else default_registry_path()
    payload = json.loads(registry_path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise ValueError("Unsupported render-registry schema version")
    if not isinstance(payload.get("renderers"), list):
        raise ValueError("render_registry.renderers must be a list")
    return payload


def get_renderer(renderer_id: str, path: str | Path | None = None) -> dict[str, Any]:
    payload = load_registry(path)
    matches = [item for item in payload["renderers"] if item.get("id") == renderer_id]
    if len(matches) != 1:
        raise KeyError(f"Renderer not found or ambiguous: {renderer_id}")
    return matches[0]


def candidate_renderers(figure_type: str, path: str | Path | None = None) -> list[dict[str, Any]]:
    payload = load_registry(path)
    return [item for item in payload["renderers"] if figure_type in item.get("figure_types", [])]
