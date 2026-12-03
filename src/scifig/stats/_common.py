"""Shared internal helpers for scifig.stats analytical modules.

This module uses only Python stdlib, ``numpy``, and :mod:`scifig.stats.schema`.
Optional statistical dependencies (``scipy``, ``statsmodels``, ``lifelines``)
are NEVER imported at module top level; they are loaded lazily inside helper
functions via :func:`scifig.stats.schema.require_stats_dep`.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.metadata
import inspect
import math
import operator
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from .schema import require_stats_dep, validate_stats_result

MISSING_TOKENS: frozenset[str] = frozenset(
    {"", "na", "n/a", "nan", "+nan", "-nan", "none", "null", "."}
)
BINARY_TRUE_TOKENS: frozenset[str] = frozenset({"1", "true", "yes", "event", "positive", "pos"})
BINARY_FALSE_TOKENS: frozenset[str] = frozenset(
    {"0", "false", "no", "censored", "negative", "neg"}
)
VALID_ENGINES: frozenset[str] = frozenset(
    {"scipy", "statsmodels", "lifelines", "R", "external", "numpy"}
)
VALID_DOMAIN_CONTEXTS: frozenset[str] = frozenset(
    {"experimental", "clinical", "survival", "oncology", "genomics"}
)


# ---------------------------------------------------------------------------
# Lazy dependency loaders
# ---------------------------------------------------------------------------


def get_scipy_stats() -> Any:
    return require_stats_dep("scipy.stats")


def get_scipy_special() -> Any:
    return require_stats_dep("scipy.special")


def get_scipy_optimize() -> Any:
    return require_stats_dep("scipy.optimize")


def get_statsmodels_api() -> Any:
    return require_stats_dep("statsmodels.api")


def get_statsmodels_proportion() -> Any:
    return require_stats_dep("statsmodels.stats.proportion")


def get_statsmodels_contingency() -> Any:
    return require_stats_dep("statsmodels.stats.contingency_tables")


def get_statsmodels_oneway() -> Any:
    return require_stats_dep("statsmodels.stats.oneway")


def get_statsmodels_multitest() -> Any:
    return require_stats_dep("statsmodels.stats.multitest")


def get_statsmodels_stattools() -> Any:
    return require_stats_dep("statsmodels.stats.stattools")


def engine_info(name: str, module: Any | None = None) -> dict[str, str | None]:
    """Return a schema-compliant engine metadata dict."""

    if name not in VALID_ENGINES:
        raise ValueError(f"Unsupported engine name: {name!r}")
    version: str | None = None
    if module is not None:
        raw = getattr(module, "__version__", None)
        if isinstance(raw, str) and raw.strip():
            version = raw.strip()
    if version is None and name in {"scipy", "statsmodels", "lifelines", "numpy"}:
        try:
            version = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            version = None
    return {"name": name, "version": version}


# ---------------------------------------------------------------------------
# Scalar & parameter hygiene
# ---------------------------------------------------------------------------


def to_python_float(value: Any, *, name: str = "value") -> float:
    """Convert numeric scalar to native finite Python float, rejecting bools."""

    if isinstance(value, (bool, np.bool_)):
        raise TypeError(f"{name} must be a real number, not bool")
    val = float(value)
    if not math.isfinite(val):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return 0.0 if val == 0.0 else val


def finite_or_none(
    value: Any,
    *,
    label: str = "",
    warnings_list: list[str] | None = None,
) -> float | None:
    """Convert scalar to finite Python float, or None (+ optional warning) if non-finite."""

    if value is None:
        return None
    if isinstance(value, (bool, np.bool_)):
        raise TypeError(f"{label or 'value'} must be numeric, not bool")
    try:
        val = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val):
        if warnings_list is not None and label:
            warnings_list.append(
                f"{label} was non-finite ({value!r}) and recorded as null in stats.json."
            )
        return None
    return 0.0 if val == 0.0 else val


def clamp_p(value: Any) -> float | None:
    """Convert a p-value to a finite Python float in [0.0, 1.0], or None if non-finite."""

    val = finite_or_none(value)
    if val is None:
        return None
    return min(1.0, max(0.0, val))


def to_python_int(value: Any, *, name: str = "value") -> int:
    """Convert an integer-valued scalar to native Python int, rejecting bools and fractions."""

    if isinstance(value, (bool, np.bool_)):
        raise TypeError(f"{name} must be an integer, not bool")
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        fval = float(value)
        if not math.isfinite(fval) or not fval.is_integer():
            raise ValueError(f"{name} must be an integer, got {value!r}")
        return int(fval)
    if isinstance(value, str):
        token = value.strip()
        try:
            return int(token)
        except ValueError:
            fval = float(token)
            if not math.isfinite(fval) or not fval.is_integer():
                raise ValueError(f"{name} must be an integer, got {value!r}") from None
            return int(fval)
    raise TypeError(f"{name} must be an integer, got {type(value).__name__}")


def clamp_bounds(
    lo: Any,
    hi: Any,
    *,
    lower_limit: float | None = None,
    upper_limit: float | None = None,
) -> tuple[float | None, float | None]:
    """Sanitize CI bounds to finite Python floats with guaranteed lo <= hi and optional clamping."""

    lo_f = finite_or_none(lo)
    hi_f = finite_or_none(hi)
    if lo_f is not None:
        if lower_limit is not None:
            lo_f = max(lower_limit, lo_f)
        if upper_limit is not None:
            lo_f = min(upper_limit, lo_f)
    if hi_f is not None:
        if lower_limit is not None:
            hi_f = max(lower_limit, hi_f)
        if upper_limit is not None:
            hi_f = min(upper_limit, hi_f)
    if lo_f is not None and hi_f is not None and lo_f > hi_f:
        if lo_f - hi_f <= 1e-9:
            mid = 0.5 * (lo_f + hi_f)
            lo_f = mid
            hi_f = mid
        else:
            lo_f, hi_f = hi_f, lo_f
    return lo_f, hi_f


def validate_ci_level(ci_level: float) -> float:
    val = to_python_float(ci_level, name="ci_level")
    if not (0.0 < val < 1.0):
        raise ValueError(f"ci_level must be strictly between 0 and 1, got {val}")
    return val


def validate_alpha(alpha: float) -> float:
    val = to_python_float(alpha, name="alpha")
    if not (0.0 < val < 1.0):
        raise ValueError(f"alpha must be strictly between 0 and 1, got {val}")
    return val


def validate_seed(seed: int) -> int:
    val = to_python_int(seed, name="seed")
    if val < 0:
        raise ValueError(f"seed must be a non-negative integer, got {val}")
    return val


def validate_group_name(name: Any) -> str:
    if not isinstance(name, str):
        raise TypeError(f"Group name must be a non-empty string, got {type(name).__name__}")
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("Group name must be a non-empty string")
    return cleaned


def validate_domain_context(domain_context: str | None) -> str | None:
    if domain_context is None:
        return None
    if domain_context not in VALID_DOMAIN_CONTEXTS:
        raise ValueError(
            f"Unsupported domain_context: {domain_context!r}; expected one of "
            f"{sorted(VALID_DOMAIN_CONTEXTS)}"
        )
    return domain_context


# ---------------------------------------------------------------------------
# Array & table hygiene
# ---------------------------------------------------------------------------


def _is_missing_label(raw: Any) -> bool:
    """Return True if a group or subject label is missing, blank, non-finite float, or NA/NaT."""

    if raw is None:
        return True
    if isinstance(raw, str):
        return not raw.strip()
    if isinstance(raw, (float, np.floating)):
        return not math.isfinite(float(raw))
    if type(raw).__name__ in {"NAType", "NaTType"}:
        return True
    if isinstance(raw, (np.datetime64, np.timedelta64)):
        return bool(np.isnat(raw))
    try:
        neq = operator.ne(raw, raw)
        if isinstance(neq, (bool, np.bool_)):
            return bool(neq)
    except (TypeError, ValueError):
        pass
    return False


def _is_missing_scalar(item: Any) -> bool:
    if item is None:
        return True
    if isinstance(item, str):
        token = item.strip().casefold()
        if token in MISSING_TOKENS:
            return True
        try:
            return math.isnan(float(token))
        except ValueError:
            return False
    if isinstance(item, (float, np.floating)):
        return math.isnan(float(item))
    if isinstance(item, (np.datetime64, np.timedelta64)):
        return bool(np.isnat(item))
    return type(item).__name__ in {"NAType", "NaTType"}


def _materialize_1d(values: Any, *, name: str) -> list[Any]:
    if isinstance(values, (str, bytes, bytearray)):
        raise TypeError(f"{name} must be a 1D sequence of values, not {type(values).__name__}")
    if isinstance(values, np.ndarray):
        if values.ndim != 1:
            raise ValueError(f"{name} must be 1-dimensional, got shape {values.shape}")
        return values.tolist()
    if hasattr(values, "tolist") and hasattr(values, "ndim"):
        if int(values.ndim) != 1:
            raise ValueError(f"{name} must be 1-dimensional")
        return list(values.tolist())
    return list(values)


def _parse_numeric_element(item: Any, *, name: str) -> float | None:
    """Parse a single scalar to float, None if missing, or raise on bool/inf/bad string."""

    if _is_missing_scalar(item):
        return None
    if isinstance(item, (bool, np.bool_)):
        raise TypeError(f"{name} cannot contain boolean values")
    if isinstance(item, (int, float, np.integer, np.floating)):
        fval = float(item)
        if not math.isfinite(fval):
            raise ValueError(f"{name} contains non-finite value {item!r}")
        return fval
    if isinstance(item, str):
        token = item.strip()
        try:
            fval = float(token)
        except ValueError as exc:
            raise ValueError(f"{name} contains non-numeric value {item!r}") from exc
        if math.isnan(fval):
            return None
        if not math.isfinite(fval):
            raise ValueError(f"{name} contains non-finite value {item!r}")
        return fval
    raise TypeError(f"{name} contains unsupported element type {type(item).__name__}")


def clean_numeric_array(values: Any, *, name: str = "values") -> tuple[np.ndarray, int, int]:
    """Validate and clean a 1D numeric sequence, counting missing tokens honestly."""

    items = _materialize_1d(values, name=name)
    total_n = len(items)
    cleaned: list[float] = []
    missing_n = 0
    for item in items:
        parsed = _parse_numeric_element(item, name=name)
        if parsed is None:
            missing_n += 1
        else:
            cleaned.append(parsed)
    return np.asarray(cleaned, dtype=np.float64), total_n, missing_n


def clean_paired_numeric_arrays(
    x: Any,
    y: Any,
    *,
    name_x: str = "x",
    name_y: str = "y",
) -> tuple[np.ndarray, np.ndarray, int, int]:
    """Validate and align two equal-length 1D numeric sequences, dropping incomplete pairs."""

    xs = _materialize_1d(x, name=name_x)
    ys = _materialize_1d(y, name=name_y)
    if len(xs) != len(ys):
        raise ValueError(
            f"Paired inputs '{name_x}' (len={len(xs)}) and '{name_y}' (len={len(ys)}) "
            "must have equal length"
        )
    total_pairs = len(xs)
    x_clean: list[float] = []
    y_clean: list[float] = []
    excluded = 0
    for xi, yi in zip(xs, ys):
        px = _parse_numeric_element(xi, name=name_x)
        py = _parse_numeric_element(yi, name=name_y)
        if px is None or py is None:
            excluded += 1
        else:
            x_clean.append(px)
            y_clean.append(py)
    return (
        np.asarray(x_clean, dtype=np.float64),
        np.asarray(y_clean, dtype=np.float64),
        total_pairs,
        excluded,
    )


def clean_binary_array(values: Any, *, name: str = "values") -> tuple[np.ndarray, int, int]:
    """Validate and clean a 1D binary outcome sequence (0/1, bool, biomedical tokens)."""

    items = _materialize_1d(values, name=name)
    total_n = len(items)
    cleaned: list[int] = []
    missing_n = 0
    for item in items:
        if _is_missing_scalar(item):
            missing_n += 1
            continue
        if isinstance(item, (bool, np.bool_)):
            cleaned.append(1 if bool(item) else 0)
            continue
        if isinstance(item, (int, np.integer)):
            iv = int(item)
            if iv in (0, 1):
                cleaned.append(iv)
                continue
            raise ValueError(f"{name} contains non-binary integer {item!r}")
        if isinstance(item, (float, np.floating)):
            fv = float(item)
            if not math.isfinite(fv):
                raise ValueError(f"{name} contains non-finite value {item!r}")
            if fv in (0.0, 1.0):
                cleaned.append(int(fv))
                continue
            raise ValueError(f"{name} contains non-binary float {item!r}")
        if isinstance(item, str):
            tok = item.strip().casefold()
            if tok in BINARY_TRUE_TOKENS or tok == "1.0":
                cleaned.append(1)
                continue
            if tok in BINARY_FALSE_TOKENS or tok == "0.0":
                cleaned.append(0)
                continue
            raise ValueError(f"{name} contains unrecognized binary token {item!r}")
        raise TypeError(f"{name} contains unsupported element type {type(item).__name__}")
    return np.asarray(cleaned, dtype=np.int64), total_n, missing_n


def detect_delimiter(path: Path, delimiter: str | None = None) -> str:
    if delimiter is not None:
        if delimiter in {"\\t", "tab", "\t"}:
            return "\t"
        if delimiter in {",", "comma"}:
            return ","
        return delimiter
    suffix = path.suffix.lower()
    if suffix in {".tsv", ".tab"}:
        return "\t"
    if suffix == ".csv":
        return ","
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for line in handle:
            if line.strip():
                return "\t" if "\t" in line else ","
    return ","


def read_table_rows(
    path: str | Path,
    *,
    delimiter: str | None = None,
) -> tuple[list[dict[str, str]], list[str], str]:
    """Read a CSV/TSV file with UTF-8 BOM support, returning (rows, fieldnames, sha256)."""

    table_path = Path(path)
    if not table_path.is_file():
        raise FileNotFoundError(f"Input table not found: {table_path}")
    digest = hashlib.sha256(table_path.read_bytes()).hexdigest()
    delim = detect_delimiter(table_path, delimiter)
    with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=delim)
        if not reader.fieldnames:
            raise ValueError(f"Input table has no header row: {table_path}")
        fieldnames = [str(col) for col in reader.fieldnames]
        if any(not col.strip() for col in fieldnames):
            raise ValueError(f"Input table has blank header column name in {table_path}: {fieldnames!r}")
        seen_headers: set[str] = set()
        dup_headers: list[str] = []
        for col in fieldnames:
            norm = col.strip()
            if norm in seen_headers:
                dup_headers.append(norm)
            else:
                seen_headers.add(norm)
        if dup_headers:
            raise ValueError(
                f"Input table has duplicate header column name(s) {dup_headers!r} in {table_path}"
            )
        expected_cols = len(fieldnames)
        rows: list[dict[str, str]] = []
        for row_idx, row in enumerate(reader, start=1):
            if None in row:
                extra = row[None]
                actual_cols = expected_cols + (len(extra) if isinstance(extra, list) else 1)
                raise ValueError(
                    f"Malformed ragged row {row_idx} in {table_path}: expected {expected_cols} column(s), "
                    f"got {actual_cols} (extra column(s) beyond header)"
                )
            if any(v is None for v in row.values()):
                missing_cols = [k for k, v in row.items() if v is None]
                actual_cols = expected_cols - len(missing_cols)
                raise ValueError(
                    f"Malformed ragged row {row_idx} in {table_path}: expected {expected_cols} column(s), "
                    f"got {actual_cols} (missing column(s): {missing_cols})"
                )
            rows.append(dict(row))
    if not rows:
        raise ValueError(f"Input table has no data rows: {table_path}")
    return rows, fieldnames, digest


def _to_row_records(data: Any) -> list[Mapping[str, Any]] | None:
    """Convert pandas-like DataFrame or list of mappings to row records, else None."""

    if hasattr(data, "to_dict") and hasattr(data, "columns"):
        return list(data.to_dict(orient="records"))
    if (
        isinstance(data, Sequence)
        and not isinstance(data, (str, bytes, bytearray))
        and len(data) > 0
        and isinstance(data[0], Mapping)
    ):
        return list(data)
    return None


def extract_grouped_values(
    data: Any,
    *,
    value_col: str = "value",
    group_col: str | None = "group",
    groups: Sequence[str] | None = None,
    default_group: str = "all",
    binary: bool = False,
) -> tuple[dict[str, tuple[np.ndarray, int, int]], list[str]]:
    """Normalize dict, DataFrame/rows, or 1D sequence into ordered {group: (arr, total_n, missing_n)}."""

    cleaner = clean_binary_array if binary else clean_numeric_array
    warnings_list: list[str] = []

    if isinstance(data, Mapping):
        if not data:
            raise ValueError("Input group mapping is empty")
        validated: dict[str, Any] = {}
        for raw_key, seq in data.items():
            gname = validate_group_name(raw_key)
            if gname in validated:
                raise ValueError(f"Duplicate group name after stripping whitespace: {gname!r}")
            validated[gname] = seq
        if groups is not None:
            if isinstance(groups, (str, bytes, bytearray)):
                raise TypeError(f"groups must be a sequence of group names, not {type(groups).__name__}")
            order = [validate_group_name(g) for g in groups]
            if len(set(order)) != len(order):
                raise ValueError(f"Duplicate group name(s) in groups after stripping whitespace: {order}")
            missing_keys = [g for g in order if g not in validated]
            if missing_keys:
                raise ValueError(f"Requested group(s) not found in input: {missing_keys}")
        else:
            order = list(validated.keys())
        out = {g: cleaner(validated[g], name=f"group '{g}'") for g in order}
        return out, warnings_list

    rows = _to_row_records(data)
    if rows is not None:
        if not rows:
            raise ValueError("Input table is empty")
        first = rows[0]
        if value_col not in first:
            raise ValueError(
                f"Required value column {value_col!r} not found; available: {sorted(first.keys())}"
            )
        if group_col is not None and group_col not in first:
            raise ValueError(
                f"Required group column {group_col!r} not found; available: {sorted(first.keys())}"
            )
        buckets: dict[str, list[Any]] = {}
        if group_col is None:
            gname = validate_group_name(default_group)
            buckets[gname] = [row.get(value_col) for row in rows]
        else:
            for idx, row in enumerate(rows, start=1):
                raw_g = row.get(group_col)
                if _is_missing_label(raw_g):
                    raise ValueError(
                        f"Missing or blank group label in column {group_col!r} at row {idx}"
                    )
                gname = validate_group_name(str(raw_g))
                buckets.setdefault(gname, []).append(row.get(value_col))
        if groups is not None:
            if isinstance(groups, (str, bytes, bytearray)):
                raise TypeError(f"groups must be a sequence of group names, not {type(groups).__name__}")
            order = [validate_group_name(g) for g in groups]
            if len(set(order)) != len(order):
                raise ValueError(f"Duplicate group name(s) in groups after stripping whitespace: {order}")
            missing_keys = [g for g in order if g not in buckets]
            if missing_keys:
                raise ValueError(f"Requested group(s) not found in table: {missing_keys}")
        else:
            order = list(buckets.keys())
        out = {g: cleaner(buckets[g], name=f"group '{g}'") for g in order}
        return out, warnings_list

    # Ungrouped 1D sequence
    gname = validate_group_name(default_group)
    arr, total_n, missing_n = cleaner(data, name=value_col)
    if total_n == 0:
        raise ValueError("Input sequence is empty")
    return {gname: (arr, total_n, missing_n)}, warnings_list


# ---------------------------------------------------------------------------
# Deterministic SciPy RNG / Bootstrap helpers
# ---------------------------------------------------------------------------


def scipy_rng_kwarg(func: Callable[..., Any], rng: np.random.Generator) -> dict[str, Any]:
    """Return {'rng': rng} on SciPy >= 1.15 or {'random_state': rng} on older SciPy."""

    params = inspect.signature(func).parameters
    if "rng" in params:
        return {"rng": rng}
    return {"random_state": rng}


def bootstrap_ci(
    data_tuple: tuple[np.ndarray, ...],
    statistic: Callable[..., Any],
    *,
    ci_level: float = 0.95,
    seed: int = 0,
    n_resamples: int = 2000,
    paired: bool = False,
    vectorized: bool | None = None,
) -> tuple[float, float]:
    """Deterministic percentile bootstrap CI via scipy.stats.bootstrap."""

    level = validate_ci_level(ci_level)
    seed_int = validate_seed(seed)
    n_res = to_python_int(n_resamples, name="n_resamples")
    if n_res < 100:
        raise ValueError(f"n_resamples must be >= 100, got {n_res}")

    st = get_scipy_stats()
    rng = np.random.default_rng(seed_int)
    kwargs: dict[str, Any] = {
        "n_resamples": n_res,
        "confidence_level": level,
        "method": "percentile",
        "paired": bool(paired),
    }
    if vectorized is not None:
        kwargs["vectorized"] = vectorized
    kwargs.update(scipy_rng_kwarg(st.bootstrap, rng))

    res = st.bootstrap(data_tuple, statistic, **kwargs)
    lo, hi = clamp_bounds(res.confidence_interval.low, res.confidence_interval.high)
    if lo is None or hi is None:
        raise ValueError("Bootstrap produced non-finite confidence bounds")
    return lo, hi


# ---------------------------------------------------------------------------
# Canonical stats.json builder
# ---------------------------------------------------------------------------


def build_stats_result(
    *,
    analysis_id: str,
    method: str,
    engine: dict[str, str | None],
    design: dict[str, Any] | None = None,
    sample_sizes: dict[str, Any] | None = None,
    parameters: dict[str, Any] | None = None,
    descriptives: list[dict[str, Any]] | None = None,
    omnibus: dict[str, Any] | None = None,
    comparisons: list[dict[str, Any]] | None = None,
    model: dict[str, Any] | None = None,
    survival: dict[str, Any] | None = None,
    agreement: dict[str, Any] | None = None,
    provenance: dict[str, Any] | None = None,
    warnings: list[str] | None = None,
    extra: dict[str, Any] | None = None,
    generated_by: str = "scifig.stats",
    source_file: str | Path | None = None,
) -> dict[str, Any]:
    """Assemble and schema-validate a canonical stats.json dictionary."""

    if not isinstance(analysis_id, str) or not analysis_id.strip():
        raise ValueError("analysis_id must be a non-empty string")
    if not isinstance(method, str) or not method.strip():
        raise ValueError("method must be a non-empty string")

    prov = dict(provenance or {})
    if source_file is not None and not prov.get("source_file"):
        prov["source_file"] = str(source_file)
        src_path = Path(source_file)
        if src_path.is_file() and not prov.get("source_sha256"):
            prov["source_sha256"] = hashlib.sha256(src_path.read_bytes()).hexdigest()
    prov.setdefault("generated_by", generated_by)
    prov.setdefault(
        "timestamp_utc",
        datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    )

    payload: dict[str, Any] = {
        "schema_version": 1,
        "analysis_id": analysis_id.strip(),
        "method": method.strip(),
        "engine": engine,
        "design": design,
        "sample_sizes": sample_sizes,
        "parameters": parameters,
        "descriptives": descriptives,
        "omnibus": omnibus,
        "comparisons": comparisons,
        "model": model,
        "survival": survival,
        "agreement": agreement,
        "provenance": prov,
        "warnings": list(warnings or []),
    }
    if extra:
        payload.update(extra)

    validate_stats_result(payload)
    return payload
