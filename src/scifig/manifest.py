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

from .assets import load_asset_manifest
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
        "fignimble",
        "biocartoon",
        *extra_packages,
    ]
    package_names = list(dict.fromkeys(package_names))
    return {
        "python": sys.version.split()[0],
        "python_implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "packages": package_versions(package_names),
    }


def _dedupe_paths(paths: Iterable[str | Path], root: Path) -> list[Path]:
    seen: set[Path] = set()
    ordered: list[Path] = []
    for raw in paths:
        resolved = _resolve(raw, root).resolve()
        if resolved not in seen:
            seen.add(resolved)
            ordered.append(resolved)
    return ordered


def _resolve_fignimble_report_path(report_ref: str | Path, root: Path) -> Path:
    candidate = _resolve(report_ref, root)
    if candidate.is_dir():
        info_path = candidate / "fignimble-info.json"
        if not info_path.is_file():
            raise FileNotFoundError(f"fignimble-info.json not found in {candidate}")
        return info_path.resolve()
    if not candidate.is_file():
        raise FileNotFoundError(f"Fignimble report not found: {report_ref}")
    payload = json.loads(candidate.read_text(encoding="utf-8"))
    if isinstance(payload, dict) and payload.get("renderer_id") == "fignimble" and "generated_files" in payload:
        for gen in payload.get("generated_files") or []:
            gen_path = _resolve(gen, root)
            if gen_path.name == "fignimble-run.json" and gen_path.is_file():
                run_cfg = json.loads(gen_path.read_text(encoding="utf-8"))
                report_path = run_cfg.get("report")
                if report_path and Path(report_path).is_file():
                    return Path(report_path).resolve()
        sibling = candidate.with_name("fignimble-info.json")
        if sibling.is_file():
            return sibling.resolve()
        raise FileNotFoundError(f"No fignimble-info.json linked from render plan {candidate}")
    return candidate.resolve()


def _extract_fignimble_files(info: dict[str, Any]) -> tuple[list[Path], list[Path]]:
    code_paths: list[Path] = []
    image_paths: list[Path] = []
    figure_file = info.get("file")
    base_dir = Path(str(figure_file)).resolve().parent if figure_file else Path.cwd()
    if figure_file:
        code_paths.append(Path(str(figure_file)))

    def _resolve_elem_path(raw: str | None) -> Path | None:
        if not raw:
            return None
        path = Path(str(raw))
        return path if path.is_absolute() else (base_dir / path)

    for element in info.get("elements") or []:
        if not isinstance(element, dict):
            continue
        kind = element.get("kind")
        code_meta = element.get("code") or {}
        props = element.get("props") or {}
        raw_path = code_meta.get("file") or props.get("source")
        elem_path = _resolve_elem_path(raw_path)
        if elem_path is None:
            continue
        if kind == "panel" or (kind == "inset" and elem_path.suffix.lower() == ".py"):
            code_paths.append(elem_path)
        elif kind == "image" or (kind == "inset" and elem_path.suffix.lower() != ".py"):
            image_paths.append(elem_path)
    return code_paths, image_paths


def _looks_like_biocartoon(path: Path) -> bool:
    if path.suffix.lower() not in {".svg", ".png"}:
        return False
    lowered_parts = [part.casefold() for part in path.parts]
    return any("biocartoon" in part for part in lowered_parts)


def _audit_biocartoon_imports(
    image_paths: list[Path],
    root: Path,
    biocartoon_manifest: str | Path | None = None,
) -> dict[str, Any]:
    bc_path = (
        _resolve(biocartoon_manifest, root)
        if biocartoon_manifest
        else (root / ".scifig" / "assets" / "biocartoon.json")
    )
    manifest_exists = bc_path.is_file()
    by_path: dict[Path, dict[str, Any]] = {}
    by_sha: dict[str, dict[str, Any]] = {}
    if manifest_exists:
        bc_payload = load_asset_manifest(bc_path)
        for item in bc_payload.get("assets") or []:
            local = item.get("local_file")
            if local:
                by_path[_resolve(local, root).resolve()] = item
            digest = item.get("sha256")
            if isinstance(digest, str) and digest:
                by_sha[digest] = item

    registered: list[dict[str, Any]] = []
    unregistered: list[str] = []
    hash_mismatches: list[dict[str, Any]] = []

    for img in _dedupe_paths(image_paths, root):
        rel = _relative(img, root)
        actual_sha = sha256_file(img) if img.is_file() else None
        matched = by_path.get(img) or (by_sha.get(actual_sha) if actual_sha else None)
        if matched is not None:
            expected_sha = matched.get("sha256")
            sha_ok = bool(actual_sha and expected_sha and actual_sha == expected_sha)
            registered.append(
                {
                    "path": rel,
                    "id": matched.get("id"),
                    "license": matched.get("license"),
                    "credit": matched.get("credit"),
                    "sha256_match": sha_ok,
                }
            )
            if expected_sha and actual_sha and not sha_ok:
                hash_mismatches.append(
                    {
                        "path": rel,
                        "id": matched.get("id"),
                        "expected_sha256": expected_sha,
                        "actual_sha256": actual_sha,
                    }
                )
        elif _looks_like_biocartoon(img):
            unregistered.append(rel)

    if unregistered or hash_mismatches:
        status = "warning"
    elif registered:
        status = "ok"
    else:
        status = "none"

    return {
        "status": status,
        "manifest_path": _relative(bc_path, root) if manifest_exists else None,
        "manifest_exists": manifest_exists,
        "imported_images": [_relative(p, root) for p in _dedupe_paths(image_paths, root)],
        "registered": registered,
        "unregistered": unregistered,
        "hash_mismatches": hash_mismatches,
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
    fignimble_report: str | Path | None = None,
    biocartoon_manifest: str | Path | None = None,
) -> dict[str, Any]:
    root = Path(project_root)
    contract_file = _resolve(contract_path, root)
    contract = load_contract(contract_file)

    resolved_inputs: list[str | Path] = list(input_files)
    resolved_code: list[str | Path] = list(code_files)
    resolved_outputs: list[str | Path] = list(output_files)

    report_path: Path | None = None
    if fignimble_report is not None:
        report_path = _resolve_fignimble_report_path(fignimble_report, root)
    elif renderer_id == "fignimble":
        auto_report = contract_file.parent / "fignimble-info.json"
        if auto_report.is_file():
            report_path = auto_report.resolve()

    biocartoon_audit: dict[str, Any] | None = None
    if report_path is not None:
        info = json.loads(report_path.read_text(encoding="utf-8"))
        fn_code, fn_images = _extract_fignimble_files(info)
        resolved_code.extend(fn_code)
        resolved_inputs.extend(fn_images)
        if renderer_version is None:
            scifig_info = info.get("scifig") or {}
            if scifig_info.get("fignimble_version"):
                renderer_version = str(scifig_info["fignimble_version"])
        biocartoon_audit = _audit_biocartoon_imports(
            fn_images,
            root,
            biocartoon_manifest=biocartoon_manifest,
        )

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

    payload: dict[str, Any] = {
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
            "inputs": _hash_records(_dedupe_paths(resolved_inputs, root), root),
            "code": _hash_records(_dedupe_paths(resolved_code, root), root),
            "outputs": _hash_records(_dedupe_paths(resolved_outputs, root), root),
        },
        "environment": capture_environment(extra_packages),
        "command": command,
    }
    if report_path is not None:
        payload["fignimble_report"] = _relative(report_path, root)
        payload["biocartoon_audit"] = biocartoon_audit
    return payload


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
