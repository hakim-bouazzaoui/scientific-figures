"""Complete figure manifests, environment capture, reproducibility audit, and packaging."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any, Iterable

from jsonschema import Draft202012Validator

from .assets import load_asset_manifest
from .contract import (
    canonical_contract_sha256,
    load_contract,
    resolve_contract_stats_file,
)
from .figure_set import load_figure_set
from .palette import canonical_palette_sha256, load_paper_palette
from .qc import sha256_file
from .resource_loader import resource_json
from .stats.schema import (
    StatsValidationError,
    canonical_stats_sha256,
    load_stats_result,
)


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


def _probe_cli_version(executable: str, flag: str = "--version", *, timeout: int = 5) -> str | None:
    exe = shutil.which(executable)
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, flag],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    output = (proc.stdout or proc.stderr or "").strip()
    if not output:
        return None
    return output.splitlines()[0].strip()


def _capture_external_tools(
    *,
    packages: dict[str, str | None],
    r_environment: dict[str, Any] | None = None,
) -> dict[str, str | None]:
    r_ver = (
        str(r_environment["r_version"])
        if isinstance(r_environment, dict) and r_environment.get("r_version")
        else _probe_cli_version("Rscript")
    )
    nf_metro_ver = packages.get("nf-metro") or _probe_cli_version("nf-metro")
    return {
        "Rscript": r_ver,
        "nf-metro": nf_metro_ver,
        "rsvg-convert": _probe_cli_version("rsvg-convert"),
        "inkscape": _probe_cli_version("inkscape"),
        "cairosvg": packages.get("cairosvg"),
        "resvg-py": packages.get("resvg-py"),
    }


def capture_environment(
    extra_packages: Iterable[str] = (),
    *,
    include_r: bool = False,
    r_packages: Iterable[str] | None = None,
    project_root: str | Path = ".",
    include_external_tools: bool | None = None,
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
        "scipy",
        "statsmodels",
        "lifelines",
        "cairosvg",
        "resvg-py",
        "nf-metro",
        *extra_packages,
    ]
    package_names = list(dict.fromkeys(package_names))
    pkgs = package_versions(package_names)
    env: dict[str, Any] = {
        "python": sys.version.split()[0],
        "python_implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "packages": pkgs,
    }
    r_env: dict[str, Any] | None = None
    if include_r:
        from .r.bridge import capture_r_environment

        r_env = capture_r_environment(
            packages=list(r_packages) if r_packages is not None else None,
            project_root=project_root,
        )
        env["r_environment"] = r_env

    want_tools = include_r if include_external_tools is None else bool(include_external_tools)
    if want_tools:
        env["external_tools"] = _capture_external_tools(packages=pkgs, r_environment=r_env)
    return env


def _dedupe_paths(paths: Iterable[str | Path], root: Path) -> list[Path]:
    seen: set[Path] = set()
    ordered: list[Path] = []
    for raw in paths:
        resolved = _resolve(raw, root).resolve()
        if resolved not in seen:
            seen.add(resolved)
            ordered.append(resolved)
    return ordered


def _resolve_stats_path(
    raw: str | Path,
    root: Path,
    contract_dir: Path | None = None,
) -> Path:
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate
    rooted = root / candidate
    if rooted.exists():
        return rooted
    if contract_dir is not None:
        sibling = contract_dir / candidate
        if sibling.exists():
            return sibling
    return rooted


def _build_stats_records(
    paths: Iterable[Path],
    root: Path,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in paths:
        rel = _relative(path, root)
        if path.is_file():
            loaded = load_stats_result(path)
            records.append(
                {
                    "path": rel,
                    "analysis_id": loaded["analysis_id"],
                    "method": loaded["method"],
                    "engine": loaded["engine"],
                    "file_sha256": sha256_file(path),
                    "canonical_sha256": canonical_stats_sha256(loaded),
                    "bytes": path.stat().st_size,
                }
            )
        else:
            records.append(
                {
                    "path": rel,
                    "analysis_id": None,
                    "method": None,
                    "engine": None,
                    "file_sha256": None,
                    "canonical_sha256": None,
                    "bytes": None,
                    "missing": True,
                }
            )
    return records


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
    stats_files: Iterable[str | Path] = (),
    palette_path: str | Path | None = None,
    project_root: str | Path = ".",
    command: str | None = None,
    renderer_version: str | None = None,
    extra_packages: Iterable[str] = (),
    fignimble_report: str | Path | None = None,
    biocartoon_manifest: str | Path | None = None,
    include_r: bool = False,
    r_packages: Iterable[str] | None = None,
    include_external_tools: bool | None = None,
) -> dict[str, Any]:
    root = Path(project_root)
    contract_file = _resolve(contract_path, root)
    contract = load_contract(contract_file)

    resolved_inputs: list[str | Path] = list(input_files)
    resolved_code: list[str | Path] = list(code_files)
    resolved_outputs: list[str | Path] = list(output_files)

    raw_stats: list[Path] = []
    contract_stats_ref = resolve_contract_stats_file(contract)
    if contract_stats_ref is not None:
        raw_stats.append(
            _resolve_stats_path(contract_stats_ref, root, contract_file.parent)
        )
    for raw_stat in stats_files:
        raw_stats.append(_resolve_stats_path(raw_stat, root, contract_file.parent))

    deduped_stats: list[Path] = []
    seen_stats: set[Path] = set()
    for stat_path in raw_stats:
        resolved_stat = stat_path.resolve()
        if resolved_stat not in seen_stats:
            seen_stats.add(resolved_stat)
            deduped_stats.append(resolved_stat)

    if deduped_stats:
        resolved_inputs.extend(deduped_stats)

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

    stats_records = _build_stats_records(deduped_stats, root) if deduped_stats else []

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
        "environment": capture_environment(
            extra_packages,
            include_r=include_r,
            r_packages=r_packages,
            project_root=root,
            include_external_tools=include_external_tools,
        ),
        "command": command,
    }
    if stats_records:
        payload["statistics"] = {"files": stats_records}
    if report_path is not None:
        payload["fignimble_report"] = _relative(report_path, root)
        payload["biocartoon_audit"] = biocartoon_audit
    return payload


def validate_manifest(payload: dict[str, Any]) -> None:
    schema = resource_json("figure-manifest.schema.json")
    errors = sorted(
        Draft202012Validator(schema).iter_errors(payload),
        key=lambda err: [
            (0, part) if isinstance(part, int) and not isinstance(part, bool) else (1, str(part))
            for part in err.absolute_path
        ],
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

    statistics_meta = manifest.get("statistics")
    if isinstance(statistics_meta, dict):
        for record in statistics_meta.get("files") or []:
            if not isinstance(record, dict) or not record.get("path"):
                continue
            raw_path = Path(str(record["path"]))
            resolved = raw_path if raw_path.is_absolute() else root / raw_path
            if not resolved.is_file():
                reasons.append(f"statistics missing: {record['path']}")
                continue
            if sha256_file(resolved) != record.get("file_sha256"):
                reasons.append(f"statistics file hash drift: {record['path']}")
            try:
                loaded = load_stats_result(resolved)
            except (StatsValidationError, ValueError, TypeError) as exc:
                reasons.append(f"statistics invalid: {record['path']} ({exc})")
                continue
            actual_canonical = canonical_stats_sha256(loaded)
            if actual_canonical != record.get("canonical_sha256"):
                reasons.append(
                    f"statistics canonical hash drift: {record['path']}"
                )
    return reasons


def _disambiguated_provenance_name(
    record_path: str,
    source_name: str,
    *,
    basename_count: int,
    reserved: set[str],
) -> str:
    if basename_count == 1 and source_name not in reserved:
        return source_name
    flat = (
        record_path.replace("\\", "/")
        .replace(":", "_")
        .replace("/", "__")
        .lstrip("._")
    )
    candidate = flat or source_name
    if candidate not in reserved:
        return candidate
    stem = Path(candidate).stem
    suffix = Path(candidate).suffix
    idx = 2
    while f"{stem}__{idx}{suffix}" in reserved:
        idx += 1
    return f"{stem}__{idx}{suffix}"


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

    reserved_prov_names: set[str] = {"checksums.json"}

    palette = manifest.get("palette")
    if isinstance(palette, dict) and palette.get("path"):
        raw = Path(str(palette["path"]))
        source = raw if raw.is_absolute() else root / raw
        if source.is_file():
            shutil.copy2(source, out / "provenance" / source.name)
            reserved_prov_names.add(source.name)

    copied_stats: list[dict[str, str]] = []
    stats_records = [
        rec
        for rec in ((manifest.get("statistics") or {}).get("files") or [])
        if isinstance(rec, dict) and rec.get("path")
    ]
    basename_counts: dict[str, int] = {}
    for rec in stats_records:
        name = Path(str(rec["path"])).name
        basename_counts[name] = basename_counts.get(name, 0) + 1

    for rec in stats_records:
        raw = Path(str(rec["path"]))
        source = raw if raw.is_absolute() else root / raw
        if not source.is_file():
            continue
        target_name = _disambiguated_provenance_name(
            str(rec["path"]),
            source.name,
            basename_count=basename_counts.get(source.name, 1),
            reserved=reserved_prov_names,
        )
        reserved_prov_names.add(target_name)
        target = out / "provenance" / target_name
        shutil.copy2(source, target)
        copied_stats.append(
            {
                "file": str(target.relative_to(out)),
                "source_path": str(rec["path"]),
                "sha256": sha256_file(target),
            }
        )

    checksums_payload: dict[str, Any] = {"schema_version": 1, "outputs": copied}
    if copied_stats:
        checksums_payload["statistics"] = copied_stats

    (out / "provenance" / "checksums.json").write_text(
        json.dumps(checksums_payload, indent=2) + "\n",
        encoding="utf-8",
    )
    return out


def _relative_posix(path: Path, root: Path) -> str:
    return Path(_relative(path, root)).as_posix()


def _sanitize_drift_messages(reasons: Iterable[str], root: Path) -> list[str]:
    prefixes = {
        str(root.resolve()) + os.sep,
        str(root) + os.sep,
        root.resolve().as_posix() + "/",
        root.as_posix() + "/",
    }
    cleaned: list[str] = []
    for reason in reasons:
        text = str(reason)
        for prefix in prefixes:
            if prefix and prefix != "./" and prefix in text:
                text = text.replace(prefix, "")
        cleaned.append(text)
    return cleaned


def _rehash_manifest_group(
    records: Iterable[dict[str, Any]],
    root: Path,
) -> list[dict[str, Any]]:
    by_path: dict[str, dict[str, Any]] = {}
    for record in records:
        raw = Path(str(record.get("path", "")))
        resolved = raw if raw.is_absolute() else root / raw
        rel = _relative_posix(resolved, root)
        recorded_sha = record.get("sha256")
        if resolved.is_file():
            actual_sha = sha256_file(resolved)
            entry: dict[str, Any] = {
                "path": rel,
                "sha256": actual_sha,
                "bytes": resolved.stat().st_size,
            }
            if isinstance(recorded_sha, str) and recorded_sha and actual_sha != recorded_sha:
                entry["recorded_sha256"] = recorded_sha
                entry["drifted"] = True
        else:
            entry = {
                "path": rel,
                "sha256": None,
                "bytes": None,
                "missing": True,
            }
            if isinstance(recorded_sha, str) and recorded_sha:
                entry["recorded_sha256"] = recorded_sha
        by_path[rel] = entry
    return [by_path[key] for key in sorted(by_path)]


def _hash_extra_outputs(
    existing_outputs: list[dict[str, Any]],
    extra_paths: Iterable[str | Path],
    root: Path,
) -> list[dict[str, Any]]:
    by_path: dict[str, dict[str, Any]] = {
        str(item["path"]): item for item in existing_outputs
    }
    for raw in extra_paths:
        raw_path = Path(raw)
        resolved = raw_path if raw_path.is_absolute() else root / raw_path
        rel = _relative_posix(resolved, root)
        if rel in by_path:
            continue
        if resolved.is_file():
            by_path[rel] = {
                "path": rel,
                "sha256": sha256_file(resolved),
                "bytes": resolved.stat().st_size,
            }
        else:
            by_path[rel] = {
                "path": rel,
                "sha256": None,
                "bytes": None,
                "missing": True,
            }
    return [by_path[key] for key in sorted(by_path)]


def _load_audit_summary(audit_path: Path, root: Path) -> dict[str, Any] | None:
    if not audit_path.is_file():
        return None
    payload = json.loads(audit_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return None
    summary: dict[str, Any] = {
        "path": _relative_posix(audit_path, root),
        "sha256": sha256_file(audit_path),
        "strict": bool(payload.get("strict", False)),
        "summary": payload.get("summary") or {},
    }
    if payload.get("journal_compliance") is not None:
        summary["journal_compliance"] = payload["journal_compliance"]
    return summary


def _write_json_atomic(payload: dict[str, Any], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, target)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise
    return target


def export_eln_provenance_entries(
    figure_set_path: str | Path,
    *,
    root: str | Path = ".",
    out_path: str | Path | None = None,
) -> dict[str, Any]:
    """Export deterministic, privacy-safe SHA-256 figure provenance for external ELNs or reproducibility ledgers."""

    base = Path(root).resolve()
    figset_file = _resolve(figure_set_path, base)
    figure_set = load_figure_set(figset_file)

    entries: list[dict[str, Any]] = []
    artifacts_index: dict[tuple[str, str], dict[str, Any]] = {}

    def _register_artifact(
        category: str,
        figure_id: str,
        rel_path: str,
        sha256: str | None,
        size_bytes: int | None,
    ) -> None:
        if not sha256 or size_bytes is None:
            return
        key = (category, rel_path)
        if key not in artifacts_index:
            artifacts_index[key] = {
                "category": category,
                "figure_id": figure_id,
                "path": rel_path,
                "size_bytes": size_bytes,
                "sha256": sha256,
            }

    verified_count = 0
    drifted_count = 0
    missing_count = 0
    total_outputs = 0

    for item in figure_set["figures"]:
        figure_id = str(item["figure_id"])
        raw_contract = Path(str(item["contract"]))
        contract_file = (
            raw_contract if raw_contract.is_absolute() else base / raw_contract
        )
        contract_rel = _relative_posix(contract_file, base)

        if not contract_file.is_file():
            outputs = _hash_extra_outputs([], item.get("outputs") or [], base)
            drift = [f"contract missing: {contract_rel}"]
            for rec in outputs:
                if rec.get("missing"):
                    drift.append(f"outputs: missing {rec['path']}")
                else:
                    _register_artifact(
                        "figure", figure_id, rec["path"], rec["sha256"], rec["bytes"]
                    )
            total_outputs += len(outputs)
            missing_count += 1
            entries.append(
                {
                    "figure_id": figure_id,
                    "purpose": item.get("purpose"),
                    "target_journal": None,
                    "journal_profile_status": "none",
                    "contract_path": contract_rel,
                    "contract_sha256": None,
                    "paper_palette_sha256": item.get("paper_palette_sha256"),
                    "manifest_path": None,
                    "manifest_sha256": None,
                    "inputs": [],
                    "code": [],
                    "outputs": outputs,
                    "audit_summary": None,
                    "drift": drift,
                    "status": "MISSING",
                }
            )
            continue

        contract = load_contract(contract_file)
        contract_sha = canonical_contract_sha256(contract)
        _register_artifact(
            "verification",
            figure_id,
            contract_rel,
            sha256_file(contract_file),
            contract_file.stat().st_size,
        )

        target_meta = contract.get("target") or {}
        style_meta = contract.get("style") or {}
        palette_sha = style_meta.get("paper_palette_sha256") or item.get(
            "paper_palette_sha256"
        )

        manifest_file = contract_file.parent / "manifest.json"
        audit_file = contract_file.parent / "audit.json"

        inputs: list[dict[str, Any]] = []
        code: list[dict[str, Any]] = []
        outputs: list[dict[str, Any]] = []
        drift: list[str] = []
        manifest_rel: str | None = None
        manifest_sha: str | None = None

        if manifest_file.is_file():
            manifest = load_manifest(manifest_file)
            manifest_rel = _relative_posix(manifest_file, base)
            manifest_sha = sha256_file(manifest_file)
            _register_artifact(
                "verification",
                figure_id,
                manifest_rel,
                manifest_sha,
                manifest_file.stat().st_size,
            )
            drift.extend(
                _sanitize_drift_messages(
                    audit_figure_manifest(manifest, project_root=base),
                    base,
                )
            )
            files_section = manifest.get("files") or {}
            inputs = _rehash_manifest_group(files_section.get("inputs") or [], base)
            code = _rehash_manifest_group(files_section.get("code") or [], base)
            outputs = _rehash_manifest_group(files_section.get("outputs") or [], base)

        outputs = _hash_extra_outputs(outputs, item.get("outputs") or [], base)
        for rec in outputs:
            if rec.get("missing"):
                missing_msg = f"outputs: missing {rec['path']}"
                if missing_msg not in drift:
                    drift.append(missing_msg)

        for rec in inputs:
            _register_artifact(
                "dataset", figure_id, rec["path"], rec["sha256"], rec["bytes"]
            )
        for rec in code:
            _register_artifact(
                "code", figure_id, rec["path"], rec["sha256"], rec["bytes"]
            )
        for rec in outputs:
            _register_artifact(
                "figure", figure_id, rec["path"], rec["sha256"], rec["bytes"]
            )

        audit_summary = _load_audit_summary(audit_file, base)
        if audit_summary is not None:
            _register_artifact(
                "verification",
                figure_id,
                audit_summary["path"],
                audit_summary["sha256"],
                audit_file.stat().st_size,
            )

        if drift:
            status = "DRIFTED"
            drifted_count += 1
        elif manifest_rel is not None:
            status = "VERIFIED"
            verified_count += 1
        else:
            status = "PARTIAL"

        total_outputs += len(outputs)
        entries.append(
            {
                "figure_id": figure_id,
                "purpose": contract.get("purpose") or item.get("purpose"),
                "target_journal": target_meta.get("journal"),
                "journal_profile_status": target_meta.get(
                    "journal_profile_status", "none"
                ),
                "contract_path": contract_rel,
                "contract_sha256": contract_sha,
                "paper_palette_sha256": palette_sha,
                "manifest_path": manifest_rel,
                "manifest_sha256": manifest_sha,
                "inputs": inputs,
                "code": code,
                "outputs": outputs,
                "audit_summary": audit_summary,
                "drift": drift,
                "status": status,
            }
        )

    ordered_artifacts = [
        artifacts_index[key] for key in sorted(artifacts_index.keys())
    ]

    payload: dict[str, Any] = {
        "schema_version": "scifig_eln_provenance/1.0.0",
        "set_id": figure_set["set_id"],
        "purpose": figure_set.get("purpose"),
        "figure_set_path": _relative_posix(figset_file, base),
        "figure_set_sha256": sha256_file(figset_file),
        "privacy_safe_metadata_only": True,
        "summary": {
            "figure_count": len(entries),
            "verified_figures": verified_count,
            "drifted_figures": drifted_count,
            "missing_figures": missing_count,
            "total_outputs": total_outputs,
        },
        "figures": entries,
        "artifacts": ordered_artifacts,
    }
    if out_path is not None:
        _write_json_atomic(payload, out_path)
    return payload
