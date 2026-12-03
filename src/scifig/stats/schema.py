"""Schema validation, I/O, hashing, external import, and lazy dependency guards for stats.json.

This module intentionally imports neither ``numpy``/``matplotlib`` nor any
optional statistical packages (``scipy``, ``statsmodels``, ``lifelines``).
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import numbers
from copy import deepcopy
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from ..resource_loader import resource_json


class StatsValidationError(ValueError):
    """Raised when a statistical result payload violates schema or semantic rules."""


def require_stats_dep(package: str = "scipy") -> Any:
    """Import an optional statistical dependency lazily with clear install guidance."""

    try:
        return importlib.import_module(package)
    except ImportError as exc:
        root_pkg = package.split(".")[0]
        if root_pkg == "lifelines":
            raise ImportError(
                f"Optional survival analysis dependency '{package}' is required. "
                "Install it with: pip install -e '.[survival]'"
            ) from exc
        raise ImportError(
            f"Optional statistical dependency '{package}' is required. "
            "Install it with: pip install -e '.[stats]'"
        ) from exc


def require_survival_dep(package: str = "lifelines") -> Any:
    """Import an optional survival analysis dependency lazily with install guidance."""

    try:
        return importlib.import_module(package)
    except ImportError as exc:
        raise ImportError(
            f"Optional survival analysis dependency '{package}' is required. "
            "Install it with: pip install -e '.[survival]'"
        ) from exc


def _schema() -> dict[str, Any]:
    return resource_json("stats-result.schema.json")


def _sha256_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_finite_number(value: Any) -> bool:
    return _is_number(value) and math.isfinite(float(value))


def _is_non_finite_real(value: Any) -> bool:
    if isinstance(value, Decimal):
        return not value.is_finite()
    return (
        isinstance(value, numbers.Real)
        and not isinstance(value, (bool, int))
        and not math.isfinite(float(value))
    )


def _non_finite_errors(value: Any, path: str = "") -> list[str]:
    errors: list[str] = []
    if _is_non_finite_real(value):
        location = path or "<root>"
        errors.append(
            f"{location}: non-finite numeric value {value!r} is not allowed in stats.json"
        )
    elif isinstance(value, dict):
        for key, item in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            if _is_non_finite_real(key):
                errors.append(
                    f"{child_path}: non-finite numeric dict key {key!r} is not allowed in stats.json"
                )
            elif not isinstance(key, str):
                errors.append(
                    f"{child_path}: non-string dict key {key!r} ({type(key).__name__}) "
                    "is not allowed in stats result"
                )
            errors.extend(_non_finite_errors(item, child_path))
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            child_path = f"{path}[{index}]" if path else f"[{index}]"
            errors.extend(_non_finite_errors(item, child_path))
    return errors


def _check_ordered_bounds(
    mapping: dict[str, Any],
    lower_key: str,
    upper_key: str,
    prefix: str,
    errors: list[str],
) -> None:
    lower = mapping.get(lower_key)
    upper = mapping.get(upper_key)
    if _is_finite_number(lower) and _is_finite_number(upper) and float(lower) > float(upper):
        errors.append(
            f"{prefix}: {lower_key} ({lower}) must be less than or equal to {upper_key} ({upper})"
        )


def _check_ordered_pair(
    mapping: dict[str, Any],
    key: str,
    prefix: str,
    errors: list[str],
) -> None:
    pair = mapping.get(key)
    if (
        isinstance(pair, list)
        and len(pair) == 2
        and _is_finite_number(pair[0])
        and _is_finite_number(pair[1])
        and float(pair[0]) > float(pair[1])
    ):
        errors.append(
            f"{prefix}.{key}: lower bound ({pair[0]}) must be less than or equal to upper bound ({pair[1]})"
        )


def stats_validation_errors(payload: Any) -> list[str]:
    """Return a list of schema and semantic validation errors for a stats payload."""

    if not isinstance(payload, dict):
        return ["<root>: stats result root must be a mapping/object"]

    validator = Draft202012Validator(_schema())
    errors: list[str] = []
    for error in sorted(
        validator.iter_errors(payload),
        key=lambda err: [
            (0, part) if isinstance(part, int) and not isinstance(part, bool) else (1, str(part))
            for part in err.absolute_path
        ],
    ):
        location = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{location}: {error.message}")

    errors.extend(_non_finite_errors(payload))

    sample_sizes = payload.get("sample_sizes")
    if isinstance(sample_sizes, dict):
        total_n = sample_sizes.get("total_n")
        evaluable_n = sample_sizes.get("evaluable_n")
        if (
            _is_finite_number(total_n)
            and _is_finite_number(evaluable_n)
            and float(evaluable_n) > float(total_n)
        ):
            errors.append(
                f"sample_sizes: evaluable_n ({evaluable_n}) cannot exceed total_n ({total_n})"
            )

    descriptives = payload.get("descriptives")
    if isinstance(descriptives, list):
        for idx, item in enumerate(descriptives):
            if isinstance(item, dict):
                prefix = f"descriptives[{idx}]"
                _check_ordered_bounds(item, "ci_lower", "ci_upper", prefix, errors)
                _check_ordered_bounds(item, "q1", "q3", prefix, errors)
                _check_ordered_bounds(item, "min", "max", prefix, errors)
                _check_ordered_bounds(item, "events", "total", prefix, errors)

    omnibus = payload.get("omnibus")
    if isinstance(omnibus, dict):
        _check_ordered_bounds(omnibus, "ci_lower", "ci_upper", "omnibus", errors)

    comparisons = payload.get("comparisons")
    if isinstance(comparisons, list):
        for idx, item in enumerate(comparisons):
            if isinstance(item, dict):
                _check_ordered_bounds(
                    item, "ci_lower", "ci_upper", f"comparisons[{idx}]", errors
                )

    model = payload.get("model")
    if isinstance(model, dict):
        coeffs = model.get("coefficients")
        if isinstance(coeffs, list):
            for idx, item in enumerate(coeffs):
                if isinstance(item, dict):
                    _check_ordered_bounds(
                        item, "ci_lower", "ci_upper", f"model.coefficients[{idx}]", errors
                    )
        fitted_curve = model.get("fitted_curve")
        if isinstance(fitted_curve, list):
            for idx, item in enumerate(fitted_curve):
                if isinstance(item, dict):
                    _check_ordered_bounds(
                        item, "ci_lower", "ci_upper", f"model.fitted_curve[{idx}]", errors
                    )

    survival = payload.get("survival")
    if isinstance(survival, dict):
        groups = survival.get("groups")
        if isinstance(groups, list):
            for idx, item in enumerate(groups):
                if isinstance(item, dict):
                    prefix = f"survival.groups[{idx}]"
                    _check_ordered_bounds(
                        item,
                        "median_ci_lower",
                        "median_ci_upper",
                        prefix,
                        errors,
                    )
                    _check_ordered_bounds(item, "events", "n", prefix, errors)

    agreement = payload.get("agreement")
    if isinstance(agreement, dict):
        _check_ordered_bounds(agreement, "ci_lower", "ci_upper", "agreement", errors)
        _check_ordered_bounds(agreement, "loa_lower", "loa_upper", "agreement", errors)
        _check_ordered_pair(agreement, "bias_ci", "agreement", errors)
        _check_ordered_pair(agreement, "loa_lower_ci", "agreement", errors)
        _check_ordered_pair(agreement, "loa_upper_ci", "agreement", errors)

    return errors


def validate_stats_result(payload: dict[str, Any]) -> None:
    """Validate a stats.json payload, raising StatsValidationError on failure."""

    errors = stats_validation_errors(payload)
    if errors:
        raise StatsValidationError("Invalid stats result:\n- " + "\n- ".join(errors))


def _read_mapping_file(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    try:
        if path.suffix.lower() in {".yaml", ".yml"}:
            payload = yaml.safe_load(raw)
            if isinstance(payload, dict) and isinstance(payload.get("provenance"), dict):
                timestamp = payload["provenance"].get("timestamp_utc")
                if isinstance(timestamp, (datetime, date)):
                    payload["provenance"]["timestamp_utc"] = timestamp.isoformat()
        else:
            payload = json.loads(raw)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise StatsValidationError(f"Could not parse stats file {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise StatsValidationError("Stats result root must be a mapping/object")
    return payload


def load_stats_result(path: str | Path) -> dict[str, Any]:
    """Load and validate a stats.json (or YAML) result file."""

    stats_path = Path(path)
    payload = _read_mapping_file(stats_path)
    validate_stats_result(payload)
    return payload


def write_stats_result(payload: dict[str, Any], path: str | Path) -> Path:
    """Validate and serialize a stats result payload strictly (disallowing NaN/Inf)."""

    validate_stats_result(payload)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() in {".yaml", ".yml"}:
        target.write_text(
            yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
    else:
        target.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    return target


def canonical_stats_sha256(payload: dict[str, Any]) -> str:
    """Compute a deterministic key-order-independent SHA-256 over a validated stats payload."""

    validate_stats_result(payload)
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def import_external_stats(
    path_or_payload: str | Path | dict[str, Any],
    *,
    source_file: str | Path | None = None,
    external_script: str | Path | None = None,
    notes: str | None = None,
    analysis_id: str | None = None,
) -> dict[str, Any]:
    """Normalize provenance and validate an externally produced statistical result.

    Designed for R (``lme4``, ``glmmTMB``, ``DESeq2``, ``edgeR``, ``limma``) or
    external Python analyses. Never mutates caller dictionaries and never
    fabricates missing scientific fields such as ``analysis_id``, ``method``,
    ``engine``, or p-values.
    """

    if isinstance(path_or_payload, dict):
        payload = deepcopy(path_or_payload)
        input_path: Path | None = None
    else:
        input_path = Path(path_or_payload)
        payload = _read_mapping_file(input_path)

    payload.setdefault("schema_version", 1)
    if analysis_id is not None:
        payload["analysis_id"] = analysis_id
    if isinstance(payload.get("engine"), dict):
        payload["engine"].setdefault("version", None)

    if payload.get("provenance") is None:
        payload["provenance"] = {}
    if isinstance(payload.get("provenance"), dict):
        prov = payload["provenance"]
        if source_file is not None:
            prev_source = prov.get("source_file")
            prov["source_file"] = str(source_file)
            src_path = Path(source_file)
            if src_path.is_file():
                prov["source_sha256"] = _sha256_file(src_path)
            elif str(source_file) != prev_source:
                prov["source_sha256"] = None
        elif input_path is not None:
            existing_src = prov.get("source_file")
            if existing_src is None or (
                isinstance(existing_src, str) and not existing_src.strip()
            ):
                prov["source_file"] = str(input_path)
                if input_path.is_file():
                    prov["source_sha256"] = _sha256_file(input_path)
            elif (
                isinstance(existing_src, str)
                and existing_src == str(input_path)
                and input_path.is_file()
                and not prov.get("source_sha256")
            ):
                prov["source_sha256"] = _sha256_file(input_path)
        if external_script is not None:
            prov["external_script"] = str(external_script)
        if notes is not None:
            prov["notes"] = str(notes)
        timestamp = prov.get("timestamp_utc")
        if isinstance(timestamp, (datetime, date)):
            prov["timestamp_utc"] = timestamp.isoformat()
        prov.setdefault("generated_by", "scifig.stats.import_external_stats")
        prov.setdefault(
            "timestamp_utc",
            datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        )

    validate_stats_result(payload)
    return payload
