"""Renderer-registry loading, lookup, and deterministic routing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

import yaml

from .resource_loader import resource_json

BackendPreference = Literal["auto", "r", "python"]
_VALID_BACKENDS: frozenset[str] = frozenset({"auto", "r", "python"})
_R_KINDS: frozenset[str] = frozenset({"r-library", "r-analysis-and-plotting-library"})
_PYTHON_KINDS: frozenset[str] = frozenset({"python-library", "python-composer-and-macos-editor"})
_STATUS_RANK: dict[str, int] = {
    "core": 0,
    "adapter-available": 1,
    "external-specialized": 2,
    "external-optional": 3,
    "planned-adapter": 4,
}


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


def _read_project_preferred_backend(project_config: str | Path | None = None) -> str | None:
    candidate: Path | None = None
    if project_config is not None:
        raw = Path(project_config)
        candidate = (raw / ".scifig" / "project.yaml") if raw.is_dir() else raw
        if not candidate.is_file():
            return None
    else:
        default_cfg = Path(".scifig") / "project.yaml"
        if default_cfg.is_file():
            candidate = default_cfg
    if candidate is None:
        return None
    try:
        loaded = yaml.safe_load(candidate.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    if not isinstance(loaded, dict):
        return None
    raw_pref = loaded.get("preferred_backend")
    if raw_pref is None and isinstance(loaded.get("renderer"), dict):
        raw_pref = loaded["renderer"].get("preferred_backend")
    if raw_pref is None:
        return None
    norm = str(raw_pref).strip().lower()
    if norm in _VALID_BACKENDS:
        return norm
    return None


def _select_auto(candidates: list[dict[str, Any]]) -> tuple[dict[str, Any], str]:
    composition = next((item for item in candidates if item.get("id") == "fignimble"), None)
    if composition is not None:
        return (
            composition,
            "preferred multipanel composer; specialized panel renderers remain independent; optional dependency",
        )
    selected = min(
        enumerate(candidates),
        key=lambda pair: (_STATUS_RANK.get(str(pair[1].get("status")), 9), pair[0]),
    )[1]
    return selected, "deterministic registry routing; no dependency was installed or executed"


def route_renderer(
    figure_type: str,
    *,
    preferred: str | None = None,
    backend: BackendPreference | None = None,
    path: str | Path | None = None,
    project_config: str | Path | None = None,
) -> dict[str, Any]:
    """Resolve a renderer without installing or executing external dependencies."""

    candidates = candidate_renderers(figure_type, path)
    if not candidates:
        raise KeyError(f"No renderer registered for figure type: {figure_type}")

    if backend is not None:
        resolved_backend = str(backend).strip().lower()
        if resolved_backend not in _VALID_BACKENDS:
            raise ValueError(
                f"Unsupported backend {backend!r}; expected one of 'auto', 'r', or 'python'"
            )
    else:
        resolved_backend = _read_project_preferred_backend(project_config) or "auto"

    if preferred:
        matches = [item for item in candidates if item.get("id") == preferred]
        if not matches:
            available = ", ".join(str(item.get("id")) for item in candidates)
            raise ValueError(f"Preferred renderer {preferred!r} cannot render {figure_type!r}; candidates: {available}")
        selected = matches[0]
        reason = "explicit preferred renderer compatible with figure type"
    elif resolved_backend == "r":
        r_candidates = [
            (idx, item)
            for idx, item in enumerate(candidates)
            if str(item.get("kind")) in _R_KINDS
        ]
        if r_candidates:
            # Prefer specialized R adapters over generic ggplot2-r when both match.
            selected = min(
                r_candidates,
                key=lambda pair: (
                    1 if str(pair[1].get("id")) == "ggplot2-r" else 0,
                    _STATUS_RANK.get(str(pair[1].get("status")), 9),
                    pair[0],
                ),
            )[1]
            reason = "backend='r' preference; specialized R libraries prioritized over generic ggplot2-r; no dependency installed"
        else:
            selected, _ = _select_auto(candidates)
            reason = "backend='r' requested but no R renderer is registered for this figure type; deterministic fallback used"
    elif resolved_backend == "python":
        py_candidates = [
            (idx, item)
            for idx, item in enumerate(candidates)
            if str(item.get("kind")) in _PYTHON_KINDS
        ]
        if py_candidates:
            composition = next((item for _, item in py_candidates if item.get("id") == "fignimble"), None)
            if composition is not None:
                selected = composition
            else:
                selected = min(
                    py_candidates,
                    key=lambda pair: (_STATUS_RANK.get(str(pair[1].get("status")), 9), pair[0]),
                )[1]
            reason = "backend='python' preference; Python renderer selected without installing dependencies"
        else:
            selected, _ = _select_auto(candidates)
            reason = "backend='python' requested but no Python renderer is registered for this figure type; deterministic fallback used"
    else:
        selected, reason = _select_auto(candidates)

    return {
        "figure_type": figure_type,
        "backend": resolved_backend,
        "selected": selected,
        "selection_reason": reason,
        "candidates": candidates,
        "install_dependencies_silently": False,
    }
