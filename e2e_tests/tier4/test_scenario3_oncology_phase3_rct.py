"""Tier 4 Scenario 3 — Oncology Phase III RCT Survival, Cox Forest & RECIST Response Workflow.

Real-world workflow on `oncology_rct_cohort` (`seed=202`, `N=120`):
1. `scifig stats survival` KM + log-rank (`p_raw < 0.05`, CIs, censoring times, at-risk tables,
   medians) and multivariable Cox PH (`HR < 0.85`, `ci_lower < HR < ci_upper`, `concordance > 0.55`,
   explicit `p_raw`).
2. `scifig stats categorical` Fisher exact on objective response rates (`34/60` vs `18/60`, with
   4 `NA` rows excluded) + exact Wilson 95% CIs (`[0.441034, 0.684276]` and `[0.198982, 0.425087]`
   to `1e-4`).
3. Render ALL 6 oncology figures (PDF + SVG + QC + artist geometry):
   - `kaplan-meier`: CI ribbons, censoring ticks, aligned risk table, mandatory explicit log-rank
     p-value, AND rejection of `annotation_style="stars"` in oncology.
   - `forest-simple`: Cox HRs, `log_scale=True`, `null=1.0`, aligned CI/p columns + separate
     non-positive CI bound `ValueError` check.
   - `waterfall`: sorted descending, RECIST +20% / -30% reference lines.
   - `swimmer`: sorted duration, ongoing arrows, PR/CR/PD milestone markers.
   - `spider-trajectory`: deliberate missing-visit gaps preserved, RECIST reference lines.
   - `proportions-ci`: `34/60` & `18/60` denominators, Wilson 95% CI, explicit Fisher p-value bracket.
4. Oncology contract audit: `domain_context: "oncology"`, `annotation_style: "explicit_p"` passes
   `--strict` exit `0`; switching to `annotation_style: "stars"` fails `--strict` exit `2`.
"""

from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path
from typing import Any

import pytest

from e2e_tests.fixtures_data import write_tsv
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


def _run_rct_stats(
    oncology_rct_cohort: dict[str, Any],
    tmp_path: Path,
) -> tuple[dict[str, Any], Path, dict[str, Any], Path, dict[str, Any], Path]:
    """Run real CLI survival (KM+log-rank, Cox PH) and categorical (Fisher) analyses."""
    dur_flag = resolve_cli_flag(["stats", "survival"], ["--duration", "--time", "--duration-col"], cwd=tmp_path)
    evt_flag = resolve_cli_flag(["stats", "survival"], ["--event", "--status", "--event-col"], cwd=tmp_path)
    grp_flag = resolve_cli_flag(["stats", "survival"], ["--group", "--group-col"], cwd=tmp_path)
    cov_flag = resolve_cli_flag(["stats", "survival"], ["--covariates", "--features", "--x", "--predictors"], cwd=tmp_path)
    meth_s_flag = resolve_cli_flag(["stats", "survival"], ["--method", "--test"], cwd=tmp_path)
    out_s_flag = resolve_cli_flag(["stats", "survival"], ["--out", "--output"], cwd=tmp_path)

    m_km = resolve_stats_method("survival", ["km-logrank", "km_logrank", "km", "kaplan-meier"], cwd=tmp_path)
    m_cox = resolve_stats_method("survival", ["cox", "cox_ph", "coxph"], cwd=tmp_path)

    km_path = tmp_path / "stats_km.json"
    km_stats = run_scifig_cli(
        [
            "stats", "survival", str(oncology_rct_cohort["survival_tsv"]),
            dur_flag, "duration", evt_flag, "event", grp_flag, "arm",
            meth_s_flag, m_km, out_s_flag, str(km_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    cox_path = tmp_path / "stats_cox.json"
    cox_stats = run_scifig_cli(
        [
            "stats", "survival", str(oncology_rct_cohort["survival_tsv"]),
            dur_flag, "duration", evt_flag, "event",
            cov_flag, "arm_tx,age,stage",
            meth_s_flag, m_cox, out_s_flag, str(cox_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    row_flag = resolve_cli_flag(["stats", "categorical"], ["--row", "--row-col", "--col1", "--x", "--group"], cwd=tmp_path)
    col_flag = resolve_cli_flag(["stats", "categorical"], ["--col", "--col-col", "--col2", "--y", "--outcome"], cwd=tmp_path)
    meth_c_flag = resolve_cli_flag(["stats", "categorical"], ["--method", "--test"], cwd=tmp_path)
    out_c_flag = resolve_cli_flag(["stats", "categorical"], ["--out", "--output"], cwd=tmp_path)
    m_fisher = resolve_stats_method("categorical", ["fisher", "fisher_exact", "fisher-exact"], cwd=tmp_path)

    orr_path = tmp_path / "stats_orr.json"
    orr_stats = run_scifig_cli(
        [
            "stats", "categorical", str(oncology_rct_cohort["response_binary_tsv"]),
            row_flag, "arm", col_flag, "responder",
            meth_c_flag, m_fisher, out_c_flag, str(orr_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    return km_stats, km_path, cox_stats, cox_path, orr_stats, orr_path


def _read_tsv_dicts(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def test_scenario3_rct_survival_cox_and_categorical_stats(
    oncology_rct_cohort: dict[str, Any],
    repo_root: Path,
    tmp_path: Path,
) -> None:
    """Scenario 3A: Verify KM+log-rank, multivariable Cox PH, Fisher ORR, and exact Wilson 95% CIs."""
    from scifig.stats import descriptive as stats_desc

    km_stats, km_path, cox_stats, cox_path, orr_stats, orr_path = _run_rct_stats(
        oncology_rct_cohort, tmp_path
    )

    for payload, path in ((km_stats, km_path), (cox_stats, cox_path), (orr_stats, orr_path)):
        validate_stats_json_payload(payload, repo_root=repo_root)
        vres = run_scifig_cli(["stats", "validate", str(path)], cwd=tmp_path).assert_ok()
        assert vres.get("valid") is True or vres.get("ok") is True

    # 1. KM + log-rank checks
    surv = km_stats["survival"]
    arms = {str(g["group"]): g for g in surv["groups"]}
    assert set(arms.keys()) == {"Treatment", "Control"}
    for arm_name, g in arms.items():
        assert int(g["n"]) == 60, f"Arm {arm_name} expected n=60, got {g['n']}"
        assert int(g["events"]) > 0
        assert len(g["timeline"]) >= 5
        assert len(g["survival_function"]) == len(g["timeline"])
        assert len(g["ci_lower"]) == len(g["timeline"])
        assert len(g["ci_upper"]) == len(g["timeline"])
        for lo, s, hi in zip(g["ci_lower"], g["survival_function"], g["ci_upper"]):
            assert 0.0 - 1e-9 <= float(lo) <= float(s) + 1e-9 <= float(hi) + 1e-9 <= 1.0 + 1e-9
        assert isinstance(g.get("censored_times"), list) and len(g["censored_times"]) > 0
        at_risk = g.get("at_risk_table") or []
        assert len(at_risk) >= 3
        ar_map = {float(r["time"]): int(r["at_risk"]) for r in at_risk}
        assert 0.0 in ar_map and ar_map[0.0] == 60
        assert g.get("median_survival") is not None and math.isfinite(float(g["median_survival"]))
    assert float(arms["Treatment"]["median_survival"]) > float(arms["Control"]["median_survival"])
    assert float(surv["logrank"]["p_raw"]) < 0.05

    # 2. Multivariable Cox PH checks
    cox_block = first_not_none((cox_stats.get("survival") or {}).get("cox"), cox_stats.get("model"))
    assert isinstance(cox_block, dict), f"Missing Cox model block: {cox_stats!r}"
    assert float(cox_block["concordance"]) > 0.55
    arm_coef = next(c for c in cox_block["coefficients"] if "arm" in str(c["term"]).lower())
    hr = float(arm_coef["hazard_ratio"])
    assert hr < 0.85, f"Expected protective Treatment HR < 0.85, got {hr}"
    assert hr == pytest.approx(math.exp(float(arm_coef["estimate"])), abs=1e-4)
    c_lo = float(arm_coef["ci_lower"])
    c_hi = float(arm_coef["ci_upper"])
    assert (c_lo < hr < c_hi) or (c_lo < float(arm_coef["estimate"]) < c_hi), (
        f"Invalid Cox CI [{c_lo}, {c_hi}] around HR={hr}/beta={arm_coef['estimate']}"
    )
    assert arm_coef.get("p_raw") is not None and math.isfinite(float(arm_coef["p_raw"]))

    # 3. Categorical Fisher exact on ORR (34/60 vs 18/60; 4 NA excluded) + exact Wilson 95% CIs
    orr_entry = first_not_none(orr_stats.get("omnibus"), (orr_stats.get("comparisons") or [None])[0])
    assert isinstance(orr_entry, dict)
    assert float(orr_entry["p_raw"]) < 0.01
    ss_orr = orr_stats.get("sample_sizes")
    assert isinstance(ss_orr, dict) and ss_orr, (
        f"Categorical Fisher stats.json must populate sample_sizes: {orr_stats!r}"
    )
    eval_n = first_not_none(ss_orr.get("evaluable_n"), ss_orr.get("total_n"))
    assert eval_n is not None, f"sample_sizes missing evaluable_n/total_n: {ss_orr!r}"
    if ss_orr.get("evaluable_n") is not None:
        assert int(ss_orr["evaluable_n"]) == 120, (
            f"Expected evaluable_n == 120 (4 NA rows excluded), got {ss_orr!r}"
        )
    else:
        assert int(eval_n) == 120, f"Expected 120 evaluable rows, got {ss_orr!r}"
    missing_n = first_not_none(ss_orr.get("missing_n"), ss_orr.get("excluded_n"))
    assert missing_n is not None and int(missing_n) == 4, (
        f"Expected missing_n/excluded_n == 4 for the 4 deliberate NA rows in response_binary.tsv, got {ss_orr!r}"
    )

    prop_fn = (
        getattr(stats_desc, "proportion_ci", None)
        or getattr(stats_desc, "proportions_ci", None)
        or getattr(stats_desc, "wilson_ci", None)
    )
    assert callable(prop_fn), "scifig.stats.descriptive must expose proportion_ci / wilson_ci"
    for arm_name, oracle in oncology_rct_cohort["wilson_oracle"].items():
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
        assert float(lo) == pytest.approx(oracle["ci95"][0], abs=1e-4), f"{arm_name} Wilson lower mismatch"
        assert float(hi) == pytest.approx(oracle["ci95"][1], abs=1e-4), f"{arm_name} Wilson upper mismatch"


def test_scenario3_rct_all_six_oncology_figures_and_guards(
    oncology_rct_cohort: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Scenario 3B: Render all 6 clinical oncology figures (PDF+SVG+QC) and enforce oncology guards."""
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection, PathCollection, PolyCollection
    from matplotlib.patches import Rectangle

    from scifig.plots import (
        add_stat_brackets,
        make_forest_plot,
        make_kaplan_meier,
        make_proportions_plot,
        make_spider_plot,
        make_swimmer_plot,
        make_waterfall_plot,
    )
    from scifig.style import FigureStyle, apply_publication_style
    from scifig.template_plots import render_template

    km_stats, km_path, cox_stats, _cox_path, orr_stats, orr_path = _run_rct_stats(
        oncology_rct_cohort, tmp_path
    )
    apply_publication_style(FigureStyle(font_size=8.5), domain_profile="biomedical")

    # ------------------------------------------------------------------
    # Figure 1: Kaplan-Meier (CI ribbons, censoring ticks, aligned risk table, explicit p, NO stars)
    # ------------------------------------------------------------------
    fig_km, (ax_km, ax_risk) = plt.subplots(2, 1, figsize=(6.2, 5.2), gridspec_kw={"height_ratios": [3.5, 1.1]})
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_kaplan_meier,
            (ax_km, ax_risk),
            km_stats,
            show_ci=True,
            show_risk_table=True,
            show_censoring=True,
        )

    assert len(ax_km.lines) >= 2
    assert any(isinstance(c, PolyCollection) for c in ax_km.collections), "KM 95% CI ribbon missing"
    has_censor = (
        any(ln.get_marker() not in (None, "", "None") for ln in ax_km.lines)
        or any(isinstance(c, PathCollection) and len(c.get_offsets()) > 0 for c in ax_km.collections)
        or any(isinstance(c, LineCollection) and len(c.get_segments()) > 0 for c in ax_km.collections)
    )
    assert has_censor, "KM censoring ticks/markers missing"
    km_texts = " | ".join(extract_axes_texts(ax_km))
    assert re.search(r"p\s*(?:=|<|≤)", km_texts, flags=re.IGNORECASE), (
        f"KM plot missing mandatory explicit log-rank p-value: {km_texts!r}"
    )
    assert "*" not in km_texts, f"Oncology KM plot must NEVER use star notation: {km_texts!r}"

    fig_km.canvas.draw()
    risk_body = [t.get_text().strip() for t in ax_risk.texts if t.get_text().strip()]
    for tbl in getattr(ax_risk, "tables", ()):
        for cell in tbl.get_celld().values():
            ct = cell.get_text().get_text().strip()
            if ct:
                risk_body.append(ct)
    risk_ylabels = [t.get_text().strip() for t in ax_risk.get_yticklabels() if t.get_text().strip()]
    assert risk_body and "60" in " | ".join(risk_body), f"Risk table missing initial n=60: {risk_body!r}"
    risk_all = " | ".join(risk_body + risk_ylabels)
    assert "Treatment" in risk_all and "Control" in risk_all

    # Mandatory guard: reject stars in oncology
    with pytest.raises(ValueError):
        add_stat_brackets(
            ax_km,
            {
                "comparisons": [
                    {"group1": "Treatment", "group2": "Control", "p_raw": 0.01, "p_adjusted": 0.01}
                ]
            },
            group_positions={"Treatment": 0.0, "Control": 1.0},
            style="stars",
            domain_context="oncology",
        )
    with pytest.raises(ValueError):
        render_template(
            "kaplan-meier",
            oncology_rct_cohort["survival_tsv"],
            tmp_path / "km_stars_forbidden.pdf",
            options={
                "stats": str(km_path),
                "show_risk_table": True,
                "annotation_style": "stars",
                "domain_context": "oncology",
            },
        )

    km_pdf, km_svg = tmp_path / "km.pdf", tmp_path / "km.svg"
    km_opts = {"stats": str(km_path), "show_risk_table": True, "domain_profile": "biomedical"}
    render_template("kaplan-meier", oncology_rct_cohort["survival_tsv"], km_pdf, options=km_opts)
    render_template("kaplan-meier", oncology_rct_cohort["survival_tsv"], km_svg, options=km_opts)
    assert_valid_pdf(km_pdf)
    assert_valid_svg(km_svg)
    assert_qc_clean(km_pdf, allow_warnings=True)
    assert_qc_clean(km_svg, allow_warnings=True)
    assert re.search(r"p\s*(?:=|<|≤)", extract_pdf_text(km_pdf), flags=re.IGNORECASE)
    assert "60" in extract_pdf_text(km_pdf)
    km_svg_txt = extract_svg_text(km_svg)
    assert re.search(r"p\s*(?:=|<|≤)", km_svg_txt, flags=re.IGNORECASE)
    assert "60" in km_svg_txt

    # ------------------------------------------------------------------
    # Figure 2: Forest plot (Cox HRs, log_scale=True, null=1.0, CI/p columns + non-positive CI guard)
    # ------------------------------------------------------------------
    cox_block = first_not_none((cox_stats.get("survival") or {}).get("cox"), cox_stats.get("model"))
    coefs = cox_block["coefficients"]
    f_labels, f_hr, f_lo, f_hi, f_p = [], [], [], [], []
    for c in coefs:
        hr = float(c["hazard_ratio"])
        est = float(c["estimate"])
        lo_raw = float(c["ci_lower"])
        hi_raw = float(c["ci_upper"])
        # Convert log-HR CIs to HR scale if bounds wrap beta rather than HR
        if lo_raw <= 0.0 or (abs(est - hr) > 1e-3 and lo_raw < est < hi_raw and not (lo_raw < hr < hi_raw)):
            lo_hr, hi_hr = math.exp(lo_raw), math.exp(hi_raw)
        else:
            lo_hr, hi_hr = lo_raw, hi_raw
        f_labels.append(str(c["term"]))
        f_hr.append(hr)
        f_lo.append(lo_hr)
        f_hi.append(hi_hr)
        f_p.append(float(c["p_raw"]))

    fig_f, ax_f = plt.subplots(figsize=(7.2, 4.0))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_forest_plot,
            ax_f,
            f_labels,
            f_hr,
            f_lo,
            f_hi,
            alias_kwargs={("null_value", "null"): 1.0, ("p_values", "pvals", "p_vals"): f_p},
            log_scale=True,
            xlabel="Hazard Ratio (95% CI)",
        )
    assert ax_f.get_xscale() == "log"
    null_vlines = [
        ln for ln in ax_f.lines
        if len(ln.get_xdata()) == 2
        and abs(float(ln.get_xdata()[0]) - 1.0) < 1e-6
        and abs(float(ln.get_xdata()[1]) - 1.0) < 1e-6
        and abs(float(ln.get_ydata()[1]) - float(ln.get_ydata()[0])) > 1e-6
    ]
    assert null_vlines, "Forest plot missing vertical null line at HR=1.0"
    f_texts = " | ".join(extract_axes_texts(ax_f))
    assert any(lbl in f_texts for lbl in f_labels)

    # Separate non-positive CI bound check on log_scale=True -> MUST raise ValueError
    fig_bad_f, ax_bad_f = plt.subplots()
    with pytest.raises(ValueError):
        call_with_supported_kwargs(
            make_forest_plot,
            ax_bad_f,
            ["InvalidHR"],
            [0.65],
            [-0.10],
            [1.20],
            log_scale=True,
        )

    forest_tsv = write_tsv(
        tmp_path / "cox_forest.tsv",
        ["label", "estimate", "lower", "upper", "p_value"],
        list(zip(f_labels, f_hr, f_lo, f_hi, f_p)),
    )
    f_pdf, f_svg = tmp_path / "forest.pdf", tmp_path / "forest.svg"
    render_template("forest-simple", forest_tsv, f_pdf, options={"log_scale": True, "domain_profile": "biomedical"})
    render_template("forest-simple", forest_tsv, f_svg, options={"log_scale": True, "domain_profile": "biomedical"})
    assert_valid_pdf(f_pdf)
    assert_valid_svg(f_svg)
    assert_qc_clean(f_pdf, allow_warnings=True)
    assert_qc_clean(f_svg, allow_warnings=True)

    # ------------------------------------------------------------------
    # Figure 3: Waterfall (sorted descending, RECIST +20% / -30% lines)
    # ------------------------------------------------------------------
    wf_rows = _read_tsv_dicts(oncology_rct_cohort["waterfall_tsv"])
    wf_changes = [float(r["change"]) for r in wf_rows]
    fig_w, ax_w = plt.subplots(figsize=(7.0, 4.0))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_waterfall_plot,
            ax_w,
            wf_changes,
            labels=[r["patient"] for r in wf_rows],
            groups=[r["response"] for r in wf_rows],
        )
    wf_bars = sorted(
        [p for p in ax_w.patches if isinstance(p, Rectangle)],
        key=lambda p: float(p.get_x()),
    )
    wf_heights = [float(p.get_height()) for p in wf_bars]
    assert wf_heights == pytest.approx(sorted(wf_changes, reverse=True), abs=1e-6)
    wf_h_ys = [
        float(ln.get_ydata()[0])
        for ln in ax_w.lines
        if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
    ]
    assert any(abs(y - 20.0) < 1e-5 for y in wf_h_ys), f"Waterfall missing RECIST +20% line: {wf_h_ys}"
    assert any(abs(y + 30.0) < 1e-5 for y in wf_h_ys), f"Waterfall missing RECIST -30% line: {wf_h_ys}"

    wf_pdf, wf_svg = tmp_path / "waterfall.pdf", tmp_path / "waterfall.svg"
    render_template("waterfall", oncology_rct_cohort["waterfall_tsv"], wf_pdf, options={"domain_profile": "biomedical"})
    render_template("waterfall", oncology_rct_cohort["waterfall_tsv"], wf_svg, options={"domain_profile": "biomedical"})
    assert_valid_pdf(wf_pdf)
    assert_valid_svg(wf_svg)
    assert_qc_clean(wf_pdf, allow_warnings=True)
    assert_qc_clean(wf_svg, allow_warnings=True)

    # ------------------------------------------------------------------
    # Figure 4: Swimmer (sorted duration, ongoing arrows, PR/CR/PD milestones)
    # ------------------------------------------------------------------
    swim_rows = [
        {
            "patient": r["patient"],
            "duration": float(r["duration"]),
            "group": r["group"],
            "ongoing": int(r["ongoing"]),
            "event_time": float(r["event_time"]),
            "event_label": r["event_label"],
        }
        for r in _read_tsv_dicts(oncology_rct_cohort["swimmer_tsv"])
    ]
    fig_sw, ax_sw = plt.subplots(figsize=(6.8, 5.2))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(call_with_supported_kwargs, make_swimmer_plot, ax_sw, swim_rows)

    sw_rects = [p for p in ax_sw.patches if isinstance(p, Rectangle)]
    sw_widths = [float(p.get_width()) for p in sw_rects]
    assert len(sw_widths) == 24
    assert sw_widths == sorted(sw_widths) or sw_widths == sorted(sw_widths, reverse=True)
    has_sw_markers = (
        bool(ax_sw.collections)
        or any(not isinstance(p, Rectangle) for p in ax_sw.patches)
        or any(ln.get_marker() not in (None, "", "None") for ln in ax_sw.lines)
    )
    assert has_sw_markers, "Swimmer plot missing ongoing arrows / clinical milestone markers"

    sw_pdf, sw_svg = tmp_path / "swimmer.pdf", tmp_path / "swimmer.svg"
    render_template("swimmer", oncology_rct_cohort["swimmer_tsv"], sw_pdf, options={"domain_profile": "biomedical"})
    render_template("swimmer", oncology_rct_cohort["swimmer_tsv"], sw_svg, options={"domain_profile": "biomedical"})
    assert_valid_pdf(sw_pdf)
    assert_valid_svg(sw_svg)
    assert_qc_clean(sw_pdf, allow_warnings=True)
    assert_qc_clean(sw_svg, allow_warnings=True)

    # ------------------------------------------------------------------
    # Figure 5: Spider trajectory (missing-visit gaps preserved, RECIST lines)
    # ------------------------------------------------------------------
    spider_rows = [
        {
            "patient": r["patient"],
            "time": float(r["time"]),
            "change": float(r["change"]),
            "group": r["group"],
        }
        for r in _read_tsv_dicts(oncology_rct_cohort["spider_tsv"])
    ]
    fig_sp, ax_sp = plt.subplots(figsize=(6.4, 4.2))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(call_with_supported_kwargs, make_spider_plot, ax_sp, spider_rows)

    traj_lines = [ln for ln in ax_sp.lines if len(ln.get_xdata()) >= 4 and float(ln.get_xdata()[0]) == 0.0]
    assert len(traj_lines) == 18, f"Expected 18 patient trajectory lines, got {len(traj_lines)}"
    def _has_week12_gap(ln: Any) -> bool:
        xs = [float(x) for x in ln.get_xdata()]
        ys = [float(y) for y in ln.get_ydata()]
        if xs == [0.0, 4.0, 8.0, 16.0, 24.0]:
            return True
        if xs == [0.0, 4.0, 8.0, 12.0, 16.0, 24.0] and not math.isfinite(ys[3]):
            return True
        return False

    gap_lines = [ln for ln in traj_lines if _has_week12_gap(ln)]
    assert len(gap_lines) == 3, (
        "Expected exactly 3 patients (SP03, SP07, SP14) with preserved missing week-12 visit gaps"
    )
    sp_h_ys = [
        float(ln.get_ydata()[0])
        for ln in ax_sp.lines
        if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
    ]
    assert any(abs(y - 20.0) < 1e-5 for y in sp_h_ys)
    assert any(abs(y + 30.0) < 1e-5 for y in sp_h_ys)

    sp_pdf, sp_svg = tmp_path / "spider.pdf", tmp_path / "spider.svg"
    render_template("spider-trajectory", oncology_rct_cohort["spider_tsv"], sp_pdf, options={"domain_profile": "biomedical"})
    render_template("spider-trajectory", oncology_rct_cohort["spider_tsv"], sp_svg, options={"domain_profile": "biomedical"})
    assert_valid_pdf(sp_pdf)
    assert_valid_svg(sp_svg)
    assert_qc_clean(sp_pdf, allow_warnings=True)
    assert_qc_clean(sp_svg, allow_warnings=True)

    # ------------------------------------------------------------------
    # Figure 6: Proportions CI (34/60 & 18/60 denominators, Wilson 95% CI, explicit Fisher p)
    # ------------------------------------------------------------------
    prop_rows = [
        {"group": "Treatment", "events": 34, "total": 60},
        {"group": "Control", "events": 18, "total": 60},
    ]
    orr_entry = first_not_none(orr_stats.get("omnibus"), (orr_stats.get("comparisons") or [None])[0])
    fisher_p = float(orr_entry["p_raw"])
    orr_bracket_stats = dict(orr_stats)
    if not orr_bracket_stats.get("comparisons"):
        orr_bracket_stats["comparisons"] = [
            {
                "group1": "Treatment",
                "group2": "Control",
                "method": "fisher_exact",
                "p_raw": fisher_p,
                "p_adjusted": fisher_p,
                "significant": fisher_p < 0.05,
                "alpha": 0.05,
                "n1": 60,
                "n2": 60,
            }
        ]
    orr_bracket_path = tmp_path / "stats_orr_bracket.json"
    orr_bracket_path.write_text(json.dumps(orr_bracket_stats, indent=2), encoding="utf-8")

    fig_p, ax_p = plt.subplots(figsize=(5.4, 4.4))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_proportions_plot,
            ax_p,
            prop_rows,
            ci_method="wilson",
            alias_kwargs={("stats", "stats_result"): orr_bracket_stats},
        )
    p_texts = " | ".join(extract_axes_texts(ax_p))
    assert "34/60" in p_texts and "18/60" in p_texts, f"Missing explicit k/n denominators: {p_texts!r}"
    assert re.search(r"p\s*(?:=|<|≤)", p_texts, flags=re.IGNORECASE), (
        f"Proportions plot missing explicit Fisher p-value: {p_texts!r}"
    )

    segs = _extract_vertical_errorbar_segments(ax_p)
    for idx, (arm_name, oracle) in enumerate(oncology_rct_cohort["wilson_oracle"].items()):
        gx = _resolve_group_x(ax_p, arm_name, fallback_index=idx)
        matching = [s for s in segs if abs(s["x"] - gx) < 0.35 and s["y_low"] < oracle["p"] < s["y_high"]]
        assert matching, f"Missing Wilson CI errorbar for {arm_name} at x={gx}"
        best = max(matching, key=lambda s: s["span"])
        assert best["y_low"] == pytest.approx(oracle["ci95"][0], abs=1e-3)
        assert best["y_high"] == pytest.approx(oracle["ci95"][1], abs=1e-3)

    pr_pdf, pr_svg = tmp_path / "proportions.pdf", tmp_path / "proportions.svg"
    pr_opts = {"ci_method": "wilson", "stats": str(orr_bracket_path), "domain_profile": "biomedical"}
    render_template("proportions-ci", oncology_rct_cohort["proportions_tsv"], pr_pdf, options=pr_opts)
    render_template("proportions-ci", oncology_rct_cohort["proportions_tsv"], pr_svg, options=pr_opts)
    assert_valid_pdf(pr_pdf)
    assert_valid_svg(pr_svg)
    assert_qc_clean(pr_pdf, allow_warnings=True)
    assert_qc_clean(pr_svg, allow_warnings=True)
    assert "34/60" in extract_pdf_text(pr_pdf) and "18/60" in extract_pdf_text(pr_pdf)
    pr_svg_txt = extract_svg_text(pr_svg)
    assert "34/60" in pr_svg_txt and "18/60" in pr_svg_txt


def test_scenario3_oncology_contract_strict_audit_and_stars_rejection(
    oncology_rct_cohort: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Scenario 3C: Oncology explicit_p contract passes --strict (0); stars contract fails --strict (2)."""
    import yaml

    from scifig.contract import ContractValidationError, new_contract, save_contract, validate_contract
    from scifig.template_plots import render_template

    _km_stats, km_path, _cox_stats, _cox_path, _orr_stats, _orr_path = _run_rct_stats(
        oncology_rct_cohort, tmp_path
    )

    km_pdf = tmp_path / "oncology_km.pdf"
    km_svg = tmp_path / "oncology_km.svg"
    km_opts = {"stats": str(km_path), "show_risk_table": True, "domain_profile": "biomedical"}
    render_template("kaplan-meier", oncology_rct_cohort["survival_tsv"], km_pdf, options=km_opts)
    render_template("kaplan-meier", oncology_rct_cohort["survival_tsv"], km_svg, options=km_opts)

    km_sha = sha256_file(km_path)
    contract = new_contract(
        "fig_scenario3_oncology_rct",
        purpose="manuscript",
        claim="Treatment prolongs overall survival relative to Control in Phase III oncology RCT.",
    )
    contract["claim"]["results_question"] = (
        "Does Treatment improve overall survival compared with Control?"
    )
    contract["style"]["domain_profile"] = "biomedical"
    contract["accessibility"] = {
        "color_only_encoding": False,
        "redundant_encodings": ["linestyle", "direct_label", "risk_table"],
    }
    contract["statistics"] = {
        "stats_file": km_path.name,
        "stats_sha256": km_sha,
        "experimental_unit": "patient",
        "paired": False,
        "replicate_structure": "independent",
        "error_bar_type": "CI95",
        "tests_declared": ["logrank"],
        "multiple_testing_correction": None,
        "annotation_style": "explicit_p",
        "domain_context": "oncology",
        "normality_gate_used": False,
        "evaluable_denominator_note": "N=120 randomized patients (60 Treatment, 60 Control).",
        "missing_data_handling": "Right-censored patients retained in KM risk set until censoring time.",
        "alpha": 0.05,
    }
    contract_ok_path = save_contract(contract, tmp_path / "contract_oncology_ok.yaml")
    assert run_scifig_cli(["validate", str(contract_ok_path)], cwd=tmp_path).assert_ok()["valid"] is True

    manifest_path = tmp_path / "manifest.json"
    run_scifig_cli(
        [
            "manifest",
            str(contract_ok_path),
            "--renderer", "matplotlib",
            "--input", str(oncology_rct_cohort["survival_tsv"]),
            "--stats", str(km_path),
            "--output", str(km_pdf),
            "--output", str(km_svg),
            "--project-root", str(tmp_path),
            "--write", str(manifest_path),
        ],
        cwd=tmp_path,
    ).assert_ok()
    repro = run_scifig_cli(
        ["repro-check", str(manifest_path), "--project-root", str(tmp_path)],
        cwd=tmp_path,
    ).assert_ok()
    assert repro["ok"] is True

    # Compliant oncology explicit_p contract MUST pass --strict exit 0
    audit_ok = run_scifig_cli(
        ["audit", str(km_pdf), str(km_svg), "--contract", str(contract_ok_path), "--strict"],
        cwd=tmp_path,
    ).assert_ok()
    assert audit_ok["summary"]["error"] == 0
    assert audit_ok["summary"]["warning"] == 0

    text_res = run_scifig_cli(["text", str(contract_ok_path)], cwd=tmp_path).assert_ok()
    assert text_res["needs_scientific_completion"] is True

    # Switching oncology contract to annotation_style: "stars" MUST fail validation & --strict audit with exit 2
    contract_stars = json.loads(json.dumps(contract))
    contract_stars["statistics"]["annotation_style"] = "stars"
    with pytest.raises(ContractValidationError):
        validate_contract(contract_stars)
    contract_stars_path = tmp_path / "contract_oncology_stars.yaml"
    contract_stars_path.write_text(
        yaml.safe_dump(contract_stars, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    val_stars = run_scifig_cli(["validate", str(contract_stars_path)], cwd=tmp_path)
    assert val_stars.returncode == 2
    audit_stars = run_scifig_cli(
        ["audit", str(km_pdf), str(km_svg), "--contract", str(contract_stars_path), "--strict"],
        cwd=tmp_path,
    )
    assert audit_stars.returncode == 2, (
        f"Oncology contract with annotation_style='stars' MUST fail --strict with exit 2, "
        f"got rc={audit_stars.returncode}\nstdout={audit_stars.stdout}\nstderr={audit_stars.stderr}"
    )
