"""Tier 4 Scenario 4 — Clinical Diagnostic Concordance & Agreement Workflow.

Real-world workflow on `agreement_concordance_data` (`seed=303`):
1. Bland-Altman CLI + render PDF/SVG (`bias` within `1.5 ± 0.7`, exact sample mean/SD match,
   `loa_lower ≈ bias - 1.96*sd_diff`, `loa_upper ≈ bias + 1.96*sd_diff`, finite bias & LoA 95% CIs).
2. Cohen's Kappa unweighted, linear, and quadratic against exact analytical oracles
   (`0.75`, `0.8125`, `0.875` within `1e-5`) with valid 95% CI bounds.
3. Explicit Shrout & Fleiss (1979) 6x4 ICC:
   - Missing `--icc-model` exits with code `2` (never silently guesses ICC form).
   - `ICC(2,1) = 0.28976378 ± 1e-4`, `ICC(3,1) = 0.71484071 ± 1e-4`, `F = 11.027248 ± 1e-4`,
     `df1 == 5`, `df2 == 15`, finite 95% CIs.
4. `proportions-ci` for `42/50` vs `28/50` matching exact Wilson 95% CIs
   (`[0.714858, 0.916626]` and `[0.423060, 0.688378]`).
5. Full governance chain: Contract -> `manifest --stats` -> `repro-check` -> `audit --strict` -> `text`.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any

import pytest

from e2e_tests.helpers import (
    assert_no_plt_figure_calls,
    assert_no_stray_figures,
    assert_qc_clean,
    assert_valid_pdf,
    assert_valid_svg,
    call_with_supported_kwargs,
    extract_axes_texts,
    extract_pdf_text,
    first_not_none,
    resolve_cli_flag,
    resolve_optional_cli_flag,
    resolve_stats_method,
    run_scifig_cli,
    sha256_file,
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier4]


def _extract_vertical_errorbar_segments(ax: Any) -> list[dict[str, float]]:
    segments: list[dict[str, float]] = []
    for coll in ax.collections:
        if hasattr(coll, "get_segments"):
            for seg in coll.get_segments():
                if len(seg) != 2:
                    continue
                try:
                    x0, y0 = float(seg[0][0]), float(seg[0][1])
                    x1, y1 = float(seg[1][0]), float(seg[1][1])
                except (TypeError, ValueError, IndexError):
                    continue
                if all(math.isfinite(v) for v in (x0, y0, x1, y1)) and abs(x0 - x1) < 1e-4 and abs(y1 - y0) > 1e-9:
                    y_lo, y_hi = min(y0, y1), max(y0, y1)
                    segments.append({"x": 0.5 * (x0 + x1), "y_low": y_lo, "y_high": y_hi, "span": y_hi - y_lo})
    for ln in ax.lines:
        if ln.get_transform() != ax.transData:
            continue
        xs, ys = ln.get_xdata(), ln.get_ydata()
        if len(xs) != 2 or len(ys) != 2:
            continue
        try:
            x0, x1, y0, y1 = float(xs[0]), float(xs[1]), float(ys[0]), float(ys[1])
        except (TypeError, ValueError):
            continue
        if all(math.isfinite(v) for v in (x0, y0, x1, y1)) and abs(x0 - x1) < 1e-4 and abs(y1 - y0) > 1e-9:
            y_lo, y_hi = min(y0, y1), max(y0, y1)
            segments.append({"x": 0.5 * (x0 + x1), "y_low": y_lo, "y_high": y_hi, "span": y_hi - y_lo})
    return segments


def _resolve_group_x(ax: Any, label: str, fallback_index: int = 0) -> float:
    ax.figure.canvas.draw()
    xticks = [float(t) for t in ax.get_xticks()]
    xlabels = [t.get_text().strip() for t in ax.get_xticklabels()]
    for xt, lbl in zip(xticks, xlabels):
        if label.lower() in lbl.lower():
            return xt
    return xticks[fallback_index] if len(xticks) > fallback_index else float(fallback_index)


def _assert_finite_ci_pair(ci_val: Any, label: str) -> tuple[float, float]:
    if isinstance(ci_val, (list, tuple)) and len(ci_val) == 2:
        lo, hi = float(ci_val[0]), float(ci_val[1])
    elif isinstance(ci_val, dict):
        lo = float(first_not_none(ci_val.get("lower"), ci_val.get("ci_lower")))
        hi = float(first_not_none(ci_val.get("upper"), ci_val.get("ci_upper")))
    else:
        raise AssertionError(f"Expected 2-element 95% CI for {label}, got {ci_val!r}")
    assert math.isfinite(lo) and math.isfinite(hi) and lo < hi, (
        f"Invalid 95% CI [{lo}, {hi}] for {label}"
    )
    return lo, hi


def test_scenario4_clinical_diagnostic_concordance_full_workflow(
    agreement_concordance_data: dict[str, Any],
    repo_root: Path,
    tmp_path: Path,
) -> None:
    """Scenario 4: Bland-Altman, 3-weight Kappa, explicit Shrout & Fleiss ICC, Wilson CI & governance."""
    import jsonschema
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.contract import new_contract, save_contract
    from scifig.plots import make_bland_altman, make_proportions_plot
    from scifig.resource_loader import resource_json
    from scifig.stats import agreement as stats_agreement
    from scifig.stats import descriptive as stats_desc
    from scifig.style import FigureStyle, apply_publication_style
    from scifig.template_plots import render_template

    meth_flag = resolve_cli_flag(["stats", "agreement"], ["--method", "--test"], cwd=tmp_path)
    c1_flag = resolve_cli_flag(["stats", "agreement"], ["--col1", "--x", "--rater1", "--method1"], cwd=tmp_path)
    c2_flag = resolve_cli_flag(["stats", "agreement"], ["--col2", "--y", "--rater2", "--method2"], cwd=tmp_path)
    out_flag = resolve_cli_flag(["stats", "agreement"], ["--out", "--output"], cwd=tmp_path)

    # ------------------------------------------------------------------
    # Step 1: Bland-Altman CLI + analytical verification + PDF/SVG render
    # ------------------------------------------------------------------
    with agreement_concordance_data["bland_altman_tsv"].open("r", encoding="utf-8", newline="") as fh:
        ba_rows = list(csv.DictReader(fh, delimiter="\t"))
    m1_vals = [float(r["method1"]) for r in ba_rows]
    m2_vals = [float(r["method2"]) for r in ba_rows]
    diffs = np.asarray(m1_vals) - np.asarray(m2_vals)
    exact_bias = float(np.mean(diffs))
    exact_sd = float(np.std(diffs, ddof=1))

    m_ba = resolve_stats_method("agreement", ["bland-altman", "bland_altman", "ba"], cwd=tmp_path)
    stats_ba_path = tmp_path / "stats_ba.json"
    res_ba = run_scifig_cli(
        [
            "stats", "agreement", str(agreement_concordance_data["bland_altman_tsv"]),
            meth_flag, m_ba, c1_flag, "method1", c2_flag, "method2",
            out_flag, str(stats_ba_path),
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_ba, repo_root=repo_root)
    val_ba = run_scifig_cli(["stats", "validate", str(stats_ba_path)], cwd=tmp_path).assert_ok()
    assert val_ba.get("valid") is True or val_ba.get("ok") is True

    ag_ba = res_ba["agreement"]
    bias = float(ag_ba["bias"])
    sd_diff = float(ag_ba["sd_diff"])
    loa_lo = float(ag_ba["loa_lower"])
    loa_hi = float(ag_ba["loa_upper"])
    assert abs(abs(bias) - 1.5) <= 0.7, f"Bland-Altman bias {bias} outside 1.5 ± 0.7"
    assert abs(bias) == pytest.approx(abs(exact_bias), abs=1e-4)
    assert sd_diff == pytest.approx(exact_sd, abs=1e-4)
    assert loa_lo == pytest.approx(bias - 1.96 * sd_diff, abs=1e-2)
    assert loa_hi == pytest.approx(bias + 1.96 * sd_diff, abs=1e-2)

    bias_ci = first_not_none(
        ag_ba.get("bias_ci"),
        (ag_ba.get("bias_ci_lower"), ag_ba.get("bias_ci_upper"))
        if ag_ba.get("bias_ci_lower") is not None and ag_ba.get("bias_ci_upper") is not None
        else None,
    )
    loa_lo_ci = first_not_none(
        ag_ba.get("loa_lower_ci"),
        (ag_ba.get("loa_lower_ci_lower"), ag_ba.get("loa_lower_ci_upper"))
        if ag_ba.get("loa_lower_ci_lower") is not None and ag_ba.get("loa_lower_ci_upper") is not None
        else None,
    )
    loa_hi_ci = first_not_none(
        ag_ba.get("loa_upper_ci"),
        (ag_ba.get("loa_upper_ci_lower"), ag_ba.get("loa_upper_ci_upper"))
        if ag_ba.get("loa_upper_ci_lower") is not None and ag_ba.get("loa_upper_ci_upper") is not None
        else None,
    )
    b_lo, b_hi = _assert_finite_ci_pair(bias_ci, "bias_ci")
    assert b_lo < bias < b_hi
    ll_lo, ll_hi = _assert_finite_ci_pair(loa_lo_ci, "loa_lower_ci")
    assert ll_lo < loa_lo < ll_hi
    lh_lo, lh_hi = _assert_finite_ci_pair(loa_hi_ci, "loa_upper_ci")
    assert lh_lo < loa_hi < lh_hi

    apply_publication_style(FigureStyle(font_size=8.5), domain_profile="biomedical")
    fig_ba, ax_ba = plt.subplots(figsize=(5.8, 4.4))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(call_with_supported_kwargs, make_bland_altman, ax_ba, m1_vals, m2_vals)
    ba_pts = np.vstack([c.get_offsets() for c in ax_ba.collections if len(c.get_offsets()) > 0])
    assert len(ba_pts) == 48

    ba_pdf = tmp_path / "bland_altman.pdf"
    ba_svg = tmp_path / "bland_altman.svg"
    render_template(
        "bland-altman",
        agreement_concordance_data["bland_altman_tsv"],
        ba_pdf,
        options={"domain_profile": "biomedical", "stats": str(stats_ba_path)},
    )
    render_template(
        "bland-altman",
        agreement_concordance_data["bland_altman_tsv"],
        ba_svg,
        options={"domain_profile": "biomedical", "stats": str(stats_ba_path)},
    )
    assert_valid_pdf(ba_pdf)
    assert_valid_svg(ba_svg)
    assert_qc_clean(ba_pdf, allow_warnings=True)
    assert_qc_clean(ba_svg, allow_warnings=True)

    # ------------------------------------------------------------------
    # Step 2: Cohen's Kappa (unweighted, linear, quadratic) vs exact oracles
    # ------------------------------------------------------------------
    m_kap = resolve_stats_method("agreement", ["kappa", "cohen-kappa", "cohen_kappa"], cwd=tmp_path)
    w_flag = resolve_optional_cli_flag(
        ["stats", "agreement"],
        ["--weighting", "--weights", "--weight", "--kappa-weights"],
        cwd=tmp_path,
    )
    with agreement_concordance_data["kappa_tsv"].open("r", encoding="utf-8", newline="") as fh:
        kap_rows = list(csv.DictReader(fh, delimiter="\t"))
    r1_vals = [int(r["rater1"]) for r in kap_rows]
    r2_vals = [int(r["rater2"]) for r in kap_rows]

    kappa_oracle = agreement_concordance_data["kappa_oracle"]
    tested_weights: set[str] = set()
    for weight in ("unweighted", "linear", "quadratic"):
        if w_flag is not None or weight == "unweighted":
            out_k = tmp_path / f"stats_kappa_{weight}.json"
            cmd_k = [
                "stats", "agreement", str(agreement_concordance_data["kappa_tsv"]),
                meth_flag, m_kap, c1_flag, "rater1", c2_flag, "rater2",
                out_flag, str(out_k),
            ]
            if w_flag is not None:
                cmd_k.extend([w_flag, weight])
            res_k = run_scifig_cli(cmd_k, cwd=tmp_path).assert_ok()
        else:
            kappa_fn = (
                getattr(stats_agreement, "cohen_kappa", None)
                or getattr(stats_agreement, "kappa", None)
                or getattr(stats_agreement, "compute_kappa", None)
            )
            assert callable(kappa_fn), "Weighted Kappa must be exposed via CLI or scifig.stats.agreement"
            res_k = call_with_supported_kwargs(
                kappa_fn,
                r1_vals,
                r2_vals,
                required_alias_kwargs={("weighting", "weights", "weight"): weight},
            )
        validate_stats_json_payload(res_k, repo_root=repo_root)
        ag_k = res_k["agreement"]
        k_val = float(ag_k["kappa"])
        assert k_val == pytest.approx(kappa_oracle[weight], abs=1e-5), (
            f"Kappa ({weight}): expected exact {kappa_oracle[weight]}, got {k_val}"
        )
        assert ag_k.get("ci_lower") is not None and ag_k.get("ci_upper") is not None
        assert -1.0 <= float(ag_k["ci_lower"]) < k_val < float(ag_k["ci_upper"]) <= 1.0
        tested_weights.add(weight)

    assert tested_weights == {"unweighted", "linear", "quadratic"}

    # ------------------------------------------------------------------
    # Step 3: Explicit Shrout & Fleiss (1979) 6x4 ICC
    # ------------------------------------------------------------------
    m_icc = resolve_stats_method("agreement", ["icc", "intraclass"], cwd=tmp_path)
    icc_model_flag = resolve_cli_flag(["stats", "agreement"], ["--icc-model", "--model"], cwd=tmp_path)
    target_flag = resolve_optional_cli_flag(["stats", "agreement"], ["--target", "--subject", "--target-col"], cwd=tmp_path)
    rater_flag = resolve_optional_cli_flag(["stats", "agreement"], ["--rater", "--rater-col"], cwd=tmp_path)
    score_flag = resolve_optional_cli_flag(["stats", "agreement"], ["--score", "--value", "--value-col", "--rating"], cwd=tmp_path)
    cols_flag = resolve_optional_cli_flag(["stats", "agreement"], ["--cols", "--raters", "--columns"], cwd=tmp_path)

    def _icc_base_cmd() -> list[str]:
        if target_flag and rater_flag and score_flag:
            return [
                "stats", "agreement", str(agreement_concordance_data["icc_long_tsv"]),
                meth_flag, m_icc,
                target_flag, "target", rater_flag, "rater", score_flag, "score",
            ]
        cmd = ["stats", "agreement", str(agreement_concordance_data["icc_wide_tsv"]), meth_flag, m_icc]
        if cols_flag:
            cmd.extend([cols_flag, "R1,R2,R3,R4"])
        return cmd

    # Missing --icc-model MUST exit with code 2 (never silently guesses ICC form)
    missing_model_res = run_scifig_cli(_icc_base_cmd(), cwd=tmp_path)
    missing_model_res.assert_error(expected_code=2)

    icc_oracle = agreement_concordance_data["icc_oracle"]
    for model_name in ("ICC(2,1)", "ICC(3,1)"):
        out_icc = tmp_path / f"stats_{model_name.replace('(', '').replace(')', '').replace(',', '_')}.json"
        res_icc = run_scifig_cli(
            [*_icc_base_cmd(), icc_model_flag, model_name, out_flag, str(out_icc)],
            cwd=tmp_path,
        ).assert_ok()
        validate_stats_json_payload(res_icc, repo_root=repo_root)
        val_icc = run_scifig_cli(["stats", "validate", str(out_icc)], cwd=tmp_path).assert_ok()
        assert val_icc.get("valid") is True or val_icc.get("ok") is True

        ag_i = res_icc["agreement"]
        icc_val = float(ag_i["icc"])
        assert icc_val == pytest.approx(icc_oracle["models"][model_name], abs=1e-4), (
            f"Shrout & Fleiss {model_name}: expected {icc_oracle['models'][model_name]}, got {icc_val}"
        )
        assert float(ag_i["f_statistic"]) == pytest.approx(icc_oracle["f_twoway"], abs=1e-4)
        assert int(round(float(ag_i["df1"]))) == 5
        assert int(round(float(ag_i["df2"]))) == 15
        ci_lo_i = float(ag_i["ci_lower"])
        ci_hi_i = float(ag_i["ci_upper"])
        assert math.isfinite(ci_lo_i) and math.isfinite(ci_hi_i) and ci_lo_i < icc_val < ci_hi_i

    # ------------------------------------------------------------------
    # Step 4: Diagnostic Sensitivity Proportions CI (42/50 vs 28/50)
    # ------------------------------------------------------------------
    prop_fn = (
        getattr(stats_desc, "proportion_ci", None)
        or getattr(stats_desc, "proportions_ci", None)
        or getattr(stats_desc, "wilson_ci", None)
    )
    assert callable(prop_fn), "scifig.stats.descriptive must expose proportion_ci / wilson_ci"
    for grp, oracle in agreement_concordance_data["wilson_oracle"].items():
        res_ci = call_with_supported_kwargs(prop_fn, oracle["events"], oracle["total"], method="wilson")
        if isinstance(res_ci, dict):
            lo = first_not_none(res_ci.get("ci_lower"), res_ci.get("lower"))
            hi = first_not_none(res_ci.get("ci_upper"), res_ci.get("upper"))
        elif isinstance(res_ci, (tuple, list)) and len(res_ci) == 3:
            lo, hi = res_ci[1], res_ci[2]
        elif isinstance(res_ci, (tuple, list)) and len(res_ci) == 2:
            lo, hi = res_ci[0], res_ci[1]
        else:
            raise AssertionError(f"Unexpected proportion_ci return shape: {res_ci!r}")
        assert float(lo) == pytest.approx(oracle["ci95"][0], abs=1e-4), f"{grp} Wilson lower mismatch"
        assert float(hi) == pytest.approx(oracle["ci95"][1], abs=1e-4), f"{grp} Wilson upper mismatch"

    prop_rows = [
        {"group": "MethodA", "events": 42, "total": 50},
        {"group": "MethodB", "events": 28, "total": 50},
    ]
    fig_pr, ax_pr = plt.subplots(figsize=(5.4, 4.3))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_proportions_plot,
            ax_pr,
            prop_rows,
            ci_method="wilson",
        )
    pr_texts = " | ".join(extract_axes_texts(ax_pr))
    assert "42/50" in pr_texts and "28/50" in pr_texts
    segs = _extract_vertical_errorbar_segments(ax_pr)
    for idx, (grp, oracle) in enumerate(agreement_concordance_data["wilson_oracle"].items()):
        gx = _resolve_group_x(ax_pr, grp, fallback_index=idx)
        matching = [s for s in segs if abs(s["x"] - gx) < 0.35 and s["y_low"] < oracle["p"] < s["y_high"]]
        assert matching, f"Missing Wilson CI errorbar for {grp} at x={gx}"
        best = max(matching, key=lambda s: s["span"])
        assert best["y_low"] == pytest.approx(oracle["ci95"][0], abs=1e-3)
        assert best["y_high"] == pytest.approx(oracle["ci95"][1], abs=1e-3)

    pr_pdf = tmp_path / "diag_proportions.pdf"
    pr_svg = tmp_path / "diag_proportions.svg"
    render_template("proportions-ci", agreement_concordance_data["proportions_tsv"], pr_pdf, options={"ci_method": "wilson", "domain_profile": "biomedical"})
    render_template("proportions-ci", agreement_concordance_data["proportions_tsv"], pr_svg, options={"ci_method": "wilson", "domain_profile": "biomedical"})
    assert_valid_pdf(pr_pdf)
    assert_valid_svg(pr_svg)
    assert_qc_clean(pr_pdf, allow_warnings=True)
    assert_qc_clean(pr_svg, allow_warnings=True)
    assert "42/50" in extract_pdf_text(pr_pdf) and "28/50" in extract_pdf_text(pr_pdf)

    # ------------------------------------------------------------------
    # Step 5: Full Governance Chain (Contract -> Manifest -> Repro -> Audit -> Text)
    # ------------------------------------------------------------------
    ba_sha = sha256_file(stats_ba_path)
    contract = new_contract(
        "fig_scenario4_clinical_concordance",
        purpose="manuscript",
        claim="New diagnostic assay demonstrates high agreement (Bland-Altman, Kappa, ICC) and superior sensitivity.",
    )
    contract["claim"]["results_question"] = (
        "How closely does the candidate assay agree with the clinical reference standard?"
    )
    contract["style"]["domain_profile"] = "biomedical"
    contract["accessibility"] = {
        "color_only_encoding": False,
        "redundant_encodings": ["position", "linestyle", "direct_label"],
    }
    contract["statistics"] = {
        "stats_file": stats_ba_path.name,
        "stats_sha256": ba_sha,
        "experimental_unit": "subject",
        "paired": True,
        "replicate_structure": "repeated_measures",
        "error_bar_type": "CI95",
        "tests_declared": ["bland_altman"],
        "multiple_testing_correction": None,
        "annotation_style": "explicit_p",
        "domain_context": "clinical",
        "normality_gate_used": False,
        "evaluable_denominator_note": "N=48 paired Bland-Altman subjects, N=60 ordinal Kappa cases, 6x4 ICC targets x raters, n=50/method.",
        "missing_data_handling": "Complete diagnostic pairings; zero missing.",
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
            "--input", str(agreement_concordance_data["bland_altman_tsv"]),
            "--stats", str(stats_ba_path),
            "--output", str(ba_pdf),
            "--output", str(ba_svg),
            "--project-root", str(tmp_path),
            "--write", str(manifest_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(resource_json("figure-manifest.schema.json")).validate(manifest_payload)
    assert set(manifest_payload["files"].keys()) == {"inputs", "code", "outputs"}
    assert ba_sha in {e["sha256"] for e in manifest_payload["files"]["inputs"]}

    repro = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    ).assert_ok()
    assert repro["ok"] is True and repro["reasons"] == []

    audit_res = run_scifig_cli(
        ["audit", str(ba_pdf), str(ba_svg), "--contract", str(contract_path), "--strict"],
        cwd=tmp_path,
    ).assert_ok()
    assert audit_res["summary"]["error"] == 0
    assert audit_res["summary"]["warning"] == 0

    text_out = tmp_path / "text_concordance.json"
    text_res = run_scifig_cli(["text", str(contract_path), "--out", str(text_out)], cwd=tmp_path).assert_ok()
    assert text_out.exists()
    assert text_res["needs_scientific_completion"] is True
