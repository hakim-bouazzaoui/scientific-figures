from __future__ import annotations

import ast
import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from scifig.cli import main as cli_main
from scifig.contract import (
    ContractValidationError,
    contract_warnings,
    load_contract,
    new_contract,
    save_contract,
    validate_contract,
)
from scifig.figure_set import build_figure_set, write_figure_set
from scifig.manifest import (
    audit_figure_manifest,
    build_figure_manifest,
    capture_environment,
    export_eln_provenance_entries,
    package_figure,
    validate_manifest,
    write_manifest,
)
from scifig.stats import (
    StatsValidationError,
    canonical_stats_sha256,
    import_external_stats,
    load_stats_result,
    require_stats_dep,
    require_survival_dep,
    stats_validation_errors,
    validate_stats_result,
    write_stats_result,
)
from scifig.text_artifacts import build_text_artifacts


def _minimal_stats(analysis_id: str = "exp_01") -> dict:
    return {
        "schema_version": 1,
        "analysis_id": analysis_id,
        "method": "welch_t_test",
        "engine": {"name": "scipy", "version": "1.14.0"},
    }


def _full_stats() -> dict:
    return {
        "schema_version": 1,
        "analysis_id": "fig1_comprehensive",
        "method": "multi_section_demo",
        "engine": {"name": "R", "version": "4.4.1", "package": "lme4"},
        "design": {
            "experimental_unit": "mouse",
            "paired": False,
            "replicate_structure": "biological_and_technical",
            "groups": ["Vehicle", "DrugA", "DrugB"],
            "control_group": "Vehicle",
            "domain_context": "experimental",
        },
        "sample_sizes": {
            "total_n": 36,
            "evaluable_n": 34,
            "missing_n": 2,
            "excluded_n": 0,
            "n_per_group": {"Vehicle": 12, "DrugA": 11, "DrugB": 11},
            "n_pairs": None,
            "excluded_incomplete_pairs": 0,
            "biological_replicates_per_group": {"Vehicle": 4, "DrugA": 4, "DrugB": 4},
        },
        "parameters": {
            "alternative": "two-sided",
            "equal_var": False,
            "ci_level": 0.95,
            "correction": "holm",
            "icc_model": None,
            "seed": 42,
            "model_type": "lmm",
        },
        "descriptives": [
            {
                "group": "Vehicle",
                "n": 12,
                "missing_n": 0,
                "mean": 10.2,
                "median": 10.0,
                "sd": 1.4,
                "sem": 0.4,
                "q1": 9.1,
                "q3": 11.2,
                "iqr": 2.1,
                "min": 8.0,
                "max": 12.6,
                "ci_lower": 9.3,
                "ci_upper": 11.1,
                "ci_level": 0.95,
                "ci_method": "t_interval",
                "proportion": None,
                "events": None,
                "total": None,
            }
        ],
        "omnibus": {
            "method": "welch_anova",
            "statistic": 7.42,
            "df": 2.0,
            "df_denom": 20.4,
            "p_raw": 0.0038,
            "effect_size": 0.31,
            "effect_size_name": "omega_squared",
            "ci_lower": 0.05,
            "ci_upper": 0.55,
        },
        "comparisons": [
            {
                "group1": "Vehicle",
                "group2": "DrugA",
                "method": "dunnett",
                "statistic": 3.45,
                "p_raw": 0.0021,
                "p_adjusted": 0.0042,
                "adjustment_method": "holm",
                "significant": True,
                "alpha": 0.05,
                "effect_size": 1.25,
                "effect_size_name": "hedges_g",
                "ci_lower": 0.41,
                "ci_upper": 2.09,
                "ci_level": 0.95,
                "alternative": "two-sided",
                "n1": 12,
                "n2": 11,
            }
        ],
        "model": {
            "model_type": "lmm",
            "formula": "response ~ treatment + (1 | donor)",
            "converged": True,
            "r_squared": 0.64,
            "adj_r_squared": 0.61,
            "pseudo_r_squared": None,
            "concordance": None,
            "ic50": None,
            "ec50": None,
            "log10_ic50": None,
            "pic50": None,
            "hill_slope": None,
            "bottom": None,
            "top": None,
            "coefficients": [
                {
                    "term": "treatmentDrugA",
                    "estimate": -2.15,
                    "std_error": 0.52,
                    "statistic": -4.13,
                    "p_raw": 0.0004,
                    "p_adjusted": 0.0008,
                    "ci_lower": -3.17,
                    "ci_upper": -1.13,
                    "odds_ratio": None,
                    "hazard_ratio": None,
                }
            ],
            "fitted_curve": [
                {"x": 0.0, "y": 10.2, "ci_lower": 9.3, "ci_upper": 11.1},
                {"x": 1.0, "y": 8.05, "ci_lower": 7.1, "ci_upper": 9.0},
            ],
            "diagnostics": {"reml": True},
        },
        "survival": {
            "groups": [
                {
                    "group": "Vehicle",
                    "n": 12,
                    "events": 9,
                    "median_survival": 18.5,
                    "median_ci_lower": 12.0,
                    "median_ci_upper": 24.0,
                    "timeline": [0.0, 10.0, 18.5, 30.0],
                    "survival_function": [1.0, 0.75, 0.5, 0.25],
                    "ci_lower": [1.0, 0.48, 0.22, 0.06],
                    "ci_upper": [1.0, 0.91, 0.75, 0.51],
                    "censored_times": [22.0, 28.0],
                    "at_risk_table": [
                        {"time": 0.0, "at_risk": 12, "events": 0, "censored": 0},
                        {"time": 10.0, "at_risk": 9, "events": 3, "censored": 0},
                    ],
                }
            ],
            "logrank": {"method": "logrank", "statistic": 5.12, "df": 1.0, "p_raw": 0.0236},
            "cox": {"hazard_ratio": 0.48},
        },
        "agreement": {
            "method": "bland_altman",
            "bias": 0.12,
            "sd_diff": 0.45,
            "loa_lower": -0.76,
            "loa_upper": 1.00,
            "bias_ci": [-0.05, 0.29],
            "loa_lower_ci": [-1.05, -0.47],
            "loa_upper_ci": [0.71, 1.29],
            "proportional_bias_slope": 0.02,
            "proportional_bias_p": 0.61,
            "kappa": None,
            "weighting": None,
            "icc_model": None,
            "icc": None,
            "f_statistic": None,
            "df1": None,
            "df2": None,
            "p_raw": None,
            "ci_lower": -0.05,
            "ci_upper": 0.29,
        },
        "provenance": {
            "source_file": "data/cohort.tsv",
            "source_sha256": "a" * 64,
            "generated_by": "analysis/fit_lmm.R",
            "timestamp_utc": "2026-12-03T10:00:00+00:00",
            "external_script": "analysis/fit_lmm.R",
            "notes": "Mixed model fitted in R lme4",
        },
        "warnings": [],
        "extra_custom_field": {"allowed": True},
    }


def test_stats_schema_roundtrip_json_yaml_and_nullable_enums(tmp_path: Path) -> None:
    minimal = _minimal_stats()
    minimal["design"] = {"replicate_structure": None, "domain_context": None}
    validate_stats_result(minimal)

    full = _full_stats()
    validate_stats_result(full)

    json_out = write_stats_result(full, tmp_path / "stats.json")
    yaml_out = write_stats_result(full, tmp_path / "stats.yaml")
    assert load_stats_result(json_out) == full
    assert load_stats_result(yaml_out) == full

    reordered = {key: full[key] for key in reversed(list(full.keys()))}
    h1 = canonical_stats_sha256(full)
    h2 = canonical_stats_sha256(reordered)
    assert h1 == h2
    assert len(h1) == 64

    # Unquoted ISO timestamp in hand-authored YAML must normalize cleanly on load
    unquoted_yaml = tmp_path / "hand_authored.yaml"
    unquoted_yaml.write_text(
        "schema_version: 1\n"
        "analysis_id: yaml_ts_01\n"
        "method: welch_t_test\n"
        "engine:\n"
        "  name: scipy\n"
        "  version: '1.14.0'\n"
        "provenance:\n"
        "  timestamp_utc: 2026-12-03T10:00:00+00:00\n",
        encoding="utf-8",
    )
    loaded_yaml = load_stats_result(unquoted_yaml)
    assert loaded_yaml["provenance"]["timestamp_utc"] == "2026-12-03T10:00:00+00:00"


def test_stats_schema_rejects_invalid_and_non_finite_payloads(tmp_path: Path) -> None:
    assert stats_validation_errors(["not", "a", "dict"])

    for mutator in (
        lambda p: p.pop("analysis_id"),
        lambda p: p.__setitem__("schema_version", 2),
        lambda p: p["engine"].__setitem__("name", "unknown_engine"),
        lambda p: p.__setitem__("comparisons", [{"group1": "A", "group2": "B", "p_raw": 1.5}]),
        lambda p: p.__setitem__("comparisons", [{"group1": "A", "group2": "B", "p_raw": -0.01}]),
        lambda p: p.__setitem__("sample_sizes", {"total_n": 10, "evaluable_n": 12}),
        lambda p: p.__setitem__(
            "comparisons", [{"group1": "A", "group2": "B", "ci_lower": 2.0, "ci_upper": 1.0}]
        ),
        lambda p: p.__setitem__("agreement", {"loa_lower": 5.0, "loa_upper": 1.0}),
        lambda p: p.__setitem__("agreement", {"bias_ci": [0.5, -0.1]}),
        lambda p: p.__setitem__("agreement", {"loa_lower_ci": [-0.2, -0.8]}),
        lambda p: p.__setitem__("agreement", {"loa_upper_ci": [1.8, 0.8]}),
        lambda p: p.__setitem__("descriptives", [{"group": "A", "q1": 10.0, "q3": 5.0}]),
        lambda p: p.__setitem__("descriptives", [{"group": "A", "min": 10.0, "max": 5.0}]),
        lambda p: p.__setitem__("descriptives", [{"group": "A", "events": 6, "total": 5}]),
        lambda p: p.__setitem__("survival", {"groups": [{"group": "A", "n": 5, "events": 6}]}),
        lambda p: p.__setitem__(
            "comparisons", [{"group1": "A", "group2": "B", "statistic": float("nan")}]
        ),
        lambda p: p.__setitem__(
            "omnibus", {"method": "anova", "statistic": float("inf"), "p_raw": 0.05}
        ),
        lambda p: p.__setitem__("extra", (float("nan"), 1.0)),
        lambda p: p.__setitem__("extra", {"nested": (1.0, (float("-inf"),))}),
        lambda p: p.__setitem__("model", {"diagnostics": {float("nan"): 1.0}}),
        lambda p: p.__setitem__("model", {"diagnostics": {float("inf"): 1.0}}),
    ):
        candidate = deepcopy(_minimal_stats())
        mutator(candidate)
        with pytest.raises(StatsValidationError):
            validate_stats_result(candidate)

    tuple_nan_payload = {**_minimal_stats("tup_nan"), "extra": (float("nan"), 1.0)}
    with pytest.raises(StatsValidationError):
        write_stats_result(tuple_nan_payload, tmp_path / "tup_nan.json")

    nan_key_payload = {
        **_minimal_stats("nan_key"),
        "model": {"diagnostics": {float("nan"): 1.0}},
    }
    with pytest.raises(StatsValidationError):
        write_stats_result(nan_key_payload, tmp_path / "nan_key.json")
    with pytest.raises(StatsValidationError):
        canonical_stats_sha256(nan_key_payload)

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(StatsValidationError):
        load_stats_result(bad_json)

    list_json = tmp_path / "list.json"
    list_json.write_text("[1, 2, 3]\n", encoding="utf-8")
    with pytest.raises(StatsValidationError):
        load_stats_result(list_json)


def test_import_external_stats_r_lme4_and_deseq2_json(tmp_path: Path) -> None:
    raw_lmm = {
        "analysis_id": "donor_lmm_01",
        "method": "linear_mixed_model",
        "engine": {"name": "R", "package": "lme4"},
        "model": {
            "model_type": "lmm",
            "formula": "y ~ group + (1 | donor)",
            "converged": True,
            "coefficients": [
                {
                    "term": "groupTreated",
                    "estimate": 1.42,
                    "std_error": 0.31,
                    "p_raw": 0.0002,
                    "ci_lower": 0.81,
                    "ci_upper": 2.03,
                }
            ],
        },
    }
    snapshot = deepcopy(raw_lmm)
    imported = import_external_stats(
        raw_lmm,
        external_script="scripts/fit_lmm.R",
        notes="Imported from lme4::lmer",
    )
    assert raw_lmm == snapshot  # caller dict never mutated
    assert imported["schema_version"] == 1
    assert imported["engine"]["version"] is None
    assert imported["engine"]["package"] == "lme4"
    assert imported["provenance"]["external_script"] == "scripts/fit_lmm.R"
    assert imported["provenance"]["generated_by"] == "scifig.stats.import_external_stats"
    assert imported["provenance"]["timestamp_utc"]

    de_file = tmp_path / "deseq2_summary.json"
    de_payload = {
        "schema_version": 1,
        "analysis_id": "rnaseq_de_01",
        "method": "DESeq2_wald",
        "engine": {"name": "R", "version": "4.4.0", "package": "DESeq2"},
        "sample_sizes": {"total_n": 12, "evaluable_n": 12},
    }
    de_file.write_text(json.dumps(de_payload, indent=2) + "\n", encoding="utf-8")
    imported_disk = import_external_stats(de_file, external_script="scripts/deseq2.R")
    assert imported_disk["provenance"]["source_file"] == str(de_file)
    assert len(imported_disk["provenance"]["source_sha256"]) == 64

    with pytest.raises(StatsValidationError):
        import_external_stats({"engine": {"name": "R"}})

    # Overriding source_file to a different nonexistent path must clear stale source_sha256
    stale_payload = {
        **_minimal_stats("stale_hash_check"),
        "provenance": {
            "source_file": "old.tsv",
            "source_sha256": "a" * 64,
        },
    }
    overridden = import_external_stats(
        stale_payload,
        source_file=tmp_path / "nonexistent_new.tsv",
    )
    assert overridden["provenance"]["source_file"] == str(tmp_path / "nonexistent_new.tsv")
    assert overridden["provenance"]["source_sha256"] is None

    # Same source_file preserves existing hash when file is not on disk
    preserved = import_external_stats(stale_payload, source_file="old.tsv")
    assert preserved["provenance"]["source_sha256"] == "a" * 64

    # Pre-existing provenance.source_file naming a different file must NOT receive input_path's hash
    other_src_file = tmp_path / "deseq2_with_raw_source.json"
    other_src_file.write_text(
        json.dumps(
            {
                **_minimal_stats("ext_prov_check"),
                "provenance": {"source_file": "data/raw_counts.tsv"},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    imp_other = import_external_stats(other_src_file)
    assert imp_other["provenance"]["source_file"] == "data/raw_counts.tsv"
    assert "source_sha256" not in imp_other["provenance"]

    # Pre-existing source_file=None / whitespace populates BOTH source_file and source_sha256
    for blank_source in (None, "   "):
        null_src_file = tmp_path / f"null_src_{'none' if blank_source is None else 'ws'}.json"
        null_src_file.write_text(
            json.dumps(
                {
                    **_minimal_stats("ext_null_src"),
                    "provenance": {"source_file": blank_source, "source_sha256": None},
                }
            )
            + "\n",
            encoding="utf-8",
        )
        expected_sha = hashlib.sha256(null_src_file.read_bytes()).hexdigest()
        imp_null = import_external_stats(null_src_file)
        assert imp_null["provenance"]["source_file"] == str(null_src_file)
        assert imp_null["provenance"]["source_sha256"] == expected_sha

    # Pre-existing source_file matching input_path computes source_sha256 when missing
    same_src_file = tmp_path / "same_src.json"
    same_src_file.write_text(
        json.dumps(
            {
                **_minimal_stats("ext_same_src"),
                "provenance": {"source_file": str(same_src_file)},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    expected_same_sha = hashlib.sha256(same_src_file.read_bytes()).hexdigest()
    imp_same = import_external_stats(same_src_file)
    assert imp_same["provenance"]["source_file"] == str(same_src_file)
    assert imp_same["provenance"]["source_sha256"] == expected_same_sha


def test_lazy_imports_and_optional_dep_error_messages() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys, scifig, scifig.stats; "
                "bad = {'scipy', 'statsmodels', 'lifelines'} & set(sys.modules); "
                "assert not bad, f'Eagerly imported optional deps: {bad}'"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout

    with pytest.raises(ImportError, match=r"pip install -e '\.\[stats\]'"):
        require_stats_dep("__nonexistent_scifig_stats_pkg__")
    with pytest.raises(ImportError, match=r"pip install -e '\.\[survival\]'"):
        require_survival_dep("__nonexistent_scifig_survival_pkg__")


def test_figure_contract_statistics_backward_compat_and_semantic_rules() -> None:
    contract = new_contract(
        "fig_compat",
        purpose="manuscript",
        claim="Baseline empty statistics contract remains valid.",
    )
    assert contract["statistics"] == {}
    validate_contract(contract)
    assert contract_warnings(contract) == ["manuscript contract has no claim.results_question"]

    no_stats = deepcopy(contract)
    no_stats.pop("statistics")
    validate_contract(no_stats)

    populated = deepcopy(contract)
    populated["claim"]["results_question"] = "Does treatment alter signal?"
    populated["statistics"] = {
        "stats_file": "stats/fig1.json",
        "stats_sha256": "b" * 64,
        "experimental_unit": "mouse",
        "paired": False,
        "replicate_structure": "independent",
        "error_bar_type": "CI95",
        "tests_declared": ["welch_t_test"],
        "multiple_testing_correction": "holm",
        "annotation_style": "explicit_p",
        "domain_context": "experimental",
        "normality_gate_used": False,
        "evaluable_denominator_note": "2 samples failed QC",
        "missing_data_handling": "complete_case",
        "alpha": 0.05,
        "custom_extra": "preserved",
    }
    validate_contract(populated)
    assert contract_warnings(populated) == []

    # claim additionalProperties: false MUST remain enforced
    bad_claim = deepcopy(contract)
    bad_claim["claim"]["unexpected"] = "nope"
    with pytest.raises(ContractValidationError):
        validate_contract(bad_claim)

    # Conflicting stats_file and results_file
    conflict = deepcopy(contract)
    conflict["statistics"] = {"stats_file": "a.json", "results_file": "b.json"}
    with pytest.raises(ContractValidationError, match="conflict"):
        validate_contract(conflict)

    # stats_sha256 without file
    orphan_hash = deepcopy(contract)
    orphan_hash["statistics"] = {"stats_sha256": "c" * 64}
    with pytest.raises(ContractValidationError, match="required when statistics.stats_sha256"):
        validate_contract(orphan_hash)

    # Survival / oncology with stars rejected
    for ctx in ("survival", "oncology"):
        bad_stars = deepcopy(contract)
        bad_stars["statistics"] = {"domain_context": ctx, "annotation_style": "stars"}
        with pytest.raises(ContractValidationError, match="not allowed"):
            validate_contract(bad_stars)

    # Whitespace-only stats_file / results_file rejected
    for field in ("stats_file", "results_file"):
        blank_ref = deepcopy(contract)
        blank_ref["statistics"] = {field: "   "}
        with pytest.raises(ContractValidationError, match="whitespace-only"):
            validate_contract(blank_ref)

    # Warnings
    warn_contract = deepcopy(contract)
    warn_contract["claim"]["results_question"] = "Question?"
    warn_contract["qc_level"] = "final"
    warn_contract["provenance"] = {"author": "tester"}
    warn_contract["statistics"] = {
        "results_file": "stats/out.json",
        "normality_gate_used": True,
        "tests_declared": ["welch_t", "mann_whitney"],
    }
    validate_contract(warn_contract)
    warnings = contract_warnings(warn_contract)
    assert any("normality_gate_used" in msg for msg in warnings)
    assert any("multiple_testing_correction" in msg for msg in warnings)
    assert any("stats_sha256" in msg for msg in warnings)

    # Empty / whitespace-only multiple_testing_correction still warns, explicit "none" does not
    for blank_mtc in ("", "   "):
        blank_mtc_contract = deepcopy(populated)
        blank_mtc_contract["statistics"]["tests_declared"] = ["welch_t", "mann_whitney"]
        blank_mtc_contract["statistics"]["multiple_testing_correction"] = blank_mtc
        assert any("multiple_testing_correction" in msg for msg in contract_warnings(blank_mtc_contract))

    explicit_none_mtc = deepcopy(populated)
    explicit_none_mtc["statistics"]["tests_declared"] = ["welch_t", "mann_whitney"]
    explicit_none_mtc["statistics"]["multiple_testing_correction"] = "none"
    assert not any("multiple_testing_correction" in msg for msg in contract_warnings(explicit_none_mtc))


def test_manifest_stats_provenance_audit_packaging_cli_and_eln(tmp_path: Path) -> None:
    env = capture_environment()
    for pkg in ("scipy", "statsmodels", "lifelines"):
        assert pkg in env["packages"]

    data_file = tmp_path / "data.tsv"
    data_file.write_text("group\tvalue\nA\t1\nB\t2\n", encoding="utf-8")
    out_file = tmp_path / "fig.pdf"
    out_file.write_bytes(b"%PDF-1.4\n%stub\n")

    # 1. Backward compatibility when no stats files exist
    plain_contract = new_contract("fig_plain", purpose="manuscript", claim="Plain figure.")
    plain_contract_path = save_contract(plain_contract, tmp_path / "plain_contract.yaml")
    plain_manifest = build_figure_manifest(
        plain_contract_path,
        renderer_id="matplotlib",
        input_files=[data_file],
        output_files=[out_file],
        project_root=tmp_path,
    )
    validate_manifest(plain_manifest)
    assert "statistics" not in plain_manifest

    # 2. Auto-collected contract stats_file + explicit stats_files + deduplication
    stats_a = write_stats_result(_minimal_stats("panel_a"), tmp_path / "panel_a" / "stats.json")
    stats_b = write_stats_result(_minimal_stats("panel_b"), tmp_path / "panel_b" / "stats.json")

    contract = new_contract("fig_stats", purpose="manuscript", claim="Stats-backed figure.")
    contract["statistics"] = {"stats_file": "panel_a/stats.json"}
    contract_path = save_contract(contract, tmp_path / "contract.yaml")

    manifest = build_figure_manifest(
        contract_path,
        renderer_id="matplotlib",
        input_files=[data_file, stats_a],
        output_files=[out_file],
        stats_files=[stats_a, stats_b],
        project_root=tmp_path,
    )
    validate_manifest(manifest)
    input_paths = [rec["path"] for rec in manifest["files"]["inputs"]]
    assert input_paths.count("panel_a/stats.json") == 1
    assert input_paths.count("panel_b/stats.json") == 1
    stats_entries = manifest["statistics"]["files"]
    assert [entry["path"] for entry in stats_entries] == [
        "panel_a/stats.json",
        "panel_b/stats.json",
    ]
    assert audit_figure_manifest(manifest, project_root=tmp_path) == []

    # Packaging with duplicate basenames (panel_a/stats.json & panel_b/stats.json)
    manifest_path = write_manifest(manifest, tmp_path / "manifest.json")
    pkg_dir = package_figure(
        contract_path,
        manifest_path,
        tmp_path / "bundle",
        project_root=tmp_path,
    )
    checksums = json.loads((pkg_dir / "provenance" / "checksums.json").read_text(encoding="utf-8"))
    assert len(checksums["statistics"]) == 2
    copied_rel_paths = [item["file"] for item in checksums["statistics"]]
    assert len(set(copied_rel_paths)) == 2
    for rel in copied_rel_paths:
        assert (pkg_dir / rel).is_file()

    # Reserved-name packaging: stats file named checksums.json must disambiguate to checksums__2.json
    reserved_stats = write_stats_result(_minimal_stats("reserved_chk"), tmp_path / "checksums.json")
    reserved_manifest = build_figure_manifest(
        plain_contract_path,
        renderer_id="matplotlib",
        output_files=[out_file],
        stats_files=[reserved_stats],
        project_root=tmp_path,
    )
    reserved_manifest_path = write_manifest(reserved_manifest, tmp_path / "reserved_manifest.json")
    reserved_pkg = package_figure(
        plain_contract_path,
        reserved_manifest_path,
        tmp_path / "bundle_reserved",
        project_root=tmp_path,
    )
    reserved_checksums = json.loads(
        (reserved_pkg / "provenance" / "checksums.json").read_text(encoding="utf-8")
    )
    assert reserved_checksums["statistics"][0]["file"] == "provenance/checksums__2.json"
    assert (reserved_pkg / "provenance" / "checksums__2.json").is_file()
    assert "outputs" in reserved_checksums

    # ELN provenance export covers hashed stats.json in files.inputs without leaking abs paths
    figset = build_figure_set("set_stats", [contract_path])
    figset_path = write_figure_set(figset, tmp_path / "figure-set.json")
    eln = export_eln_provenance_entries(figset_path, root=tmp_path)
    assert eln["summary"]["verified_figures"] == 1
    assert eln["summary"]["drifted_figures"] == 0
    assert eln["figures"][0]["status"] == "VERIFIED"
    assert str(tmp_path.resolve()) not in json.dumps(eln)
    assert any(item["path"] == "panel_a/stats.json" for item in eln["artifacts"])
    assert any(item["path"] == "panel_b/stats.json" for item in eln["artifacts"])

    # Formatting-only drift -> file hash drift, canonical still matches
    stats_a.write_text(json.dumps(_minimal_stats("panel_a"), separators=(",", ":")), encoding="utf-8")
    drift_fmt = audit_figure_manifest(manifest, project_root=tmp_path)
    assert any("statistics file hash drift" in r for r in drift_fmt)
    assert not any("statistics canonical hash drift" in r for r in drift_fmt)

    # Value drift -> both file & canonical drift
    mutated = _minimal_stats("panel_a")
    mutated["method"] = "mann_whitney_u"
    write_stats_result(mutated, stats_a)
    drift_val = audit_figure_manifest(manifest, project_root=tmp_path)
    assert any("statistics canonical hash drift" in r for r in drift_val)

    # Corrupted invalid stats file -> statistics invalid
    stats_a.write_text("{broken", encoding="utf-8")
    drift_bad = audit_figure_manifest(manifest, project_root=tmp_path)
    assert any("statistics invalid" in r for r in drift_bad)

    # Deleted stats file -> statistics missing
    stats_a.unlink()
    drift_missing = audit_figure_manifest(manifest, project_root=tmp_path)
    assert any("statistics missing" in r for r in drift_missing)

    # CLI scifig manifest --stats
    good_stats = write_stats_result(_minimal_stats("cli_ok"), tmp_path / "cli_stats.json")
    cli_manifest_out = tmp_path / "cli_manifest.json"
    rc = cli_main(
        [
            "manifest",
            str(plain_contract_path),
            "--renderer",
            "matplotlib",
            "--output",
            str(out_file),
            "--stats",
            str(good_stats),
            "--project-root",
            str(tmp_path),
            "--write",
            str(cli_manifest_out),
        ]
    )
    assert rc == 0
    cli_loaded = json.loads(cli_manifest_out.read_text(encoding="utf-8"))
    assert cli_loaded["statistics"]["files"][0]["analysis_id"] == "cli_ok"

    bad_stats = tmp_path / "bad_stats.json"
    bad_stats.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
    rc_bad = cli_main(
        [
            "manifest",
            str(plain_contract_path),
            "--renderer",
            "matplotlib",
            "--output",
            str(out_file),
            "--stats",
            str(bad_stats),
            "--project-root",
            str(tmp_path),
            "--write",
            str(tmp_path / "cli_bad_manifest.json"),
        ]
    )
    assert rc_bad == 2


def test_manifest_audit_flags_null_hashes_and_never_leaks_cwd_stats(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    cwd_trap = tmp_path / "cwd_trap"
    cwd_trap.mkdir()
    write_stats_result(_minimal_stats("trap_from_cwd"), cwd_trap / "missing_stats.json")

    out_file = proj / "fig.pdf"
    out_file.write_bytes(b"%PDF-1.4\n%stub\n")
    contract = new_contract("fig_cwd", purpose="manuscript", claim="No CWD leak.")
    contract["statistics"] = {"stats_file": "missing_stats.json"}
    contract_path = save_contract(contract, proj / "contract.yaml")

    monkeypatch.chdir(cwd_trap)
    manifest = build_figure_manifest(
        contract_path,
        renderer_id="matplotlib",
        output_files=[out_file],
        project_root=proj,
    )
    validate_manifest(manifest)
    stats_rec = manifest["statistics"]["files"][0]
    assert stats_rec["missing"] is True
    assert stats_rec["file_sha256"] is None
    assert stats_rec["canonical_sha256"] is None
    assert stats_rec["analysis_id"] is None

    # If the previously missing file later appears on disk, audit MUST flag both file & canonical drift
    write_stats_result(_minimal_stats("appeared_later"), proj / "missing_stats.json")
    drift_appeared = audit_figure_manifest(manifest, project_root=proj)
    assert any("statistics file hash drift" in r for r in drift_appeared)
    assert any("statistics canonical hash drift" in r for r in drift_appeared)

    # Even if files.inputs is empty and statistics hashes were nulled out, audit MUST flag drift
    tampered = deepcopy(manifest)
    tampered["files"]["inputs"] = []
    tampered["statistics"]["files"][0]["file_sha256"] = None
    tampered["statistics"]["files"][0]["canonical_sha256"] = None
    tampered["statistics"]["files"][0].pop("missing", None)
    validate_manifest(tampered)
    drift_nulled = audit_figure_manifest(tampered, project_root=proj)
    assert any("statistics file hash drift" in r for r in drift_nulled)
    assert any("statistics canonical hash drift" in r for r in drift_nulled)


def test_text_artifacts_empty_fallback_vs_verified_stats(tmp_path: Path) -> None:
    empty_contract = new_contract(
        "fig_text_empty",
        purpose="manuscript",
        claim="Treatment changes marker abundance.",
    )
    empty_path = save_contract(empty_contract, tmp_path / "empty.yaml")
    empty_art = build_text_artifacts(empty_path)
    assert empty_art["needs_scientific_completion"] is True
    assert "must be added from the verified analysis" in empty_art["caption_draft"]
    assert "p =" not in empty_art["caption_draft"]
    assert "Visual appearance is not used to infer values" in empty_art["alt_text_draft"]
    assert "statistics_metadata" not in empty_art

    stats_file = write_stats_result(
        {
            **_minimal_stats("fig_text_verified"),
            "sample_sizes": {"n_per_group": {"Control": 10, "Treated": 12}},
        },
        tmp_path / "verified_stats.json",
    )
    pop_contract = new_contract(
        "fig_text_pop",
        purpose="manuscript",
        claim="Treatment reduces tumor burden.",
    )
    pop_contract["statistics"] = {
        "stats_file": "verified_stats.json",
        "experimental_unit": "mouse",
        "error_bar_type": "CI95",
        "tests_declared": ["welch_t_test"],
        "multiple_testing_correction": "holm",
    }
    pop_path = save_contract(pop_contract, tmp_path / "populated.yaml")
    pop_art = build_text_artifacts(pop_path, stats_path=stats_file)
    assert pop_art["needs_scientific_completion"] is True
    assert "welch_t_test" in pop_art["caption_draft"]
    assert "CI95" in pop_art["caption_draft"]
    assert "Control (n=10), Treated (n=12)" in pop_art["caption_draft"]
    assert "p =" not in pop_art["caption_draft"]
    assert "Visual appearance is not used to infer values" in pop_art["alt_text_draft"]
    assert pop_art["statistics_metadata"]["analysis_id"] == "fig_text_verified"
    assert pop_art["statistics_metadata"]["stats_file"] == str(stats_file)

    # Explicit stats_path override cites the overridden file, not contract.statistics.stats_file
    other_stats = write_stats_result(
        {
            **_minimal_stats("other_02"),
            "sample_sizes": {"total_n": 20, "evaluable_n": 18},
        },
        tmp_path / "other_stats.json",
    )
    override_art = build_text_artifacts(pop_path, stats_path=other_stats)
    assert override_art["statistics_metadata"]["analysis_id"] == "other_02"
    assert override_art["statistics_metadata"]["stats_file"] == str(other_stats)
    assert str(other_stats) in override_art["caption_draft"]
    assert "verified_stats.json" not in override_art["caption_draft"]

    # Corrupt non-UTF-8 binary stats file referenced in contract falls back cleanly
    corrupt_bin = tmp_path / "corrupt_stats.json"
    corrupt_bin.write_bytes(b"\xff\xfe\x00\x01")
    corrupt_contract = new_contract(
        "fig_text_corrupt",
        purpose="manuscript",
        claim="Corrupt stats file fallback.",
    )
    corrupt_contract["statistics"] = {"stats_file": "corrupt_stats.json"}
    corrupt_path = save_contract(corrupt_contract, tmp_path / "corrupt.yaml")
    corrupt_art = build_text_artifacts(corrupt_path)
    assert corrupt_art["needs_scientific_completion"] is True
    assert "analysis_id" not in corrupt_art["statistics_metadata"]
    assert "must be added from the verified analysis" in corrupt_art["caption_draft"]


def test_mixed_type_error_path_sorting_never_raises_type_error(tmp_path: Path) -> None:
    # 1. In-memory stats payload: non-finite float key + string key with sibling schema errors
    in_memory_mixed = {
        **_minimal_stats("mixed_nan_sibling"),
        "sample_sizes": {"n_per_group": {float("nan"): -1, "A": -1}},
    }
    with pytest.raises(StatsValidationError):
        validate_stats_result(in_memory_mixed)

    # 2. YAML-on-disk stats payload: .nan + A with sibling schema errors
    yaml_nan_sibling = tmp_path / "nan_sibling.yaml"
    yaml_nan_sibling.write_text(
        "schema_version: 1\n"
        "analysis_id: yaml_nan_sibling\n"
        "method: welch_t_test\n"
        "engine:\n"
        "  name: scipy\n"
        "  version: '1.18.1'\n"
        "sample_sizes:\n"
        "  n_per_group:\n"
        "    .nan: -1\n"
        "    A: -1\n",
        encoding="utf-8",
    )
    with pytest.raises(StatsValidationError):
        load_stats_result(yaml_nan_sibling)

    # 3. YAML-on-disk contract payload: mixed int + str keys under style.semantic_colors
    bad_contract_yaml = tmp_path / "mixed_keys_contract.yaml"
    bad_contract_yaml.write_text(
        "schema_version: 1\n"
        "figure_id: fig_mixed_keys\n"
        "purpose: manuscript\n"
        "claim:\n"
        "  main: Test mixed key contract errors.\n"
        "style:\n"
        "  semantic_colors:\n"
        "    1: bad\n"
        "    a: bad\n"
        "outputs:\n"
        "  - pdf\n",
        encoding="utf-8",
    )
    with pytest.raises(ContractValidationError):
        load_contract(bad_contract_yaml)

    # 4. Manifest validator with array indices and invalid entries sorts cleanly without TypeError
    bad_manifest = {
        "schema_version": 1,
        "figure_id": "fig_bad_manifest",
        "contract": {"path": "contract.yaml", "sha256": "a" * 64},
        "renderer": {"id": "matplotlib"},
        "files": {
            "inputs": [{"path": "", "sha256": "bad", "bytes": -1} for _ in range(11)],
            "code": [],
            "outputs": [],
        },
        "environment": {},
    }
    with pytest.raises(ValueError, match="Invalid figure manifest") as exc_info:
        validate_manifest(bad_manifest)
    msg = str(exc_info.value)
    assert msg.index("files.inputs.2.") < msg.index("files.inputs.10.")


def test_stats_schema_rejects_all_non_string_dict_keys(tmp_path: Path) -> None:
    # In-memory non-string keys across int, finite float, tuple, bool, None
    non_string_cases = [
        {"sample_sizes": {"n_per_group": {0: 10, "Vehicle": 12}}},
        {"model": {"diagnostics": {1.5: 1.0, "a": 2.0}}},
        {"model": {"diagnostics": {(1, 2): 1.0}}},
        {"model": {"diagnostics": {True: 1.0}}},
        {"model": {"diagnostics": {None: 1.0}}},
        {0: "root_int_key"},
    ]
    for extra in non_string_cases:
        payload = {**_minimal_stats("non_str_key"), **extra}
        with pytest.raises(StatsValidationError, match="non-string dict key"):
            validate_stats_result(payload)
        with pytest.raises(StatsValidationError, match="non-string dict key"):
            canonical_stats_sha256(payload)

    # Tuple key must also be rejected before json serialization in write_stats_result
    tuple_payload = {
        **_minimal_stats("tuple_key"),
        "model": {"diagnostics": {(1, 2): 1.0}},
    }
    with pytest.raises(StatsValidationError, match="non-string dict key"):
        write_stats_result(tuple_payload, tmp_path / "tuple_key.json")
    assert not (tmp_path / "tuple_key.json").exists()

    # Realistic biomedical YAML with unquoted numeric dose key (0: 10, Vehicle: 12)
    dose_yaml = tmp_path / "dose_stats.yaml"
    dose_yaml.write_text(
        "schema_version: 1\n"
        "analysis_id: dose_01\n"
        "method: dunnett\n"
        "engine:\n"
        "  name: scipy\n"
        "sample_sizes:\n"
        "  n_per_group:\n"
        "    0: 10\n"
        "    Vehicle: 12\n",
        encoding="utf-8",
    )
    with pytest.raises(StatsValidationError, match="non-string dict key"):
        load_stats_result(dose_yaml)

    # build_figure_manifest must raise StatsValidationError (never TypeError) on that YAML
    contract = new_contract("fig_dose_bad_key", purpose="manuscript", claim="Dose test.")
    contract_path = save_contract(contract, tmp_path / "dose_contract.yaml")
    out_file = tmp_path / "dose.pdf"
    out_file.write_bytes(b"%PDF-1.4\n%stub\n")
    with pytest.raises(StatsValidationError, match="non-string dict key"):
        build_figure_manifest(
            contract_path,
            renderer_id="matplotlib",
            output_files=[out_file],
            stats_files=[dose_yaml],
            project_root=tmp_path,
        )

    # YAML bool/null keys also rejected cleanly with StatsValidationError
    for yaml_key in ("true", "null"):
        special_yaml = tmp_path / f"special_{yaml_key}.yaml"
        special_yaml.write_text(
            "schema_version: 1\n"
            f"analysis_id: yaml_{yaml_key}\n"
            "method: welch_t_test\n"
            "engine:\n"
            "  name: scipy\n"
            "model:\n"
            "  diagnostics:\n"
            f"    {yaml_key}: 1.0\n",
            encoding="utf-8",
        )
        with pytest.raises(StatsValidationError, match="non-string dict key"):
            load_stats_result(special_yaml)


def test_stats_schema_rejects_non_finite_numpy_and_decimal_without_importing_numpy() -> None:
    # Non-finite values: np.float32, np.float16, Decimal
    value_cases = [
        np.float32("nan"),
        np.float32("inf"),
        np.float32("-inf"),
        np.float16("nan"),
        np.float16("inf"),
        np.float16("-inf"),
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    ]
    for bad_val in value_cases:
        payload = {
            **_minimal_stats("non_finite_val"),
            "model": {"diagnostics": {"x": bad_val}},
        }
        with pytest.raises(StatsValidationError, match="non-finite"):
            validate_stats_result(payload)

    # Non-finite dict keys: np.float32, np.float16, Decimal("Infinity")
    key_cases = [
        np.float32("nan"),
        np.float16("inf"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    ]
    for bad_key in key_cases:
        payload = {
            **_minimal_stats("non_finite_key"),
            "model": {"diagnostics": {bad_key: 1.0}},
        }
        with pytest.raises(StatsValidationError, match="non-finite"):
            validate_stats_result(payload)

    # AST check confirms scifig.stats.schema itself NEVER imports numpy/matplotlib/stats/survival deps
    import scifig.stats.schema as schema_mod

    tree = ast.parse(Path(schema_mod.__file__).read_text(encoding="utf-8"))
    imported_roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_roots.add(node.module.split(".")[0])
    forbidden = {"numpy", "matplotlib", "scipy", "statsmodels", "lifelines"}
    assert not (imported_roots & forbidden), f"Unexpectedly imported in schema.py: {imported_roots & forbidden}"

    # Fresh subprocess confirms importing scifig.stats.schema never imports optional deps
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys, scifig.stats.schema; "
                "bad = {'scipy', 'statsmodels', 'lifelines'} & set(sys.modules); "
                "assert not bad, f'Unexpectedly imported: {bad}'"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
