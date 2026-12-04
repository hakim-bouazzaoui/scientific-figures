"""Autonomous agent CLI for ``scifig stats ...`` (Feature #21, M1 portion).

This module intentionally avoids importing analytical ``scifig.stats.*``
submodules or optional statistical backends (``scipy``, ``statsmodels``,
``lifelines``) at module top level so ``scifig stats list-methods`` and
``scifig stats validate`` work with zero optional dependencies installed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .stats.schema import (
    canonical_stats_sha256,
    import_external_stats,
    load_stats_result,
    validate_stats_result,
    write_stats_result,
)

_MISSING_TOKENS: frozenset[str] = frozenset(
    {"", "na", "n/a", "nan", "+nan", "-nan", "none", "null", "."}
)


def _is_missing_token(raw: str) -> bool:
    tok = raw.strip().casefold()
    if tok in _MISSING_TOKENS:
        return True
    try:
        return math.isnan(float(tok))
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# Pure-stdlib table I/O & JSON emission helpers
# ---------------------------------------------------------------------------


def _detect_delimiter(path: Path, delimiter: str | None) -> str:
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


def _read_table(
    path: str | Path, *, delimiter: str | None = None
) -> tuple[list[dict[str, str]], list[str], str]:
    table_path = Path(path)
    if not table_path.is_file():
        raise FileNotFoundError(f"Input table not found: {table_path}")
    sha256 = hashlib.sha256(table_path.read_bytes()).hexdigest()
    delim = _detect_delimiter(table_path, delimiter)
    with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=delim)
        if not reader.fieldnames:
            raise ValueError(f"Input table has no header row: {table_path}")
        fieldnames = [str(c) for c in reader.fieldnames]
        if any(not c.strip() for c in fieldnames):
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
    return rows, fieldnames, sha256


def _require_columns(fieldnames: list[str], required: list[str]) -> None:
    missing = [col for col in required if col not in fieldnames]
    if missing:
        raise ValueError(
            f"Missing required column(s): {missing}. Available columns: {fieldnames}"
        )


def _parse_float_or_nan(raw: Any, col: str, row_idx: int) -> float:
    if raw is None:
        return math.nan
    s = str(raw).strip()
    if _is_missing_token(s):
        return math.nan
    try:
        val = float(s)
    except ValueError as exc:
        raise ValueError(f"Non-numeric value {raw!r} in column {col!r} at row {row_idx}") from exc
    if math.isnan(val):
        return math.nan
    if not math.isfinite(val):
        raise ValueError(f"Non-finite value {raw!r} in column {col!r} at row {row_idx}")
    return val


def _require_group_label(row: dict[str, Any], col: str, row_idx: int) -> str:
    raw = row.get(col)
    if raw is None:
        raise ValueError(f"Missing group label in column {col!r} at row {row_idx}")
    label = str(raw).strip()
    if not label or _is_missing_token(label):
        raise ValueError(f"Missing or blank group label {raw!r} in column {col!r} at row {row_idx}")
    return label


def _validate_requested_groups(requested: list[str], available: dict[str, Any]) -> list[str]:
    cleaned = [g.strip() for g in requested]
    if any(not g for g in cleaned):
        raise ValueError("Requested --groups contains a blank group name")
    if len(set(cleaned)) != len(cleaned):
        raise ValueError(f"Duplicate group name(s) in --groups after stripping whitespace: {cleaned}")
    missing = [g for g in cleaned if g not in available]
    if missing:
        raise ValueError(
            f"Requested group(s) {missing} not found in data; available groups: {list(available.keys())}"
        )
    return cleaned


def _resolve_posthoc_correction(posthoc: str | None, correction: str) -> str:
    corr_key = correction.strip().casefold()
    if corr_key == "none":
        if posthoc is not None and posthoc.strip().casefold() in {
            "dunn",
            "friedman_posthoc",
            "paired_t",
            "wilcoxon",
        }:
            raise ValueError(
                f"--correction 'none' is not supported with --posthoc {posthoc!r}; "
                "specify an explicit multiple-testing adjustment ('holm', 'bonferroni', or 'fdr_bh')."
            )
        return "holm"
    return corr_key


def _attach_provenance(
    result: dict[str, Any],
    *,
    source_path: str | Path,
    source_sha256: str,
    subcommand: str,
) -> dict[str, Any]:
    prov = dict(result.get("provenance") or {})
    prov["source_file"] = str(source_path)
    prov["source_sha256"] = source_sha256
    prov["generated_by"] = f"scifig stats {subcommand}"
    prov.setdefault(
        "timestamp_utc",
        datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    )
    result["provenance"] = prov
    validate_stats_result(result)
    return result


def _emit_result(result: dict[str, Any], out_path: str | None) -> int:
    if out_path:
        write_stats_result(result, out_path)
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    return 0


# ---------------------------------------------------------------------------
# Subcommand handlers (all analytical imports are lazy inside handlers)
# ---------------------------------------------------------------------------


def _cmd_describe(args: argparse.Namespace) -> int:
    rows, fieldnames, sha256 = _read_table(args.input, delimiter=args.delimiter)
    if args.events and args.total:
        req = [args.events, args.total]
        if args.group:
            req.append(args.group)
        _require_columns(fieldnames, req)
        from .stats.descriptive import describe_proportions

        result = describe_proportions(
            rows,
            group_col=args.group,
            events_col=args.events,
            total_col=args.total,
            ci_level=args.ci_level,
            ci_method=args.prop_ci_method,
            analysis_id=args.analysis_id or "cli_describe_proportions",
            domain_context=args.domain_context,
            experimental_unit=args.experimental_unit,
        )
    elif args.event:
        req = [args.event]
        if args.group:
            req.append(args.group)
        _require_columns(fieldnames, req)
        from .stats.descriptive import describe_proportions

        result = describe_proportions(
            rows,
            event_col=args.event,
            group_col=args.group,
            ci_level=args.ci_level,
            ci_method=args.prop_ci_method,
            analysis_id=args.analysis_id or "cli_describe_proportions",
            domain_context=args.domain_context,
            experimental_unit=args.experimental_unit,
        )
    elif args.value:
        req = [args.value]
        if args.group:
            req.append(args.group)
        _require_columns(fieldnames, req)
        from .stats.descriptive import describe

        result = describe(
            rows,
            value_col=args.value,
            group_col=args.group,
            ci_level=args.ci_level,
            ci_method=args.ci_method,
            seed=args.seed,
            analysis_id=args.analysis_id or "cli_describe_continuous",
            domain_context=args.domain_context,
            experimental_unit=args.experimental_unit,
        )
    else:
        raise ValueError(
            "scifig stats describe requires --value (continuous), --event (binary), or both --events and --total"
        )

    _attach_provenance(result, source_path=args.input, source_sha256=sha256, subcommand="describe")
    return _emit_result(result, args.out)


def _cmd_compare(args: argparse.Namespace) -> int:
    rows, fieldnames, sha256 = _read_table(args.input, delimiter=args.delimiter)
    if not args.method:
        raise ValueError("scifig stats compare requires --method")
    req = [args.value, args.group]
    if args.subject:
        req.append(args.subject)
    _require_columns(fieldnames, req)

    from .stats.compare import (
        compare_independent,
        compare_multi,
        compare_paired,
    )

    method = args.method.strip().casefold()
    if method in {"paired_t", "wilcoxon"}:
        if args.subject:
            subjects = [row.get(args.subject) for row in rows]
            groups = [_require_group_label(row, args.group, i) for i, row in enumerate(rows, 1)]
            values = [_parse_float_or_nan(row.get(args.value), args.value, i) for i, row in enumerate(rows, 1)]
            group_names = tuple(args.groups) if args.groups else None
            result = compare_paired(
                subjects=subjects,
                groups=groups,
                values=values,
                group_names=group_names,  # type: ignore[arg-type]
                method=method,
                alternative=args.alternative,
                alpha=args.alpha,
                ci_level=args.ci_level,
                analysis_id=args.analysis_id,
                experimental_unit=args.experimental_unit,
                domain_context=args.domain_context,
            )
        else:
            # Group into two ordered buckets if no subject column was supplied
            buckets: dict[str, list[float]] = {}
            for idx, row in enumerate(rows, 1):
                g = _require_group_label(row, args.group, idx)
                buckets.setdefault(g, []).append(_parse_float_or_nan(row[args.value], args.value, idx))
            order = _validate_requested_groups(list(args.groups), buckets) if args.groups else list(buckets.keys())
            if len(order) != 2:
                raise ValueError(f"Paired comparison requires 2 groups, got {order}")
            result = compare_paired(
                buckets[order[0]],
                buckets[order[1]],
                group_names=(order[0], order[1]),
                method=method,
                alternative=args.alternative,
                alpha=args.alpha,
                ci_level=args.ci_level,
                analysis_id=args.analysis_id,
                experimental_unit=args.experimental_unit,
                domain_context=args.domain_context,
            )
    elif method in {"student_t", "welch_t", "mann_whitney"}:
        buckets = {}
        for idx, row in enumerate(rows, 1):
            g = _require_group_label(row, args.group, idx)
            buckets.setdefault(g, []).append(_parse_float_or_nan(row[args.value], args.value, idx))
        order = _validate_requested_groups(list(args.groups), buckets) if args.groups else list(buckets.keys())
        if len(order) != 2:
            raise ValueError(
                f"2-group comparison '{method}' requires exactly 2 groups, got {len(order)}: {order}"
            )
        result = compare_independent(
            buckets[order[0]],
            buckets[order[1]],
            group_names=(order[0], order[1]),
            method=method,
            alternative=args.alternative,
            alpha=args.alpha,
            ci_level=args.ci_level,
            effect_size=args.effect_size,
            analysis_id=args.analysis_id,
            experimental_unit=args.experimental_unit,
            domain_context=args.domain_context,
        )
    elif method == "friedman":
        posthoc = None if args.posthoc == "none" else args.posthoc
        corr = _resolve_posthoc_correction(posthoc, args.correction)
        if args.subject:
            subjects = [row[args.subject] for row in rows]
            groups = [_require_group_label(row, args.group, i) for i, row in enumerate(rows, 1)]
            values = [_parse_float_or_nan(row[args.value], args.value, i) for i, row in enumerate(rows, 1)]
            result = compare_multi(
                None,
                omnibus_method="friedman",
                posthoc_method=posthoc,
                control=args.control,
                correction=corr,
                alternative=args.alternative,
                alpha=args.alpha,
                ci_level=args.ci_level,
                seed=args.seed,
                subjects=subjects,
                groups=groups,
                values=values,
                group_order=args.groups,
                analysis_id=args.analysis_id,
                experimental_unit=args.experimental_unit,
                domain_context=args.domain_context,
            )
        else:
            buckets = {}
            for idx, row in enumerate(rows, 1):
                g = _require_group_label(row, args.group, idx)
                buckets.setdefault(g, []).append(_parse_float_or_nan(row[args.value], args.value, idx))
            if args.groups:
                _validate_requested_groups(list(args.groups), buckets)
            result = compare_multi(
                buckets,
                omnibus_method="friedman",
                posthoc_method=posthoc,
                control=args.control,
                correction=corr,
                alternative=args.alternative,
                alpha=args.alpha,
                ci_level=args.ci_level,
                seed=args.seed,
                group_order=args.groups,
                analysis_id=args.analysis_id,
                experimental_unit=args.experimental_unit,
                domain_context=args.domain_context,
            )
    else:
        # Multi-group independent omnibus (+ optional posthoc)
        buckets = {}
        for idx, row in enumerate(rows, 1):
            g = _require_group_label(row, args.group, idx)
            buckets.setdefault(g, []).append(_parse_float_or_nan(row[args.value], args.value, idx))
        if args.groups:
            _validate_requested_groups(list(args.groups), buckets)
        posthoc = None if args.posthoc == "none" else args.posthoc
        corr = _resolve_posthoc_correction(posthoc, args.correction)
        result = compare_multi(
            buckets,
            omnibus_method=method,
            posthoc_method=posthoc,
            control=args.control,
            correction=corr,
            alternative=args.alternative,
            alpha=args.alpha,
            ci_level=args.ci_level,
            seed=args.seed,
            group_order=args.groups,
            analysis_id=args.analysis_id,
            experimental_unit=args.experimental_unit,
            domain_context=args.domain_context,
        )

    _attach_provenance(result, source_path=args.input, source_sha256=sha256, subcommand="compare")
    return _emit_result(result, args.out)


def _build_contingency_from_rows(
    rows: list[dict[str, Any]],
    row_col: str,
    col_col: str,
    count_col: str | None = None,
    *,
    square_paired: bool = False,
) -> tuple[list[list[int]], list[str], list[str], int]:
    row_labels: list[str] = []
    col_labels: list[str] = []
    counts: dict[tuple[str, str], int] = {}
    missing_rows = 0

    for idx, row in enumerate(rows, 1):
        raw_r = row.get(row_col)
        raw_c = row.get(col_col)
        r = "" if raw_r is None else str(raw_r).strip()
        c = "" if raw_c is None else str(raw_c).strip()
        if not r or not c or _is_missing_token(r) or _is_missing_token(c):
            missing_rows += 1
            continue
        if square_paired:
            if r not in row_labels:
                row_labels.append(r)
            if c not in row_labels:
                row_labels.append(c)
        else:
            if r not in row_labels:
                row_labels.append(r)
            if c not in col_labels:
                col_labels.append(c)
        if count_col is not None:
            raw_cnt_val = row.get(count_col)
            raw_cnt = "" if raw_cnt_val is None else str(raw_cnt_val).strip()
            try:
                cnt = int(raw_cnt)
            except ValueError as exc:
                raise ValueError(
                    f"Non-integer count {raw_cnt!r} in column {count_col!r} at row {idx}"
                ) from exc
        else:
            cnt = 1
        counts[(r, c)] = counts.get((r, c), 0) + cnt

    if square_paired:
        col_labels = list(row_labels)

    table = [[counts.get((r, c), 0) for c in col_labels] for r in row_labels]
    return table, row_labels, col_labels, missing_rows


def _cmd_categorical(args: argparse.Namespace) -> int:
    rows, fieldnames, sha256 = _read_table(args.input, delimiter=args.delimiter)
    method = args.method.strip().casefold()

    if args.before and args.after:
        r_col, c_col = args.before, args.after
    elif args.row and args.col:
        r_col, c_col = args.row, args.col
    else:
        raise ValueError(
            "scifig stats categorical requires (--row and --col) or (--before and --after for McNemar)"
        )

    req = [r_col, c_col]
    if args.count:
        req.append(args.count)
    _require_columns(fieldnames, req)

    table, row_labels, col_labels, missing_rows = _build_contingency_from_rows(
        rows, r_col, c_col, args.count, square_paired=(method == "mcnemar")
    )

    from .stats.categorical import chi2_test, fisher_exact_test, mcnemar_test

    if method == "fisher":
        result = fisher_exact_test(
            table,
            alternative=args.alternative,
            ci_level=args.ci_level,
            row_labels=row_labels,
            col_labels=col_labels,
            analysis_id=args.analysis_id,
            experimental_unit=args.experimental_unit,
            domain_context=args.domain_context,
        )
    elif method == "chi2":
        result = chi2_test(
            table,
            correction=not args.no_correction,
            row_labels=row_labels,
            col_labels=col_labels,
            analysis_id=args.analysis_id,
            experimental_unit=args.experimental_unit,
            domain_context=args.domain_context,
        )
    elif method == "mcnemar":
        result = mcnemar_test(
            table,
            exact=bool(args.exact),
            correction=not args.no_correction,
            row_labels=row_labels,
            col_labels=col_labels,
            analysis_id=args.analysis_id,
            experimental_unit=args.experimental_unit,
            domain_context=args.domain_context,
        )
    else:
        raise ValueError(f"Unsupported categorical method: {args.method!r}")

    if missing_rows > 0:
        if args.count is None:
            ss = dict(result.get("sample_sizes") or {})
            ss["missing_n"] = int(missing_rows)
            ss["total_n"] = int(ss.get("evaluable_n", 0)) + int(missing_rows)
            result["sample_sizes"] = ss
        warns = list(result.get("warnings") or [])
        warns.append(f"Excluded {missing_rows} row(s) with missing category label(s).")
        result["warnings"] = warns

    _attach_provenance(result, source_path=args.input, source_sha256=sha256, subcommand="categorical")
    return _emit_result(result, args.out)


def _cmd_correlate(args: argparse.Namespace) -> int:
    rows, fieldnames, sha256 = _read_table(args.input, delimiter=args.delimiter)
    _require_columns(fieldnames, [args.x, args.y])
    xs = [_parse_float_or_nan(row[args.x], args.x, i) for i, row in enumerate(rows, 1)]
    ys = [_parse_float_or_nan(row[args.y], args.y, i) for i, row in enumerate(rows, 1)]

    from .stats.correlation import correlate

    result = correlate(
        xs,
        ys,
        method=args.method,
        alternative=args.alternative,
        ci_level=args.ci_level,
        x_name=args.x,
        y_name=args.y,
        analysis_id=args.analysis_id,
        experimental_unit=args.experimental_unit,
        domain_context=args.domain_context,
    )
    _attach_provenance(result, source_path=args.input, source_sha256=sha256, subcommand="correlate")
    return _emit_result(result, args.out)


def _cmd_regress(args: argparse.Namespace) -> int:
    model_key = args.model.strip().casefold()
    # Reject LMM/GLMM immediately BEFORE reading files so agents get immediate actionable guidance!
    if model_key in {"lmm", "glmm", "mixed", "mixedlm", "lmer", "glmer"}:
        from .stats.regression import reject_mixed_model

        reject_mixed_model(args.model)
    if model_key not in {"linear", "ols", "logistic", "logit"}:
        raise ValueError(
            f"Unsupported regression model {args.model!r}; expected 'linear', 'ols', 'logistic', or 'logit' "
            "(for mixed-effects models 'lmm'/'glmm', fit in R and import via stats.json)."
        )

    # Expand comma-separated predictor names as well as space-separated args
    x_cols: list[str] = []
    for token in args.x:
        for part in token.split(","):
            cleaned = part.strip()
            if cleaned:
                x_cols.append(cleaned)
    if not x_cols:
        raise ValueError("At least one predictor column must be supplied via --x")
    if len(set(x_cols)) != len(x_cols):
        raise ValueError(f"Duplicate predictor column(s) supplied via --x: {x_cols}")

    rows, fieldnames, sha256 = _read_table(args.input, delimiter=args.delimiter)
    _require_columns(fieldnames, [args.y, *x_cols])

    x_map = {
        col: [_parse_float_or_nan(row[col], col, i) for i, row in enumerate(rows, 1)]
        for col in x_cols
    }
    if model_key in {"logistic", "logit"}:
        y_vals: list[Any] = [row[args.y] for row in rows]
        kwargs: dict[str, Any] = {
            "add_intercept": not args.no_intercept,
            "ci_level": args.ci_level,
            "maxiter": args.maxiter,
            "n_curve_points": args.n_curve_points,
            "analysis_id": args.analysis_id or "cli_logistic_regression",
            "domain_context": args.domain_context,
            "experimental_unit": args.experimental_unit,
        }
    else:
        y_vals = [_parse_float_or_nan(row[args.y], args.y, i) for i, row in enumerate(rows, 1)]
        kwargs = {
            "add_intercept": not args.no_intercept,
            "cov_type": args.cov_type,
            "ci_level": args.ci_level,
            "n_curve_points": args.n_curve_points,
            "analysis_id": args.analysis_id or "cli_linear_regression",
            "domain_context": args.domain_context,
            "experimental_unit": args.experimental_unit,
        }

    from .stats.regression import run_regression

    result = run_regression(model_key, x_map, y_vals, **kwargs)
    _attach_provenance(result, source_path=args.input, source_sha256=sha256, subcommand="regress")
    return _emit_result(result, args.out)


def _cmd_dose_response(args: argparse.Namespace) -> int:
    rows, fieldnames, sha256 = _read_table(args.input, delimiter=args.delimiter)
    req = [args.dose, args.response]
    if args.group:
        req.append(args.group)
    _require_columns(fieldnames, req)

    doses = [_parse_float_or_nan(row[args.dose], args.dose, i) for i, row in enumerate(rows, 1)]
    responses = [
        _parse_float_or_nan(row[args.response], args.response, i) for i, row in enumerate(rows, 1)
    ]
    groups = [row[args.group] for row in rows] if args.group else None

    from .stats.pharmacology import fit_dose_response

    result = fit_dose_response(
        doses,
        responses,
        groups=groups,
        model=args.model,
        response_type=args.response_type,
        vehicle_handling=args.vehicle_handling,
        vehicle_log10_offset_decades=args.vehicle_offset_decades,
        dose_unit=args.dose_unit,
        ci_level=args.ci_level,
        n_curve_points=args.n_curve_points,
        maxfev=args.maxfev,
        strict_convergence=bool(args.strict_convergence),
        analysis_id=args.analysis_id or "cli_dose_response",
        domain_context=args.domain_context,
        experimental_unit=args.experimental_unit,
    )
    _attach_provenance(
        result, source_path=args.input, source_sha256=sha256, subcommand="dose-response"
    )
    return _emit_result(result, args.out)


def _split_col_args(raw_cols: list[str] | None) -> list[str]:
    if not raw_cols:
        return []
    out: list[str] = []
    for token in raw_cols:
        for part in str(token).split(","):
            cleaned = part.strip()
            if cleaned:
                out.append(cleaned)
    return out


def _cmd_survival(args: argparse.Namespace) -> int:
    rows, fieldnames, sha256 = _read_table(args.input, delimiter=args.delimiter)
    method = str(args.method).strip().casefold().replace("-", "_")
    req = [args.duration, args.event]
    cov_cols = _split_col_args(args.covariates)
    if args.group:
        req.append(args.group)
    if method in {"cox", "cox_ph", "coxph"}:
        if not cov_cols:
            raise ValueError("Cox PH regression requires --covariates <col1,col2,...>")
        req.extend(cov_cols)
    _require_columns(fieldnames, req)

    durations = [_parse_float_or_nan(row[args.duration], args.duration, i) for i, row in enumerate(rows, 1)]
    events_raw = [row[args.event] for row in rows]
    groups = [row[args.group] for row in rows] if args.group else None

    from .stats.survival import cox_ph, kaplan_meier, logrank_test

    if method in {"cox", "cox_ph", "coxph"}:
        cov_map = {
            col: [_parse_float_or_nan(row[col], col, i) for i, row in enumerate(rows, 1)]
            for col in cov_cols
        }
        result = cox_ph(
            durations,
            events_raw,
            cov_map,
            ci_level=args.ci_level,
            penalizer=args.penalizer,
            alpha=args.alpha,
            analysis_id=args.analysis_id or "cli_cox_ph",
            experimental_unit=args.experimental_unit,
            domain_context=args.domain_context,
            source_file=str(args.input),
        )
    elif method in {"logrank", "log_rank"}:
        if groups is None:
            raise ValueError("log-rank test requires --group <col>")
        result = logrank_test(
            durations,
            events_raw,
            groups,
            weights=args.weights,
            ci_level=args.ci_level,
            alpha=args.alpha,
            analysis_id=args.analysis_id or "cli_logrank",
            experimental_unit=args.experimental_unit,
            domain_context=args.domain_context,
            source_file=str(args.input),
        )
    elif method in {"km", "kaplan_meier", "km_logrank"}:
        result = kaplan_meier(
            durations,
            events_raw,
            groups=groups,
            ci_level=args.ci_level,
            include_logrank=bool(groups is not None),
            weights=args.weights,
            alpha=args.alpha,
            analysis_id=args.analysis_id or "cli_kaplan_meier",
            experimental_unit=args.experimental_unit,
            domain_context=args.domain_context,
            source_file=str(args.input),
        )
    else:
        raise ValueError(f"Unsupported survival method: {args.method!r}")

    _attach_provenance(result, source_path=args.input, source_sha256=sha256, subcommand="survival")
    return _emit_result(result, args.out)


def _cmd_agreement(args: argparse.Namespace) -> int:
    rows, fieldnames, sha256 = _read_table(args.input, delimiter=args.delimiter)
    method = str(args.method).strip().casefold().replace("-", "_")

    from .stats.agreement import bland_altman, cohens_kappa, icc

    if method in {"bland_altman", "ba"}:
        if not args.col1 or not args.col2:
            raise ValueError("Bland-Altman requires --col1 and --col2")
        _require_columns(fieldnames, [args.col1, args.col2])
        x = [_parse_float_or_nan(row[args.col1], args.col1, i) for i, row in enumerate(rows, 1)]
        y = [_parse_float_or_nan(row[args.col2], args.col2, i) for i, row in enumerate(rows, 1)]
        result = bland_altman(
            x,
            y,
            percent_diff=bool(args.percent_diff),
            ci_level=args.ci_level,
            analysis_id=args.analysis_id or "cli_bland_altman",
            experimental_unit=args.experimental_unit,
            domain_context=args.domain_context,
            source_file=str(args.input),
        )
    elif method in {"kappa", "cohen_kappa", "cohens_kappa"}:
        if not args.col1 or not args.col2:
            raise ValueError("Cohen's Kappa requires --col1 and --col2")
        _require_columns(fieldnames, [args.col1, args.col2])
        r1 = [row[args.col1] for row in rows]
        r2 = [row[args.col2] for row in rows]
        result = cohens_kappa(
            r1,
            r2,
            weighting=args.weighting,
            ci_level=args.ci_level,
            analysis_id=args.analysis_id or "cli_cohens_kappa",
            experimental_unit=args.experimental_unit,
            domain_context=args.domain_context,
            source_file=str(args.input),
        )
    elif method == "icc":
        cols = _split_col_args(args.cols)
        if not cols:
            if args.col1 and args.col2:
                cols = [args.col1, args.col2]
            else:
                cols = list(fieldnames)
        _require_columns(fieldnames, cols)
        matrix = [
            [_parse_float_or_nan(row[c], c, i) for c in cols]
            for i, row in enumerate(rows, 1)
        ]
        result = icc(
            matrix,
            model=args.icc_model,
            ci_level=args.ci_level,
            analysis_id=args.analysis_id or "cli_icc",
            experimental_unit=args.experimental_unit,
            domain_context=args.domain_context,
            source_file=str(args.input),
        )
    else:
        raise ValueError(f"Unsupported agreement method: {args.method!r}")

    _attach_provenance(result, source_path=args.input, source_sha256=sha256, subcommand="agreement")
    return _emit_result(result, args.out)


def _cmd_validate(args: argparse.Namespace) -> int:
    if args.import_external:
        payload = import_external_stats(
            args.stats_file,
            source_file=args.source_file,
            external_script=args.external_script,
            notes=args.notes,
            analysis_id=args.analysis_id,
        )
        if args.out:
            write_stats_result(payload, args.out)
        summary = {
            "valid": True,
            "imported_external": True,
            "analysis_id": payload["analysis_id"],
            "method": payload["method"],
            "engine": payload["engine"],
            "sha256": canonical_stats_sha256(payload),
            "out": str(args.out) if args.out else None,
            "result": payload,
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False))
        return 0

    payload = load_stats_result(args.stats_file)
    if args.out:
        write_stats_result(payload, args.out)
    summary = {
        "valid": True,
        "analysis_id": payload["analysis_id"],
        "method": payload["method"],
        "engine": payload["engine"],
        "sha256": canonical_stats_sha256(payload),
        "warnings_count": len(payload.get("warnings") or []),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False))
    return 0


def _methods_catalog() -> dict[str, Any]:
    methods = [
        # Descriptive
        {
            "id": "describe_continuous",
            "category": "descriptive",
            "subcommand": "describe",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--value"],
            "optional_flags": ["--group", "--ci-level", "--ci-method", "--seed", "--out"],
            "example_command": "scifig stats describe data.tsv --value response --group arm --out stats.json",
            "notes": "Computes n, missing_n, mean, median, SD, SEM, Q1/Q3/IQR, min/max, and 95% t-interval or deterministic bootstrap CI.",
        },
        {
            "id": "describe_proportion",
            "category": "descriptive",
            "subcommand": "describe",
            "status": "available",
            "engine": "statsmodels",
            "optional_extra": "stats",
            "required_flags": ["input", "--event OR (--events --total)"],
            "optional_flags": ["--group", "--prop-ci-method", "--ci-level", "--out"],
            "example_command": "scifig stats describe cohort.csv --event responder --group arm --prop-ci-method wilson --out stats.json",
            "notes": "Computes binomial proportions with Wilson or exact Clopper-Pearson 95% CIs.",
        },
        # Independent & paired comparisons
        {
            "id": "welch_t",
            "category": "comparison",
            "subcommand": "compare",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--value", "--group", "--method welch_t"],
            "optional_flags": ["--alternative", "--alpha", "--ci-level", "--effect-size", "--out"],
            "example_command": "scifig stats compare data.csv --value y --group arm --method welch_t --out stats.json",
            "notes": "Default parametric 2-group comparison (unequal variances) with mean difference CI and Hedges' g.",
        },
        {
            "id": "student_t",
            "category": "comparison",
            "subcommand": "compare",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--value", "--group", "--method student_t"],
            "optional_flags": ["--alternative", "--alpha", "--ci-level", "--effect-size", "--out"],
            "example_command": "scifig stats compare data.csv --value y --group arm --method student_t --out stats.json",
            "notes": "Equal-variance Student's two-sample t-test.",
        },
        {
            "id": "mann_whitney",
            "category": "comparison",
            "subcommand": "compare",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--value", "--group", "--method mann_whitney"],
            "optional_flags": ["--alternative", "--alpha", "--ci-level", "--effect-size", "--out"],
            "example_command": "scifig stats compare data.csv --value y --group arm --method mann_whitney --out stats.json",
            "notes": "Independent 2-group rank-sum test with rank-biserial r and Hodges-Lehmann shift.",
        },
        {
            "id": "paired_t",
            "category": "comparison",
            "subcommand": "compare",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--value", "--group", "--subject", "--method paired_t"],
            "optional_flags": ["--alternative", "--alpha", "--ci-level", "--out"],
            "example_command": "scifig stats compare paired.tsv --value y --group time --subject patient_id --method paired_t --out stats.json",
            "notes": "Paired Student's t-test with explicit subject alignment, duplicate rejection, and incomplete-pair accounting.",
        },
        {
            "id": "wilcoxon",
            "category": "comparison",
            "subcommand": "compare",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--value", "--group", "--subject", "--method wilcoxon"],
            "optional_flags": ["--alternative", "--alpha", "--ci-level", "--out"],
            "example_command": "scifig stats compare paired.tsv --value y --group time --subject patient_id --method wilcoxon --out stats.json",
            "notes": "Paired Wilcoxon signed-rank test with matched-pairs rank-biserial r.",
        },
        # Omnibus & posthoc
        {
            "id": "anova",
            "category": "omnibus",
            "subcommand": "compare",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--value", "--group", "--method anova"],
            "optional_flags": ["--posthoc", "--control", "--correction", "--alpha", "--out"],
            "example_command": "scifig stats compare data.csv --value y --group dose --method anova --posthoc tukey --out stats.json",
            "notes": "One-way ANOVA with eta-squared and omega-squared.",
        },
        {
            "id": "welch_anova",
            "category": "omnibus",
            "subcommand": "compare",
            "status": "available",
            "engine": "statsmodels",
            "optional_extra": "stats",
            "required_flags": ["input", "--value", "--group", "--method welch_anova"],
            "optional_flags": ["--posthoc", "--alpha", "--out"],
            "example_command": "scifig stats compare data.csv --value y --group dose --method welch_anova --out stats.json",
            "notes": "Unequal-variance Welch one-way ANOVA.",
        },
        {
            "id": "kruskal",
            "category": "omnibus",
            "subcommand": "compare",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--value", "--group", "--method kruskal"],
            "optional_flags": ["--posthoc", "--correction", "--control", "--alpha", "--out"],
            "example_command": "scifig stats compare data.csv --value y --group dose --method kruskal --posthoc dunn --correction holm --out stats.json",
            "notes": "Kruskal-Wallis rank test with epsilon-squared.",
        },
        {
            "id": "friedman",
            "category": "omnibus",
            "subcommand": "compare",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--value", "--group", "--subject", "--method friedman"],
            "optional_flags": ["--posthoc", "--correction", "--alpha", "--out"],
            "example_command": "scifig stats compare rep.tsv --value y --group cond --subject id --method friedman --posthoc wilcoxon --correction holm --out stats.json",
            "notes": "Repeated-measures Friedman test (k >= 3) with Kendall's W.",
        },
        {
            "id": "tukey",
            "category": "posthoc",
            "subcommand": "compare",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["--posthoc tukey"],
            "optional_flags": ["--alpha", "--ci-level"],
            "example_command": "scifig stats compare data.csv --value y --group g --method anova --posthoc tukey",
            "notes": "Tukey HSD pairwise mean-difference comparisons with 95% CIs.",
        },
        {
            "id": "dunnett",
            "category": "posthoc",
            "subcommand": "compare",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["--posthoc dunnett", "--control"],
            "optional_flags": ["--alternative", "--seed", "--ci-level"],
            "example_command": "scifig stats compare data.csv --value y --group g --method anova --posthoc dunnett --control Vehicle",
            "notes": "Treatment-vs-control Dunnett test requiring explicit --control group and deterministic seed.",
        },
        {
            "id": "dunn",
            "category": "posthoc",
            "subcommand": "compare",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["--posthoc dunn"],
            "optional_flags": ["--correction", "--control", "--alpha"],
            "example_command": "scifig stats compare data.csv --value y --group g --method kruskal --posthoc dunn --correction holm",
            "notes": "Tie-corrected Dunn rank-sum post-hoc test preserving both p_raw and p_adjusted.",
        },
        # Corrections
        {
            "id": "holm",
            "category": "correction",
            "subcommand": "compare",
            "status": "available",
            "engine": "statsmodels",
            "optional_extra": "stats",
            "required_flags": ["--correction holm"],
            "optional_flags": ["--alpha"],
            "example_command": "scifig stats compare data.csv --value y --group g --method kruskal --posthoc dunn --correction holm",
            "notes": "Holm-Bonferroni step-down FWER adjustment using evaluable_m denominator.",
        },
        {
            "id": "bonferroni",
            "category": "correction",
            "subcommand": "compare",
            "status": "available",
            "engine": "statsmodels",
            "optional_extra": "stats",
            "required_flags": ["--correction bonferroni"],
            "optional_flags": ["--alpha"],
            "example_command": "scifig stats compare data.csv --value y --group g --method kruskal --posthoc dunn --correction bonferroni",
            "notes": "Bonferroni FWER adjustment using evaluable_m denominator.",
        },
        {
            "id": "fdr_bh",
            "category": "correction",
            "subcommand": "compare",
            "status": "available",
            "engine": "statsmodels",
            "optional_extra": "stats",
            "required_flags": ["--correction fdr_bh"],
            "optional_flags": ["--alpha"],
            "example_command": "scifig stats compare data.csv --value y --group g --method kruskal --posthoc dunn --correction fdr_bh",
            "notes": "Benjamini-Hochberg FDR adjustment using evaluable_m denominator.",
        },
        # Categorical
        {
            "id": "fisher",
            "category": "categorical",
            "subcommand": "categorical",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--method fisher", "--row", "--col"],
            "optional_flags": ["--count", "--alternative", "--ci-level", "--out"],
            "example_command": "scifig stats categorical table.csv --method fisher --row arm --col response --out stats.json",
            "notes": "2x2 Fisher's exact test with conditional odds ratio and exact CI.",
        },
        {
            "id": "chi2",
            "category": "categorical",
            "subcommand": "categorical",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--method chi2", "--row", "--col"],
            "optional_flags": ["--count", "--no-correction", "--out"],
            "example_command": "scifig stats categorical table.csv --method chi2 --row arm --col grade --out stats.json",
            "notes": "Chi-square test of independence with expected-count < 5 warning and Cramer's V.",
        },
        {
            "id": "mcnemar",
            "category": "categorical",
            "subcommand": "categorical",
            "status": "available",
            "engine": "statsmodels",
            "optional_extra": "stats",
            "required_flags": ["input", "--method mcnemar", "--before/--after OR --row/--col"],
            "optional_flags": ["--count", "--exact", "--no-correction", "--out"],
            "example_command": "scifig stats categorical paired_bin.csv --method mcnemar --before pre --after post --exact --out stats.json",
            "notes": "Paired 2x2 McNemar test (exact binomial or continuity-corrected chi-square).",
        },
        # Correlation
        {
            "id": "pearson",
            "category": "correlation",
            "subcommand": "correlate",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--x", "--y"],
            "optional_flags": ["--method pearson", "--alternative", "--ci-level", "--out"],
            "example_command": "scifig stats correlate xy.tsv --x expr_a --y expr_b --method pearson --out stats.json",
            "notes": "Pearson product-moment r with Fisher-z 95% CI.",
        },
        {
            "id": "spearman",
            "category": "correlation",
            "subcommand": "correlate",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--x", "--y", "--method spearman"],
            "optional_flags": ["--alternative", "--ci-level", "--out"],
            "example_command": "scifig stats correlate xy.tsv --x expr_a --y expr_b --method spearman --out stats.json",
            "notes": "Spearman rank correlation rho with Bonett-Wright Fisher-z 95% CI.",
        },
        # Regression & mixed models
        {
            "id": "linear_ols",
            "category": "regression",
            "subcommand": "regress",
            "status": "available",
            "engine": "statsmodels",
            "optional_extra": "stats",
            "required_flags": ["input", "--model linear", "--y", "--x"],
            "optional_flags": ["--no-intercept", "--cov-type", "--ci-level", "--out"],
            "example_command": "scifig stats regress data.tsv --model linear --y outcome --x age bmi --cov-type HC3 --out stats.json",
            "notes": "OLS linear regression with coefficients, 95% CIs, R-squared, omnibus F-test, and diagnostics.",
        },
        {
            "id": "logistic",
            "category": "regression",
            "subcommand": "regress",
            "status": "available",
            "engine": "statsmodels",
            "optional_extra": "stats",
            "required_flags": ["input", "--model logistic", "--y", "--x"],
            "optional_flags": ["--no-intercept", "--maxiter", "--ci-level", "--out"],
            "example_command": "scifig stats regress data.tsv --model logistic --y response --x biomarker age --out stats.json",
            "notes": "Binary logistic regression with log-odds, odds ratios + 95% CIs, and separation/convergence checks.",
        },
        {
            "id": "lmm",
            "category": "regression",
            "subcommand": "validate",
            "status": "external_import_only",
            "engine": "R",
            "optional_extra": None,
            "required_flags": ["stats_file", "--import-external"],
            "optional_flags": ["--source-file", "--external-script", "--out"],
            "example_command": "scifig stats validate r_lmm_result.json --import-external --external-script fit_lmm.R --out stats.json",
            "notes": "Fit in R (lme4/lmerTest/nlme) and import via validated stats.json; statsmodels.MixedLM is intentionally not wrapped.",
        },
        {
            "id": "glmm",
            "category": "regression",
            "subcommand": "validate",
            "status": "external_import_only",
            "engine": "R",
            "optional_extra": None,
            "required_flags": ["stats_file", "--import-external"],
            "optional_flags": ["--source-file", "--external-script", "--out"],
            "example_command": "scifig stats validate r_glmm_result.json --import-external --external-script fit_glmm.R --out stats.json",
            "notes": "Fit in R (lme4/glmmTMB) and import via validated stats.json.",
        },
        # Pharmacology
        {
            "id": "hill_4pl",
            "category": "pharmacology",
            "subcommand": "dose-response",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--dose", "--response"],
            "optional_flags": ["--group", "--model 4pl", "--response-type", "--vehicle-handling", "--dose-unit", "--out"],
            "example_command": "scifig stats dose-response assay.tsv --dose conc_uM --response viability --dose-unit uM --out stats.json",
            "notes": "4-parameter logistic Hill curve fitting estimating IC50/EC50, log10(IC50), pIC50, Hill slope, asymptotes, and 95% CIs.",
        },
        {
            "id": "hill_3pl",
            "category": "pharmacology",
            "subcommand": "dose-response",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--dose", "--response", "--model 3pl"],
            "optional_flags": ["--group", "--response-type", "--vehicle-handling", "--dose-unit", "--out"],
            "example_command": "scifig stats dose-response assay.tsv --dose conc_uM --response viability --model 3pl --out stats.json",
            "notes": "3-parameter logistic Hill curve fitting with Hill slope fixed at 1.0.",
        },
        # Survival (Milestone M2 — lifelines lazy extra)
        {
            "id": "kaplan_meier",
            "category": "survival",
            "subcommand": "survival",
            "status": "available",
            "engine": "lifelines",
            "optional_extra": "survival",
            "required_flags": ["input", "--duration", "--event", "--method km_logrank"],
            "optional_flags": ["--group", "--weights", "--ci-level", "--alpha", "--out"],
            "example_command": "scifig stats survival km.tsv --duration months --event event --group arm --method km_logrank --out stats.json",
            "notes": "Kaplan-Meier survival curve, Greenwood/log-log 95% CI, median survival, risk table, and optional log-rank test (explicit p-value mandatory).",
        },
        {
            "id": "logrank",
            "category": "survival",
            "subcommand": "survival",
            "status": "available",
            "engine": "lifelines",
            "optional_extra": "survival",
            "required_flags": ["input", "--duration", "--event", "--group", "--method logrank"],
            "optional_flags": ["--weights", "--alpha", "--out"],
            "example_command": "scifig stats survival km.tsv --duration months --event event --group arm --method logrank --out stats.json",
            "notes": "2-group and k-group Mantel-Haenszel log-rank test (explicit p-value mandatory).",
        },
        {
            "id": "cox_ph",
            "category": "survival",
            "subcommand": "survival",
            "status": "available",
            "engine": "lifelines",
            "optional_extra": "survival",
            "required_flags": ["input", "--duration", "--event", "--covariates", "--method cox_ph"],
            "optional_flags": ["--penalizer", "--ci-level", "--alpha", "--out"],
            "example_command": "scifig stats survival cox.tsv --duration months --event event --covariates arm,age --method cox_ph --out stats.json",
            "notes": "Cox proportional hazards regression with HR, 95% CI, p-values, and concordance index.",
        },
        # Agreement (Milestone M2)
        {
            "id": "bland_altman",
            "category": "agreement",
            "subcommand": "agreement",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--col1", "--col2", "--method bland_altman"],
            "optional_flags": ["--percent-diff", "--ci-level", "--out"],
            "example_command": "scifig stats agreement methods.tsv --col1 m1 --col2 m2 --method bland_altman --out stats.json",
            "notes": "Bland-Altman bias, +/-1.96 SD limits of agreement, 95% CIs, and proportional bias check.",
        },
        {
            "id": "cohen_kappa",
            "category": "agreement",
            "subcommand": "agreement",
            "status": "available",
            "engine": "statsmodels",
            "optional_extra": "stats",
            "required_flags": ["input", "--col1", "--col2", "--method cohen_kappa"],
            "optional_flags": ["--weighting", "--ci-level", "--out"],
            "example_command": "scifig stats agreement raters.tsv --col1 r1 --col2 r2 --method cohen_kappa --weighting quadratic --out stats.json",
            "notes": "Unweighted, linear-weighted, and quadratic-weighted Cohen's Kappa with 95% CI.",
        },
        {
            "id": "icc",
            "category": "agreement",
            "subcommand": "agreement",
            "status": "available",
            "engine": "scipy",
            "optional_extra": "stats",
            "required_flags": ["input", "--method icc", "--icc-model"],
            "optional_flags": ["--cols", "--ci-level", "--out"],
            "example_command": "scifig stats agreement ratings.tsv --method icc --icc-model 'ICC(2,1)' --cols r1,r2,r3,r4 --out stats.json",
            "notes": "Explicit Shrout & Fleiss (1979) ICC(1,1), ICC(2,1), ICC(3,1), ICC(1,k), ICC(2,k), ICC(3,k) with F, p, and 95% CI.",
        },
    ]

    return {
        "schema_version": 1,
        "cli_prefix": "scifig stats",
        "stats_schema": "schemas/stats-result.schema.json",
        "optional_extras": {
            "stats": {
                "packages": ["scipy>=1.13", "statsmodels>=0.14"],
                "install": "pip install -e '.[stats]'",
            },
            "survival": {
                "packages": ["lifelines>=0.29"],
                "install": "pip install -e '.[survival]'",
            },
        },
        "statistical_integrity_rules": [
            "Never auto-select parametric vs nonparametric tests solely via a normality test gate.",
            "Always preserve total_n, evaluable_n, missing_n, excluded_n, and n_per_group.",
            "Always preserve both p_raw and p_adjusted alongside the adjustment method and evaluable_m denominator.",
            "Never confuse biological replicates with technical replicates; never pool technical replicates as independent n.",
            "Explicitly label uncertainty metrics (SD, SEM, IQR, CI95) and never fabricate p-values or IC50/EC50 estimates.",
        ],
        "annotation_conventions": {
            "default_style": "explicit_p",
            "mandatory_explicit_p_contexts": ["survival", "oncology"],
            "stars_allowed_contexts": ["experimental"],
            "p_format": {
                "exact_below_threshold": 0.001,
                "exact_below_label": "p < 0.001",
                "decimals_small": 3,
                "decimals_large": 2,
                "large_threshold": 0.01,
                "ns_label": "ns",
            },
            "star_thresholds": {
                "****": 0.0001,
                "***": 0.001,
                "**": 0.01,
                "*": 0.05,
            },
        },
        "mixed_models_guidance": {
            "supported_internally": False,
            "wraps_statsmodels_mixedlm": False,
            "recommended_external_engines": [
                "R::lme4",
                "R::lmerTest",
                "R::glmmTMB",
                "R::nlme",
            ],
            "import_commands": [
                "scifig stats validate <stats.json> --import-external",
                "scifig.stats.import_external_stats(<path>)",
                "scifig.stats.load_stats_result(<path>)",
            ],
            "schema_path": "schemas/stats-result.schema.json",
        },
        "methods": methods,
    }


def _cmd_list_methods(args: argparse.Namespace) -> int:
    catalog = _methods_catalog()
    methods = catalog["methods"]
    if args.category:
        cat = args.category.strip().casefold()
        methods = [m for m in methods if m["category"].casefold() == cat]
    if args.status:
        st_filter = args.status.strip().casefold()
        methods = [m for m in methods if m["status"].casefold() == st_filter]
    catalog["methods"] = methods
    print(json.dumps(catalog, indent=2, ensure_ascii=False, allow_nan=False))
    return 0


# ---------------------------------------------------------------------------
# Subparser registration
# ---------------------------------------------------------------------------


def register_stats_subparsers(subparsers: argparse._SubParsersAction[Any]) -> None:
    """Register ``scifig stats ...`` subcommands onto the main CLI parser."""

    stats_parser = subparsers.add_parser(
        "stats",
        help="run renderer-independent biomedical statistical analyses and validate stats.json",
        description=(
            "Run renderer-independent biomedical statistical analyses on CSV/TSV tables, "
            "validate or import external R/Python stats.json payloads, and query supported "
            "methods and integrity policies. Emits schema-validated JSON to stdout and "
            "optionally writes --out."
        ),
        epilog=(
            "Examples:\n"
            "  scifig stats list-methods\n"
            "  scifig stats describe cohort.tsv --value tumor_volume_mm3 --group treatment_arm --out stats_desc.json\n"
            "  scifig stats compare cohort.tsv --value tumor_volume_mm3 --group treatment_arm --method welch_t --out stats_welch.json\n"
            "  scifig stats survival clinical_os.tsv --duration os_months --event death --group arm --method km_logrank --out stats_km.json\n"
            "  scifig stats validate r_lmm_summary.json --import-external --source-file cohort.tsv --external-script fit_lmm.R --out stats.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    stats_sub = stats_parser.add_subparsers(dest="stats_command", required=True)

    # 1. describe
    p_desc = stats_sub.add_parser(
        "describe",
        help="descriptive statistics (continuous or proportions)",
        description=(
            "Reads a CSV or TSV table and computes descriptive summary statistics, optionally "
            "stratified by --group. Supply --value for continuous metrics (mean, median, SD, "
            "SEM, Q1/Q3/IQR, min/max, and CI) or --event / --events + --total for binomial "
            "proportions. Writes schema-validated stats.json to stdout and optional --out."
        ),
        epilog=(
            "Examples:\n"
            "  scifig stats describe cohort.tsv --value tumor_volume_mm3 --group treatment_arm --out stats_desc.json\n"
            "  scifig stats describe trial_response.csv --event responder --group arm --prop-ci-method wilson --out stats_prop.json\n"
            "  scifig stats describe center_counts.tsv --events responders --total enrolled --group center --prop-ci-method clopper_pearson"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p_desc.add_argument("input", help="input CSV or TSV table")
    p_desc.add_argument("--value", help="continuous numeric value column")
    p_desc.add_argument("--event", help="binary event column for proportions")
    p_desc.add_argument("--events", help="pre-aggregated event count column")
    p_desc.add_argument("--total", help="pre-aggregated total count column")
    p_desc.add_argument("--group", help="optional grouping column")
    p_desc.add_argument("--delimiter", help="explicit field delimiter (auto-detected by default)")
    p_desc.add_argument("--ci-level", type=float, default=0.95, help="confidence interval level between 0 and 1 (default: 0.95)")
    p_desc.add_argument("--ci-method", default="t_interval", choices=["t", "t_interval", "bootstrap"], help="confidence interval method for continuous values (default: t_interval)")
    p_desc.add_argument(
        "--prop-ci-method",
        default="wilson",
        choices=["wilson", "clopper_pearson", "exact", "beta"],
        help="binomial confidence interval method for proportions (default: wilson)",
    )
    p_desc.add_argument("--seed", type=int, default=0, help="random seed for deterministic bootstrap CIs (default: 0)")
    p_desc.add_argument("--analysis-id", help="custom analysis_id identifier recorded in stats.json")
    p_desc.add_argument(
        "--domain-context",
        default="experimental",
        choices=["experimental", "clinical", "survival", "oncology", "genomics"],
        help="scientific reporting context (default: experimental)",
    )
    p_desc.add_argument("--experimental-unit", help="experimental unit label recorded in design metadata (e.g., mouse, patient)")
    p_desc.add_argument("--out", help="write validated stats.json to path")
    p_desc.set_defaults(func=_cmd_describe)

    # 2. compare
    p_cmp = stats_sub.add_parser(
        "compare",
        help="2-group, paired, omnibus, and post-hoc comparisons",
        description=(
            "Reads a CSV or TSV table and executes explicit 2-group, paired, or k-group omnibus "
            "and post-hoc hypothesis tests without normality-gate auto-switching. Preserves "
            "evaluable/missing sample sizes, effect sizes, CIs, and both raw and adjusted "
            "p-values; emits stats.json to stdout and optionally writes --out."
        ),
        epilog=(
            "Examples:\n"
            "  scifig stats compare cohort.tsv --value tumor_volume_mm3 --group arm --method welch_t --out stats_welch.json\n"
            "  scifig stats compare dose_groups.tsv --value cytokine_pg_ml --group dose --method anova --posthoc dunnett --control Vehicle --out stats_dunnett.json\n"
            "  scifig stats compare longitudinal.tsv --value score --group timepoint --subject patient_id --method paired_t --out stats_paired.json\n"
            "  scifig stats compare cohort.tsv --value intensity --group arm --method kruskal --posthoc dunn --correction holm --out stats_dunn.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p_cmp.add_argument("input", help="input CSV or TSV table")
    p_cmp.add_argument("--value", required=True, help="numeric response column")
    p_cmp.add_argument("--group", required=True, help="group/condition column")
    p_cmp.add_argument(
        "--method",
        choices=[
            "student_t",
            "welch_t",
            "mann_whitney",
            "paired_t",
            "wilcoxon",
            "anova",
            "welch_anova",
            "kruskal",
            "friedman",
        ],
        help="explicit hypothesis test method (2-group, paired, or omnibus)",
    )
    p_cmp.add_argument("--subject", help="subject/block ID column for paired or Friedman tests")
    p_cmp.add_argument(
        "--posthoc",
        default="none",
        choices=["none", "tukey", "dunnett", "dunn", "paired_t", "wilcoxon"],
        help="post-hoc pairwise procedure for omnibus tests (default: none)",
    )
    p_cmp.add_argument("--control", help="explicit control group name (required for Dunnett)")
    p_cmp.add_argument(
        "--correction",
        default="holm",
        choices=["none", "holm", "bonferroni", "fdr_bh"],
        help="multiple-testing p-value adjustment for post-hoc comparisons (default: holm)",
    )
    p_cmp.add_argument(
        "--alternative",
        default="two-sided",
        choices=["two-sided", "less", "greater"],
        help="alternative hypothesis direction for supported tests (default: two-sided)",
    )
    p_cmp.add_argument("--alpha", type=float, default=0.05, help="significance threshold alpha recorded in output comparisons (default: 0.05)")
    p_cmp.add_argument("--ci-level", type=float, default=0.95, help="confidence interval level between 0 and 1 (default: 0.95)")
    p_cmp.add_argument("--effect-size", help="primary 2-group effect size metric: mean_difference, hedges_g, cohens_d, rank_biserial, or hodges_lehmann")
    p_cmp.add_argument("--groups", nargs="+", help="explicit group order/subset")
    p_cmp.add_argument("--seed", type=int, default=0, help="random seed for deterministic resampling post-hoc steps (default: 0)")
    p_cmp.add_argument("--delimiter", help="explicit field delimiter (auto-detected by default)")
    p_cmp.add_argument("--analysis-id", help="custom analysis_id identifier recorded in stats.json")
    p_cmp.add_argument(
        "--domain-context",
        default="experimental",
        choices=["experimental", "clinical", "survival", "oncology", "genomics"],
        help="scientific reporting context (default: experimental)",
    )
    p_cmp.add_argument("--experimental-unit", help="experimental unit label recorded in design metadata (e.g., mouse, patient)")
    p_cmp.add_argument("--out", help="write validated stats.json to path")
    p_cmp.set_defaults(func=_cmd_compare)

    # 3. categorical
    p_cat = stats_sub.add_parser(
        "categorical",
        help="Fisher's exact, Chi-square, and McNemar tests",
        description=(
            "Reads a CSV or TSV table of individual observations or pre-aggregated --count rows "
            "and runs Fisher's exact test, Pearson's Chi-square test, or paired McNemar's test. "
            "Accounts for missing category tokens and emits stats.json to stdout and optional --out."
        ),
        epilog=(
            "Examples:\n"
            "  scifig stats categorical trial_arm.csv --method fisher --row arm --col objective_response --out stats_fisher.json\n"
            "  scifig stats categorical mutation_grade.tsv --method chi2 --row genotype --col grade --count n_patients --out stats_chi2.json\n"
            "  scifig stats categorical paired_biopsy.csv --method mcnemar --before baseline_ihc --after post_tx_ihc --exact --out stats_mcnemar.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p_cat.add_argument("input", help="input CSV or TSV table")
    p_cat.add_argument("--method", required=True, choices=["fisher", "chi2", "mcnemar"], help="categorical hypothesis test method")
    p_cat.add_argument("--row", help="row category column")
    p_cat.add_argument("--col", help="column category column")
    p_cat.add_argument("--before", help="paired before-state column (for McNemar)")
    p_cat.add_argument("--after", help="paired after-state column (for McNemar)")
    p_cat.add_argument("--count", help="optional pre-aggregated count column")
    p_cat.add_argument(
        "--alternative",
        default="two-sided",
        choices=["two-sided", "less", "greater"],
        help="alternative hypothesis direction for 2x2 Fisher exact test (default: two-sided)",
    )
    p_cat.add_argument("--exact", action="store_true", help="use exact binomial McNemar test")
    p_cat.add_argument(
        "--no-correction",
        action="store_true",
        help="disable Yates/continuity correction for chi2 or asymptotic McNemar",
    )
    p_cat.add_argument("--ci-level", type=float, default=0.95, help="confidence interval level for odds ratio estimates (default: 0.95)")
    p_cat.add_argument("--delimiter", help="explicit field delimiter (auto-detected by default)")
    p_cat.add_argument("--analysis-id", help="custom analysis_id identifier recorded in stats.json")
    p_cat.add_argument(
        "--domain-context",
        default="experimental",
        choices=["experimental", "clinical", "survival", "oncology", "genomics"],
        help="scientific reporting context (default: experimental)",
    )
    p_cat.add_argument("--experimental-unit", help="experimental unit label recorded in design metadata (e.g., patient, sample)")
    p_cat.add_argument("--out", help="write validated stats.json to path")
    p_cat.set_defaults(func=_cmd_categorical)

    # 4. correlate
    p_corr = stats_sub.add_parser(
        "correlate",
        help="Pearson or Spearman correlation with CI",
        description=(
            "Reads a CSV or TSV table and computes Pearson product-moment or Spearman rank "
            "correlation between numeric columns --x and --y with Fisher-z confidence intervals "
            "and listwise missing-value accounting. Emits stats.json to stdout and optional --out."
        ),
        epilog=(
            "Examples:\n"
            "  scifig stats correlate rna_panel.tsv --x tp53_tpm --y mdm2_tpm --method pearson --out stats_pearson.json\n"
            "  scifig stats correlate biomarker_scores.csv --x serum_biomarker --y pathology_score --method spearman --out stats_spearman.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p_corr.add_argument("input", help="input CSV or TSV table")
    p_corr.add_argument("--x", required=True, help="x numeric column")
    p_corr.add_argument("--y", required=True, help="y numeric column")
    p_corr.add_argument("--method", default="pearson", choices=["pearson", "spearman"], help="correlation method (default: pearson)")
    p_corr.add_argument(
        "--alternative",
        default="two-sided",
        choices=["two-sided", "less", "greater"],
        help="alternative hypothesis direction (default: two-sided)",
    )
    p_corr.add_argument("--ci-level", type=float, default=0.95, help="confidence interval level between 0 and 1 (default: 0.95)")
    p_corr.add_argument("--delimiter", help="explicit field delimiter (auto-detected by default)")
    p_corr.add_argument("--analysis-id", help="custom analysis_id identifier recorded in stats.json")
    p_corr.add_argument(
        "--domain-context",
        default="experimental",
        choices=["experimental", "clinical", "survival", "oncology", "genomics"],
        help="scientific reporting context (default: experimental)",
    )
    p_corr.add_argument("--experimental-unit", help="experimental unit label recorded in design metadata (e.g., patient, sample)")
    p_corr.add_argument("--out", help="write validated stats.json to path")
    p_corr.set_defaults(func=_cmd_correlate)

    # 5. regress
    p_reg = stats_sub.add_parser(
        "regress",
        help="OLS linear or logistic regression (LMM/GLMM via external stats.json)",
        description=(
            "Reads a CSV or TSV table and fits OLS linear regression or binary logistic "
            "regression with coefficient estimates, confidence intervals, and diagnostics. "
            "Mixed-effects models (lmm, glmm, mixed, lmer, glmer, mixedlm) are intentionally "
            "not wrapped internally and return actionable R/stats.json import instructions."
        ),
        epilog=(
            "Examples:\n"
            "  scifig stats regress clinical.tsv --model linear --y fev1_pct --x age bmi --cov-type HC3 --out stats_ols.json\n"
            "  scifig stats regress clinical.tsv --model logistic --y remission --x biomarker_z age --out stats_logit.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p_reg.add_argument("input", help="input CSV or TSV table")
    p_reg.add_argument(
        "--model",
        required=True,
        help="regression model: linear|ols|logistic|logit (lmm|glmm|mixed|lmer|glmer|mixedlm return R/stats.json import guidance)",
    )
    p_reg.add_argument("--y", required=True, help="outcome/response column")
    p_reg.add_argument(
        "--x", required=True, nargs="+", help="predictor column(s) (space- or comma-separated)"
    )
    p_reg.add_argument("--no-intercept", action="store_true", help="omit the intercept term from the regression design matrix")
    p_reg.add_argument(
        "--cov-type",
        default="nonrobust",
        choices=["nonrobust", "HC0", "HC1", "HC2", "HC3"],
        help="covariance estimator for OLS standard errors (default: nonrobust)",
    )
    p_reg.add_argument("--maxiter", type=int, default=100, help="maximum optimizer iterations for logistic regression (default: 100)")
    p_reg.add_argument("--ci-level", type=float, default=0.95, help="confidence interval level between 0 and 1 (default: 0.95)")
    p_reg.add_argument("--n-curve-points", type=int, default=50, help="number of fitted curve grid points for single-predictor models (default: 50)")
    p_reg.add_argument("--delimiter", help="explicit field delimiter (auto-detected by default)")
    p_reg.add_argument("--analysis-id", help="custom analysis_id identifier recorded in stats.json")
    p_reg.add_argument(
        "--domain-context",
        default="experimental",
        choices=["experimental", "clinical", "survival", "oncology", "genomics"],
        help="scientific reporting context (default: experimental)",
    )
    p_reg.add_argument("--experimental-unit", help="experimental unit label recorded in design metadata (e.g., patient, mouse)")
    p_reg.add_argument("--out", help="write validated stats.json to path")
    p_reg.set_defaults(func=_cmd_regress)

    # 6. dose-response
    p_dr = stats_sub.add_parser(
        "dose-response",
        help="4PL/3PL Hill curve fitting and IC50/EC50 estimation",
        description=(
            "Reads a CSV or TSV pharmacology assay table and fits 4PL or 3PL Hill curves on "
            "log10(dose), handling vehicle controls (dose == 0) explicitly and estimating "
            "IC50/EC50, pIC50, Hill slope, and 95% CIs without fabricating estimates on flat "
            "or non-convergent curves. Emits stats.json to stdout and optionally writes --out."
        ),
        epilog=(
            "Examples:\n"
            "  scifig stats dose-response cell_viability.tsv --dose conc_uM --response viability_pct --dose-unit uM --out stats_ic50.json\n"
            "  scifig stats dose-response screen.tsv --dose conc_nM --response inhibition_pct --group compound --model 4pl --dose-unit nM --strict-convergence --out stats_screen.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p_dr.add_argument("input", help="input CSV or TSV table")
    p_dr.add_argument("--dose", required=True, help="dose/concentration column")
    p_dr.add_argument("--response", required=True, help="response column")
    p_dr.add_argument("--group", help="optional compound/group column")
    p_dr.add_argument("--model", default="4pl", choices=["4pl", "3pl"], help="Hill equation parameterization: 4pl (free slope) or 3pl (slope fixed to 1.0) (default: 4pl)")
    p_dr.add_argument(
        "--response-type",
        default="auto",
        choices=["auto", "inhibition", "activation"],
        help="expected monotonic curve direction with increasing dose (default: auto)",
    )
    p_dr.add_argument(
        "--vehicle-handling",
        default="offset",
        choices=["offset", "exclude", "error"],
        help="how to handle dose == 0 vehicle observations (default: offset)",
    )
    p_dr.add_argument("--vehicle-offset-decades", type=float, default=2.0, help="log10 decades below lowest positive dose when --vehicle-handling=offset (default: 2.0)")
    p_dr.add_argument("--dose-unit", help="optional concentration unit (e.g., uM, nM, M)")
    p_dr.add_argument("--ci-level", type=float, default=0.95, help="confidence interval level between 0 and 1 (default: 0.95)")
    p_dr.add_argument("--n-curve-points", type=int, default=100, help="number of grid points for the fitted Hill curve (default: 100)")
    p_dr.add_argument("--maxfev", type=int, default=10000, help="maximum nonlinear least-squares function evaluations (default: 10000)")
    p_dr.add_argument("--strict-convergence", action="store_true", help="exit with code 2 if curve fitting fails to converge or IC50/EC50 is unidentifiable")
    p_dr.add_argument("--delimiter", help="explicit field delimiter (auto-detected by default)")
    p_dr.add_argument("--analysis-id", help="custom analysis_id identifier recorded in stats.json")
    p_dr.add_argument(
        "--domain-context",
        default="experimental",
        choices=["experimental", "clinical", "survival", "oncology", "genomics"],
        help="scientific reporting context (default: experimental)",
    )
    p_dr.add_argument("--experimental-unit", help="experimental unit label recorded in design metadata (e.g., replicate_well, plate)")
    p_dr.add_argument("--out", help="write validated stats.json to path")
    p_dr.set_defaults(func=_cmd_dose_response)

    # 7. survival (Milestone M2)
    p_surv = stats_sub.add_parser(
        "survival",
        help="Kaplan-Meier, log-rank test, and Cox proportional hazards (lifelines)",
        description=(
            "Reads a CSV or TSV time-to-event cohort table and computes Kaplan-Meier survival "
            "curves (Greenwood/log-log CIs, median survival, risk counts), k-group log-rank "
            "tests, or Cox proportional hazards regression via lifelines. Preserves mandatory "
            "explicit p-values for survival/oncology reporting and writes stats.json to stdout "
            "and optional --out."
        ),
        epilog=(
            "Examples:\n"
            "  scifig stats survival trial_os.tsv --duration os_months --event death --group arm --method km_logrank --out stats_km.json\n"
            "  scifig stats survival trial_os.tsv --duration os_months --event death --covariates arm_binary age stage --method cox_ph --out stats_cox.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p_surv.add_argument("input", help="input CSV or TSV table")
    p_surv.add_argument("--duration", required=True, help="survival duration/time column")
    p_surv.add_argument("--event", required=True, help="event indicator column (1=event, 0=censored)")
    p_surv.add_argument("--group", help="optional stratification/arm column (required for logrank)")
    p_surv.add_argument(
        "--covariates",
        nargs="+",
        help="covariate column(s) for Cox PH (space- or comma-separated)",
    )
    p_surv.add_argument(
        "--method",
        default="km_logrank",
        choices=["km", "kaplan_meier", "km_logrank", "logrank", "cox", "cox_ph"],
        help="survival analysis method (default: km_logrank)",
    )
    p_surv.add_argument(
        "--weights",
        choices=["wilcoxon", "tarone-ware", "peto", "fleming-harrington"],
        help="optional log-rank weighting",
    )
    p_surv.add_argument("--penalizer", type=float, default=0.0, help="L2 ridge penalizer for Cox PH regression (default: 0.0)")
    p_surv.add_argument("--ci-level", type=float, default=0.95, help="confidence interval level between 0 and 1 (default: 0.95)")
    p_surv.add_argument("--alpha", type=float, default=0.05, help="significance threshold alpha recorded in test outputs (default: 0.05)")
    p_surv.add_argument("--delimiter", help="explicit field delimiter (auto-detected by default)")
    p_surv.add_argument("--analysis-id", help="custom analysis_id identifier recorded in stats.json")
    p_surv.add_argument(
        "--domain-context",
        default="survival",
        choices=["experimental", "clinical", "survival", "oncology", "genomics"],
        help="scientific reporting context (default: survival)",
    )
    p_surv.add_argument("--experimental-unit", help="experimental unit label recorded in design metadata (e.g., patient)")
    p_surv.add_argument("--out", help="write validated stats.json to path")
    p_surv.set_defaults(func=_cmd_survival)

    # 8. agreement (Milestone M2)
    p_agr = stats_sub.add_parser(
        "agreement",
        help="Bland-Altman, Cohen's Kappa, and explicit Shrout & Fleiss ICC",
        description=(
            "Reads a CSV or TSV method-comparison or inter-rater table and computes "
            "Bland-Altman bias and +/-1.96 SD limits of agreement, Cohen's Kappa, or "
            "explicit Shrout & Fleiss (1979) intraclass correlation coefficients (ICC). "
            "Emits stats.json to stdout and optionally writes --out."
        ),
        epilog=(
            "Examples:\n"
            "  scifig stats agreement assay_qc.tsv --method bland_altman --col1 lab_ref --col2 point_of_care --out stats_ba.json\n"
            "  scifig stats agreement pathology_grades.tsv --method cohen_kappa --col1 rater_a --col2 rater_b --weighting quadratic --out stats_kappa.json\n"
            "  scifig stats agreement multi_rater.tsv --method icc --icc-model \"ICC(2,1)\" --cols r1 r2 r3 r4 --out stats_icc.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p_agr.add_argument("input", help="input CSV or TSV table")
    p_agr.add_argument(
        "--method",
        required=True,
        choices=["bland_altman", "cohen_kappa", "kappa", "icc"],
        help="agreement or inter-rater reliability method",
    )
    p_agr.add_argument("--col1", help="first measurement/rater column (Bland-Altman, Kappa)")
    p_agr.add_argument("--col2", help="second measurement/rater column (Bland-Altman, Kappa)")
    p_agr.add_argument(
        "--cols",
        nargs="+",
        help="rater columns for ICC matrix (space- or comma-separated)",
    )
    p_agr.add_argument("--percent-diff", action="store_true", help="use percentage difference in Bland-Altman")
    p_agr.add_argument(
        "--weighting",
        default="unweighted",
        choices=["unweighted", "linear", "quadratic"],
        help="weighting scheme for Cohen's Kappa",
    )
    p_agr.add_argument(
        "--icc-model",
        help="explicit Shrout & Fleiss (1979) model: ICC(1,1), ICC(2,1), ICC(3,1), ICC(1,k), ICC(2,k), ICC(3,k)",
    )
    p_agr.add_argument("--ci-level", type=float, default=0.95, help="confidence interval level between 0 and 1 (default: 0.95)")
    p_agr.add_argument("--delimiter", help="explicit field delimiter (auto-detected by default)")
    p_agr.add_argument("--analysis-id", help="custom analysis_id identifier recorded in stats.json")
    p_agr.add_argument(
        "--domain-context",
        default="clinical",
        choices=["experimental", "clinical", "survival", "oncology", "genomics"],
        help="scientific reporting context (default: clinical)",
    )
    p_agr.add_argument("--experimental-unit", help="experimental unit label recorded in design metadata (e.g., patient, slide)")
    p_agr.add_argument("--out", help="write validated stats.json to path")
    p_agr.set_defaults(func=_cmd_agreement)

    # 9. validate
    p_val = stats_sub.add_parser(
        "validate",
        help="validate or import external (e.g. R lme4/DESeq2) stats.json",
        description=(
            "Reads a stats.json or YAML statistical result without importing SciPy, statsmodels, "
            "or lifelines, validates it against schemas/stats-result.schema.json, optionally "
            "normalizes provenance for external R/Python outputs (--import-external), prints "
            "validation summary JSON to stdout, and optionally writes --out."
        ),
        epilog=(
            "Examples:\n"
            "  scifig stats validate results/stats.json\n"
            "  scifig stats validate r_lmm_summary.json --import-external --source-file cohort.tsv --external-script scripts/fit_lmm.R --out .scifig/figures/fig1/stats.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p_val.add_argument("stats_file", help="path to stats.json or YAML file")
    p_val.add_argument(
        "--import-external",
        action="store_true",
        help="normalize provenance and import external R/Python statistical results",
    )
    p_val.add_argument("--source-file", help="optional path to primary input data table for SHA-256 provenance")
    p_val.add_argument("--external-script", help="optional path to external R or Python script that generated the result")
    p_val.add_argument("--notes", help="optional free-text provenance or model notes to attach")
    p_val.add_argument("--analysis-id", help="optional analysis_id override when importing external results")
    p_val.add_argument("--out", help="write validated or normalized stats.json to path")
    p_val.set_defaults(func=_cmd_validate)

    # 10. list-methods
    p_list = stats_sub.add_parser(
        "list-methods",
        help="emit machine-readable catalog of statistical methods, policies, and CLI flags",
        description=(
            "Emits a machine-readable JSON catalog of supported statistical methods, optional "
            "extras, required/optional flags, p-value formatting conventions, and external "
            "mixed-model import rules without loading SciPy, statsmodels, or lifelines."
        ),
        epilog=(
            "Examples:\n"
            "  scifig stats list-methods\n"
            "  scifig stats list-methods --category survival --status available"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p_list.add_argument("--category", help="filter methods by category (e.g., comparison, survival, pharmacology)")
    p_list.add_argument(
        "--status",
        choices=["available", "external_import_only"],
        help="filter methods by availability status",
    )
    p_list.set_defaults(func=_cmd_list_methods)
