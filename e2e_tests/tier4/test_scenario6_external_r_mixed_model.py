"""Tier 4 Scenario 6 — External R Mixed-Model (lme4/glmmTMB) stats.json Interoperability Pipeline.

Real-world workflow on `external_r_lmm_stats`:
1. `scifig stats regress ... --method lmm` returns exit `2` with guidance pointing to external
   R/Python `stats.json` import; `scifig stats list-methods` documents mixed-model `stats.json`
   import for autonomous agents.
2. `scifig stats validate stats_r_lmm.json` -> exit `0`.
3. Consume `stats_r_lmm.json` in BOTH:
   - `make_column_scatter` + `add_stat_brackets(ax, r_stats, style="explicit_p", use_adjusted=True)`
     (zero overlap, headroom containment, adjusted Holm p-values rendered from R contrasts).
   - `make_forest_plot` consuming `model.coefficients` (estimates, 95% CIs, explicit p-values).
4. Full governance chain: Contract (`replicate_structure: "clustered"`,
   `experimental_unit: "patient"`) -> `manifest --stats` -> `repro-check` pass -> tamper 1 byte ->
   `repro-check` exit `2` & `audit` exit `2` -> restore -> `audit --strict` exit `0` -> `scifig text`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from e2e_tests.fixtures_data import write_tsv
from e2e_tests.helpers import (
    assert_no_bracket_overlap,
    assert_no_plt_figure_calls,
    assert_no_stray_figures,
    assert_qc_clean,
    assert_valid_pdf,
    assert_valid_svg,
    assert_y_headroom_contains_brackets,
    call_with_supported_kwargs,
    extract_axes_texts,
    extract_pdf_text,
    extract_svg_text,
    resolve_cli_flag,
    run_scifig_cli,
    sha256_file,
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier4]


def test_scenario6_external_r_mixed_model_full_interoperability_pipeline(
    external_r_lmm_stats: dict[str, Any],
    repo_root: Path,
    tmp_path: Path,
) -> None:
    """Scenario 6: R lme4 stats.json import guidance -> scatter+brackets & forest -> tamper governance."""
    import jsonschema
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.contract import new_contract, save_contract
    from scifig.plots import add_stat_brackets, make_column_scatter, make_forest_plot
    from scifig.resource_loader import resource_json
    from scifig.style import FigureStyle, apply_publication_style

    # ------------------------------------------------------------------
    # Step 1: Agent guidance for LMM/GLMM (User Decision #1)
    # ------------------------------------------------------------------
    dummy_lmm_tsv = write_tsv(
        tmp_path / "longitudinal_biomarker.tsv",
        ["patient_id", "treatment", "time", "biomarker"],
        [
            ("PT1", "Placebo", 0, 10.1),
            ("PT1", "Placebo", 4, 10.4),
            ("PT2", "LowDose", 0, 10.0),
            ("PT2", "LowDose", 4, 12.1),
            ("PT3", "HighDose", 0, 10.2),
            ("PT3", "HighDose", 4, 14.3),
        ],
    )
    x_flag = resolve_cli_flag(["stats", "regress"], ["--x", "--x-col", "--predictors", "--covariates"], cwd=tmp_path)
    y_flag = resolve_cli_flag(["stats", "regress"], ["--y", "--y-col", "--response", "--outcome"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "regress"], ["--method", "--model", "--type"], cwd=tmp_path)

    lmm_err = run_scifig_cli(
        [
            "stats", "regress", str(dummy_lmm_tsv),
            x_flag, "time", y_flag, "biomarker", meth_flag, "lmm",
        ],
        cwd=tmp_path,
    )
    lmm_err.assert_error(expected_code=2, error_match=r"stats\.json|external|lme4|glmm|mixed")

    methods_catalog = run_scifig_cli(["stats", "list-methods"], cwd=tmp_path).assert_ok()
    catalog_blob = json.dumps(methods_catalog).lower()
    assert any(tok in catalog_blob for tok in ("lmm", "glmm", "mixed")), (
        f"list-methods must document mixed-model external stats.json import: {catalog_blob[:500]}"
    )
    assert "stats.json" in catalog_blob or "external" in catalog_blob, (
        "list-methods must explicitly guide external stats.json import for mixed models"
    )

    # ------------------------------------------------------------------
    # Step 2: Validate external R lme4 stats.json via CLI & schema
    # ------------------------------------------------------------------
    stats_path = tmp_path / "stats_r_lmm.json"
    orig_bytes = external_r_lmm_stats["path"].read_bytes()
    stats_path.write_bytes(orig_bytes)
    r_stats = json.loads(orig_bytes.decode("utf-8"))

    validate_stats_json_payload(r_stats, repo_root=repo_root)
    val_res = run_scifig_cli(["stats", "validate", str(stats_path)], cwd=tmp_path).assert_ok()
    assert val_res.get("valid") is True or val_res.get("ok") is True

    # ------------------------------------------------------------------
    # Step 3: Consume stats_r_lmm.json in BOTH Column Scatter + Brackets AND Forest Plot
    # ------------------------------------------------------------------
    apply_publication_style(FigureStyle(font_size=8.5), domain_profile="biomedical")
    rng = np.random.default_rng(606)
    grouped_biomarker = {
        "Placebo": rng.normal(10.0, 1.4, size=29).tolist(),
        "LowDose": rng.normal(11.85, 1.4, size=29).tolist(),
        "HighDose": rng.normal(13.92, 1.4, size=29).tolist(),
    }

    # Plot A: Column Scatter + add_stat_brackets (explicit_p, use_adjusted=True -> Holm p-values)
    fig_sc, ax_sc = plt.subplots(figsize=(5.8, 4.6))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_column_scatter,
            ax_sc,
            grouped_biomarker,
            alias_kwargs={("error", "error_bar", "error_bar_type", "uncertainty", "error_type", "summary_error"): "ci95"},
            ylabel="Serum Biomarker (ng/mL)",
            seed=606,
        )
        assert_no_stray_figures(
            add_stat_brackets,
            ax_sc,
            r_stats,
            style="explicit_p",
            domain_context="clinical",
            use_adjusted=True,
        )

    assert_no_bracket_overlap(ax_sc, min_brackets=3)
    assert_y_headroom_contains_brackets(ax_sc)

    sc_texts = " | ".join(extract_axes_texts(ax_sc))
    # Verify Holm-adjusted p-values (0.036, < 0.001, 0.039) rather than raw 0.018
    assert "0.036" in sc_texts, f"Expected Holm-adjusted p=0.036 on bracket: {sc_texts!r}"
    assert "0.039" in sc_texts, f"Expected Holm-adjusted p=0.039 on bracket: {sc_texts!r}"
    assert "0.001" in sc_texts, f"Expected p < 0.001 for HighDose vs Placebo: {sc_texts!r}"
    assert "0.018" not in sc_texts, f"Bracket used raw p=0.018 instead of Holm-adjusted p=0.036: {sc_texts!r}"

    fig_sc.tight_layout()
    scatter_pdf = tmp_path / "lmm_scatter.pdf"
    scatter_svg = tmp_path / "lmm_scatter.svg"
    fig_sc.savefig(scatter_pdf)
    fig_sc.savefig(scatter_svg)
    assert_valid_pdf(scatter_pdf)
    assert_valid_svg(scatter_svg)
    assert_qc_clean(scatter_pdf, allow_warnings=True)
    assert_qc_clean(scatter_svg, allow_warnings=True)
    assert "0.036" in extract_pdf_text(scatter_pdf) and "0.036" in extract_svg_text(scatter_svg)

    # Plot B: Forest Plot consuming r_stats["model"]["coefficients"]
    coefs = r_stats["model"]["coefficients"]
    f_terms = [str(c["term"]) for c in coefs]
    f_est = [float(c["estimate"]) for c in coefs]
    f_lo = [float(c["ci_lower"]) for c in coefs]
    f_hi = [float(c["ci_upper"]) for c in coefs]
    f_p = [float(c["p_adjusted"]) for c in coefs]

    fig_fr, ax_fr = plt.subplots(figsize=(7.0, 3.8))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_forest_plot,
            ax_fr,
            f_terms,
            f_est,
            f_lo,
            f_hi,
            alias_kwargs={("null_value", "null"): 0.0, ("p_values", "pvals", "p_vals"): f_p},
            log_scale=False,
            xlabel="LMM Estimate (95% CI)",
        )
    null_vlines = [
        ln for ln in ax_fr.lines
        if len(ln.get_xdata()) == 2
        and abs(float(ln.get_xdata()[0]) - 0.0) < 1e-6
        and abs(float(ln.get_xdata()[1]) - 0.0) < 1e-6
        and abs(float(ln.get_ydata()[1]) - float(ln.get_ydata()[0])) > 1e-6
    ]
    assert null_vlines, "LMM linear forest plot missing vertical null line at x=0.0"
    fr_texts = " | ".join(extract_axes_texts(ax_fr))
    for term in f_terms:
        assert term in fr_texts, f"Missing R LMM coefficient term {term!r} in forest plot: {fr_texts!r}"
    assert any(tok in fr_texts for tok in ("1.85", "3.92", "0.45"))
    assert re.search(r"0\.036|0\.039|0\.001|p\s*(?:=|<|≤)", fr_texts, flags=re.IGNORECASE), (
        f"R LMM forest plot missing explicit p-value annotations: {fr_texts!r}"
    )

    fig_fr.tight_layout()
    forest_pdf = tmp_path / "lmm_forest.pdf"
    forest_svg = tmp_path / "lmm_forest.svg"
    fig_fr.savefig(forest_pdf)
    fig_fr.savefig(forest_svg)
    assert_valid_pdf(forest_pdf)
    assert_valid_svg(forest_svg)
    assert_qc_clean(forest_pdf, allow_warnings=True)
    assert_qc_clean(forest_svg, allow_warnings=True)

    # ------------------------------------------------------------------
    # Step 4: Full Governance Chain + 1-Byte Tamper Drift + Restore
    # ------------------------------------------------------------------
    orig_sha = sha256_file(stats_path)
    contract = new_contract(
        "fig_scenario6_r_lmm",
        purpose="manuscript",
        claim="HighDose and LowDose significantly increase longitudinal biomarker concentrations in clustered patient LMM.",
    )
    contract["claim"]["results_question"] = (
        "What is the patient-clustered mixed-model treatment effect on serum biomarker?"
    )
    contract["style"]["domain_profile"] = "biomedical"
    contract["accessibility"] = {
        "color_only_encoding": False,
        "redundant_encodings": ["position", "marker", "direct_label"],
    }
    contract["statistics"] = {
        "stats_file": stats_path.name,
        "stats_sha256": orig_sha,
        "experimental_unit": "patient",
        "paired": True,
        "replicate_structure": "clustered",
        "error_bar_type": "CI95",
        "tests_declared": ["linear_mixed_model"],
        "multiple_testing_correction": "holm",
        "annotation_style": "explicit_p",
        "domain_context": "clinical",
        "normality_gate_used": False,
        "evaluable_denominator_note": "87 evaluable of 90 longitudinal observations (29/arm; 3 missing).",
        "missing_data_handling": "REML linear mixed model under MAR; 3 missing visits reported explicitly.",
        "alpha": 0.05,
    }
    contract_path = save_contract(contract, tmp_path / "contract.yaml")
    assert run_scifig_cli(["validate", str(contract_path)], cwd=tmp_path).assert_ok()["valid"] is True

    manifest_path = tmp_path / "manifest.json"
    run_scifig_cli(
        [
            "manifest",
            str(contract_path),
            "--renderer", "matplotlib",
            "--input", str(dummy_lmm_tsv),
            "--stats", str(stats_path),
            "--output", str(scatter_pdf),
            "--output", str(scatter_svg),
            "--output", str(forest_pdf),
            "--output", str(forest_svg),
            "--project-root", str(tmp_path),
            "--write", str(manifest_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(resource_json("figure-manifest.schema.json")).validate(manifest_payload)
    assert set(manifest_payload["files"].keys()) == {"inputs", "code", "outputs"}
    assert orig_sha in {e["sha256"] for e in manifest_payload["files"]["inputs"]}

    repro_ok = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    ).assert_ok()
    assert repro_ok["ok"] is True and repro_ok["reasons"] == []

    # Tamper 1 byte in stats_r_lmm.json -> repro-check exit 2 & audit exit 2 (even without --strict)
    tampered = orig_bytes.replace(b"0.0364", b"0.0365", 1)
    assert tampered != orig_bytes
    stats_path.write_bytes(tampered)

    repro_tampered = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    )
    assert repro_tampered.returncode == 2
    repro_tampered_json = repro_tampered.json_stdout()
    assert repro_tampered_json["ok"] is False
    assert any("stats_r_lmm.json" in str(r) or "hash" in str(r).lower() or "sha" in str(r).lower() for r in repro_tampered_json["reasons"])

    audit_tampered = run_scifig_cli(
        ["audit", str(scatter_pdf), str(scatter_svg), "--contract", str(contract_path)],
        cwd=tmp_path,
    )
    assert audit_tampered.returncode == 2, (
        f"Tampered stats_r_lmm.json MUST fail audit with exit 2 even without --strict; "
        f"got rc={audit_tampered.returncode}\nstdout={audit_tampered.stdout}\nstderr={audit_tampered.stderr}"
    )

    # Restore exact bytes -> repro-check exit 0, audit --strict exit 0, text artifact exit 0
    stats_path.write_bytes(orig_bytes)
    assert sha256_file(stats_path) == orig_sha

    repro_restored = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    ).assert_ok()
    assert repro_restored["ok"] is True and repro_restored["reasons"] == []

    audit_clean = run_scifig_cli(
        [
            "audit",
            str(scatter_pdf),
            str(scatter_svg),
            str(forest_pdf),
            str(forest_svg),
            "--contract",
            str(contract_path),
            "--strict",
        ],
        cwd=tmp_path,
    ).assert_ok()
    assert audit_clean["summary"]["error"] == 0
    assert audit_clean["summary"]["warning"] == 0

    text_out = tmp_path / "text_r_lmm.json"
    text_res = run_scifig_cli(["text", str(contract_path), "--out", str(text_out)], cwd=tmp_path).assert_ok()
    assert text_out.exists()
    assert text_res["needs_scientific_completion"] is True
    assert re.search(r"holm|ci95|95%|patient|mixed|clustered", str(text_res["caption_draft"]), flags=re.IGNORECASE)
