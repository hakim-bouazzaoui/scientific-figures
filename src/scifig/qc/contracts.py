"""Contract-level accessibility and statistical-integrity QC primitives."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Mapping

from .common import _finding, sha256_file


def audit_accessibility_contract(
    contract: Mapping[str, Any],
) -> dict[str, Any]:
    """Audit contract-level accessibility declarations independently of color."""

    accessibility = contract.get("accessibility") or {}
    findings: list[dict[str, Any]] = []
    if not isinstance(accessibility, Mapping):
        return {
            "findings": [
                _finding(
                    "error",
                    "invalid_accessibility_contract",
                    "accessibility must be a mapping",
                )
            ]
        }
    if accessibility.get("color_only_encoding") is True:
        findings.append(
            _finding(
                "warning",
                "color_only_encoding",
                "categories are declared as color-only; add labels, markers, line styles, or hatching",
            )
        )
    if contract.get("purpose") == "web" and not accessibility.get("alt_text"):
        findings.append(
            _finding(
                "warning",
                "missing_alt_text",
                "web figure contract has no accessibility.alt_text",
            )
        )
    redundant = accessibility.get("redundant_encodings")
    if (
        accessibility.get("color_only_encoding") is False
        and redundant is not None
        and not isinstance(redundant, list)
    ):
        findings.append(
            _finding(
                "warning",
                "invalid_redundant_encodings",
                "accessibility.redundant_encodings should be a list",
            )
        )
    return {"findings": findings}


def _is_finite_real(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _is_valid_prob(value: Any) -> bool:
    return _is_finite_real(value) and 0.0 <= float(value) <= 1.0


def audit_statistics_contract(
    contract: Mapping[str, Any],
    *,
    project_root: str | Path = ".",
    stats_payload: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Audit contract-level statistical integrity invariants and linked ``stats.json`` provenance.

    Preserves 100% backward compatibility with legacy contracts where
    ``contract["statistics"]`` is absent or empty ``{}`` (producing zero findings).
    """

    from ..stats.schema import (
        StatsValidationError,
        canonical_stats_sha256,
        load_stats_result,
        stats_validation_errors,
    )

    figure_id = contract.get("figure_id")
    raw_stats = contract.get("statistics")
    if raw_stats is None:
        stats: Mapping[str, Any] = {}
    elif not isinstance(raw_stats, Mapping):
        return {
            "figure_id": figure_id,
            "stats_file": None,
            "findings": [
                _finding(
                    "error",
                    "invalid_statistics_contract",
                    "statistics must be a mapping",
                )
            ],
        }
    else:
        stats = raw_stats

    if not stats and stats_payload is None:
        return {
            "figure_id": figure_id,
            "stats_file": None,
            "findings": [],
        }

    findings: list[dict[str, Any]] = []

    # 1. Resolve stats_file / results_file and verify schema + SHA-256 hash
    raw_sf = stats.get("stats_file")
    raw_rf = stats.get("results_file")
    sf_clean: str | None = None
    rf_clean: str | None = None

    if isinstance(raw_sf, str):
        if raw_sf.strip():
            sf_clean = raw_sf.strip()
        else:
            findings.append(
                _finding(
                    "error",
                    "invalid_stats_file_reference",
                    "statistics.stats_file must not be empty or whitespace-only",
                )
            )
    elif raw_sf is not None:
        findings.append(
            _finding(
                "error",
                "invalid_stats_file_reference",
                "statistics.stats_file must be a string or null",
            )
        )

    if isinstance(raw_rf, str):
        if raw_rf.strip():
            rf_clean = raw_rf.strip()
        else:
            findings.append(
                _finding(
                    "error",
                    "invalid_stats_file_reference",
                    "statistics.results_file must not be empty or whitespace-only",
                )
            )
    elif raw_rf is not None:
        findings.append(
            _finding(
                "error",
                "invalid_stats_file_reference",
                "statistics.results_file must be a string or null",
            )
        )

    if sf_clean and rf_clean and sf_clean != rf_clean:
        findings.append(
            _finding(
                "error",
                "conflicting_stats_file_refs",
                f"statistics.stats_file ({sf_clean!r}) conflicts with statistics.results_file ({rf_clean!r})",
                stats_file=sf_clean,
                results_file=rf_clean,
            )
        )

    stats_ref = sf_clean or rf_clean
    expected_sha = stats.get("stats_sha256")
    if expected_sha and not stats_ref:
        findings.append(
            _finding(
                "error",
                "stats_sha256_without_file",
                "statistics.stats_sha256 is set without statistics.stats_file or statistics.results_file",
            )
        )

    loaded_payload: dict[str, Any] | None = None
    if stats_ref:
        ref_path = Path(stats_ref)
        resolved_path = ref_path if ref_path.is_absolute() else (Path(project_root) / ref_path)
        if not resolved_path.is_file():
            findings.append(
                _finding(
                    "error",
                    "missing_stats_file",
                    f"Declared stats file does not exist: {resolved_path}",
                    stats_file=stats_ref,
                    path=str(resolved_path),
                )
            )
        else:
            actual_file_sha = sha256_file(resolved_path)
            try:
                loaded_payload = load_stats_result(resolved_path)
            except (StatsValidationError, OSError, ValueError) as exc:
                findings.append(
                    _finding(
                        "error",
                        "invalid_stats_file",
                        f"Declared stats file failed parsing or schema validation: {exc}",
                        stats_file=stats_ref,
                        path=str(resolved_path),
                    )
                )
            if isinstance(expected_sha, str) and expected_sha.strip():
                expected_norm = expected_sha.strip().lower()
                matches_file = actual_file_sha.lower() == expected_norm
                matches_canonical = (
                    loaded_payload is not None
                    and canonical_stats_sha256(loaded_payload).lower() == expected_norm
                )
                if not (matches_file or matches_canonical):
                    findings.append(
                        _finding(
                            "error",
                            "stats_sha256_drift",
                            f"stats_sha256 mismatch for {stats_ref!r}: expected {expected_norm}, got {actual_file_sha}",
                            stats_file=stats_ref,
                            path=str(resolved_path),
                            expected_sha256=expected_norm,
                            actual_sha256=actual_file_sha,
                        )
                    )
            elif contract.get("qc_level") == "final":
                findings.append(
                    _finding(
                        "warning",
                        "missing_stats_sha256",
                        f"final figure contract references {stats_ref!r} without freezing statistics.stats_sha256",
                        stats_file=stats_ref,
                    )
                )

    if stats_payload is not None:
        if not isinstance(stats_payload, Mapping):
            findings.append(
                _finding(
                    "error",
                    "invalid_stats_payload",
                    "stats_payload must be a mapping",
                )
            )
        else:
            payload_errors = stats_validation_errors(dict(stats_payload))
            if payload_errors:
                findings.append(
                    _finding(
                        "error",
                        "invalid_stats_payload",
                        "Supplied stats_payload failed schema validation: " + "; ".join(payload_errors[:3]),
                        errors=payload_errors,
                    )
                )

    effective_payload: Mapping[str, Any] | None = (
        loaded_payload
        if loaded_payload is not None
        else (stats_payload if isinstance(stats_payload, Mapping) else None)
    )

    design = (
        effective_payload.get("design")
        if isinstance(effective_payload, Mapping) and isinstance(effective_payload.get("design"), Mapping)
        else {}
    )
    params = (
        effective_payload.get("parameters")
        if isinstance(effective_payload, Mapping) and isinstance(effective_payload.get("parameters"), Mapping)
        else {}
    )
    sample_sizes = (
        effective_payload.get("sample_sizes")
        if isinstance(effective_payload, Mapping) and isinstance(effective_payload.get("sample_sizes"), Mapping)
        else {}
    )
    comparisons = (
        effective_payload.get("comparisons")
        if isinstance(effective_payload, Mapping) and isinstance(effective_payload.get("comparisons"), list)
        else []
    )

    # 2. Missing error_bar_type / unlabeled uncertainty
    error_bar_type = stats.get("error_bar_type")
    if not (isinstance(error_bar_type, str) and error_bar_type.strip()):
        findings.append(
            _finding(
                "warning",
                "missing_error_bar_type",
                "statistics does not declare error_bar_type (specify 'SD', 'SEM', 'IQR', 'CI95', 'CI', 'range', or 'none')",
            )
        )

    # 3. Normality-gate auto-selection check
    if stats.get("normality_gate_used") is True or params.get("normality_gate_used") is True:
        findings.append(
            _finding(
                "warning",
                "normality_gate_used",
                "normality_gate_used is true; do not auto-select parametric vs nonparametric tests solely via normality testing",
            )
        )

    # 4. Star-only notation policy in survival / oncology domain context
    domain_context = stats.get("domain_context") or design.get("domain_context")
    annotation_style = stats.get("annotation_style")
    if domain_context in {"survival", "oncology"} and annotation_style == "stars":
        findings.append(
            _finding(
                "error",
                "stars_forbidden_in_clinical_context",
                f"annotation_style='stars' is forbidden in domain_context={domain_context!r}; use explicit p-values ('explicit_p') or 'none'",
                domain_context=domain_context,
                annotation_style=annotation_style,
            )
        )

    # 5. Multiple comparisons without multiple_testing_correction or missing p_adjusted
    tests_declared = stats.get("tests_declared")
    mtc_raw = stats.get("multiple_testing_correction")
    mtc_str = mtc_raw.strip() if isinstance(mtc_raw, str) else ""
    has_mtc = bool(mtc_str) and mtc_str.casefold() != "none"
    multi_tests = isinstance(tests_declared, list) and len(tests_declared) > 1
    multi_comps = len(comparisons) > 1

    if (multi_tests or multi_comps) and not has_mtc:
        findings.append(
            _finding(
                "warning",
                "missing_multiple_testing_correction",
                "multiple statistical tests or pairwise comparisons declared without specifying statistics.multiple_testing_correction",
                n_tests_declared=len(tests_declared) if isinstance(tests_declared, list) else 0,
                n_comparisons=len(comparisons),
            )
        )

    if comparisons and (has_mtc or multi_comps):
        missing_adj_n = sum(
            1
            for comp in comparisons
            if isinstance(comp, Mapping) and not _is_finite_real(comp.get("p_adjusted"))
        )
        if missing_adj_n > 0:
            findings.append(
                _finding(
                    "warning",
                    "missing_adjusted_pvalues",
                    f"{missing_adj_n} comparison(s) lack finite p_adjusted despite multiple testing / declared correction {mtc_str or 'none'!r}",
                    missing_p_adjusted_n=missing_adj_n,
                    multiple_testing_correction=mtc_str or None,
                )
            )

    # 6. Pseudoreplication check for biological_and_technical designs
    replicate_structure = stats.get("replicate_structure") or design.get("replicate_structure")
    experimental_unit = stats.get("experimental_unit") or design.get("experimental_unit")
    if replicate_structure == "biological_and_technical":
        pooled_flag = bool(
            stats.get("pooled_technical_replicates") is True
            or params.get("pooled_technical_replicates") is True
        )
        unit_lower = str(experimental_unit).strip().casefold() if isinstance(experimental_unit, str) else ""
        technical_tokens = (
            "technical",
            "cell",
            "well",
            "field",
            "fov",
            "measurement",
            "observation",
            "pooled",
        )
        unit_missing_or_tech = (not unit_lower) or any(tok in unit_lower for tok in technical_tokens)

        exceeds_bio_n = False
        bio_counts = sample_sizes.get("biological_replicates_per_group")
        if isinstance(bio_counts, Mapping):
            for comp in comparisons:
                if not isinstance(comp, Mapping):
                    continue
                for g_key, n_key in (("group1", "n1"), ("group2", "n2")):
                    grp = comp.get(g_key)
                    n_val = comp.get(n_key)
                    if (
                        grp in bio_counts
                        and _is_finite_real(n_val)
                        and _is_finite_real(bio_counts[grp])
                        and float(n_val) > float(bio_counts[grp])
                    ):
                        exceeds_bio_n = True

        if pooled_flag or unit_missing_or_tech or exceeds_bio_n:
            findings.append(
                _finding(
                    "warning",
                    "possible_pseudoreplication",
                    "replicate_structure='biological_and_technical' indicates pooled technical replicates or missing/technical experimental_unit; run inference at the biological-replicate level",
                    experimental_unit=experimental_unit,
                    pooled_technical_replicates=pooled_flag,
                    exceeds_biological_n=exceeds_bio_n,
                )
            )

    # 7. Fabricated/invalid p-values, unmapped groups, and missing-data/denominator honesty
    invalid_p_n = 0
    unmapped_groups: set[str] = set()
    declared_groups = (
        {str(g) for g in design.get("groups", [])}
        if isinstance(design.get("groups"), list) and design.get("groups")
        else set()
    )
    for comp in comparisons:
        if not isinstance(comp, Mapping):
            invalid_p_n += 1
            continue
        p_raw = comp.get("p_raw")
        p_adj = comp.get("p_adjusted")
        if (
            (p_raw is None and p_adj is None)
            or (p_raw is not None and not _is_valid_prob(p_raw))
            or (p_adj is not None and not _is_valid_prob(p_adj))
        ):
            invalid_p_n += 1
        if declared_groups:
            for g_key in ("group1", "group2"):
                grp = comp.get(g_key)
                if grp is not None and str(grp) not in declared_groups:
                    unmapped_groups.add(str(grp))

    if invalid_p_n > 0:
        findings.append(
            _finding(
                "error",
                "invalid_or_fabricated_pvalue",
                f"{invalid_p_n} comparison(s) contain missing, non-finite, or out-of-range p-values",
                invalid_count=invalid_p_n,
            )
        )

    if unmapped_groups:
        findings.append(
            _finding(
                "warning",
                "unmapped_comparison_group",
                f"Comparison group(s) not declared in design.groups: {', '.join(sorted(unmapped_groups))}",
                unmapped_groups=sorted(unmapped_groups),
            )
        )

    contract_missing_n = stats.get("missing_n")
    payload_missing_n = sample_sizes.get("missing_n")
    contract_has_missing = _is_finite_real(contract_missing_n) and float(contract_missing_n) > 0.0
    payload_has_missing = _is_finite_real(payload_missing_n) and float(payload_missing_n) > 0.0
    has_denom_note = bool(
        isinstance(stats.get("evaluable_denominator_note"), str)
        and stats["evaluable_denominator_note"].strip()
    )
    has_missing_note = bool(
        isinstance(stats.get("missing_data_handling"), str)
        and stats["missing_data_handling"].strip()
    )
    payload_has_evaluable_n = _is_finite_real(sample_sizes.get("evaluable_n"))

    if not (has_denom_note or has_missing_note):
        if contract_has_missing or (
            payload_has_missing
            and (not payload_has_evaluable_n or domain_context == "genomics")
        ):
            findings.append(
                _finding(
                    "warning",
                    "missing_denominator_or_missingness_note",
                    "missing_n > 0 without statistics.evaluable_denominator_note or statistics.missing_data_handling",
                    missing_n=contract_missing_n if contract_has_missing else payload_missing_n,
                    domain_context=domain_context,
                )
            )

    return {
        "figure_id": figure_id,
        "stats_file": stats_ref,
        "findings": findings,
    }
