"""Tier 1 E2E Feature Coverage — Clinical, Survival, Agreement & Oncology (Features #32–#40)."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from e2e_tests.fixtures_data import (
    ORACLE_O1_DESCRIPTIVE,
    ORACLE_O10_SURVIVAL,
    ORACLE_O11_AGREEMENT,
    write_json,
    write_tsv,
)
from e2e_tests.helpers import (
    assert_no_plt_figure_calls,
    assert_no_stray_figures,
    assert_qc_clean,
    assert_valid_pdf,
    assert_valid_png,
    call_with_supported_kwargs,
    extract_axes_texts,
    extract_pdf_text,
    resolve_cli_flag,
    resolve_optional_cli_flag,
    resolve_stats_method,
    run_scifig_cli,
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier1]


def _extract_vertical_errorbar_segments(ax) -> list[dict[str, float]]:
    """Extract all finite vertical data-space line segments (LineCollection + 2-pt Line2D) on `ax`."""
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
                    y_low, y_high = min(y0, y1), max(y0, y1)
                    segments.append({
                        "x": 0.5 * (x0 + x1),
                        "y_low": y_low,
                        "y_high": y_high,
                        "span": y_high - y_low,
                        "center": 0.5 * (y_low + y_high),
                    })

    for ln in ax.lines:
        if ln.get_transform() != ax.transData:
            continue
        xs = ln.get_xdata()
        ys = ln.get_ydata()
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
            y_low, y_high = min(y0, y1), max(y0, y1)
            segments.append({
                "x": 0.5 * (x0 + x1),
                "y_low": y_low,
                "y_high": y_high,
                "span": y_high - y_low,
                "center": 0.5 * (y_low + y_high),
            })

    return segments


def _resolve_group_x(ax, group_label: str, fallback_index: int = 0) -> float:
    """Resolve the plotted x-coordinate of `group_label` from ticks/labels (supports 0- or 1-based axes)."""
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


# ---------------------------------------------------------------------------
# Feature #32: Survival stats — KM, Log-rank, Cox PH (Oracle O10)
# ---------------------------------------------------------------------------


def test_f32_survival_stats_km_logrank_cox(repo_root: Path, tmp_path: Path) -> None:
    """Feature #32: KM survival/CI/median/at-risk, 2- & 3-group log-rank, and Cox PH match Oracle O10."""
    o10 = ORACLE_O10_SURVIVAL

    rows_ab = [("A", t, e) for t, e in o10["group_a"]] + [("B", t, e) for t, e in o10["group_b"]]
    tsv_ab = write_tsv(tmp_path / "o10_ab.tsv", ["group", "duration", "event"], rows_ab)

    dur_flag = resolve_cli_flag(["stats", "survival"], ["--duration", "--time", "--duration-col"], cwd=tmp_path)
    evt_flag = resolve_cli_flag(["stats", "survival"], ["--event", "--status", "--event-col"], cwd=tmp_path)
    grp_flag = resolve_cli_flag(["stats", "survival"], ["--group", "--group-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "survival"], ["--method", "--test"], cwd=tmp_path)

    m_km = resolve_stats_method("survival", ["km-logrank", "km_logrank", "km", "kaplan-meier", "logrank"], cwd=tmp_path)
    res_ab = run_scifig_cli(
        [
            "stats", "survival", str(tsv_ab),
            dur_flag, "duration", evt_flag, "event", grp_flag, "group", meth_flag, m_km,
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_ab, repo_root=repo_root)

    surv = res_ab["survival"]
    grp_a = next(g for g in surv["groups"] if str(g["group"]) == "A")
    assert grp_a["n"] == 6
    assert grp_a["events"] == 4
    assert grp_a["median_survival"] == pytest.approx(o10["group_a_median"], abs=1e-6)

    # Exact KM step function values & 95% CI containment
    tl = [float(x) for x in grp_a["timeline"]]
    sf = [float(x) for x in grp_a["survival_function"]]
    ci_lo = [float(x) for x in grp_a["ci_lower"]]
    ci_hi = [float(x) for x in grp_a["ci_upper"]]
    for t_check, s_exp in o10["group_a_survival"].items():
        # Right-continuous step lookup
        idx = max(i for i, tv in enumerate(tl) if tv <= t_check + 1e-9)
        assert sf[idx] == pytest.approx(s_exp, abs=1e-5)
        if t_check in o10["group_a_loglog_ci95"]:
            assert 0.0 <= ci_lo[idx] < sf[idx] < ci_hi[idx] <= 1.0
            exp_lo, exp_hi = o10["group_a_loglog_ci95"][t_check]
            assert ci_lo[idx] == pytest.approx(exp_lo, abs=5e-3)
            assert ci_hi[idx] == pytest.approx(exp_hi, abs=5e-3)

    # Exact at-risk counts — unconditionally non-empty, t=0.0 present without default, every row verified
    at_risk_rows = grp_a.get("at_risk_table") or []
    at_risk_map = {float(r["time"]): int(r["at_risk"]) for r in at_risk_rows}
    assert len(at_risk_map) >= 4, (
        f"Expected non-empty at_risk_table with >= 4 timepoints, got {at_risk_rows!r}"
    )
    assert 0.0 in at_risk_map and at_risk_map[0.0] == 6, (
        f"Expected t=0.0 with at_risk=6 in at_risk_table, got {at_risk_map!r}"
    )
    assert max(at_risk_map) >= 10.0 - 1e-9, (
        f"at_risk_table must span follow-up to t=10.0, got {at_risk_map!r}"
    )
    # Every reported row must match exact right-continuous at-risk count sum(dur >= t)
    for t_row, n_row in at_risk_map.items():
        expected_at_risk = sum(1 for dur, _ in o10["group_a"] if dur >= t_row - 1e-9)
        assert n_row == expected_at_risk, (
            f"at_risk_table mismatch at t={t_row}: expected {expected_at_risk}, got {n_row}"
        )
    # Verify Oracle O10 event times unconditionally (every O10 event time if event_table, or >=3 on regular grid)
    matched_o10 = 0
    for t_ar, n_ar in o10["group_a_at_risk"].items():
        if t_ar in at_risk_map:
            assert at_risk_map[t_ar] == n_ar
            matched_o10 += 1
    assert matched_o10 >= 3, (
        f"Expected >= 3 Oracle O10 timepoints ({list(o10['group_a_at_risk'])}) in at_risk_table, "
        f"got {at_risk_map!r}"
    )

    # 2-group Mantel-Haenszel log-rank
    lr = surv["logrank"]
    assert lr["statistic"] == pytest.approx(o10["logrank_ab_chi2"], abs=1e-3)
    assert lr["df"] == o10["logrank_ab_df"]
    assert lr["p_raw"] == pytest.approx(o10["logrank_ab_p"], abs=1e-3)

    # 3-group log-rank (df == 2, p < 0.01)
    rows_abc = rows_ab + [("C", t, e) for t, e in o10["group_c"]]
    tsv_abc = write_tsv(tmp_path / "o10_abc.tsv", ["group", "duration", "event"], rows_abc)
    res_abc = run_scifig_cli(
        [
            "stats", "survival", str(tsv_abc),
            dur_flag, "duration", evt_flag, "event", grp_flag, "group", meth_flag, m_km,
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_abc, repo_root=repo_root)
    assert res_abc["survival"]["logrank"]["df"] == 2
    assert res_abc["survival"]["logrank"]["p_raw"] < 0.01

    # Cox PH
    cox_tsv = write_tsv(
        tmp_path / "o10_cox.tsv",
        ["duration", "event", "arm_B", "age"],
        o10["cox_rows"],
    )
    cov_flag = resolve_cli_flag(["stats", "survival"], ["--covariates", "--features", "--x", "--predictors"], cwd=tmp_path)
    m_cox = resolve_stats_method("survival", ["cox", "cox_ph", "coxph"], cwd=tmp_path)
    res_cox = run_scifig_cli(
        [
            "stats", "survival", str(cox_tsv),
            dur_flag, "duration", evt_flag, "event", cov_flag, "arm_B,age", meth_flag, m_cox,
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_cox, repo_root=repo_root)
    cox_block = res_cox.get("survival", {}).get("cox") or res_cox.get("model")
    assert cox_block is not None
    assert 0.5 < float(cox_block["concordance"]) <= 1.0
    arm_coef = next(c for c in cox_block["coefficients"] if "arm" in c["term"].lower())
    assert arm_coef["hazard_ratio"] < 1.0
    assert arm_coef["hazard_ratio"] == pytest.approx(math.exp(arm_coef["estimate"]), abs=1e-4)
    assert arm_coef["ci_lower"] < arm_coef["hazard_ratio"] < arm_coef["ci_upper"] or (
        arm_coef["ci_lower"] < arm_coef["estimate"] < arm_coef["ci_upper"]
    )


# ---------------------------------------------------------------------------
# Feature #33: Agreement stats — Bland-Altman, Kappa, Shrout & Fleiss ICC (Oracle O11)
# ---------------------------------------------------------------------------


def test_f33_agreement_stats_ba_kappa_shrout_fleiss_icc(repo_root: Path, tmp_path: Path) -> None:
    """Feature #33: Bland-Altman, 3x3 Kappa, and all 6 Shrout & Fleiss (1979) Table 2 ICCs match Oracle O11."""
    o11 = ORACLE_O11_AGREEMENT
    meth_flag = resolve_cli_flag(["stats", "agreement"], ["--method", "--test"], cwd=tmp_path)
    c1_flag = resolve_cli_flag(["stats", "agreement"], ["--col1", "--x", "--rater1", "--method1"], cwd=tmp_path)
    c2_flag = resolve_cli_flag(["stats", "agreement"], ["--col2", "--y", "--rater2", "--method2"], cwd=tmp_path)

    # (a) Bland-Altman
    ba = o11["bland_altman"]
    ba_tsv = write_tsv(tmp_path / "o11_ba.tsv", ["m1", "m2"], list(zip(ba["m1"], ba["m2"])))
    m_ba = resolve_stats_method("agreement", ["bland-altman", "bland_altman", "ba"], cwd=tmp_path)
    res_ba = run_scifig_cli(
        ["stats", "agreement", str(ba_tsv), meth_flag, m_ba, c1_flag, "m1", c2_flag, "m2"],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_ba, repo_root=repo_root)
    ag_ba = res_ba["agreement"]
    assert abs(ag_ba["bias"]) == pytest.approx(ba["bias"], abs=1e-4)
    assert ag_ba["sd_diff"] == pytest.approx(ba["sd_diff"], abs=1e-4)
    if ag_ba["bias"] > 0:
        assert ag_ba["loa_lower"] == pytest.approx(ba["loa_lower"], abs=1e-4)
        assert ag_ba["loa_upper"] == pytest.approx(ba["loa_upper"], abs=1e-4)
    else:
        assert ag_ba["loa_lower"] == pytest.approx(-ba["loa_upper"], abs=1e-4)
        assert ag_ba["loa_upper"] == pytest.approx(-ba["loa_lower"], abs=1e-4)
    assert (ag_ba["loa_upper"] - ag_ba["bias"]) == pytest.approx(1.96 * ag_ba["sd_diff"], abs=1e-3)
    assert (ag_ba["bias"] - ag_ba["loa_lower"]) == pytest.approx(1.96 * ag_ba["sd_diff"], abs=1e-3)

    # (b) Cohen's Kappa (unweighted, linear, quadratic) on 3x3 matrix — UNCONDITIONAL + CI bounds
    kap = o11["kappa"]
    kap_rows = []
    for i in range(3):
        for j in range(3):
            for _ in range(kap["matrix"][i][j]):
                kap_rows.append((i, j))
    kap_tsv = write_tsv(tmp_path / "o11_kappa.tsv", ["r1", "r2"], kap_rows)
    m_kap = resolve_stats_method("agreement", ["kappa", "cohen-kappa", "cohen_kappa"], cwd=tmp_path)
    w_flag = resolve_optional_cli_flag(
        ["stats", "agreement"],
        ["--weighting", "--weights", "--weight", "--kappa-weights"],
        cwd=tmp_path,
    )
    from scifig.stats import agreement as stats_agreement

    tested_weights: set[str] = set()
    for weight, exp_k in (
        ("unweighted", kap["unweighted"]),
        ("linear", kap["linear"]),
        ("quadratic", kap["quadratic"]),
    ):
        if w_flag is not None or weight == "unweighted":
            cmd_k = ["stats", "agreement", str(kap_tsv), meth_flag, m_kap, c1_flag, "r1", c2_flag, "r2"]
            if w_flag is not None:
                cmd_k.extend([w_flag, weight])
            res_k = run_scifig_cli(cmd_k, cwd=tmp_path).assert_ok()
        else:
            # CLI weighting flag not matched by known aliases — unconditionally verify via Python API
            kappa_fn = (
                getattr(stats_agreement, "cohen_kappa", None)
                or getattr(stats_agreement, "kappa", None)
                or getattr(stats_agreement, "compute_kappa", None)
            )
            assert callable(kappa_fn), (
                "Weighted Kappa must be exposed via `scifig stats agreement --weighting` "
                "or scifig.stats.agreement.{cohen_kappa,kappa,compute_kappa}()"
            )
            r1_vals = [r[0] for r in kap_rows]
            r2_vals = [r[1] for r in kap_rows]
            res_k = call_with_supported_kwargs(
                kappa_fn,
                r1_vals,
                r2_vals,
                required_alias_kwargs={("weighting", "weights", "weight"): weight},
            )
        validate_stats_json_payload(res_k, repo_root=repo_root)
        ag_k = res_k["agreement"]
        k_val = float(ag_k["kappa"])
        assert k_val == pytest.approx(exp_k, abs=1e-4), (
            f"Kappa ({weight}): expected {exp_k}, got {k_val}"
        )
        assert ag_k.get("ci_lower") is not None and ag_k.get("ci_upper") is not None, (
            f"Kappa ({weight}) must report 95% CI bounds: {ag_k!r}"
        )
        assert -1.0 <= float(ag_k["ci_lower"]) < k_val < float(ag_k["ci_upper"]) <= 1.0, (
            f"Invalid Kappa ({weight}) CI bounds: [{ag_k['ci_lower']}, {ag_k['ci_upper']}] around {k_val}"
        )
        tested_weights.add(weight)

    assert tested_weights == {"unweighted", "linear", "quadratic"}

    # (c) Shrout & Fleiss (1979) Table 2 — ALL 6 ICC models exact to 1e-4
    sf = o11["icc_shrout_fleiss_1979"]

    icc_fn = getattr(stats_agreement, "icc", None) or getattr(stats_agreement, "compute_icc", None)
    assert callable(icc_fn), "scifig.stats.agreement must expose icc() or compute_icc()"

    computed: dict[str, float] = {}
    for model_name, expected_icc in sf["models"].items():
        res_icc = call_with_supported_kwargs(
            icc_fn,
            sf["matrix"],
            required_alias_kwargs={("model", "icc_model"): model_name},
        )
        validate_stats_json_payload(res_icc, repo_root=repo_root)
        ag = res_icc["agreement"]
        val = float(ag["icc"])
        computed[model_name] = val
        assert val == pytest.approx(expected_icc, abs=1e-4), (
            f"Shrout & Fleiss {model_name}: expected {expected_icc}, got {val}"
        )
        expected_f = sf["f_oneway"] if model_name.startswith("ICC(1,") else sf["f_twoway"]
        assert float(ag["f_statistic"]) == pytest.approx(expected_f, abs=1e-4), (
            f"Shrout & Fleiss {model_name} F-statistic: expected {expected_f}, got {ag['f_statistic']}"
        )
        assert float(ag["ci_lower"]) < val < float(ag["ci_upper"])

    assert computed["ICC(1,1)"] < computed["ICC(2,1)"] < computed["ICC(3,1)"]
    assert computed["ICC(1,1)"] < computed["ICC(1,k)"]
    assert computed["ICC(2,1)"] < computed["ICC(2,k)"]
    assert computed["ICC(3,1)"] < computed["ICC(3,k)"]


# ---------------------------------------------------------------------------
# Feature #34: Kaplan-Meier with censoring, CI & risk table (improved)
# ---------------------------------------------------------------------------


def test_f34_kaplan_meier_censoring_ci_risk_table(tmp_path: Path) -> None:
    """Feature #34: KM renders censoring ticks, 95% CI ribbon, aligned risk table, explicit log-rank p."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_kaplan_meier
    from scifig.template_plots import render_template

    o10 = ORACLE_O10_SURVIVAL
    rows = [("A", t, e) for t, e in o10["group_a"]] + [("B", t, e) for t, e in o10["group_b"]]
    km_tsv = write_tsv(tmp_path / "km.tsv", ["group", "duration", "event"], rows)

    # Generate real survival stats.json via CLI
    dur_flag = resolve_cli_flag(["stats", "survival"], ["--duration", "--time", "--duration-col"], cwd=tmp_path)
    evt_flag = resolve_cli_flag(["stats", "survival"], ["--event", "--status", "--event-col"], cwd=tmp_path)
    grp_flag = resolve_cli_flag(["stats", "survival"], ["--group", "--group-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "survival"], ["--method", "--test"], cwd=tmp_path)
    m_km = resolve_stats_method("survival", ["km-logrank", "km_logrank", "km", "kaplan-meier"], cwd=tmp_path)
    stats_path = tmp_path / "km_stats.json"
    km_stats = run_scifig_cli(
        [
            "stats", "survival", str(km_tsv),
            dur_flag, "duration", evt_flag, "event", grp_flag, "group", meth_flag, m_km,
            "--out", str(stats_path),
        ],
        cwd=tmp_path,
    ).assert_ok()

    fig, (ax_km, ax_risk) = plt.subplots(2, 1, figsize=(6.0, 5.2), gridspec_kw={"height_ratios": [3.5, 1.0]})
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

    from matplotlib.collections import LineCollection, PathCollection, PolyCollection

    assert len(ax_km.lines) >= 2, "KM curves missing"
    ci_polys = [c for c in ax_km.collections if isinstance(c, PolyCollection)]
    assert len(ci_polys) >= 1, "Expected 95% CI shaded PolyCollection on KM axes"

    # Explicit censoring marker/tick verification (O10 Group A has 2 censored, Group B has 3 censored)
    censor_lines = [ln for ln in ax_km.lines if ln.get_marker() not in (None, "", "None")]
    censor_scatters = [
        c for c in ax_km.collections
        if isinstance(c, PathCollection) and len(c.get_offsets()) > 0
    ]
    censor_vlines = [
        c for c in ax_km.collections
        if isinstance(c, LineCollection) and len(c.get_segments()) > 0
    ]
    assert censor_lines or censor_scatters or censor_vlines, (
        "KM plot with show_censoring=True must render censoring markers/ticks "
        "(marker Line2D, PathCollection, or LineCollection)"
    )

    km_texts = " | ".join(extract_axes_texts(ax_km))
    assert "0.028" in km_texts or "p =" in km_texts.lower(), (
        f"Expected explicit log-rank p-value (~0.028) on KM plot: {km_texts!r}"
    )
    assert "*" not in km_texts, "Survival KM plot must NEVER use star-only notation"

    # Inspect risk table body texts (ax_risk.texts / ax_risk.tables) and y-labels, EXCLUDING x-tick labels
    fig.canvas.draw()
    risk_body_texts = [t.get_text().strip() for t in ax_risk.texts if t.get_text().strip()]
    for tbl in getattr(ax_risk, "tables", ()):
        for cell in tbl.get_celld().values():
            ct = cell.get_text().get_text().strip()
            if ct:
                risk_body_texts.append(ct)
    risk_ylabels = [t.get_text().strip() for t in ax_risk.get_yticklabels() if t.get_text().strip()]
    risk_body_joined = " | ".join(risk_body_texts)
    risk_non_xtick = " | ".join(risk_body_texts + risk_ylabels)
    assert risk_body_texts, "Risk table axes must render at-risk text cells (excluding x-tick labels)"
    assert "6" in risk_body_joined, (
        f"Expected initial at-risk count '6' in ax_risk.texts (excluding x-ticks): {risk_body_texts!r}"
    )
    assert any(tok in risk_body_texts for tok in ("4", "3", "5")), (
        f"Expected follow-up at-risk counts in ax_risk.texts: {risk_body_texts!r}"
    )
    assert "A" in risk_non_xtick and "B" in risk_non_xtick, (
        f"Expected group labels 'A' and 'B' in risk table (ax_risk.texts/yticklabels): {risk_non_xtick!r}"
    )

    out_pdf = tmp_path / "km_full.pdf"
    out_png = tmp_path / "km_full.png"
    render_template("kaplan-meier", km_tsv, out_pdf, options={"stats": str(stats_path), "show_risk_table": True})
    render_template("kaplan-meier", km_tsv, out_png, options={"stats": str(stats_path), "show_risk_table": True})
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)
    pdf_txt = extract_pdf_text(out_pdf)
    assert "p =" in pdf_txt.lower() or "0.028" in pdf_txt


# ---------------------------------------------------------------------------
# Feature #35: Unified Forest plot OR/RR/HR & CI (improved)
# ---------------------------------------------------------------------------


def test_f35_unified_forest_plot_or_rr_hr(tmp_path: Path) -> None:
    """Feature #35: Forest plot supports log/linear scale, null line, Estimate/CI/p/n, summary diamond."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_forest_plot
    from scifig.template_plots import render_template

    labels = ["Age > 65", "Stage III/IV", "Treatment Arm", "Overall"]
    estimates = [1.45, 1.82, 0.58, 0.72]
    lower = [1.05, 1.25, 0.39, 0.55]
    upper = [2.01, 2.65, 0.86, 0.94]
    p_values = [0.024, 0.002, 0.007, 0.016]
    ns = [120, 120, 120, 120]

    # Log scale (HR/OR)
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_forest_plot,
            ax,
            labels,
            estimates,
            lower,
            upper,
            alias_kwargs={
                ("null_value", "null"): 1.0,
                ("p_values", "pvals", "p_vals"): p_values,
                ("n_values", "ns", "sample_sizes"): ns,
            },
            log_scale=True,
            summary_rows=[3],
            xlabel="Hazard Ratio (95% CI)",
        )
    assert ax.get_xscale() == "log"
    # Vertical null line at x == 1.0 (both x endpoints == 1.0 and non-zero vertical span)
    vlines = [
        ln for ln in ax.lines
        if len(ln.get_xdata()) == 2
        and abs(float(ln.get_xdata()[0]) - 1.0) < 1e-6
        and abs(float(ln.get_xdata()[1]) - 1.0) < 1e-6
        and abs(float(ln.get_ydata()[1]) - float(ln.get_ydata()[0])) > 1e-6
    ]
    assert vlines, "Expected vertical null line at x=1.0 (both xdata endpoints equal to 1.0)"
    forest_texts = " | ".join(extract_axes_texts(ax))
    assert "Age > 65" in forest_texts and "Overall" in forest_texts
    assert any(tok in forest_texts for tok in ("1.45", "0.72", "0.024", "0.002")), (
        f"Expected rendered estimate/CI/p-value annotations on forest plot: {forest_texts!r}"
    )

    # Linear scale (mean difference, null=0.0)
    fig_lin, ax_lin = plt.subplots(figsize=(6.5, 3.8))
    with assert_no_plt_figure_calls():
        call_with_supported_kwargs(
            make_forest_plot,
            ax_lin,
            ["Cohort A", "Cohort B"],
            [-1.2, 2.4],
            [-2.5, 0.8],
            [0.1, 4.0],
            alias_kwargs={("null_value", "null"): 0.0},
            log_scale=False,
        )
    assert ax_lin.get_xscale() == "linear"

    # Template render
    forest_tsv = write_tsv(
        tmp_path / "forest.tsv",
        ["label", "estimate", "lower", "upper", "p_value", "n"],
        list(zip(labels, estimates, lower, upper, p_values, ns)),
    )
    out_pdf = tmp_path / "forest.pdf"
    out_png = tmp_path / "forest.png"
    render_template("forest-simple", forest_tsv, out_pdf, options={"log_scale": True})
    render_template("forest-simple", forest_tsv, out_png, options={"log_scale": True})
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #36: Bland-Altman plot
# ---------------------------------------------------------------------------


def test_f36_bland_altman_plot(tmp_path: Path) -> None:
    """Feature #36: Bland-Altman plots exact (mean, diff) points, bias & ±1.96 SD LoA lines matching Oracle O11."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.plots import make_bland_altman
    from scifig.template_plots import render_template

    ba = ORACLE_O11_AGREEMENT["bland_altman"]
    fig, ax = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(call_with_supported_kwargs, make_bland_altman, ax, ba["m1"], ba["m2"])

    offs = np.vstack([c.get_offsets() for c in ax.collections if len(c.get_offsets()) > 0])
    assert len(offs) == len(ba["m1"])
    expected_means = np.array([(a + b) / 2.0 for a, b in zip(ba["m1"], ba["m2"])])
    expected_diffs = np.array([a - b for a, b in zip(ba["m1"], ba["m2"])])
    assert np.allclose(np.sort(offs[:, 0]), np.sort(expected_means), atol=1e-4)
    assert (
        np.allclose(np.sort(offs[:, 1]), np.sort(expected_diffs), atol=1e-4)
        or np.allclose(np.sort(offs[:, 1]), np.sort(-expected_diffs), atol=1e-4)
    )

    # Horizontal lines at bias, loa_upper, and loa_lower with consistent bias sign
    h_ys = [
        float(ln.get_ydata()[0])
        for ln in ax.lines
        if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
    ]
    bias_matches = [y for y in h_ys if abs(abs(y) - ba["bias"]) < 1e-3]
    assert bias_matches, f"Missing bias line ~±{ba['bias']} in {h_ys}"
    sign = 1.0 if bias_matches[0] >= 0.0 else -1.0
    assert any(abs(y - sign * ba["loa_upper"]) < 1e-3 for y in h_ys), (
        f"Missing upper LoA ~{sign * ba['loa_upper']:.4f} in {h_ys}"
    )
    assert any(abs(y - sign * ba["loa_lower"]) < 1e-3 for y in h_ys), (
        f"Missing lower LoA ~{sign * ba['loa_lower']:.4f} in {h_ys}"
    )

    tsv = write_tsv(tmp_path / "ba.tsv", ["method1", "method2"], list(zip(ba["m1"], ba["m2"])))
    out_pdf = tmp_path / "ba.pdf"
    out_png = tmp_path / "ba.png"
    render_template("bland-altman", tsv, out_pdf)
    render_template("bland-altman", tsv, out_png)
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #37: Waterfall plot (RECIST)
# ---------------------------------------------------------------------------


def test_f37_waterfall_plot_recist(tmp_path: Path) -> None:
    """Feature #37: Waterfall sorts bars descending and renders RECIST +20% and -30% reference lines."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_waterfall_plot
    from scifig.template_plots import render_template

    unsorted_changes = [-60.0, 35.0, -32.0, 10.0, -80.0, 22.0]
    patients = [f"P{i + 1}" for i in range(len(unsorted_changes))]
    responses = ["PR", "PD", "PR", "SD", "CR", "PD"]

    fig, ax = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_waterfall_plot,
            ax,
            unsorted_changes,
            labels=patients,
            groups=responses,
        )

    from matplotlib.patches import Rectangle

    bar_heights = [float(p.get_height()) for p in ax.patches if isinstance(p, Rectangle)]
    assert bar_heights == pytest.approx(sorted(unsorted_changes, reverse=True), abs=1e-6)

    h_ys = [
        float(ln.get_ydata()[0])
        for ln in ax.lines
        if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
    ]
    assert any(abs(y - 20.0) < 1e-5 for y in h_ys), f"Missing RECIST +20% line in {h_ys}"
    assert any(abs(y + 30.0) < 1e-5 for y in h_ys), f"Missing RECIST -30% line in {h_ys}"

    tsv = write_tsv(
        tmp_path / "waterfall.tsv",
        ["patient", "change", "response"],
        list(zip(patients, unsorted_changes, responses)),
    )
    out_pdf = tmp_path / "waterfall.pdf"
    out_png = tmp_path / "waterfall.png"
    render_template("waterfall", tsv, out_pdf)
    render_template("waterfall", tsv, out_png)
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #38: Swimmer plot & patient-timeline backward compatibility
# ---------------------------------------------------------------------------


def test_f38_swimmer_plot_and_patient_timeline_compat(tmp_path: Path) -> None:
    """Feature #38: Swimmer renders sorted durations, ongoing markers & milestones; patient-timeline intact."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_swimmer_plot
    from scifig.template_plots import render_template

    swim_rows = [
        {"patient": "P1", "duration": 6.0, "group": "Ctrl", "ongoing": 0, "event_time": 3.0, "event_label": "PD"},
        {"patient": "P2", "duration": 18.0, "group": "Tx", "ongoing": 1, "event_time": 6.0, "event_label": "PR"},
        {"patient": "P3", "duration": 12.0, "group": "Tx", "ongoing": 0, "event_time": 4.0, "event_label": "PR"},
        {"patient": "P4", "duration": 22.0, "group": "Tx", "ongoing": 1, "event_time": 8.0, "event_label": "CR"},
    ]

    fig, ax = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(call_with_supported_kwargs, make_swimmer_plot, ax, swim_rows)

    from matplotlib.patches import Rectangle

    rect_patches = [p for p in ax.patches if isinstance(p, Rectangle)]
    bar_widths = [float(p.get_width()) for p in rect_patches]
    assert len(bar_widths) == 4
    # Sorted ascending or descending by duration
    assert bar_widths == sorted(bar_widths) or bar_widths == sorted(bar_widths, reverse=True)
    # Ongoing markers (including FancyArrow patches) and/or event milestone markers present
    has_markers = (
        bool(ax.collections)
        or bool(ax.texts)
        or any(not isinstance(p, Rectangle) for p in ax.patches)
        or any(ln.get_marker() not in (None, "", "None") for ln in ax.lines)
    )
    assert has_markers, "Swimmer plot must render ongoing arrows and/or milestone event markers"

    swim_tsv = write_tsv(
        tmp_path / "swimmer.tsv",
        ["patient", "duration", "group", "ongoing", "event_time", "event_label"],
        swim_rows,
    )
    swim_pdf = tmp_path / "swimmer.pdf"
    swim_png = tmp_path / "swimmer.png"
    render_template("swimmer", swim_tsv, swim_pdf)
    render_template("swimmer", swim_tsv, swim_png)
    assert_valid_pdf(swim_pdf)
    assert_valid_png(swim_png)
    assert_qc_clean(swim_pdf, allow_warnings=True)

    # Backward compatibility: legacy patient-timeline template remains 100% functional
    tl_tsv = write_tsv(
        tmp_path / "timeline.tsv",
        ["row", "start", "end", "label"],
        [("P1", 0, 5, "Induction"), ("P1", 5, 14, "Maintenance"), ("P2", 0, 10, "Induction")],
    )
    tl_pdf = tmp_path / "timeline.pdf"
    render_template("patient-timeline", tl_tsv, tl_pdf)
    assert_valid_pdf(tl_pdf)


# ---------------------------------------------------------------------------
# Feature #39: Spider plot & longitudinal trajectories
# ---------------------------------------------------------------------------


def test_f39_spider_plot_longitudinal_trajectories(tmp_path: Path) -> None:
    """Feature #39: Spider plot draws 5 patient trajectories, RECIST lines, preserves missing-visit gaps."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_spider_plot
    from scifig.template_plots import render_template

    spider_rows = [
        # P1 complete
        {"patient": "P1", "time": 0, "change": 0.0, "group": "Tx"},
        {"patient": "P1", "time": 4, "change": -20.0, "group": "Tx"},
        {"patient": "P1", "time": 8, "change": -42.0, "group": "Tx"},
        # P2 misses week 4 (deliberate gap — must NOT inject fabricated 0.0 at week 4)
        {"patient": "P2", "time": 0, "change": 0.0, "group": "Tx"},
        {"patient": "P2", "time": 8, "change": -35.0, "group": "Tx"},
        # P3-P5
        {"patient": "P3", "time": 0, "change": 0.0, "group": "Ctrl"},
        {"patient": "P3", "time": 4, "change": 15.0, "group": "Ctrl"},
        {"patient": "P3", "time": 8, "change": 28.0, "group": "Ctrl"},
        {"patient": "P4", "time": 0, "change": 0.0, "group": "Ctrl"},
        {"patient": "P4", "time": 4, "change": 8.0, "group": "Ctrl"},
        {"patient": "P4", "time": 8, "change": 12.0, "group": "Ctrl"},
        {"patient": "P5", "time": 0, "change": 0.0, "group": "Tx"},
        {"patient": "P5", "time": 4, "change": -10.0, "group": "Tx"},
        {"patient": "P5", "time": 8, "change": -15.0, "group": "Tx"},
    ]

    fig, ax = plt.subplots()
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(call_with_supported_kwargs, make_spider_plot, ax, spider_rows)

    # At least 5 trajectory lines + RECIST horizontal lines (+20, -30)
    traj_lines = [ln for ln in ax.lines if len(ln.get_xdata()) >= 2 and float(ln.get_xdata()[0]) == 0.0]
    assert len(traj_lines) >= 5, f"Expected 5 patient trajectory lines, found {len(traj_lines)}"
    # Verify P2's trajectory has exactly 2 observed points (no fabricated week 4)
    p2_candidates = [ln for ln in traj_lines if list(ln.get_xdata()) == [0.0, 8.0]]
    assert len(p2_candidates) == 1, "Patient P2 trajectory should contain only observed timepoints [0, 8]"

    h_ys = [
        float(ln.get_ydata()[0])
        for ln in ax.lines
        if len(ln.get_ydata()) == 2 and abs(float(ln.get_ydata()[0]) - float(ln.get_ydata()[1])) < 1e-6
    ]
    assert any(abs(y - 20.0) < 1e-5 for y in h_ys)
    assert any(abs(y + 30.0) < 1e-5 for y in h_ys)

    tsv = write_tsv(tmp_path / "spider.tsv", ["patient", "time", "change", "group"], spider_rows)
    out_pdf = tmp_path / "spider.pdf"
    out_png = tmp_path / "spider.png"
    render_template("spider-trajectory", tsv, out_pdf)
    render_template("spider-trajectory", tsv, out_png)
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)


# ---------------------------------------------------------------------------
# Feature #40: Proportions comparison with Wilson/Clopper-Pearson CI
# ---------------------------------------------------------------------------


def test_f40_proportions_comparison_with_ci(tmp_path: Path) -> None:
    """Feature #40: Proportions plot displays exact Wilson CI (Oracle O1), explicit k/n denominators, [0,1] scale."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_proportions_plot
    from scifig.template_plots import render_template

    o1_prop = ORACLE_O1_DESCRIPTIVE["proportion"]
    prop_rows = [
        {"group": "Treatment", "events": 15, "total": 20},
        {"group": "Control", "events": 4, "total": 20},
    ]
    fisher_stats = {
        "schema_version": 1,
        "analysis_id": "t1_prop_fisher_001",
        "method": "fisher_exact",
        "engine": {"name": "scipy", "version": "1.14.0"},
        "comparisons": [
            {
                "group1": "Treatment",
                "group2": "Control",
                "method": "fisher_exact",
                "statistic": 12.0,
                "p_raw": 0.0012,
                "p_adjusted": 0.0012,
                "adjustment_method": "none",
                "significant": True,
                "alpha": 0.05,
                "n1": 20,
                "n2": 20,
            }
        ],
    }
    stats_path = write_json(tmp_path / "prop_stats.json", fisher_stats)

    fig, ax = plt.subplots()
    with assert_no_plt_figure_calls():
        ret = assert_no_stray_figures(
            call_with_supported_kwargs,
            make_proportions_plot,
            ax,
            prop_rows,
            ci_method="wilson",
            alias_kwargs={("stats", "stats_result"): fisher_stats},
        )

    ymin, ymax = ax.get_ylim()
    assert ymin >= -0.05 and ymax >= 1.0
    texts = " | ".join(extract_axes_texts(ax))
    assert "15/20" in texts and "4/20" in texts, f"Explicit k/n denominators missing: {texts!r}"
    assert "0.001" in texts or "p =" in texts.lower()

    # Verify Wilson CI for Treatment (15/20) matches Oracle O1 [0.53130, 0.88814]
    checked_wilson = False
    if isinstance(ret, dict) and "proportions" in ret:
        tx_entry = next(p for p in ret["proportions"] if p["group"] == "Treatment")
        assert tx_entry["ci_lower"] == pytest.approx(o1_prop["wilson_ci95"][0], abs=1e-4)
        assert tx_entry["ci_upper"] == pytest.approx(o1_prop["wilson_ci95"][1], abs=1e-4)
        checked_wilson = True

    # Unconditional Matplotlib errorbar artist y-extent check (works even if ret is Axes/None)
    tx_x = _resolve_group_x(ax, "Treatment", fallback_index=0)
    all_segs = _extract_vertical_errorbar_segments(ax)
    tx_segs = [
        s for s in all_segs
        if abs(s["x"] - tx_x) < 0.35 and s["y_low"] < o1_prop["p_hat"] < s["y_high"]
    ]
    assert tx_segs, (
        f"Expected vertical Wilson 95% CI errorbar for Treatment (p=0.75) near x={tx_x}; "
        f"observed segments={all_segs!r}"
    )
    tx_ci_seg = max(tx_segs, key=lambda s: s["span"])
    assert tx_ci_seg["y_low"] == pytest.approx(o1_prop["wilson_ci95"][0], abs=1e-3), (
        f"Treatment lower Wilson CI {tx_ci_seg['y_low']:.5f} != expected {o1_prop['wilson_ci95'][0]:.5f}"
    )
    assert tx_ci_seg["y_high"] == pytest.approx(o1_prop["wilson_ci95"][1], abs=1e-3), (
        f"Treatment upper Wilson CI {tx_ci_seg['y_high']:.5f} != expected {o1_prop['wilson_ci95'][1]:.5f}"
    )
    checked_wilson = True
    assert checked_wilson

    tsv = write_tsv(tmp_path / "proportions.tsv", ["group", "events", "total"], prop_rows)
    out_pdf = tmp_path / "proportions.pdf"
    out_png = tmp_path / "proportions.png"
    render_template("proportions-ci", tsv, out_pdf, options={"ci_method": "wilson", "stats": str(stats_path)})
    render_template("proportions-ci", tsv, out_png, options={"ci_method": "wilson"})
    assert_valid_pdf(out_pdf)
    assert_valid_png(out_png)
    assert_qc_clean(out_pdf, allow_warnings=True)
    assert "15/20" in extract_pdf_text(out_pdf)
