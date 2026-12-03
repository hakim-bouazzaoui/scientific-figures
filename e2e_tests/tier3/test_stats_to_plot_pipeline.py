"""Tier 3 E2E Pairwise Matrix — Statistical CLI -> stats.json -> Brackets & Plot Templates."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pytest

from e2e_tests.fixtures_data import (
    ORACLE_O2_INDEPENDENT,
    ORACLE_O3_PAIRED,
    ORACLE_O10_SURVIVAL,
    write_tsv,
)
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
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier3]


def test_cli_compare_independent_to_column_scatter_pdf_svg(
    repo_root: Path, tmp_path: Path
) -> None:
    """CLI `stats compare` (Welch) -> validated stats.json -> column-scatter PDF & SVG with explicit p."""
    from scifig.template_plots import render_template

    o2 = ORACLE_O2_INDEPENDENT
    data_tsv = write_tsv(
        tmp_path / "indep_o2.tsv",
        ["group", "value"],
        [("A", v) for v in o2["group_a"]] + [("B", v) for v in o2["group_b"]],
    )

    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    m_welch = resolve_stats_method("compare", ["welch", "welch_t", "welch-t"], cwd=tmp_path)

    stats_path = tmp_path / "stats_welch.json"
    stdout_payload = run_scifig_cli(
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

    assert stats_path.is_file(), "CLI --out did not write stats_welch.json"
    file_payload = json.loads(stats_path.read_text(encoding="utf-8"))
    validate_stats_json_payload(stdout_payload, repo_root=repo_root)
    validate_stats_json_payload(file_payload, repo_root=repo_root)
    assert file_payload["analysis_id"] == stdout_payload["analysis_id"]

    # Validate via CLI `scifig stats validate`
    val_res = run_scifig_cli(["stats", "validate", str(stats_path)], cwd=tmp_path).assert_ok()
    assert val_res.get("valid") is True or val_res.get("ok") is True

    comp = find_comparison(file_payload, "A", "B")
    p_raw = float(comp["p_raw"])
    assert p_raw == pytest.approx(o2["welch_p"], abs=1e-4)

    out_pdf = tmp_path / "col_scatter_welch.pdf"
    out_svg = tmp_path / "col_scatter_welch.svg"
    opts = {"stats": str(stats_path), "annotation_style": "explicit_p"}
    render_template("column-scatter", data_tsv, out_pdf, options=opts)
    render_template("column-scatter", data_tsv, out_svg, options=opts)

    assert_valid_pdf(out_pdf)
    assert_valid_svg(out_svg)
    assert_qc_clean(out_pdf, allow_warnings=True)
    assert_qc_clean(out_svg, allow_warnings=True)

    pdf_txt = extract_pdf_text(out_pdf)
    svg_txt = extract_svg_text(out_svg)
    for fmt_label, text_blob in (("PDF", pdf_txt), ("SVG", svg_txt)):
        lowered = text_blob.lower()
        assert re.search(r"\bp\s*(?:=|<|≤)", lowered), (
            f"Expected Nature/NEJM explicit p-value in {fmt_label} text: {text_blob!r}"
        )
        assert "0.002" in text_blob or "0.0019" in text_blob, (
            f"Expected real Welch p (~0.00193 -> 0.002) in {fmt_label} text: {text_blob!r}"
        )
        assert "*" not in text_blob, (
            f"explicit_p mode must not render star notation in {fmt_label}: {text_blob!r}"
        )


def test_cli_multi_group_tukey_brackets_non_overlap_and_headroom(
    repo_root: Path, tmp_path: Path
) -> None:
    """4-group Tukey 6-pair brackets never overlap or clip, and use_adjusted toggles borderline ns vs *."""
    import matplotlib.pyplot as plt

    from scifig.plots import add_stat_brackets, make_box_plot
    from scifig.style import apply_publication_style

    # Part A: 4 well-separated groups -> 6 all-significant Tukey pairwise comparisons
    group_dict = {
        "G1": [8.5, 9.2, 9.8, 10.0, 10.2, 10.6, 11.0, 11.5],
        "G2": [14.5, 15.1, 15.7, 16.0, 16.3, 16.7, 17.1, 17.6],
        "G3": [20.4, 21.0, 21.6, 22.0, 22.4, 22.8, 23.2, 23.6],
        "G4": [26.5, 27.1, 27.7, 28.0, 28.3, 28.7, 29.1, 29.5],
    }
    tukey_tsv = write_tsv(
        tmp_path / "four_groups_tukey.tsv",
        ["group", "value"],
        [(grp, val) for grp, vals in group_dict.items() for val in vals],
    )

    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    ph_flag = resolve_cli_flag(["stats", "compare"], ["--posthoc", "--post-hoc"], cwd=tmp_path)
    m_anova = resolve_stats_method("compare", ["anova", "oneway_anova", "one-way-anova"], cwd=tmp_path)
    m_tukey = resolve_stats_method("compare", ["tukey", "tukey_hsd", "tukey-hsd"], cwd=tmp_path)

    tukey_stats_path = tmp_path / "stats_tukey.json"
    tukey_payload = run_scifig_cli(
        [
            "stats",
            "compare",
            str(tukey_tsv),
            grp_flag,
            "group",
            val_flag,
            "value",
            meth_flag,
            m_anova,
            ph_flag,
            m_tukey,
            "--out",
            str(tukey_stats_path),
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(tukey_payload, repo_root=repo_root)

    comparisons = tukey_payload.get("comparisons") or []
    assert len(comparisons) == 6, f"Expected 6 pairwise Tukey comparisons for 4 groups, got {len(comparisons)}"
    checked_pairs = 0
    for comp in comparisons:
        p_raw = comp.get("p_raw")
        p_adj = comp.get("p_adjusted")
        assert p_raw is not None and math.isfinite(float(p_raw)), f"Missing finite p_raw in {comp!r}"
        assert p_adj is not None and math.isfinite(float(p_adj)), f"Missing finite p_adjusted in {comp!r}"
        assert float(p_adj) < 0.05, f"Expected separated 4-group pair to be significant: {comp!r}"
        checked_pairs += 1
    assert checked_pairs == 6

    apply_publication_style()
    fig, ax = plt.subplots(figsize=(6.8, 5.2))
    with assert_no_plt_figure_calls():
        assert_no_stray_figures(
            call_with_supported_kwargs,
            make_box_plot,
            ax,
            group_dict,
            show_points=True,
            seed=42,
        )
        ymax_before = ax.get_ylim()[1]
        assert_no_stray_figures(
            add_stat_brackets,
            ax,
            tukey_payload,
            style="stars",
            domain_context="experimental",
            use_adjusted=True,
            show_ns=True,
        )

    assert ax.get_ylim()[1] > ymax_before, "6-bracket Tukey plot must expand y-axis headroom"
    assert_no_bracket_overlap(ax, min_brackets=6)
    assert_y_headroom_contains_brackets(ax)

    out_pdf = tmp_path / "tukey_6brackets.pdf"
    out_svg = tmp_path / "tukey_6brackets.svg"
    fig.savefig(out_pdf, bbox_inches="tight")
    fig.savefig(out_svg, bbox_inches="tight")
    assert_valid_pdf(out_pdf)
    assert_valid_svg(out_svg)
    assert_qc_clean(out_pdf, allow_warnings=True)
    assert_qc_clean(out_svg, allow_warnings=True)

    # Part B: Real CLI borderline pair (p_raw = 0.03577 < 0.05 vs p_holm = 0.10730 >= 0.05)
    # 4 strictly non-overlapping groups of 12 obs -> Dunn+Holm produces exact borderline consecutive pairs.
    borderline_groups = {
        "B1": [float(i) for i in range(1, 13)],
        "B2": [float(i) for i in range(13, 25)],
        "B3": [float(i) for i in range(25, 37)],
        "B4": [float(i) for i in range(37, 49)],
    }
    borderline_tsv = write_tsv(
        tmp_path / "four_groups_dunn_borderline.tsv",
        ["group", "value"],
        [(grp, val) for grp, vals in borderline_groups.items() for val in vals],
    )
    corr_flag = resolve_cli_flag(
        ["stats", "compare"], ["--correction", "--adjust", "--p-adjust"], cwd=tmp_path
    )
    m_kw = resolve_stats_method("compare", ["kruskal", "kruskal_wallis", "kruskal-wallis"], cwd=tmp_path)
    m_dunn = resolve_stats_method("compare", ["dunn"], cwd=tmp_path)
    m_holm = resolve_stats_method("compare", ["holm"], cwd=tmp_path)

    borderline_payload = run_scifig_cli(
        [
            "stats",
            "compare",
            str(borderline_tsv),
            grp_flag,
            "group",
            val_flag,
            "value",
            meth_flag,
            m_kw,
            ph_flag,
            m_dunn,
            corr_flag,
            m_holm,
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(borderline_payload, repo_root=repo_root)

    b1_b2 = find_comparison(borderline_payload, "B1", "B2")
    assert float(b1_b2["p_raw"]) == pytest.approx(0.035767, abs=2e-3)
    assert float(b1_b2["p_adjusted"]) == pytest.approx(0.107302, abs=5e-3)
    assert float(b1_b2["p_raw"]) < 0.05 <= float(b1_b2["p_adjusted"])

    # Isolate the borderline B1 vs B2 comparison into a valid single-comparison payload
    # so bracket text reflects that exact pair unambiguously under use_adjusted=True vs False.
    single_borderline = {
        **borderline_payload,
        "comparisons": [b1_b2],
    }
    validate_stats_json_payload(single_borderline, repo_root=repo_root)

    fig_adj, ax_adj = plt.subplots(figsize=(5.5, 4.2))
    call_with_supported_kwargs(make_box_plot, ax_adj, borderline_groups, show_points=False)
    add_stat_brackets(
        ax_adj,
        single_borderline,
        style="stars",
        domain_context="experimental",
        use_adjusted=True,
        show_ns=True,
    )
    assert_no_bracket_overlap(ax_adj, min_brackets=1)
    assert_y_headroom_contains_brackets(ax_adj)
    adj_labels = [t.get_text().strip().lower() for t in ax_adj.texts if t.get_text().strip()]
    assert any(lbl in ("ns", "n.s.") for lbl in adj_labels), (
        f"Expected 'ns' for borderline pair (p_adj={b1_b2['p_adjusted']:.4f} >= 0.05) with use_adjusted=True; "
        f"got {adj_labels!r}"
    )
    assert "*" not in " ".join(adj_labels), (
        f"Borderline pair with p_adj >= 0.05 must NOT show '*' under use_adjusted=True: {adj_labels!r}"
    )
    plt.close(fig_adj)

    fig_raw, ax_raw = plt.subplots(figsize=(5.5, 4.2))
    call_with_supported_kwargs(make_box_plot, ax_raw, borderline_groups, show_points=False)
    add_stat_brackets(
        ax_raw,
        single_borderline,
        style="stars",
        domain_context="experimental",
        use_adjusted=False,
        show_ns=True,
    )
    assert_no_bracket_overlap(ax_raw, min_brackets=1)
    assert_y_headroom_contains_brackets(ax_raw)
    raw_labels = [t.get_text().strip() for t in ax_raw.texts if t.get_text().strip()]
    assert "*" in raw_labels, (
        f"Expected '*' for borderline pair (p_raw={b1_b2['p_raw']:.4f} < 0.05) with use_adjusted=False; "
        f"got {raw_labels!r}"
    )
    plt.close(fig_raw)


def test_cli_paired_to_paired_change_bracket_with_incomplete_subject(
    repo_root: Path, tmp_path: Path
) -> None:
    """Paired CLI excludes 1 incomplete subject explicitly, records count, and feeds paired-change PDF/SVG."""
    from scifig.template_plots import render_template

    o3 = ORACLE_O3_PAIRED
    rows: list[tuple[str, str, float]] = []
    for subj, v_pre, v_post in zip(o3["subjects"], o3["pre"], o3["post"]):
        rows.append((subj, "pre", v_pre))
        rows.append((subj, "post", v_post))
    # Deliberate incomplete subject: S7 has only 'pre' (missing 'post')
    rows.append(("S7_incomplete", "pre", 15.5))

    paired_tsv = write_tsv(tmp_path / "paired_incomplete.tsv", ["subject", "state", "value"], rows)

    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    subj_flag = resolve_cli_flag(
        ["stats", "compare"], ["--subject", "--subject-col", "--id", "--pair-id"], cwd=tmp_path
    )
    paired_flag = resolve_optional_cli_flag(["stats", "compare"], ["--paired"], cwd=tmp_path)
    m_paired_t = resolve_stats_method(
        "compare", ["paired-t", "paired_t", "student-paired", "student_paired"], cwd=tmp_path
    )

    stats_path = tmp_path / "stats_paired.json"
    paired_cmd = [
        "stats",
        "compare",
        str(paired_tsv),
        subj_flag,
        "subject",
        grp_flag,
        "state",
        val_flag,
        "value",
        meth_flag,
        m_paired_t,
        "--out",
        str(stats_path),
    ]
    if paired_flag is not None:
        paired_cmd.insert(3, paired_flag)
    payload = run_scifig_cli(paired_cmd, cwd=tmp_path).assert_ok()

    validate_stats_json_payload(payload, repo_root=repo_root)
    ss = payload.get("sample_sizes") or {}
    assert ss.get("n_pairs") == 6, f"Expected n_pairs == 6, got {ss!r}"
    assert ss.get("excluded_incomplete_pairs") == 1, (
        f"Expected excluded_incomplete_pairs == 1 for incomplete subject S7, got {ss!r}"
    )

    comp = find_comparison(payload, "pre", "post")
    assert float(comp["p_raw"]) == pytest.approx(o3["paired_p"], abs=1e-4)

    out_pdf = tmp_path / "paired_change.pdf"
    out_svg = tmp_path / "paired_change.svg"
    render_template("paired-change", paired_tsv, out_pdf, options={"stats": str(stats_path)})
    render_template("paired-change", paired_tsv, out_svg, options={"stats": str(stats_path)})

    assert_valid_pdf(out_pdf)
    assert_valid_svg(out_svg)
    assert_qc_clean(out_pdf, allow_warnings=True)
    assert_qc_clean(out_svg, allow_warnings=True)

    pdf_txt = extract_pdf_text(out_pdf)
    svg_txt = extract_svg_text(out_svg)
    for fmt_label, text_blob in (("PDF", pdf_txt), ("SVG", svg_txt)):
        lowered = text_blob.lower()
        assert re.search(r"\bp\s*(?:<|=|≤)", lowered), (
            f"Expected explicit paired p-value format in {fmt_label} output: {text_blob!r}"
        )
        assert any(
            tok in lowered
            for tok in ("< 0.001", "<0.001", "0.0003", "3.3e-4", "3.26e-4", "3.27e-4")
        ), (
            f"Expected real paired-t p (~0.0003265 -> p < 0.001) in {fmt_label} output: {text_blob!r}"
        )


def test_survival_oncology_rejects_stars_and_enforces_explicit_p(
    repo_root: Path, tmp_path: Path
) -> None:
    """Mandatory Policy: survival & oncology reject star-only brackets and enforce Nature/NEJM explicit p."""
    import matplotlib.pyplot as plt

    from scifig.plots import add_stat_brackets

    o10 = ORACLE_O10_SURVIVAL
    km_rows = [("ArmA", t, e) for t, e in o10["group_a"]] + [("ArmB", t, e) for t, e in o10["group_b"]]
    km_tsv = write_tsv(tmp_path / "surv_o10.tsv", ["group", "duration", "event"], km_rows)

    dur_flag = resolve_cli_flag(["stats", "survival"], ["--duration", "--time", "--duration-col"], cwd=tmp_path)
    evt_flag = resolve_cli_flag(["stats", "survival"], ["--event", "--status", "--event-col"], cwd=tmp_path)
    grp_flag = resolve_cli_flag(["stats", "survival"], ["--group", "--group-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "survival"], ["--method", "--test"], cwd=tmp_path)
    m_km = resolve_stats_method("survival", ["km-logrank", "km_logrank", "km", "kaplan-meier"], cwd=tmp_path)

    surv_stats = run_scifig_cli(
        [
            "stats",
            "survival",
            str(km_tsv),
            dur_flag,
            "duration",
            evt_flag,
            "event",
            grp_flag,
            "group",
            meth_flag,
            m_km,
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(surv_stats, repo_root=repo_root)

    logrank_block = (surv_stats.get("survival") or {}).get("logrank") or {}
    lr_p = float(first_not_none(logrank_block.get("p_raw"), logrank_block.get("p_value")))
    assert lr_p == pytest.approx(o10["logrank_ab_p"], abs=1e-4)
    lr_stat = logrank_block.get("statistic")
    assert lr_stat is not None and float(lr_stat) == pytest.approx(o10["logrank_ab_chi2"], abs=1e-3), (
        f"Missing or mismatched log-rank chi2 statistic (expected {o10['logrank_ab_chi2']}): {logrank_block!r}"
    )

    bracket_payload = {
        "schema_version": 1,
        "analysis_id": "surv_logrank_brackets_001",
        "method": "logrank",
        "engine": surv_stats["engine"],
        "design": {"domain_context": "survival", "groups": ["ArmA", "ArmB"]},
        "comparisons": [
            {
                "group1": "ArmA",
                "group2": "ArmB",
                "method": "logrank",
                "statistic": float(lr_stat),
                "p_raw": lr_p,
                "p_adjusted": lr_p,
                "significant": lr_p < 0.05,
                "alpha": 0.05,
                "n1": 6,
                "n2": 6,
            }
        ],
    }
    validate_stats_json_payload(bracket_payload, repo_root=repo_root)

    # Both survival and oncology contexts MUST reject style="stars"
    rejected_contexts = 0
    for forbidden_ctx in ("survival", "oncology"):
        fig_rej, ax_rej = plt.subplots(figsize=(5.0, 4.0))
        ax_rej.bar([0, 1], [6.0, 14.0])
        ax_rej.set_xticks([0, 1], ["ArmA", "ArmB"])
        with pytest.raises(ValueError):
            add_stat_brackets(
                ax_rej,
                bracket_payload,
                domain_context=forbidden_ctx,
                style="stars",
            )
        plt.close(fig_rej)
        rejected_contexts += 1
    assert rejected_contexts == 2

    # Explicit p-value succeeds cleanly for both survival and oncology
    accepted_contexts = 0
    for allowed_ctx in ("survival", "oncology"):
        fig_ok, ax_ok = plt.subplots(figsize=(5.0, 4.0))
        ax_ok.bar([0, 1], [6.0, 14.0])
        ax_ok.set_xticks([0, 1], ["ArmA", "ArmB"])
        with assert_no_plt_figure_calls():
            assert_no_stray_figures(
                add_stat_brackets,
                ax_ok,
                bracket_payload,
                domain_context=allowed_ctx,
                style="explicit_p",
            )
        assert_no_bracket_overlap(ax_ok, min_brackets=1)
        assert_y_headroom_contains_brackets(ax_ok)
        joined = " | ".join(extract_axes_texts(ax_ok))
        assert re.search(r"\bp\s*(?:=|<|≤)", joined, re.IGNORECASE), (
            f"Expected explicit p-value for {allowed_ctx!r}, got {joined!r}"
        )
        assert "0.028" in joined, f"Expected log-rank p ~ 0.028 for {allowed_ctx!r}, got {joined!r}"
        assert "*" not in joined, f"Explicit p mode in {allowed_ctx!r} must not contain '*': {joined!r}"
        plt.close(fig_ok)
        accepted_contexts += 1
    assert accepted_contexts == 2


def test_fabricated_or_unmapped_stats_rejected_by_brackets() -> None:
    """Zero fabricated brackets: missing/non-finite/non-numeric p-values and unmapped groups raise ValueError."""
    import matplotlib.pyplot as plt

    from scifig.plots import add_stat_brackets

    bad_cases = [
        # Missing p_raw and p_adjusted keys entirely
        {"group1": "Ctrl", "group2": "Tx", "method": "welch_t", "statistic": 2.5},
        # None p-values
        {"group1": "Ctrl", "group2": "Tx", "method": "welch_t", "p_raw": None, "p_adjusted": None},
        # NaN p-values
        {
            "group1": "Ctrl",
            "group2": "Tx",
            "method": "welch_t",
            "p_raw": float("nan"),
            "p_adjusted": float("nan"),
        },
        # Infinite p-values
        {
            "group1": "Ctrl",
            "group2": "Tx",
            "method": "welch_t",
            "p_raw": float("inf"),
            "p_adjusted": float("inf"),
        },
        # Non-numeric fabricated star string as p-value
        {"group1": "Ctrl", "group2": "Tx", "method": "welch_t", "p_raw": "***", "p_adjusted": "***"},
        # Unmapped group name not present on axes
        {"group1": "Ctrl", "group2": "GhostGroup", "method": "welch_t", "p_raw": 0.01, "p_adjusted": 0.01},
    ]

    rejected = 0
    for idx, comp in enumerate(bad_cases):
        fig, ax = plt.subplots(figsize=(4.8, 3.8))
        ax.bar([0, 1], [5.0, 9.0])
        ax.set_xticks([0, 1], ["Ctrl", "Tx"])
        payload = {
            "schema_version": 1,
            "analysis_id": f"bad_bracket_{idx}",
            "method": "welch_t",
            "engine": {"name": "scipy", "version": "1.14.0"},
            "comparisons": [comp],
        }
        with pytest.raises(ValueError):
            add_stat_brackets(ax, payload)
        plt.close(fig)
        rejected += 1
    assert rejected == len(bad_cases)
