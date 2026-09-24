"""Traceable third-party asset manifests, including Bioicons metadata."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .qc import sha256_file


def empty_asset_manifest() -> dict[str, Any]:
    return {"schema_version": 1, "provider": "bioicons", "assets": []}


def load_asset_manifest(path: str | Path) -> dict[str, Any]:
    target = Path(path)
    if not target.exists():
        return empty_asset_manifest()
    payload = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("unsupported asset-manifest schema")
    if not isinstance(payload.get("assets"), list):
        raise ValueError("asset manifest assets must be a list")
    return payload


def write_asset_manifest(payload: dict[str, Any], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def register_bioicon(
    manifest_path: str | Path,
    *,
    icon_id: str,
    name: str,
    author: str,
    license_id: str,
    source: str,
    local_file: str | Path | None = None,
    modified: bool = False,
    modification_note: str | None = None,
    used_in: list[str] | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    if not all(str(value).strip() for value in (icon_id, name, author, license_id, source)):
        raise ValueError("Bioicon registration requires id, name, author, license, and source")
    if modified and not modification_note:
        raise ValueError("modified Bioicons require modification_note")
    payload = load_asset_manifest(manifest_path)
    record: dict[str, Any] = {
        "id": icon_id,
        "name": name,
        "author": author,
        "license": license_id,
        "source": source,
        "modified": bool(modified),
        "modification_note": modification_note,
        "used_in": used_in or [],
        "tags": tags or [],
    }
    if local_file:
        target = Path(local_file)
        if not target.is_file():
            raise FileNotFoundError(target)
        record["local_file"] = str(target)
        record["sha256"] = sha256_file(target)
    assets = [item for item in payload["assets"] if item.get("id") != icon_id]
    assets.append(record)
    payload["assets"] = sorted(assets, key=lambda item: str(item.get("id")))
    write_asset_manifest(payload, manifest_path)
    return record


def search_bioicons(payload: dict[str, Any], query: str) -> list[dict[str, Any]]:
    needle = query.casefold().strip()
    if not needle:
        return list(payload.get("assets", []))
    matches = []
    for item in payload.get("assets", []):
        haystack = " ".join(
            str(value)
            for value in [item.get("id"), item.get("name"), item.get("author"), *(item.get("tags") or [])]
        ).casefold()
        if needle in haystack:
            matches.append(item)
    return matches


def audit_asset_manifest(payload: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in payload.get("assets", []):
        icon_id = str(item.get("id", "<missing>"))
        if icon_id in seen:
            findings.append({"severity": "error", "id": icon_id, "message": "duplicate asset id"})
        seen.add(icon_id)
        for field in ("name", "author", "license", "source"):
            if not item.get(field):
                findings.append({"severity": "error", "id": icon_id, "message": f"missing {field}"})
        if item.get("modified") and not item.get("modification_note"):
            findings.append({"severity": "error", "id": icon_id, "message": "modified asset has no modification_note"})
        local = item.get("local_file")
        digest = item.get("sha256")
        if local:
            path = Path(str(local))
            if not path.is_file():
                findings.append({"severity": "warning", "id": icon_id, "message": "local asset file is not currently available"})
            elif digest and sha256_file(path) != digest:
                findings.append({"severity": "warning", "id": icon_id, "message": "local asset hash differs from registered snapshot"})
    return findings
