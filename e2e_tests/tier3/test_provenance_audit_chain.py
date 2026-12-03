"""Tier 3 E2E Pairwise Matrix — End-to-End Provenance, Manifest, Audit, Text & Packaging Chain."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from e2e_tests.fixtures_data import (
    ORACLE_O2_INDEPENDENT,
    build_external_r_lmm_stats,
    write_json,
    write_tsv,
)
from e2e_tests.helpers import (
    assert_valid_pdf,
    assert_valid_svg,
    first_not_none,
    resolve_cli_flag,
    resolve_stats_method,
    run_scifig_cli,
    sha256_file,
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier3]


def _all_audit_findings(report: dict) -> list[dict]:
    """Collect all findings across top-level and nested sections of a `scifig audit` report."""
    collected: list[dict] = []
    for item in report.get("reports") or []:
        if isinstance(item, dict):
            collected.extend(item.get("findings") or [])
    for key in (
        "findings",
        "statistics_contract",
        "contract_statistics",
        "statistics",
        "contract_accessibility",
        "journal_compliance",
        "color_accessibility",
        "alignment",
    ):
        section = report.get(key)
        if isinstance(section, list):
            collected.extend(f for f in section if isinstance(f, dict))
        elif isinstance(section, dict) and isinstance(section.get("findings"), list):
            collected.extend(f for f in section["findings"] if isinstance(f, dict))
    return collected


def test_full_provenance_chain_clean_pass_and_tamper_drift_failure(
    repo_root: Path, tmp_path: Path
) -> None:
    """9-step chain: stats CLI -> contract -> render -> manifest -> repro -> audit --strict -> text -> package -> tamper."""
    import jsonschema

    from scifig.contract import new_contract, save_contract
    from scifig.render_spec import save_render_spec

    # Step 1: Run `scifig stats compare` -> stats.json + SHA-256
    o2 = ORACLE_O2_INDEPENDENT
    data_tsv = write_tsv(
        tmp_path / "data.tsv",
        ["group", "value"],
        [("Control", v) for v in o2["group_a"]] + [("Treatment", v) for v in o2["group_b"]],
    )
    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    m_welch = resolve_stats_method("compare", ["welch", "welch_t", "welch-t"], cwd=tmp_path)

    stats_path = tmp_path / "stats.json"
    stats_payload = run_scifig_cli(
        [
            "stats",
            "compare",
            str(data_tsv),
            grp_flag,
            "group",
            val_flag,
            "value",
            meth_flag,
            m_welch,
            "--out",
            str(stats_path),
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(stats_payload, repo_root=repo_root)
    stats_hash = sha256_file(stats_path)

    # Step 2: Create Figure Contract with complete statistics block & validate via CLI
    contract = new_contract(
        "fig_prov_chain_01",
        purpose="manuscript",
        claim="Treatment significantly increases biomarker readout relative to Control.",
        figure_type="column-scatter",
        outputs=["pdf", "svg"],
    )
    contract["claim"]["results_question"] = "Does treatment increase biomarker readout relative to Control?"
    contract["renderer"]["selected"] = "matplotlib"
    contract["statistics"] = {
        "stats_file": "stats.json",
        "stats_sha256": stats_hash,
        "experimental_unit": "mouse",
        "paired": False,
        "replicate_structure": "independent",
        "error_bar_type": "CI95",
        "tests_declared": ["welch_t"],
        "multiple_testing_correction": None,
        "annotation_style": "explicit_p",
        "domain_context": "experimental",
        "normality_gate_used": False,
    }
    contract_path = save_contract(contract, tmp_path / "contract.yaml")
    val_out = run_scifig_cli(["validate", str(contract_path)], cwd=tmp_path).assert_ok()
    assert val_out["valid"] is True

    # Step 3: Render PDF + SVG via `scifig render --contract contract.yaml --execute`
    fig_pdf = tmp_path / "fig.pdf"
    fig_svg = tmp_path / "fig.svg"
    for suffix, out_file in (("pdf", fig_pdf), ("svg", fig_svg)):
        spec = {
            "schema_version": 1,
            "renderer_id": "matplotlib",
            "figure_type": "column-scatter",
            "inputs": {"data": str(data_tsv)},
            "output": {"path": str(out_file), "dpi": 300},
            "options": {
                "template_id": "column-scatter",
                "stats": str(stats_path),
                "annotation_style": "explicit_p",
            },
        }
        spec_path = save_render_spec(spec, tmp_path / f"render_{suffix}.yaml")
        run_scifig_cli(
            [
                "render",
                str(spec_path),
                "--contract",
                str(contract_path),
                "--out-dir",
                str(tmp_path / f"plan_{suffix}"),
                "--execute",
                "--cwd",
                str(tmp_path),
            ],
            cwd=tmp_path,
        ).assert_ok()
    assert_valid_pdf(fig_pdf)
    assert_valid_svg(fig_svg)

    # Step 4: Build manifest with --stats -> validate schema, files.inputs hash, top-level statistics, env
    manifest_path = tmp_path / "manifest.json"
    run_scifig_cli(
        [
            "manifest",
            str(contract_path),
            "--renderer",
            "matplotlib",
            "--input",
            str(data_tsv),
            "--stats",
            str(stats_path),
            "--output",
            str(fig_pdf),
            "--output",
            str(fig_svg),
            "--project-root",
            str(tmp_path),
            "--write",
            str(manifest_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_schema = json.loads(
        (repo_root / "schemas" / "figure-manifest.schema.json").read_text(encoding="utf-8")
    )
    schema_errors = list(jsonschema.Draft202012Validator(manifest_schema).iter_errors(manifest))
    assert not schema_errors, f"manifest.json failed schema validation: {schema_errors!r}"

    # files has additionalProperties: false -> strictly {inputs, code, outputs}
    assert set(manifest["files"].keys()) == {"inputs", "code", "outputs"}
    stats_input_matches = [
        rec for rec in manifest["files"]["inputs"] if rec.get("sha256") == stats_hash
    ]
    assert stats_input_matches, (
        f"stats.json SHA-256 {stats_hash} missing from manifest.files.inputs: {manifest['files']['inputs']!r}"
    )

    # Top-level statistics metadata block must record path, sha256, analysis_id, method
    stats_meta = manifest.get("statistics")
    assert isinstance(stats_meta, dict) and stats_meta, (
        f"Expected populated top-level 'statistics' metadata block in manifest.json: {manifest!r}"
    )
    stats_records = stats_meta.get("files") if isinstance(stats_meta.get("files"), list) else [stats_meta]
    assert len(stats_records) >= 1
    rec0 = stats_records[0]
    rec_sha = first_not_none(rec0.get("file_sha256"), rec0.get("sha256"))
    assert rec_sha == stats_hash, f"Manifest statistics record hash mismatch: {rec0!r}"
    assert rec0.get("analysis_id") == stats_payload["analysis_id"]
    assert isinstance(rec0.get("method"), str) and rec0["method"].strip()
    assert isinstance(rec0.get("path"), str) and "stats.json" in rec0["path"]

    # Environment packages capture scipy, statsmodels, lifelines with non-null versions in .venv
    env_pkgs = (manifest.get("environment") or {}).get("packages") or {}
    checked_env_pkgs = 0
    for pkg_name in ("scipy", "statsmodels", "lifelines"):
        assert pkg_name in env_pkgs, f"Manifest environment missing package key {pkg_name!r}: {env_pkgs!r}"
        assert isinstance(env_pkgs[pkg_name], str) and env_pkgs[pkg_name].strip(), (
            f"Expected non-null version for {pkg_name!r} in test venv: {env_pkgs!r}"
        )
        checked_env_pkgs += 1
    assert checked_env_pkgs == 3

    # Step 5: repro-check passes cleanly
    repro_ok = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    ).assert_ok()
    assert repro_ok == {"ok": True, "reasons": []}

    # Step 6: audit --contract --strict passes cleanly (exit 0)
    audit_ok = run_scifig_cli(
        [
            "audit",
            str(fig_pdf),
            str(fig_svg),
            "--contract",
            str(contract_path),
            "--strict",
        ],
        cwd=tmp_path,
    ).assert_ok()
    assert not [
        f for f in _all_audit_findings(audit_ok) if f.get("severity") in ("error", "warning")
    ], f"Clean provenance chain produced unexpected audit findings: {audit_ok!r}"

    # Step 7: `scifig text contract.yaml --out text-artifacts.json`
    text_out_path = tmp_path / "text-artifacts.json"
    text_res = run_scifig_cli(
        ["text", str(contract_path), "--out", str(text_out_path)],
        cwd=tmp_path,
    ).assert_ok()
    assert text_out_path.is_file()
    assert text_res["needs_scientific_completion"] is True
    cap_lower = text_res["caption_draft"].lower()
    assert any(tok in cap_lower for tok in ("ci95", "95%", "welch", "mouse")), (
        f"Caption draft did not surface verified statistical metadata: {text_res['caption_draft']!r}"
    )
    # Must never fabricate unlisted numeric p-values
    assert "p = 0.0" not in cap_lower

    # Step 8: `scifig package` creates bundle with stats.json and checksums
    bundle_dir = tmp_path / "bundle"
    run_scifig_cli(
        [
            "package",
            str(contract_path),
            str(manifest_path),
            "--out",
            str(bundle_dir),
            "--project-root",
            str(tmp_path),
        ],
        cwd=tmp_path,
    ).assert_ok()
    assert (bundle_dir / "manifest.json").is_file()
    assert (bundle_dir / "provenance" / "checksums.json").is_file()
    assert (bundle_dir / "outputs" / "fig.pdf").is_file()
    assert (bundle_dir / "outputs" / "fig.svg").is_file()
    bundled_stats = list(bundle_dir.rglob("stats.json"))
    assert bundled_stats, (
        f"Expected stats.json inside packaged bundle {bundle_dir}; "
        f"files={[str(p.relative_to(bundle_dir)) for p in bundle_dir.rglob('*') if p.is_file()]}"
    )
    assert sha256_file(bundled_stats[0]) == stats_hash

    # Step 9: Tamper 1 logical field in stats.json (valid JSON, altered SHA-256)
    tampered = json.loads(stats_path.read_text(encoding="utf-8"))
    tampered["analysis_id"] = str(tampered["analysis_id"]) + "_tampered"
    write_json(stats_path, tampered)
    assert sha256_file(stats_path) != stats_hash

    # repro-check MUST fail with exit 2 and cite hash drift on stats.json
    repro_drift = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    )
    assert repro_drift.returncode == 2
    drift_payload = repro_drift.json_stdout()
    assert drift_payload["ok"] is False
    reasons_joined = " | ".join(drift_payload["reasons"]).lower()
    assert "stats.json" in reasons_joined and ("drift" in reasons_joined or "hash" in reasons_joined), (
        f"Expected hash drift reason mentioning stats.json, got {drift_payload['reasons']!r}"
    )

    # `scifig audit` MUST fail with exit 2 and severity='error' EVEN WITHOUT `--strict`
    audit_drift = run_scifig_cli(
        ["audit", str(fig_pdf), "--contract", str(contract_path)],
        cwd=tmp_path,
    )
    assert audit_drift.returncode == 2, (
        f"Tampered stats_sha256 must fail `scifig audit` with exit 2 even without --strict; "
        f"got rc={audit_drift.returncode}, stdout={audit_drift.stdout!r}, stderr={audit_drift.stderr!r}"
    )
    drift_audit_payload = audit_drift.json_stdout()
    error_findings = [f for f in _all_audit_findings(drift_audit_payload) if f.get("severity") == "error"]
    assert error_findings, (
        f"Expected at least one severity='error' finding for stats_sha256 drift: {drift_audit_payload!r}"
    )
    err_text = json.dumps(error_findings).lower()
    assert any(tok in err_text for tok in ("sha256", "hash", "drift", "mismatch")), (
        f"Error finding did not identify stats_sha256 drift: {error_findings!r}"
    )


@pytest.mark.parametrize(
    "violation_case",
    [
        "normality_gate_used",
        "missing_error_bar_type",
        "survival_with_stars",
        "multitest_missing_p_adjusted",
        "malformed_stats_file",
    ],
)
def test_audit_statistics_contract_advisory_vs_strict_matrix(
    tmp_path: Path, violation_case: str
) -> None:
    """Parametrized matrix verifying advisory vs --strict vs hard-error semantics across 5 violations."""
    import yaml

    from scifig.contract import (
        ContractValidationError,
        new_contract,
        save_contract,
        validate_contract,
    )
    from scifig.qc import audit_statistics_contract

    r_lmm = build_external_r_lmm_stats(tmp_path)
    stats_path = r_lmm["path"]
    stats_hash = sha256_file(stats_path)

    contract = new_contract(
        f"fig_audit_{violation_case}",
        purpose="manuscript",
        claim="Statistical integrity audit matrix test case.",
        figure_type="column-scatter",
        outputs=["pdf"],
    )
    contract["claim"]["results_question"] = "Does the contract satisfy statistical reporting integrity rules?"
    contract["statistics"] = {
        "stats_file": stats_path.name,
        "stats_sha256": stats_hash,
        "experimental_unit": "patient",
        "paired": True,
        "replicate_structure": "clustered",
        "error_bar_type": "CI95",
        "tests_declared": ["linear_mixed_model"],
        "multiple_testing_correction": "holm",
        "annotation_style": "explicit_p",
        "domain_context": "clinical",
        "normality_gate_used": False,
    }

    if violation_case == "normality_gate_used":
        contract["statistics"]["normality_gate_used"] = True
    elif violation_case == "missing_error_bar_type":
        contract["statistics"].pop("error_bar_type", None)
    elif violation_case == "survival_with_stars":
        contract["statistics"]["domain_context"] = "survival"
        contract["statistics"]["annotation_style"] = "stars"
    elif violation_case == "multitest_missing_p_adjusted":
        unadj_payload = json.loads(json.dumps(r_lmm["payload"]))
        for comp in unadj_payload["comparisons"]:
            comp.pop("p_adjusted", None)
        unadj_path = write_json(tmp_path / "stats_unadjusted.json", unadj_payload)
        contract["statistics"]["stats_file"] = unadj_path.name
        contract["statistics"]["stats_sha256"] = sha256_file(unadj_path)
        contract["statistics"]["multiple_testing_correction"] = "holm"
    elif violation_case == "malformed_stats_file":
        corrupt_path = tmp_path / "corrupt_stats.json"
        corrupt_path.write_text("{not valid json!!!", encoding="utf-8")
        contract["statistics"]["stats_file"] = corrupt_path.name
        contract["statistics"]["stats_sha256"] = sha256_file(corrupt_path)
    else:
        raise AssertionError(f"Unknown violation_case: {violation_case}")

    if violation_case == "survival_with_stars":
        with pytest.raises(ContractValidationError):
            validate_contract(contract)
        contract_path = tmp_path / "contract.yaml"
        contract_path.write_text(
            yaml.safe_dump(contract, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
    else:
        contract_path = save_contract(contract, tmp_path / "contract.yaml")

    # Direct Python QC API check
    direct_report = audit_statistics_contract(contract, project_root=tmp_path)
    assert isinstance(direct_report, dict) and isinstance(direct_report.get("findings"), list)
    direct_findings = direct_report["findings"]

    # CLI check (both default advisory and --strict)
    res_default = run_scifig_cli(["audit", "--contract", str(contract_path)], cwd=tmp_path)
    res_strict = run_scifig_cli(["audit", "--contract", str(contract_path), "--strict"], cwd=tmp_path)

    if violation_case in ("normality_gate_used", "missing_error_bar_type"):
        assert any(f.get("severity") == "warning" for f in direct_findings), (
            f"Expected warning finding for {violation_case!r}, got {direct_findings!r}"
        )
        assert res_default.returncode == 0, (
            f"{violation_case!r} should be advisory (exit 0) without --strict; got rc={res_default.returncode}"
        )
        assert res_strict.returncode == 2, (
            f"{violation_case!r} must fail (exit 2) under --strict; got rc={res_strict.returncode}"
        )
    elif violation_case == "survival_with_stars":
        assert any(f.get("severity") in ("warning", "error") for f in direct_findings), (
            f"Expected warning or error finding for {violation_case!r}, got {direct_findings!r}"
        )
        assert res_default.returncode == 2, (
            f"survival_with_stars must be rejected with exit 2 even without --strict; got rc={res_default.returncode}"
        )
        assert res_strict.returncode == 2, (
            f"survival_with_stars must fail (exit 2) under --strict; got rc={res_strict.returncode}"
        )
    elif violation_case == "multitest_missing_p_adjusted":
        assert any(f.get("severity") in ("warning", "error") for f in direct_findings), (
            f"Expected warning or error finding for {violation_case!r}, got {direct_findings!r}"
        )
        assert res_strict.returncode == 2, (
            f"{violation_case!r} must fail (exit 2) under --strict; got rc={res_strict.returncode}"
        )
        # If flagged as error, default mode must also exit 2; if warning, default exits 0
        has_error = any(f.get("severity") == "error" for f in direct_findings)
        expected_default_rc = 2 if has_error else 0
        assert res_default.returncode == expected_default_rc
    elif violation_case == "malformed_stats_file":
        assert any(f.get("severity") == "error" for f in direct_findings), (
            f"Malformed stats_file must emit severity='error', got {direct_findings!r}"
        )
        assert res_default.returncode == 2, (
            f"Malformed stats_file must fail (exit 2) even WITHOUT --strict; got rc={res_default.returncode}"
        )
        assert res_strict.returncode == 2


def test_manifest_auto_discovers_stats_file_from_contract(tmp_path: Path) -> None:
    """`scifig manifest` without `--stats` auto-hashes `contract.statistics.stats_file` into files.inputs."""
    from scifig.contract import new_contract, save_contract

    r_lmm = build_external_r_lmm_stats(tmp_path)
    stats_path = r_lmm["path"]
    stats_hash = sha256_file(stats_path)

    data_tsv = write_tsv(tmp_path / "data.tsv", ["group", "value"], [("A", 1.0), ("B", 2.0)])
    fig_pdf = tmp_path / "fig.pdf"
    fig_pdf.write_bytes(b"%PDF-1.4\n%auto-discover-stub\n%%EOF\n")

    contract = new_contract(
        "fig_auto_stats_manifest",
        purpose="manuscript",
        claim="Manifest auto-discovers contract.statistics.stats_file without explicit --stats flag.",
    )
    contract["statistics"] = {
        "stats_file": stats_path.name,
        "stats_sha256": stats_hash,
    }
    contract_path = save_contract(contract, tmp_path / "contract.yaml")
    manifest_path = tmp_path / "manifest.json"

    # Deliberately omit `--stats` flag!
    run_scifig_cli(
        [
            "manifest",
            str(contract_path),
            "--renderer",
            "matplotlib",
            "--input",
            str(data_tsv),
            "--output",
            str(fig_pdf),
            "--project-root",
            str(tmp_path),
            "--write",
            str(manifest_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert set(manifest["files"].keys()) == {"inputs", "code", "outputs"}
    input_hashes = {rec.get("sha256") for rec in manifest["files"]["inputs"]}
    assert stats_hash in input_hashes, (
        f"Auto-discovered stats.json hash {stats_hash} missing from files.inputs: {manifest['files']['inputs']!r}"
    )

    repro_ok = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    ).assert_ok()
    assert repro_ok == {"ok": True, "reasons": []}

    # Tampering auto-discovered stats.json must trigger repro-check failure (exit 2)
    tampered = json.loads(stats_path.read_text(encoding="utf-8"))
    tampered["analysis_id"] = "tampered_auto"
    write_json(stats_path, tampered)
    repro_fail = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    )
    assert repro_fail.returncode == 2
    assert repro_fail.json_stdout()["ok"] is False
