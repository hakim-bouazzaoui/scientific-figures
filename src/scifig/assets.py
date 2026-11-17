"""Traceable third-party asset manifests, including Bioicons metadata."""

from __future__ import annotations

import json
from datetime import datetime, timezone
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



def register_biocartoon_asset(
    manifest_path: str | Path,
    *,
    metadata_path: str | Path,
    local_file: str | Path,
    modified: bool = False,
    modification_note: str | None = None,
    used_in: list[str] | None = None,
) -> dict[str, Any]:
    """Register a downloaded BioCartoon item using its original 'get --json' metadata.

    Registration is offline and does not assume a common license across icons.
    """
    metadata = json.loads(Path(metadata_path).read_text(encoding="utf-8"))
    if not isinstance(metadata, dict):
        raise ValueError("BioCartoon metadata must be a JSON object")
    for key in ("id", "title", "license", "credit", "source"):
        if not str(metadata.get(key) or "").strip():
            raise ValueError(f"BioCartoon metadata requires {key}")
    source_url = metadata.get("source_url") or metadata.get("svg_url") or metadata.get("url")
    if not str(source_url or "").strip():
        raise ValueError("BioCartoon metadata requires source_url, svg_url or url")
    if modified and not modification_note:
        raise ValueError("modified BioCartoon assets require modification_note")

    local = Path(local_file)
    if not local.is_file():
        raise FileNotFoundError(local)
    if local.suffix.lower() not in {".svg", ".png"}:
        raise ValueError("BioCartoon asset must be a locally downloaded .svg or .png file")
    if local.suffix.lower() == ".svg" and not metadata.get("svg_url"):
        raise ValueError("BioCartoon metadata has no SVG URL for this selected icon")

    target = Path(manifest_path)
    payload = (
        load_asset_manifest(target)
        if target.exists()
        else {"schema_version": 1, "provider": "biocartoon", "assets": []}
    )
    if payload.get("provider") != "biocartoon":
        raise ValueError("BioCartoon assets need a separate manifest with provider='biocartoon'")
    # Preserve uses across several figures instead of losing earlier provenance
    # when a previously acquired asset is registered again.
    asset_id = f"biocartoon:{metadata['id']}"
    previous = next((item for item in payload["assets"] if item.get("id") == asset_id), None)
    previous_uses = previous.get("used_in") or [] if previous else []
    merged_uses = list(dict.fromkeys([*previous_uses, *(used_in or [])]))
    record = {
        "id": asset_id,
        "catalog_id": str(metadata["id"]),
        "name": str(metadata["title"]),
        "author": str(metadata.get("author") or ""),
        "license": str(metadata["license"]),
        "credit": str(metadata["credit"]),
        "source": str(source_url),
        "source_collection": str(metadata["source"]),
        "source_name": str(metadata.get("source_name") or metadata["source"]),
        "variant": metadata.get("variant"),
        "category": metadata.get("category"),
        "tags": metadata.get("tags") or [],
        "svg_url": metadata.get("svg_url"),
        "png_url": metadata.get("url"),
        "retrieved_at": datetime.now(timezone.utc).date().isoformat(),
        "modified": bool(modified),
        "modification_note": modification_note,
        "used_in": merged_uses,
        "local_file": str(local),
        "sha256": sha256_file(local),
    }
    payload["assets"] = sorted(
        [item for item in payload["assets"] if item.get("id") != record["id"]] + [record],
        key=lambda item: str(item.get("id")),
    )
    write_asset_manifest(payload, target)
    return record


def search_bioicons(payload: dict[str, Any], query: str) -> list[dict[str, Any]]:
    needle = query.casefold().strip()
    if not needle:
        return list(payload.get("assets", []))
    matches = []
    for item in payload.get("assets", []):
        haystack = " ".join(
            str(value)
            for value in [item.get("id"), item.get("name"), item.get("author"), item.get("category"), item.get("source_collection"), *(item.get("tags") or [])]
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
        for field in (("name", "license", "source", "credit", "source_collection") if payload.get("provider") == "biocartoon" else ("name", "author", "license", "source")):
            if not item.get(field):
                findings.append({"severity": "error", "id": icon_id, "message": f"missing {field}"})
        if payload.get("provider") == "biocartoon" and not item.get("author"):
            findings.append({
                "severity": "warning", "id": icon_id,
                "message": "author not supplied by catalog; verify credit/source attribution",
            })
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
