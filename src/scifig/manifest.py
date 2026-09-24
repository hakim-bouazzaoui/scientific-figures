"""Complete figure manifests, environment capture, reproducibility audit, and packaging."""

from __future__ import annotations

import json
import platform
import shutil
import sys
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any, Iterable

from jsonschema import Draft202012Validator

from .contract import canonical_contract_sha256, load_contract
from .palette import canonical_palette_sha256, load_paper_palette
from .qc import sha256_file
from .resource_loader import resource_json


def _resolve(path: str | Path, root: Path) -> Path:
    candidate = Path(path)
    if candidate.is_absolute():
        return candidate
    rooted = root / candidate
    return rooted if rooted.exists() else candidate


def _relative(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path.resolve())


def _hash_records(
    paths: Iterable[str | Path],
    root: Path,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for raw_path in paths:
        path = _resolve(raw_path, root)
        record: dict[str, Any] = {"path": _relative(path, root)}
        if path.is_file():
            record.update(
                {"sha256": sha256_file(path), "bytes": path.stat().st_size}
            )
        else:
            record.update(
                {"sha256": None, "bytes": None, "missing": True}
            )
        records.append(record)
    return records


def package_versions(names: Iterable[str]) -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for name in names:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def capture_environment(
    extra_packages: Iterable[str] = (),
) -> dict[str, Any]:
    package_names = [
        "scientific-figures",
        "matplotlib",
        "numpy",
        "PyYAML",
        "jsonschema",
        "Pillow",
        "PyMuPDF",
        *extra_packages,
    ]
    package_names = list(dict.fromkeys(package_names))
    return {
        "python": sys.version.split()[0],
        "python_implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "packages": package_versions(package_names),
    }


def build_figure_manifest(
    contract_path: str | Path,
    *,
    renderer_id: str,
    input_files: Iterable[str | Path] = (),
    code_files: Iterable[str | Path] = (),
    output_files: Iterable[str | Path] = (),
    palette_path: str | Path | None = None,
    project_root: str | Path = ".",
    command: str | None = None,
    renderer_version: str | None = None,
    extra_packages: Iterable[str] = (),
) -> dict[str, Any]:
    root = Path(project_root)
    contract_file = _resolve(contract_path, root)
    contract = load_contract(contract_file)
    palette_record = None
    if palette_path:
        resolved_palette = _resolve(palette_path, root)
        palette = load_paper_palette(resolved_palette)
        palette_record = {
            "path": _relative(resolved_palette, root),
            "palette_id": palette["palette_id"],
            "paper_id": palette["paper_id"],
            "status": palette["status"],
            "sha256": canonical_palette_sha256(palette),
        }

    return {
        "schema_version": 1,
        "figure_id": contract["figure_id"],
        "created_at_utc": datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat(),
        "project_root": ".",
        "contract": {
            "path": _relative(contract_file, root),
            "sha256": canonical_contract_sha256(contract),
        },
        "renderer": {"id": renderer_id, "version": renderer_version},
        "palette": palette_record,
        "files": {
            "inputs": _hash_records(input_files, root),
            "code": _hash_records(code_files, root),
            "outputs": _hash_records(output_files, root),
        },
        "environment": capture_environment(extra_packages),
        "command": command,
    }


def validate_manifest(payload: dict[str, Any]) -> None:
    schema = resource_json("figure-manifest.schema.json")
    errors = sorted(
        Draft202012Validator(schema).iter_errors(payload),
        key=lambda err: list(err.absolute_path),
    )
    if errors:
        messages = []
        for error in errors:
            location = (
                ".".join(str(part) for part in error.absolute_path)
                or "<root>"
            )
            messages.append(f"{location}: {error.message}")
        raise ValueError(
            "Invalid figure manifest:\n- " + "\n- ".join(messages)
        )


def write_manifest(payload: dict[str, Any], path: str | Path) -> Path:
    validate_manifest(payload)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return target


def load_manifest(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("figure manifest root must be an object")
    validate_manifest(payload)
    return payload


def audit_figure_manifest(
    manifest: dict[str, Any],
    *,
    project_root: str | Path = ".",
) -> list[str]:
    root = Path(project_root)
    reasons: list[str] = []

    contract_record = manifest.get("contract") or {}
    contract_path = root / str(contract_record.get("path", ""))
    if not contract_path.is_file():
        reasons.append(f"contract missing: {contract_path}")
    else:
        actual = canonical_contract_sha256(load_contract(contract_path))
        if actual != contract_record.get("sha256"):
            reasons.append(f"contract hash drift: {contract_path}")

    for group_name in ("inputs", "code", "outputs"):
        for record in (manifest.get("files") or {}).get(group_name, []):
            path = Path(str(record.get("path", "")))
            resolved = path if path.is_absolute() else root / path
            if not resolved.is_file():
                reasons.append(
                    f"{group_name}: missing {record.get('path')}"
                )
            elif sha256_file(resolved) != record.get("sha256"):
                reasons.append(
                    f"{group_name}: hash drift {record.get('path')}"
                )

    palette = manifest.get("palette")
    if isinstance(palette, dict) and palette.get("path"):
        palette_path = Path(str(palette["path"]))
        resolved = (
            palette_path if palette_path.is_absolute() else root / palette_path
        )
        if not resolved.is_file():
            reasons.append(f"palette missing: {palette['path']}")
        else:
            actual = canonical_palette_sha256(load_paper_palette(resolved))
            if actual != palette.get("sha256"):
                reasons.append(f"palette hash drift: {palette['path']}")
    return reasons


def package_figure(
    contract_path: str | Path,
    manifest_path: str | Path,
    destination: str | Path,
    *,
    project_root: str | Path = ".",
) -> Path:
    """Create a portable review/submission bundle with hashes preserved."""

    root = Path(project_root)
    contract = _resolve(contract_path, root)
    manifest_file = _resolve(manifest_path, root)
    manifest = load_manifest(manifest_file)
    drift = audit_figure_manifest(manifest, project_root=root)
    if drift:
        raise ValueError(
            "Cannot package a drifted manifest:\n- " + "\n- ".join(drift)
        )

    out = Path(destination)
    (out / "outputs").mkdir(parents=True, exist_ok=True)
    (out / "provenance").mkdir(parents=True, exist_ok=True)
    shutil.copy2(contract, out / f"contract{contract.suffix}")
    shutil.copy2(manifest_file, out / "manifest.json")

    copied: list[dict[str, str]] = []
    seen_names: set[str] = set()
    for record in (manifest.get("files") or {}).get("outputs", []):
        raw = Path(str(record["path"]))
        source = raw if raw.is_absolute() else root / raw
        if source.name in seen_names:
            raise ValueError(
                f"Cannot package outputs with duplicate basename: {source.name}"
            )
        seen_names.add(source.name)
        target = out / "outputs" / source.name
        shutil.copy2(source, target)
        copied.append(
            {
                "file": str(target.relative_to(out)),
                "sha256": sha256_file(target),
            }
        )

    palette = manifest.get("palette")
    if isinstance(palette, dict) and palette.get("path"):
        raw = Path(str(palette["path"]))
        source = raw if raw.is_absolute() else root / raw
        if source.is_file():
            shutil.copy2(source, out / "provenance" / source.name)

    (out / "provenance" / "checksums.json").write_text(
        json.dumps(
            {"schema_version": 1, "outputs": copied},
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return out
