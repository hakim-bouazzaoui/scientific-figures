"""Paper-level semantic palette loading, validation, freezing, and cross-figure audit."""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable

import yaml

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def load_paper_palette(path: str | Path) -> dict[str, Any]:
    palette_path = Path(path)
    raw = palette_path.read_text(encoding="utf-8")
    payload = (
        json.loads(raw)
        if palette_path.suffix.lower() == ".json"
        else yaml.safe_load(raw)
    )
    if not isinstance(payload, dict):
        raise TypeError("paper palette root must be a mapping")
    validate_paper_palette(payload)
    return payload


def normalize_paper_palette(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a canonical semantic representation without changing meaning."""

    normalized = deepcopy(payload)
    semantic = normalized.get("semantic")
    if isinstance(semantic, dict):
        normalized["semantic"] = {
            str(role).strip(): color.upper() if isinstance(color, str) else color
            for role, color in semantic.items()
        }
    chart_roles = normalized.get("chart_roles")
    if isinstance(chart_roles, dict):
        normalized["chart_roles"] = {
            str(role).strip(): str(target).strip() if isinstance(target, str) else target
            for role, target in chart_roles.items()
        }
    return normalized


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

    chart_roles = payload.get("chart_roles", {})
    if not isinstance(chart_roles, dict):
        raise ValueError("paper palette chart_roles must be a mapping")
    missing = sorted(
        repr(target)
        for target in chart_roles.values()
        if not isinstance(target, str) or target not in semantic
    )
    if missing:
        raise ValueError(
            "chart_roles must reference semantic roles; invalid target(s): "
            + ", ".join(missing)
        )


def canonical_palette_sha256(payload: dict[str, Any]) -> str:
    """Hash normalized complete palette content for a stable frozen identity."""

    validate_paper_palette(payload)
    normalized = normalize_paper_palette(payload)
    canonical = json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def freeze_paper_palette(
    path: str | Path,
    *,
    lock_path: str | Path | None = None,
) -> tuple[Path, Path, dict[str, Any]]:
    """Normalize and freeze a palette, then write a tamper-evident lock file."""

    source = Path(path)
    payload = normalize_paper_palette(load_paper_palette(source))
    payload["status"] = "frozen"
    validate_paper_palette(payload)
    digest = canonical_palette_sha256(payload)

    if source.suffix.lower() == ".json":
        source.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    else:
        source.write_text(
            yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )

    lock = {
        "schema_version": 1,
        "palette_id": payload["palette_id"],
        "paper_id": payload["paper_id"],
        "palette_sha256": digest,
        "source": source.name,
    }
    lock_target = (
        Path(lock_path)
        if lock_path
        else source.with_suffix(source.suffix + ".lock.json")
    )
    lock_target.write_text(
        json.dumps(lock, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return source, lock_target, lock


def audit_palette_lock(path: str | Path, lock_path: str | Path) -> list[str]:
    payload = load_paper_palette(path)
    lock = json.loads(Path(lock_path).read_text(encoding="utf-8"))
    reasons: list[str] = []
    if payload.get("status") != "frozen":
        reasons.append("palette status is not frozen")
    expected = lock.get("palette_sha256")
    if not isinstance(expected, str) or not SHA256_RE.fullmatch(expected):
        reasons.append("lock has no valid palette_sha256")
    elif canonical_palette_sha256(payload) != expected:
        reasons.append("palette hash drift")
    if lock.get("palette_id") != payload.get("palette_id"):
        reasons.append("palette_id mismatch")
    if lock.get("paper_id") != payload.get("paper_id"):
        reasons.append("paper_id mismatch")
    return reasons


def bind_palette_to_contract(
    palette: dict[str, Any],
    contract: dict[str, Any],
    *,
    palette_reference: str | None = None,
) -> dict[str, Any]:
    """Bind a frozen paper palette id/hash to one Figure Contract."""

    validate_paper_palette(palette)
    if palette.get("status") != "frozen":
        raise ValueError(
            "paper palette must be frozen before binding to a Figure Contract"
        )
    bound = deepcopy(contract)
    style = bound.setdefault("style", {})
    if not isinstance(style, dict):
        raise ValueError("Figure Contract style must be a mapping")
    style["paper_palette"] = palette_reference
    style["paper_palette_id"] = palette["palette_id"]
    style["paper_palette_sha256"] = canonical_palette_sha256(palette)
    return bound


def audit_palette_contracts(
    palette: dict[str, Any],
    contracts: Iterable[dict[str, Any]],
) -> list[dict[str, str]]:
    """Audit cross-figure semantic palette binding and color drift."""

    validate_paper_palette(palette)
    digest = canonical_palette_sha256(palette)
    findings: list[dict[str, str]] = []
    for contract in contracts:
        figure_id = str(contract.get("figure_id", "<unknown>"))
        style = contract.get("style") or {}
        if not isinstance(style, dict):
            findings.append(
                {
                    "severity": "error",
                    "figure_id": figure_id,
                    "message": "style is not a mapping",
                }
            )
            continue
        bound_id = style.get("paper_palette_id")
        bound_hash = style.get("paper_palette_sha256")
        if bound_id and bound_id != palette["palette_id"]:
            findings.append(
                {
                    "severity": "error",
                    "figure_id": figure_id,
                    "message": f"palette_id drift: {bound_id!r}",
                }
            )
        if bound_hash and bound_hash != digest:
            findings.append(
                {
                    "severity": "error",
                    "figure_id": figure_id,
                    "message": "paper_palette_sha256 drift",
                }
            )
        if not bound_id or not bound_hash:
            findings.append(
                {
                    "severity": "warning",
                    "figure_id": figure_id,
                    "message": "contract is not fully bound to frozen palette id/hash",
                }
            )

        colors = style.get("semantic_colors") or {}
        if isinstance(colors, dict):
            for role, observed in colors.items():
                expected = palette["semantic"].get(role)
                if expected is None:
                    findings.append(
                        {
                            "severity": "warning",
                            "figure_id": figure_id,
                            "message": f"semantic role {role!r} is not defined in paper palette",
                        }
                    )
                elif isinstance(observed, str) and observed.upper() != expected.upper():
                    findings.append(
                        {
                            "severity": "error",
                            "figure_id": figure_id,
                            "message": (
                                f"semantic color drift for {role!r}: "
                                f"{observed} != {expected}"
                            ),
                        }
                    )
    return findings
