"""Renderer-registry loading, lookup, and deterministic routing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .resource_loader import resource_json


def load_registry(path: str | Path | None = None) -> dict[str, Any]:
    if path is None:
        payload = resource_json("render_registry.json")
    else:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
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


def route_renderer(
    figure_type: str,
    *,
    preferred: str | None = None,
    path: str | Path | None = None,
) -> dict[str, Any]:
    """Resolve a renderer without installing or executing external dependencies."""

    candidates = candidate_renderers(figure_type, path)
    if not candidates:
        raise KeyError(f"No renderer registered for figure type: {figure_type}")

    if preferred:
        matches = [item for item in candidates if item.get("id") == preferred]
        if not matches:
            available = ", ".join(str(item.get("id")) for item in candidates)
            raise ValueError(f"Preferred renderer {preferred!r} cannot render {figure_type!r}; candidates: {available}")
        selected = matches[0]
        reason = "explicit preferred renderer compatible with figure type"
    else:
        rank = {"core": 0, "adapter-available": 1, "external-specialized": 2, "external-optional": 3, "planned-adapter": 4}
        composition = next((item for item in candidates if item.get("id") == "fignimble"), None)
        if composition is not None:
            selected = composition
            reason = "preferred multipanel composer; specialized panel renderers remain independent; optional dependency"
        else:
            selected = sorted(candidates, key=lambda item: (rank.get(str(item.get("status")), 9), str(item.get("id"))))[0]
            reason = "deterministic registry routing; no dependency was installed or executed"

    return {
        "figure_type": figure_type,
        "selected": selected,
        "selection_reason": reason,
        "candidates": candidates,
        "install_dependencies_silently": False,
    }
