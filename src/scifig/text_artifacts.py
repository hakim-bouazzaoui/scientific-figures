"""Generate conservative caption and alt-text scaffolds from Figure Contracts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .contract import load_contract, resolve_contract_stats_file
from .stats.schema import StatsValidationError, load_stats_result

_EMPTY_STATS_FALLBACK = (
    "Statistical details, sample sizes, exclusions and uncertainty must be "
    "added from the verified analysis when applicable."
)
_VERIFY_STATS_NOTE = (
    "Statistical details, sample sizes, exclusions and uncertainty must be "
    "verified against the primary analysis."
)


def _has_populated_statistics(stats_contract: dict[str, Any]) -> bool:
    return any(
        value is not None and value != [] and value != ""
        for value in stats_contract.values()
    )


def _load_optional_contract_stats(
    contract: dict[str, Any],
    contract_path: str | Path,
) -> dict[str, Any] | None:
    ref = resolve_contract_stats_file(contract)
    if not ref:
        return None
    raw = Path(ref)
    candidates = [raw] if raw.is_absolute() else [Path(contract_path).resolve().parent / raw, raw]
    for candidate in candidates:
        if candidate.is_file():
            try:
                return load_stats_result(candidate)
            except (StatsValidationError, OSError, UnicodeDecodeError):
                return None
    return None


def build_text_artifacts(
    contract_path: str | Path,
    *,
    stats_path: str | Path | None = None,
) -> dict[str, Any]:
    contract = load_contract(contract_path)
    claim = contract.get("claim") or {}
    main = str(claim.get("main") or "").strip()
    panels = contract.get("panels") or []
    panel_bits = []
    for panel in panels:
        if isinstance(panel, dict):
            panel_bits.append(
                {
                    "id": panel.get("id"),
                    "role": panel.get("role"),
                    "purpose": panel.get("purpose"),
                }
            )
    caption_parts = [main.rstrip(".") + "."] if main else []
    if panel_bits:
        descriptions = [
            f"({p['id']}) {p['purpose']}"
            for p in panel_bits
            if p.get("id") and p.get("purpose")
        ]
        if descriptions:
            caption_parts.append(" ".join(descriptions))

    stats_contract = (
        contract.get("statistics")
        if isinstance(contract.get("statistics"), dict)
        else {}
    )
    has_stats_meta = _has_populated_statistics(stats_contract) or stats_path is not None

    alt = f"Scientific figure for: {main}." if main else "Scientific figure."
    if panel_bits:
        alt += (
            " Panels: "
            + "; ".join(
                f"{p.get('id')}: {p.get('purpose')}"
                for p in panel_bits
                if p.get("id") and p.get("purpose")
            )
            + "."
        )
    alt += " Visual appearance is not used to infer values not present in the Figure Contract."

    if not has_stats_meta:
        caption_parts.append(_EMPTY_STATS_FALLBACK)
        return {
            "schema_version": 1,
            "figure_id": contract["figure_id"],
            "caption_draft": " ".join(caption_parts),
            "alt_text_draft": alt,
            "needs_scientific_completion": True,
            "panel_structure": panel_bits,
        }

    stats_payload: dict[str, Any] | None = None
    if stats_path is not None:
        stats_payload = load_stats_result(stats_path)
    else:
        stats_payload = _load_optional_contract_stats(contract, contract_path)

    surfaced_meta: dict[str, Any] = {}
    has_loaded_sample_sizes = False

    tests_declared = stats_contract.get("tests_declared")
    if isinstance(tests_declared, list):
        clean_tests = [str(item).strip() for item in tests_declared if str(item).strip()]
        if clean_tests:
            caption_parts.append("Statistical tests declared: " + ", ".join(clean_tests) + ".")
            surfaced_meta["tests_declared"] = clean_tests

    correction = stats_contract.get("multiple_testing_correction")
    if isinstance(correction, str) and correction.strip():
        caption_parts.append(f"Multiple-testing correction: {correction.strip()}.")
        surfaced_meta["multiple_testing_correction"] = correction.strip()

    error_bar_type = stats_contract.get("error_bar_type")
    if isinstance(error_bar_type, str) and error_bar_type.strip():
        eb = error_bar_type.strip()
        if eb == "none":
            caption_parts.append("No error bars shown.")
        else:
            caption_parts.append(f"Error bars represent {eb}.")
        surfaced_meta["error_bar_type"] = eb

    experimental_unit = stats_contract.get("experimental_unit")
    if isinstance(experimental_unit, str) and experimental_unit.strip():
        caption_parts.append(f"Experimental unit: {experimental_unit.strip()}.")
        surfaced_meta["experimental_unit"] = experimental_unit.strip()

    paired = stats_contract.get("paired")
    replicate_structure = stats_contract.get("replicate_structure")
    if isinstance(paired, bool) or (
        isinstance(replicate_structure, str) and replicate_structure.strip()
    ):
        design_tokens: list[str] = []
        if isinstance(paired, bool):
            design_tokens.append("paired" if paired else "unpaired")
            surfaced_meta["paired"] = paired
        if isinstance(replicate_structure, str) and replicate_structure.strip():
            design_tokens.append(replicate_structure.strip())
            surfaced_meta["replicate_structure"] = replicate_structure.strip()
        caption_parts.append("Design: " + ", ".join(design_tokens) + ".")

    denom_note = stats_contract.get("evaluable_denominator_note")
    if isinstance(denom_note, str) and denom_note.strip():
        note = denom_note.strip()
        caption_parts.append(note if note.endswith(".") else note + ".")
        surfaced_meta["evaluable_denominator_note"] = note

    missing_note = stats_contract.get("missing_data_handling")
    if isinstance(missing_note, str) and missing_note.strip():
        note = missing_note.strip()
        caption_parts.append(note if note.endswith(".") else note + ".")
        surfaced_meta["missing_data_handling"] = note

    stats_ref = (
        str(stats_path)
        if stats_path is not None
        else resolve_contract_stats_file(contract)
    )
    if stats_ref:
        caption_parts.append(f"Statistical results source: {stats_ref}.")
        surfaced_meta["stats_file"] = stats_ref

    if stats_payload is not None:
        analysis_id = stats_payload.get("analysis_id")
        method = stats_payload.get("method")
        if method and analysis_id:
            caption_parts.append(f"Verified analysis ({analysis_id}): {method}.")
            surfaced_meta["analysis_id"] = analysis_id
            surfaced_meta["method"] = method
        sample_sizes = stats_payload.get("sample_sizes")
        if isinstance(sample_sizes, dict):
            n_per_group = sample_sizes.get("n_per_group")
            if isinstance(n_per_group, dict) and n_per_group:
                group_bits = [
                    f"{group} (n={count})"
                    for group, count in n_per_group.items()
                    if isinstance(count, int) and not isinstance(count, bool)
                ]
                if group_bits:
                    caption_parts.append("Sample sizes: " + ", ".join(group_bits) + ".")
                    surfaced_meta["n_per_group"] = dict(n_per_group)
                    has_loaded_sample_sizes = True
            else:
                size_bits: list[str] = []
                total_n = sample_sizes.get("total_n")
                evaluable_n = sample_sizes.get("evaluable_n")
                if isinstance(total_n, int) and not isinstance(total_n, bool):
                    size_bits.append(f"total N={total_n}")
                    surfaced_meta["total_n"] = total_n
                if isinstance(evaluable_n, int) and not isinstance(evaluable_n, bool):
                    size_bits.append(f"evaluable N={evaluable_n}")
                    surfaced_meta["evaluable_n"] = evaluable_n
                if size_bits:
                    caption_parts.append("Sample sizes: " + ", ".join(size_bits) + ".")
                    has_loaded_sample_sizes = True

    caption_parts.append(
        _VERIFY_STATS_NOTE if has_loaded_sample_sizes else _EMPTY_STATS_FALLBACK
    )
    return {
        "schema_version": 1,
        "figure_id": contract["figure_id"],
        "caption_draft": " ".join(caption_parts),
        "alt_text_draft": alt,
        "needs_scientific_completion": True,
        "panel_structure": panel_bits,
        "statistics_metadata": surfaced_meta,
    }


def write_text_artifacts(payload: dict[str, Any], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return target
