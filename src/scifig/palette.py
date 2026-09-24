"""Paper-level semantic palette loading, validation, and hashing."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def load_paper_palette(path: str | Path) -> dict[str, Any]:
    """Load and minimally validate a paper-level palette YAML/JSON file."""

    palette_path = Path(path)
    raw = palette_path.read_text(encoding="utf-8")
    if palette_path.suffix.lower() == ".json":
        payload = json.loads(raw)
    else:
        payload = yaml.safe_load(raw)
    if not isinstance(payload, dict):
        raise TypeError("paper palette root must be a mapping")
    validate_paper_palette(payload)
    return payload


def validate_paper_palette(payload: dict[str, Any]) -> None:
    if payload.get("schema_version") != 1:
        raise ValueError("paper palette schema_version must be 1")
    for key in ("palette_id", "paper_id"):
        if not isinstance(payload.get(key), str) or not payload[key].strip():
            raise ValueError(f"paper palette {key} must be non-empty text")
    if payload.get("status") not in {"draft", "frozen"}:
        raise ValueError("paper palette status must be draft or frozen")
    semantic = payload.get("semantic")
    if not isinstance(semantic, dict) or not semantic:
        raise ValueError("paper palette semantic must be a non-empty mapping")
    for role, color in semantic.items():
        if not isinstance(role, str) or not role.strip():
            raise ValueError("semantic palette role names must be non-empty text")
        if not isinstance(color, str) or not HEX_RE.fullmatch(color):
            raise ValueError(f"semantic color for {role!r} must be #RRGGBB")


def canonical_palette_sha256(payload: dict[str, Any]) -> str:
    """Hash canonical palette content so a frozen mapping can be bound to figures."""

    validate_paper_palette(payload)
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
