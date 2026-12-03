"""Tier 4 Scenario 2 — Pharmacology Multi-Compound 4PL Dose-Response IC50 Workflow.

Real-world workflow on `dose_response_data` (`seed=101`: `CompoundX` true IC50=1.5e-6, `CompoundY`
true IC50=3.2e-5, plus `dose == 0.0` vehicle rows in triplicate):
1. Fit 4PL Hill curves via `scifig stats dose-response` and validate via `scifig stats validate`.
   Verify `CompoundX` IC50 in `[1.1e-6, 1.9e-6]`, `|hill_slope| ≈ 1.2` & monotonically decreasing
   curve, `r_squared > 0.95`, finite positive 95% CI `0 < ci_lower < ic50 < ci_upper`; `CompoundY`
   IC50 in `[2.4e-5, 4.0e-5]`, `ic50_X < ic50_Y`; explicit `dose == 0.0` vehicle handling without
   `inf`/`NaN`.
2. Render `dose-response` PDF + SVG under `domain_profile: "biomedical"` consuming `stats_dr.json`;
   verify curves, replicate markers, and IC50 text annotations.
3. Full governance chain: Contract -> `manifest --stats` -> `repro-check` ->
   `audit --contract --strict` -> `text`.
"""

from __future__ import annotations

import json
import math
import re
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
    extract_svg_text,
    first_not_none,
    resolve_cli_flag,
    resolve_optional_cli_flag,
    resolve_stats_method,
    run_scifig_cli,
    sha256_file,
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier4]


def _extract_compound_model(payload: dict[str, Any], compound_name: str) -> dict[str, Any] | None:
    """Locate a compound's fitted model dict inside a grouped or single-curve dose-response payload."""
    target = compound_name.lower()

    # Check common multi-curve containers: models / curves / groups / fits
    for container_key in ("models", "curves", "groups", "fits"):
        container = payload.get(container_key)
        if isinstance(container, dict):
            for k, v in container.items():
                if str(k).lower() == target and isinstance(v, dict):
                    return v
        elif isinstance(container, list):
            for item in container:
                if isinstance(item, dict):
                    lbl = str(
                        first_not_none(item.get("group"), item.get("compound"), item.get("name"), default="")
                    ).lower()
                    if lbl == target:
                        return item.get("model") if isinstance(item.get("model"), dict) else item

    # Nested inside payload["model"]
    model = payload.get("model")
    if isinstance(model, dict):
        for sub_key in ("groups", "curves", "by_group", "compounds"):
            sub = model.get(sub_key)
            if isinstance(sub, dict):
                for k, v in sub.items():
                    if str(k).lower() == target and isinstance(v, dict):
                        return v
            elif isinstance(sub, list):
                for item in sub:
                    if isinstance(item, dict):
                        lbl = str(
                            first_not_none(item.get("group"), item.get("compound"), item.get("name"), default="")
                        ).lower()
                        if lbl == target:
                            return item
        if first_not_none(model.get("ic50"), model.get("ec50")) is not None:
            return model
    return None


def _extract_ic50_ci(model: dict[str, Any]) -> tuple[float, float]:
    """Extract (ci_lower, ci_upper) for IC50/EC50 from model fields or coefficients."""
    # Direct flat fields
    lo = first_not_none(model.get("ic50_ci_lower"), model.get("ec50_ci_lower"), model.get("ci_lower"))
    hi = first_not_none(model.get("ic50_ci_upper"), model.get("ec50_ci_upper"), model.get("ci_upper"))
    if lo is not None and hi is not None:
        return float(lo), float(hi)

    # Tuple/list field
    ci_pair = first_not_none(model.get("ic50_ci"), model.get("ec50_ci"), model.get("ci95"))
    if isinstance(ci_pair, (list, tuple)) and len(ci_pair) == 2:
        return float(ci_pair[0]), float(ci_pair[1])

    # Coefficients array (term == ic50 / ec50 / log10_ic50)
    for coef in model.get("coefficients") or []:
        if not isinstance(coef, dict):
            continue
        term = str(coef.get("term", "")).lower()
        c_lo = coef.get("ci_lower")
        c_hi = coef.get("ci_upper")
        if c_lo is None or c_hi is None:
            continue
        if "log10" in term and ("ic50" in term or "ec50" in term):
            return 10.0 ** float(c_lo), 10.0 ** float(c_hi)
        if "ic50" in term or "ec50" in term:
            return float(c_lo), float(c_hi)

    raise AssertionError(f"Could not locate finite 95% CI for IC50 in dose-response model: {model!r}")


def _assert_vehicle_handling_recorded(payload: dict[str, Any], model: dict[str, Any]) -> None:
    """Assert explicit vehicle (dose == 0.0) handling is documented without inf/NaN."""
    meta_blob = json.dumps(
        {
            "parameters": payload.get("parameters"),
            "diagnostics": model.get("diagnostics"),
            "warnings": payload.get("warnings"),
            "sample_sizes": payload.get("sample_sizes"),
            "vehicle": model.get("vehicle"),
        }
    ).lower()
    assert any(
        tok in meta_blob
        for tok in ("vehicle", "zero", "dose_0", "dose==0", "excluded", "pseudo", "offset", "n_vehicle")
    ), f"Dose-response stats.json must explicitly record vehicle (dose==0.0) handling: {meta_blob}"


def test_scenario2_pharmacology_4pl_dose_response_workflow(
    dose_response_data: dict[str, Any],
    repo_root: Path,
    tmp_path: Path,
) -> None:
    """Scenario 2: Multi-compound 4PL IC50 + vehicle handling -> biomedical plot -> governance."""
    import jsonschema
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.contract import new_contract, save_contract
    from scifig.plots import make_dose_response
    from scifig.resource_loader import resource_json
    from scifig.style import FigureStyle, apply_publication_style
    from scifig.template_plots import render_template

    # ------------------------------------------------------------------
    # Step 1: Fit 4PL Hill curves via CLI + schema validation
    # ------------------------------------------------------------------
    dose_flag = resolve_cli_flag(["stats", "dose-response"], ["--dose", "--dose-col", "--x"], cwd=tmp_path)
    resp_flag = resolve_cli_flag(["stats", "dose-response"], ["--response", "--response-col", "--y"], cwd=tmp_path)
    out_flag = resolve_cli_flag(["stats", "dose-response"], ["--out", "--output"], cwd=tmp_path)
    grp_flag = resolve_optional_cli_flag(["stats", "dose-response"], ["--group", "--group-col", "--compound"], cwd=tmp_path)
    mode_flag = resolve_optional_cli_flag(["stats", "dose-response"], ["--mode", "--metric", "--endpoint"], cwd=tmp_path)
    model_flag = resolve_optional_cli_flag(
        ["stats", "dose-response"],
        ["--model", "--method", "--curve", "--model-type", "--kind"],
        cwd=tmp_path,
    )

    m_4pl = (
        resolve_stats_method("dose-response", ["4pl", "4PL", "hill_4pl"], cwd=tmp_path)
        if model_flag is not None
        else None
    )

    def _build_dr_cmd(tsv_path: Path, out_json: Path, *, include_group: bool) -> list[str]:
        cmd = [
            "stats", "dose-response", str(tsv_path),
            dose_flag, "dose", resp_flag, "response",
            out_flag, str(out_json),
        ]
        if include_group and grp_flag is not None:
            cmd.extend([grp_flag, "compound"])
        if mode_flag is not None:
            cmd.extend([mode_flag, "IC50"])
        if model_flag is not None and m_4pl is not None:
            cmd.extend([model_flag, m_4pl])
        return cmd

    stats_dr_path = tmp_path / "stats_dr.json"
    if grp_flag is not None:
        stats_dr = run_scifig_cli(
            _build_dr_cmd(dose_response_data["tsv"], stats_dr_path, include_group=True),
            cwd=tmp_path,
        ).assert_ok()
        validate_stats_json_payload(stats_dr, repo_root=repo_root)
        val_dr = run_scifig_cli(["stats", "validate", str(stats_dr_path)], cwd=tmp_path).assert_ok()
        assert val_dr.get("valid") is True or val_dr.get("ok") is True

        model_x = _extract_compound_model(stats_dr, "CompoundX")
        model_y = _extract_compound_model(stats_dr, "CompoundY")
        payload_x = stats_dr
        payload_y = stats_dr
        assert model_x is not None and model_y is not None and model_x is not model_y, (
            f"Grouped `scifig stats dose-response {grp_flag} compound` must separate CompoundX and CompoundY "
            f"into distinct fitted models; got payload={stats_dr!r}"
        )
    else:
        stats_x_path = stats_dr_path
        stats_y_path = tmp_path / "stats_dr_y.json"
        payload_x = run_scifig_cli(
            _build_dr_cmd(dose_response_data["per_compound_tsv"]["CompoundX"], stats_x_path, include_group=False),
            cwd=tmp_path,
        ).assert_ok()
        payload_y = run_scifig_cli(
            _build_dr_cmd(dose_response_data["per_compound_tsv"]["CompoundY"], stats_y_path, include_group=False),
            cwd=tmp_path,
        ).assert_ok()
        validate_stats_json_payload(payload_x, repo_root=repo_root)
        validate_stats_json_payload(payload_y, repo_root=repo_root)
        val_x = run_scifig_cli(["stats", "validate", str(stats_x_path)], cwd=tmp_path).assert_ok()
        val_y = run_scifig_cli(["stats", "validate", str(stats_y_path)], cwd=tmp_path).assert_ok()
        assert val_x.get("valid") is True or val_x.get("ok") is True
        assert val_y.get("valid") is True or val_y.get("ok") is True
        stats_dr = payload_x
        model_x = payload_x["model"]
        model_y = payload_y["model"]

    assert model_x is not None and model_y is not None

    # Validate CompoundX oracle recovery
    assert model_x["converged"] is True
    ic50_x_raw = first_not_none(model_x.get("ic50"), model_x.get("ec50"))
    assert ic50_x_raw is not None
    ic50_x = float(ic50_x_raw)
    assert 1.1e-6 <= ic50_x <= 1.9e-6, f"CompoundX IC50 {ic50_x:.3e} outside expected [1.1e-6, 1.9e-6]"
    assert 0.6 <= abs(float(model_x["hill_slope"])) <= 2.0, (
        f"CompoundX |hill_slope| outside expected [0.6, 2.0] around true 1.2, got {model_x['hill_slope']!r}"
    )
    assert float(model_x["r_squared"]) > 0.95
    ci_lo_x, ci_hi_x = _extract_ic50_ci(model_x)
    assert math.isfinite(ci_lo_x) and math.isfinite(ci_hi_x)
    assert 0.0 < ci_lo_x < ic50_x < ci_hi_x, (
        f"Invalid CompoundX IC50 95% CI: [{ci_lo_x:.3e}, {ci_hi_x:.3e}] around {ic50_x:.3e}"
    )
    if model_x.get("log10_ic50") is not None:
        assert float(model_x["log10_ic50"]) == pytest.approx(math.log10(ic50_x), abs=1e-4)

    curve_x = model_x.get("fitted_curve") or []
    assert len(curve_x) >= 10
    assert all(math.isfinite(float(pt["x"])) and math.isfinite(float(pt["y"])) for pt in curve_x)
    curve_x_sorted = sorted(curve_x, key=lambda pt: float(pt["x"]))
    assert float(curve_x_sorted[0]["y"]) > float(curve_x_sorted[-1]["y"]), (
        f"Inhibition curve CompoundX must decrease with dose: start={curve_x_sorted[0]}, end={curve_x_sorted[-1]}"
    )

    # Validate CompoundY oracle recovery & potency ordering
    assert model_y["converged"] is True
    ic50_y_raw = first_not_none(model_y.get("ic50"), model_y.get("ec50"))
    assert ic50_y_raw is not None
    ic50_y = float(ic50_y_raw)
    assert 2.4e-5 <= ic50_y <= 4.0e-5, f"CompoundY IC50 {ic50_y:.3e} outside expected [2.4e-5, 4.0e-5]"
    assert float(model_y["r_squared"]) > 0.95
    assert ic50_x < ic50_y, f"Expected CompoundX ({ic50_x:.3e}) more potent than CompoundY ({ic50_y:.3e})"

    _assert_vehicle_handling_recorded(payload_x, model_x)

    # ------------------------------------------------------------------
    # Step 2: Render biomedical dose-response PDF + SVG consuming stats_dr.json
    # ------------------------------------------------------------------
    apply_publication_style(FigureStyle(font_size=8.5), domain_profile="biomedical")
    fig, ax = plt.subplots(figsize=(5.8, 4.3))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_dose_response,
            ax,
            dose_response_data["tsv"],
            alias_kwargs={
                ("stats", "stats_result", "fit"): stats_dr,
                ("group_col", "group"): "compound",
            },
        )
    assert ax.get_xscale() == "log", f"Dose-response x-axis must be log scale, got {ax.get_xscale()!r}"
    assert len(ax.lines) >= 1, "Expected fitted Hill curve Line2D artist(s)"
    has_markers = any(
        len(c.get_offsets()) > 0 for c in ax.collections if hasattr(c, "get_offsets")
    ) or any(ln.get_marker() not in (None, "", "None") for ln in ax.lines)
    assert has_markers, "Dose-response plot must render replicate data markers"

    for ln in ax.lines:
        xs = np.asarray(ln.get_xdata(), dtype=float)
        ys = np.asarray(ln.get_ydata(), dtype=float)
        assert np.all(np.isfinite(xs)) and np.all(np.isfinite(ys)), "Non-finite curve coordinates!"

    ax_txt = " | ".join(extract_axes_texts(ax))
    assert re.search(r"[ie]c[_{}\s\\a-z]*50", ax_txt, flags=re.IGNORECASE), (
        f"Expected IC50/EC50 text annotation on dose-response axes: {ax_txt!r}"
    )

    out_pdf = tmp_path / "dose_response.pdf"
    out_svg = tmp_path / "dose_response.svg"
    render_template(
        "dose-response",
        dose_response_data["tsv"],
        out_pdf,
        options={"domain_profile": "biomedical", "stats": str(stats_dr_path)},
    )
    render_template(
        "dose-response",
        dose_response_data["tsv"],
        out_svg,
        options={"domain_profile": "biomedical", "stats": str(stats_dr_path)},
    )
    assert_valid_pdf(out_pdf)
    assert_valid_svg(out_svg)
    assert_qc_clean(out_pdf, allow_warnings=True)
    assert_qc_clean(out_svg, allow_warnings=True)

    pdf_txt = extract_pdf_text(out_pdf)
    svg_txt = extract_svg_text(out_svg)
    for fmt, txt in (("PDF", pdf_txt), ("SVG", svg_txt)):
        assert re.search(r"[ie]c[_{}\s\\a-z]*50", txt, flags=re.IGNORECASE), (
            f"Rendered dose-response {fmt} missing IC50 annotation: {txt!r}"
        )

    # ------------------------------------------------------------------
    # Step 3: Full Governance Chain (Contract -> Manifest -> Repro -> Audit -> Text)
    # ------------------------------------------------------------------
    stats_sha = sha256_file(stats_dr_path)
    contract = new_contract(
        "fig_scenario2_dose_response",
        purpose="manuscript",
        claim="CompoundX inhibits target kinase activity ~20-fold more potently than CompoundY.",
    )
    contract["claim"]["results_question"] = (
        "What are the 4PL IC50 potencies of CompoundX and CompoundY across 9 log-spaced concentrations?"
    )
    contract["style"]["domain_profile"] = "biomedical"
    contract["accessibility"] = {
        "color_only_encoding": False,
        "redundant_encodings": ["marker", "linestyle", "direct_label"],
    }
    contract["statistics"] = {
        "stats_file": stats_dr_path.name,
        "stats_sha256": stats_sha,
        "experimental_unit": "assay_well",
        "paired": False,
        "replicate_structure": "independent",
        "error_bar_type": "SD",
        "tests_declared": ["4pl_dose_response"],
        "multiple_testing_correction": None,
        "annotation_style": "none",
        "domain_context": "experimental",
        "normality_gate_used": False,
        "evaluable_denominator_note": "9 log-spaced concentrations x 3 replicates plus dose=0.0 vehicle controls per compound.",
        "missing_data_handling": "Vehicle dose=0.0 handled explicitly without log(0) distortion.",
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
            "--input", str(dose_response_data["tsv"]),
            "--stats", str(stats_dr_path),
            "--output", str(out_pdf),
            "--output", str(out_svg),
            "--project-root", str(tmp_path),
            "--write", str(manifest_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(resource_json("figure-manifest.schema.json")).validate(manifest_payload)
    assert set(manifest_payload["files"].keys()) == {"inputs", "code", "outputs"}
    assert stats_sha in {e["sha256"] for e in manifest_payload["files"]["inputs"]}

    repro = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    ).assert_ok()
    assert repro["ok"] is True and repro["reasons"] == []

    audit_res = run_scifig_cli(
        ["audit", str(out_pdf), str(out_svg), "--contract", str(contract_path), "--strict"],
        cwd=tmp_path,
    ).assert_ok()
    assert audit_res["summary"]["error"] == 0
    assert audit_res["summary"]["warning"] == 0

    text_out = tmp_path / "text_dr.json"
    text_res = run_scifig_cli(["text", str(contract_path), "--out", str(text_out)], cwd=tmp_path).assert_ok()
    assert text_out.exists()
    assert text_res["needs_scientific_completion"] is True
