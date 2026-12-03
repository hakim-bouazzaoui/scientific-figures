"""Tier 4 Scenario 1 — Experimental Biology SuperPlot + Biological-Unit ANOVA/Tukey + Governance.

Real-world workflow on `superplot_data` (`seed=42`: 3 groups x 4 biological replicates x 15 technical
cells/rep = 180 rows):
1. Biological-replicate-level one-way ANOVA + Tukey HSD (`n=4`/group, `df_denom == 9`, explicitly
   rejecting pseudoreplicated technical-cell `df_denom == 177` / `n == 60`), validated via
   `scifig stats validate` and verified against an independent closed-form ANOVA F-statistic oracle.
2. Two SuperPlot variants under `style.domain_profile: "biomedical"`:
   - Variant A (Nature/NEJM default `explicit_p`): explicit `p =`/`p <` and explicit uncertainty
     metric (`SD` / `95% CI`) in rendered PDF + SVG text.
   - Variant B (Experimental biology opt-in `stars`): star labels with `assert_no_bracket_overlap`
     and `assert_y_headroom_contains_brackets`.
3. Full governance chain: Figure Contract (`replicate_structure: "biological_and_technical"`,
   `error_bar_type: "SD"`, `stats_file`, `stats_sha256`) -> `scifig manifest --stats` ->
   `scifig repro-check` -> `scifig audit --contract --strict` -> `scifig text`.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import pytest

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
    find_comparison,
    first_not_none,
    resolve_cli_flag,
    resolve_optional_cli_flag,
    resolve_stats_method,
    run_scifig_cli,
    sha256_file,
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier4]


def _closed_form_oneway_anova(groups: dict[str, list[float]]) -> tuple[float, int, int]:
    """Compute exact closed-form one-way ANOVA (F, df_between, df_within) without SciPy."""
    k = len(groups)
    all_vals = [v for vals in groups.values() for v in vals]
    n_total = len(all_vals)
    grand_mean = sum(all_vals) / n_total
    ss_between = sum(
        len(vals) * ((sum(vals) / len(vals)) - grand_mean) ** 2 for vals in groups.values()
    )
    ss_within = sum(
        (v - (sum(vals) / len(vals))) ** 2 for vals in groups.values() for v in vals
    )
    df1 = k - 1
    df2 = n_total - k
    ms_between = ss_between / df1
    ms_within = ss_within / df2
    return ms_between / ms_within, df1, df2


def _extract_vertical_errorbar_segments(ax: Any) -> list[dict[str, float]]:
    """Extract all finite vertical data-space segments (LineCollection + 2-pt Line2D) on `ax`."""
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
                if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
                    continue
                if abs(x0 - x1) < 1e-4 and abs(y1 - y0) > 1e-9:
                    y_lo, y_hi = min(y0, y1), max(y0, y1)
                    segments.append(
                        {
                            "x": 0.5 * (x0 + x1),
                            "y_low": y_lo,
                            "y_high": y_hi,
                            "span": y_hi - y_lo,
                            "center": 0.5 * (y_lo + y_hi),
                        }
                    )
    for ln in ax.lines:
        if ln.get_transform() != ax.transData:
            continue
        xs, ys = ln.get_xdata(), ln.get_ydata()
        if len(xs) != 2 or len(ys) != 2:
            continue
        try:
            x0, x1 = float(xs[0]), float(xs[1])
            y0, y1 = float(ys[0]), float(ys[1])
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
            continue
        if abs(x0 - x1) < 1e-4 and abs(y1 - y0) > 1e-9:
            y_lo, y_hi = min(y0, y1), max(y0, y1)
            segments.append(
                {
                    "x": 0.5 * (x0 + x1),
                    "y_low": y_lo,
                    "y_high": y_hi,
                    "span": y_hi - y_lo,
                    "center": 0.5 * (y_lo + y_hi),
                }
            )
    return segments


def _resolve_group_x(ax: Any, group_label: str, fallback_index: int = 0) -> float:
    ax.figure.canvas.draw()
    xticks = [float(t) for t in ax.get_xticks()]
    xlabels = [t.get_text().strip() for t in ax.get_xticklabels()]
    target = group_label.lower()
    for xt, lbl in zip(xticks, xlabels):
        if target in lbl.lower():
            return xt
    if len(xticks) > fallback_index:
        return xticks[fallback_index]
    return float(fallback_index)


def test_scenario1_experimental_superplot_full_workflow(
    superplot_data: dict[str, Any],
    repo_root: Path,
    tmp_path: Path,
) -> None:
    """Scenario 1: Bio-unit ANOVA/Tukey -> Nature/NEJM & stars SuperPlots -> full governance chain."""
    import jsonschema
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.contract import new_contract, save_contract
    from scifig.plots import add_stat_brackets, make_superplot
    from scifig.resource_loader import resource_json
    from scifig.style import FigureStyle, apply_publication_style
    from scifig.template_plots import render_template

    # ------------------------------------------------------------------
    # Step 1: Biological-replicate-level ANOVA + Tukey HSD via CLI
    # ------------------------------------------------------------------
    bio_means_by_group: dict[str, list[float]] = superplot_data["bio_means_by_group"]
    expected_f, expected_df1, expected_df2 = _closed_form_oneway_anova(bio_means_by_group)
    assert expected_df1 == 2 and expected_df2 == 9

    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    ph_flag = resolve_cli_flag(["stats", "compare"], ["--posthoc", "--post-hoc"], cwd=tmp_path)
    out_flag = resolve_cli_flag(["stats", "compare"], ["--out", "--output"], cwd=tmp_path)
    rep_flag = resolve_optional_cli_flag(
        ["stats", "compare"],
        ["--replicate", "--replicate-col", "--bio-replicate", "--unit-col"],
        cwd=tmp_path,
    )
    unit_flag = resolve_optional_cli_flag(
        ["stats", "compare"],
        ["--experimental-unit", "--unit"],
        cwd=tmp_path,
    )

    m_anova = resolve_stats_method("compare", ["anova", "oneway_anova", "one-way-anova"], cwd=tmp_path)
    m_tukey = resolve_stats_method("compare", ["tukey", "tukey_hsd", "tukey-hsd"], cwd=tmp_path)

    stats_path = tmp_path / "stats_superplot.json"
    if rep_flag is not None:
        cmd_cmp = [
            "stats", "compare", str(superplot_data["tsv"]),
            grp_flag, "group", val_flag, "value",
            rep_flag, "replicate",
            meth_flag, m_anova, ph_flag, m_tukey,
            out_flag, str(stats_path),
        ]
        if unit_flag is not None:
            cmd_cmp.extend([unit_flag, "biological_replicate"])
    else:
        cmd_cmp = [
            "stats", "compare", str(superplot_data["bio_means_tsv"]),
            grp_flag, "group", val_flag, "value",
            meth_flag, m_anova, ph_flag, m_tukey,
            out_flag, str(stats_path),
        ]
        if unit_flag is not None:
            cmd_cmp.extend([unit_flag, "biological_replicate"])

    stats_payload = run_scifig_cli(cmd_cmp, cwd=tmp_path).assert_ok()
    assert stats_path.exists()
    validate_stats_json_payload(stats_payload, repo_root=repo_root)

    val_res = run_scifig_cli(["stats", "validate", str(stats_path)], cwd=tmp_path).assert_ok()
    assert val_res.get("valid") is True or val_res.get("ok") is True, (
        f"Expected valid=True or ok=True from stats validate: {val_res!r}"
    )

    # Anti-pseudoreplication checks: strictly biological replicate level (n=4/group, df_denom=9)
    omnibus = stats_payload.get("omnibus")
    assert isinstance(omnibus, dict), f"Missing omnibus block in ANOVA result: {stats_payload!r}"
    df_num = first_not_none(omnibus.get("df"), omnibus.get("df1"), omnibus.get("df_num"))
    df_den = first_not_none(omnibus.get("df_denom"), omnibus.get("df2"))
    assert df_num == pytest.approx(2.0, abs=1e-6)
    assert df_den == pytest.approx(9.0, abs=1e-6), (
        f"Expected biological-replicate df_denom == 9 (NOT pseudoreplicated 177), got {df_den!r}"
    )
    assert df_den != 177
    assert float(omnibus["statistic"]) == pytest.approx(expected_f, abs=1e-3), (
        f"ANOVA F={omnibus['statistic']} does not match closed-form bio-replicate F={expected_f}"
    )
    assert float(omnibus["p_raw"]) < 0.05

    ss = stats_payload.get("sample_sizes") or {}
    bio_counts = first_not_none(ss.get("biological_replicates_per_group"), ss.get("n_per_group"))
    assert isinstance(bio_counts, dict), f"Expected per-group biological replicate counts: {ss!r}"
    for grp in ("Control", "DrugA", "DrugB"):
        assert int(bio_counts[grp]) == 4, (
            f"Group {grp} must have n_bio=4 (NOT pseudoreplicated 60), got {bio_counts[grp]!r}"
        )

    assert len(stats_payload.get("comparisons") or []) == 3
    c_ctrl_b = find_comparison(stats_payload, "Control", "DrugB")
    c_ctrl_a = find_comparison(stats_payload, "Control", "DrugA")
    c_a_b = find_comparison(stats_payload, "DrugA", "DrugB")
    for comp in (c_ctrl_b, c_ctrl_a, c_a_b):
        assert comp.get("p_adjusted") is not None, f"Tukey HSD comparison missing p_adjusted: {comp!r}"
        p_adj = float(comp["p_adjusted"])
        assert 0.0 <= p_adj <= 1.0
        p_raw = first_not_none(comp.get("p_raw"), p_adj)
        assert 0.0 <= float(p_raw) <= 1.0
    assert float(c_ctrl_b["p_adjusted"]) < 0.01

    # ------------------------------------------------------------------
    # Step 2: Variant A — Nature/NEJM explicit_p SuperPlot (biomedical profile)
    # ------------------------------------------------------------------
    apply_publication_style(FigureStyle(font_size=8.5), domain_profile="biomedical")
    fig_a, ax_a = plt.subplots(figsize=(5.6, 4.4))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_superplot,
            ax_a,
            superplot_data["rows"],
            alias_kwargs={("error", "error_bar", "error_bar_type", "uncertainty", "error_type", "summary_error"): "sd"},
            seed=42,
        )
        assert_no_stray_figures(
            add_stat_brackets,
            ax_a,
            stats_payload,
            style="explicit_p",
            domain_context="experimental",
            use_adjusted=True,
        )

    # Verify technical scatter count (>=180 cells) + biological SD errorbar at Control
    total_pts_a = sum(
        len(c.get_offsets()) for c in ax_a.collections if hasattr(c, "get_offsets")
    )
    assert total_pts_a >= superplot_data["total_rows"], (
        f"Expected >= {superplot_data['total_rows']} technical/bio scatter points, got {total_pts_a}"
    )

    ctrl_bio_vals = np.asarray(bio_means_by_group["Control"], dtype=float)
    ctrl_bio_mean = float(np.mean(ctrl_bio_vals))
    ctrl_bio_sd = float(np.std(ctrl_bio_vals, ddof=1))
    ctrl_tech_vals = np.asarray(
        [float(r["value"]) for r in superplot_data["rows"] if r["group"] == "Control"],
        dtype=float,
    )
    ctrl_tech_sem = float(np.std(ctrl_tech_vals, ddof=1) / math.sqrt(len(ctrl_tech_vals)))

    ctrl_x = _resolve_group_x(ax_a, "Control", fallback_index=0)
    ctrl_segs = [s for s in _extract_vertical_errorbar_segments(ax_a) if abs(s["x"] - ctrl_x) < 0.35]
    assert ctrl_segs, f"Missing biological-level grand summary errorbar at Control x={ctrl_x}"
    best_ctrl = max(ctrl_segs, key=lambda s: s["span"])
    assert best_ctrl["center"] == pytest.approx(ctrl_bio_mean, abs=0.15)
    assert best_ctrl["span"] == pytest.approx(2.0 * ctrl_bio_sd, rel=0.15), (
        f"Control errorbar span {best_ctrl['span']:.3f} != expected bio 2*SD={2.0 * ctrl_bio_sd:.3f}"
    )
    assert best_ctrl["span"] > 2.5 * (2.0 * ctrl_tech_sem), (
        "Control errorbar span appears to be pseudoreplicated technical SEM!"
    )

    assert_no_bracket_overlap(ax_a, min_brackets=1)
    assert_y_headroom_contains_brackets(ax_a)

    fig_a.tight_layout()
    pdf_a = tmp_path / "superplot_explicit_p.pdf"
    svg_a = tmp_path / "superplot_explicit_p.svg"
    fig_a.savefig(pdf_a)
    fig_a.savefig(svg_a)
    assert_valid_pdf(pdf_a)
    assert_valid_svg(svg_a)
    assert_qc_clean(pdf_a, allow_warnings=True)
    assert_qc_clean(svg_a, allow_warnings=True)

    pdf_a_txt = extract_pdf_text(pdf_a)
    svg_a_txt = extract_svg_text(svg_a)
    for label, txt in (("PDF", pdf_a_txt), ("SVG", svg_a_txt)):
        assert re.search(r"p\s*(?:=|<|≤)", txt, flags=re.IGNORECASE), (
            f"Nature/NEJM explicit_p {label} missing explicit 'p ='/'p <': {txt!r}"
        )
        assert re.search(r"\b(?:sd|95%\s*ci|ci\s*95)\b", txt, flags=re.IGNORECASE), (
            f"SuperPlot {label} missing explicit uncertainty metric label (SD/95% CI): {txt!r}"
        )

    # ------------------------------------------------------------------
    # Step 3: Variant B — Experimental biology opt-in stars SuperPlot
    # ------------------------------------------------------------------
    apply_publication_style(FigureStyle(font_size=8.5), domain_profile="biomedical")
    fig_b, ax_b = plt.subplots(figsize=(5.6, 4.4))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_superplot,
            ax_b,
            superplot_data["rows"],
            alias_kwargs={("error", "error_bar", "error_bar_type", "uncertainty", "error_type", "summary_error"): "sd"},
            seed=42,
        )
        assert_no_stray_figures(
            add_stat_brackets,
            ax_b,
            stats_payload,
            style="stars",
            domain_context="experimental",
            use_adjusted=True,
        )

    assert_no_bracket_overlap(ax_b, min_brackets=1)
    assert_y_headroom_contains_brackets(ax_b)
    b_texts = " | ".join(extract_axes_texts(ax_b))
    assert "*" in b_texts, f"Expected star significance labels in Variant B: {b_texts!r}"

    fig_b.tight_layout()
    pdf_b = tmp_path / "superplot_stars.pdf"
    svg_b = tmp_path / "superplot_stars.svg"
    fig_b.savefig(pdf_b)
    fig_b.savefig(svg_b)
    assert_valid_pdf(pdf_b)
    assert_valid_svg(svg_b)
    assert_qc_clean(pdf_b, allow_warnings=True)
    assert_qc_clean(svg_b, allow_warnings=True)

    # Template pipeline check with biomedical domain_profile + stats.json
    tpl_pdf = tmp_path / "superplot_template.pdf"
    tpl_svg = tmp_path / "superplot_template.svg"
    tpl_opts = {
        "domain_profile": "biomedical",
        "stats": str(stats_path),
        "annotation_style": "explicit_p",
    }
    render_template("superplot", superplot_data["tsv"], tpl_pdf, options=tpl_opts)
    render_template("superplot", superplot_data["tsv"], tpl_svg, options=tpl_opts)
    assert_valid_pdf(tpl_pdf)
    assert_valid_svg(tpl_svg)
    assert_qc_clean(tpl_pdf, allow_warnings=True)
    assert_qc_clean(tpl_svg, allow_warnings=True)

    # ------------------------------------------------------------------
    # Step 4: Full Governance Chain (Contract -> Manifest -> Repro -> Audit -> Text)
    # ------------------------------------------------------------------
    stats_sha = sha256_file(stats_path)
    contract = new_contract(
        "fig_scenario1_superplot",
        purpose="manuscript",
        claim="DrugA and DrugB elevate cellular fluorescence intensity across 4 independent biological replicates.",
    )
    contract["claim"]["results_question"] = (
        "Do DrugA and DrugB increase fluorescence intensity at the biological-replicate level?"
    )
    contract["style"]["domain_profile"] = "biomedical"
    contract["accessibility"] = {
        "color_only_encoding": False,
        "redundant_encodings": ["position", "marker", "direct_label"],
    }
    contract["statistics"] = {
        "stats_file": stats_path.name,
        "stats_sha256": stats_sha,
        "experimental_unit": "biological_replicate",
        "paired": False,
        "replicate_structure": "biological_and_technical",
        "error_bar_type": "SD",
        "tests_declared": ["anova", "tukey"],
        "multiple_testing_correction": "tukey",
        "annotation_style": "explicit_p",
        "domain_context": "experimental",
        "normality_gate_used": False,
        "evaluable_denominator_note": "n=4 biological replicates/group (15 technical cells/replicate; 180 total cells).",
        "missing_data_handling": "Complete biological and technical observations; zero missing.",
        "alpha": 0.05,
    }
    contract_path = save_contract(contract, tmp_path / "contract.yaml")
    val_contract = run_scifig_cli(["validate", str(contract_path)], cwd=tmp_path).assert_ok()
    assert val_contract["valid"] is True

    manifest_path = tmp_path / "manifest.json"
    run_scifig_cli(
        [
            "manifest",
            str(contract_path),
            "--renderer", "matplotlib",
            "--input", str(superplot_data["tsv"]),
            "--stats", str(stats_path),
            "--output", str(pdf_a),
            "--output", str(svg_a),
            "--project-root", str(tmp_path),
            "--write", str(manifest_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_schema = resource_json("figure-manifest.schema.json")
    jsonschema.Draft202012Validator(manifest_schema).validate(manifest_payload)
    assert set(manifest_payload["files"].keys()) == {"inputs", "code", "outputs"}
    input_hashes = {entry["sha256"] for entry in manifest_payload["files"]["inputs"]}
    assert stats_sha in input_hashes, "stats_superplot.json SHA-256 missing from manifest.files.inputs"

    repro = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    ).assert_ok()
    assert repro["ok"] is True
    assert repro["reasons"] == []

    audit_res = run_scifig_cli(
        ["audit", str(pdf_a), str(svg_a), "--contract", str(contract_path), "--strict"],
        cwd=tmp_path,
    ).assert_ok()
    assert audit_res["summary"]["error"] == 0
    assert audit_res["summary"]["warning"] == 0

    text_out = tmp_path / "text_artifacts.json"
    text_res = run_scifig_cli(
        ["text", str(contract_path), "--out", str(text_out)],
        cwd=tmp_path,
    ).assert_ok()
    assert text_out.exists()
    assert text_res["needs_scientific_completion"] is True
    caption_lower = str(text_res["caption_draft"]).lower()
    assert any(tok in caption_lower for tok in ("sd", "anova", "tukey", "biological")), (
        f"Caption draft did not surface verified SuperPlot metadata: {text_res['caption_draft']!r}"
    )
