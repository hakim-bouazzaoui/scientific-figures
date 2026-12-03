"""Tier 2 E2E Boundary, Corner & Negative Tests — Plot Primitives, Brackets, Rasterization & Style Precedence.

Covers Edge Cases EC-01, EC-10..EC-16, and EC-18..EC-20 from `PROJECT.md` and `explorer_t1_t2/handoff.md § 4`.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

import pytest

from e2e_tests.fixtures_data import (
    ORACLE_O2_INDEPENDENT,
    ORACLE_O10_SURVIVAL,
    ORACLE_O12_GENOMICS,
    write_tsv,
)
from e2e_tests.helpers import (
    assert_dense_scatter_rasterized_vector_axes,
    assert_no_bracket_overlap,
    assert_no_plt_figure_calls,
    assert_no_stray_figures,
    assert_valid_pdf,
    assert_y_headroom_contains_brackets,
    call_with_supported_kwargs,
    extract_axes_texts,
    extract_pdf_text,
    run_python_with_blocked_modules,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier2]


def _extract_vertical_errorbar_segments(ax: Any) -> list[dict[str, float]]:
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


def _resolve_group_x(ax: Any, group_label: str, fallback_index: int = 0) -> float:
    """Resolve the plotted x-coordinate of `group_label` from ticks/labels."""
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


def _sample_km_stats_payload() -> dict[str, Any]:
    """Deterministic valid survival stats.json payload matching Oracle O10."""
    return {
        "schema_version": 1,
        "analysis_id": "t2_km_fignimble_001",
        "method": "kaplan_meier_logrank",
        "engine": {"name": "lifelines", "version": "0.29.0"},
        "design": {"domain_context": "survival", "groups": ["A", "B"]},
        "survival": {
            "groups": [
                {
                    "group": "A",
                    "n": 6,
                    "events": 4,
                    "median_survival": 6.0,
                    "timeline": [0.0, 2.0, 3.0, 5.0, 6.0, 8.0, 10.0],
                    "survival_function": [1.0, 5.0 / 6.0, 5.0 / 6.0, 5.0 / 8.0, 5.0 / 12.0, 5.0 / 12.0, 0.0],
                    "ci_lower": [1.0, 0.2731, 0.2731, 0.1419, 0.0560, 0.0560, 0.0],
                    "ci_upper": [1.0, 0.9747, 0.9747, 0.8931, 0.7665, 0.7665, 0.0],
                    "censored_times": [3.0, 8.0],
                    "at_risk_table": [
                        {"time": 0.0, "at_risk": 6, "events": 0, "censored": 0},
                        {"time": 5.0, "at_risk": 4, "events": 2, "censored": 1},
                        {"time": 10.0, "at_risk": 1, "events": 4, "censored": 2},
                    ],
                },
                {
                    "group": "B",
                    "n": 6,
                    "events": 3,
                    "median_survival": 16.0,
                    "timeline": [0.0, 6.0, 9.0, 12.0, 14.0, 16.0, 20.0],
                    "survival_function": [1.0, 5.0 / 6.0, 5.0 / 6.0, 5.0 / 8.0, 5.0 / 8.0, 5.0 / 16.0, 5.0 / 16.0],
                    "ci_lower": [1.0, 0.2731, 0.2731, 0.1419, 0.1419, 0.036, 0.036],
                    "ci_upper": [1.0, 0.9747, 0.9747, 0.8931, 0.8931, 0.680, 0.680],
                    "censored_times": [9.0, 14.0, 20.0],
                    "at_risk_table": [
                        {"time": 0.0, "at_risk": 6, "events": 0, "censored": 0},
                        {"time": 5.0, "at_risk": 6, "events": 0, "censored": 0},
                        {"time": 10.0, "at_risk": 4, "events": 1, "censored": 1},
                    ],
                },
            ],
            "logrank": {"method": "logrank", "statistic": 4.8011, "df": 1, "p_raw": 0.02844},
        },
    }


# ---------------------------------------------------------------------------
# EC-01: make_grouped_bar mismatched categories/series/labels lengths
# ---------------------------------------------------------------------------


def test_ec01_grouped_bar_mismatched_lengths() -> None:
    """EC-01: 3 categories x 2 series succeeds with exact x-ticks/labels; mismatched lengths raise ValueError."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    from scifig import make_grouped_bar

    # (a) Valid 3 categories x 2 series
    fig, ax = plt.subplots()
    try:
        categories = ["A", "B", "C"]
        series = [[1.5, 2.5, 3.5], [4.0, 5.0, 6.0]]
        labels = ["Ctrl", "Tx"]
        containers = make_grouped_bar(ax, categories, series, labels)
        fig.canvas.draw()

        assert [t.get_text() for t in ax.get_xticklabels()] == categories
        _, legend_labels = ax.get_legend_handles_labels()
        assert legend_labels == labels
        assert [c.get_label() for c in containers] == labels

        rect_heights = [float(p.get_height()) for p in ax.patches if isinstance(p, Rectangle)]
        assert len(rect_heights) == 6
        assert sorted(rect_heights) == pytest.approx(sorted(series[0] + series[1]))
    finally:
        plt.close(fig)

    # (b) len(series) != len(labels) -> ValueError
    fig_b, ax_b = plt.subplots()
    try:
        with pytest.raises(ValueError):
            make_grouped_bar(ax_b, ["A", "B", "C"], [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]], ["Ctrl", "Tx", "Extra"])
    finally:
        plt.close(fig_b)

    # (c) len(series[i]) != len(categories) -> ValueError
    fig_c, ax_c = plt.subplots()
    try:
        with pytest.raises(ValueError):
            make_grouped_bar(ax_c, ["A", "B", "C"], [[1.0, 2.0, 3.0], [4.0, 5.0]], ["Ctrl", "Tx"])
    finally:
        plt.close(fig_c)


# ---------------------------------------------------------------------------
# EC-10: Survival / Oncology rejects star-only notation
# ---------------------------------------------------------------------------


def test_ec10_survival_oncology_rejects_stars() -> None:
    """EC-10: survival & oncology reject style='stars' with ValueError; explicit_p renders explicit p text."""
    import matplotlib.pyplot as plt

    from scifig.plots import add_stat_brackets

    stats_result = {
        "schema_version": 1,
        "analysis_id": "ec10_surv_onc_001",
        "method": "logrank",
        "engine": {"name": "lifelines", "version": "0.29.0"},
        "comparisons": [
            {
                "group1": "Control",
                "group2": "Treatment",
                "method": "logrank",
                "statistic": 6.8,
                "p_raw": 0.0082,
                "p_adjusted": 0.0082,
                "adjustment_method": "none",
                "significant": True,
                "alpha": 0.05,
                "n1": 40,
                "n2": 40,
            }
        ],
    }

    for ctx in ("survival", "oncology"):
        # Star-only notation MUST raise ValueError
        fig_star, ax_star = plt.subplots()
        try:
            ax_star.bar([0, 1], [0.45, 0.72])
            ax_star.set_xticks([0, 1], ["Control", "Treatment"])
            with pytest.raises(ValueError):
                add_stat_brackets(ax_star, stats_result, domain_context=ctx, style="stars")
        finally:
            plt.close(fig_star)

        # Explicit p-value MUST succeed and draw explicit `p = ...` / `p < ...` without stars
        fig_exp, ax_exp = plt.subplots()
        try:
            ax_exp.bar([0, 1], [0.45, 0.72])
            ax_exp.set_xticks([0, 1], ["Control", "Treatment"])
            add_stat_brackets(ax_exp, stats_result, domain_context=ctx, style="explicit_p")
            assert_no_bracket_overlap(ax_exp, min_brackets=1)
            assert_y_headroom_contains_brackets(ax_exp)
            joined = " | ".join(extract_axes_texts(ax_exp))
            assert re.search(r"p\s*[=<]\s*0\.008", joined, re.IGNORECASE) or "0.008" in joined, (
                f"Expected explicit p-value text for domain_context={ctx!r}, got {joined!r}"
            )
            assert "*" not in joined, f"Unexpected star character in explicit_p mode ({ctx}): {joined!r}"
        finally:
            plt.close(fig_exp)


# ---------------------------------------------------------------------------
# EC-11: Bracket anti-collision for 4 groups / all 6 significant pairs
# ---------------------------------------------------------------------------


def test_ec11_bracket_anticollision_4groups_6pairs() -> None:
    """EC-11: 4 groups x 6 significant pairwise brackets render with zero overlap and full y-headroom."""
    import matplotlib.pyplot as plt

    from scifig.plots import add_stat_brackets

    groups = ["A", "B", "C", "D"]
    heights = [5.0, 8.0, 11.0, 14.0]
    pairs = [
        ("A", "B", 0.0091),
        ("B", "C", 0.0074),
        ("C", "D", 0.0048),
        ("A", "C", 0.0029),
        ("B", "D", 0.0014),
        ("A", "D", 0.0002),
    ]
    payload = {
        "schema_version": 1,
        "analysis_id": "ec11_6pairs_001",
        "method": "tukey_hsd",
        "engine": {"name": "scipy", "version": "1.14.0"},
        "comparisons": [
            {
                "group1": g1,
                "group2": g2,
                "method": "tukey",
                "statistic": 4.2,
                "p_raw": p * 0.5,
                "p_adjusted": p,
                "adjustment_method": "tukey",
                "significant": True,
                "alpha": 0.05,
                "n1": 8,
                "n2": 8,
            }
            for g1, g2, p in pairs
        ],
    }

    fig, ax = plt.subplots(figsize=(6.8, 5.2))
    try:
        ax.bar([0, 1, 2, 3], heights)
        ax.set_xticks([0, 1, 2, 3], groups)
        top_data = max(heights)

        add_stat_brackets(ax, payload, style="explicit_p")
        boxes = assert_no_bracket_overlap(ax, min_brackets=6)
        assert len(boxes) == 6, f"Expected 6 distinct rendered bracket labels, got {len(boxes)}"
        assert_y_headroom_contains_brackets(ax)
        assert ax.get_ylim()[1] > top_data, (
            f"Expanded y-limit {ax.get_ylim()[1]} must strictly exceed top data value {top_data}"
        )
    finally:
        plt.close(fig)


# ---------------------------------------------------------------------------
# EC-12: Kaplan-Meier backward compatibility without lifelines or p-value
# ---------------------------------------------------------------------------


def test_ec12_km_without_lifelines_or_pvalue(tmp_path: Path) -> None:
    """EC-12: `kaplan-meier` renders empirical curves without `lifelines`, zero fabricated p-value or CI ribbon."""
    o10 = ORACLE_O10_SURVIVAL
    km_rows = [("A", t, e) for t, e in o10["group_a"]] + [("B", t, e) for t, e in o10["group_b"]]
    km_tsv = write_tsv(tmp_path / "ec12_km_basic.tsv", ["group", "duration", "event"], km_rows)
    out_pdf = tmp_path / "ec12_km_basic.pdf"

    snippet = (
        "import sys\n"
        "from pathlib import Path\n"
        "from matplotlib.collections import PolyCollection\n"
        "import scifig.template_plots as tp\n"
        "captured = {}\n"
        "orig_save = tp._save\n"
        "def _spy_save(fig, output_path, *args, **kwargs):\n"
        "    captured['axes'] = list(fig.axes)\n"
        "    captured['lines'] = sum(len(a.lines) for a in fig.axes)\n"
        "    captured['polys'] = sum(len([c for c in a.collections if isinstance(c, PolyCollection)]) for a in fig.axes)\n"
        "    texts = []\n"
        "    for a in fig.axes:\n"
        "        texts.extend(t.get_text() for t in a.texts)\n"
        "        texts.append(a.get_title())\n"
        "        leg = a.get_legend()\n"
        "        if leg is not None:\n"
        "            texts.extend(t.get_text() for t in leg.get_texts())\n"
        "    captured['texts'] = ' | '.join(texts)\n"
        "    return orig_save(fig, output_path, *args, **kwargs)\n"
        "tp._save = _spy_save\n"
        f"tp.render_template('kaplan-meier', Path({str(km_tsv)!r}), Path({str(out_pdf)!r}))\n"
        "assert 'lifelines' not in sys.modules, 'lifelines should not be imported'\n"
        "assert captured['lines'] >= 2, f'Expected >=2 empirical KM step lines, got {captured}'\n"
        "assert captured['polys'] == 0, f'Fabricated CI PolyCollection ribbon found without stats.json: {captured}'\n"
        "lower_txt = captured['texts'].lower()\n"
        "assert 'p =' not in lower_txt and 'p <' not in lower_txt and 'p=' not in lower_txt and 'p<' not in lower_txt, (\n"
        "    f'Fabricated p-value text found on KM plot without stats.json: {captured[\"texts\"]!r}'\n"
        ")\n"
        "print('KM_NO_LIFELINES_OK')\n"
    )
    proc = run_python_with_blocked_modules(snippet, blocked=("lifelines",), cwd=tmp_path)
    assert proc.returncode == 0, (
        f"KM without lifelines failed:\nstdout={proc.stdout!r}\nstderr={proc.stderr!r}"
    )
    assert "KM_NO_LIFELINES_OK" in proc.stdout
    assert_valid_pdf(out_pdf)
    pdf_txt = extract_pdf_text(out_pdf).lower()
    assert (
        "p =" not in pdf_txt
        and "p <" not in pdf_txt
        and "p=" not in pdf_txt
        and "p<" not in pdf_txt
        and not re.search(r"\bp\s*[=<]", pdf_txt)
    ), f"Fabricated p-value detected in rendered KM PDF text: {pdf_txt!r}"


# ---------------------------------------------------------------------------
# EC-13: Fignimble multi-axes safety (zero plt.figure() / plt.subplots() calls)
# ---------------------------------------------------------------------------


def test_ec13_fignimble_multiaxes_no_plt_figure() -> None:
    """EC-13: All 3 composite multi-axes primitives work on tuples AND single-ax SubGridSpec with zero plt.figure()."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.plots import make_estimation_plot, make_kaplan_meier, make_pca_plot

    km_stats = _sample_km_stats_payload()
    o2 = ORACLE_O2_INDEPENDENT
    est_data = {"A": o2["group_a"], "B": o2["group_b"]}
    o12 = ORACLE_O12_GENOMICS
    pca_x = np.asarray(o12["pca_matrix_6x4"], dtype=float)

    km_aliases = {
        ("show_ci", "ci"): True,
        ("show_risk_table", "risk_table", "include_risk_table"): True,
        ("show_censoring", "censoring"): True,
    }

    # 1. make_kaplan_meier (with risk table) — Mode A (tuple) & Mode B (single placeholder ax)
    fig_km_a, (ax_km, ax_risk) = plt.subplots(2, 1, figsize=(6.0, 5.0), gridspec_kw={"height_ratios": [3.5, 1.0]})
    try:
        with assert_no_plt_figure_calls():
            assert_no_stray_figures(
                call_with_supported_kwargs,
                make_kaplan_meier,
                (ax_km, ax_risk),
                km_stats,
                alias_kwargs=km_aliases,
            )
        assert len(ax_km.lines) >= 2
        assert len(ax_risk.texts) >= 1 or len(getattr(ax_risk, "tables", ())) >= 1
    finally:
        plt.close(fig_km_a)

    fig_km_b, ax_km_single = plt.subplots(figsize=(6.0, 5.0))
    try:
        with assert_no_plt_figure_calls():
            assert_no_stray_figures(
                call_with_supported_kwargs,
                make_kaplan_meier,
                ax_km_single,
                km_stats,
                alias_kwargs=km_aliases,
            )
        assert len(fig_km_b.axes) >= 2, "Single-ax make_kaplan_meier with risk table must subdivide into >=2 axes"
        assert sum(len(a.lines) for a in fig_km_b.axes) >= 2
    finally:
        plt.close(fig_km_b)

    # 2. make_estimation_plot — Mode A (tuple) & Mode B (single placeholder ax)
    fig_est_a, (ax_raw, ax_eff) = plt.subplots(1, 2, figsize=(6.5, 3.8))
    try:
        with assert_no_plt_figure_calls():
            assert_no_stray_figures(
                call_with_supported_kwargs, make_estimation_plot, (ax_raw, ax_eff), est_data, seed=42
            )
        assert sum(len(c.get_offsets()) for c in ax_raw.collections if hasattr(c, "get_offsets")) == 11
        assert len(ax_eff.collections) >= 1 or len(ax_eff.lines) >= 1
    finally:
        plt.close(fig_est_a)

    fig_est_b, ax_est_single = plt.subplots(figsize=(6.5, 3.8))
    try:
        with assert_no_plt_figure_calls():
            assert_no_stray_figures(
                call_with_supported_kwargs, make_estimation_plot, ax_est_single, est_data, seed=42
            )
        assert len(fig_est_b.axes) >= 2, "Single-ax make_estimation_plot must subdivide into >=2 axes"
    finally:
        plt.close(fig_est_b)

    pca_aliases = {("show_scree", "scree", "include_scree"): True}

    # 3. make_pca_plot (with scree panel) — Mode A (tuple) & Mode B (single placeholder ax)
    fig_pca_a, (ax_pca, ax_scree) = plt.subplots(1, 2, figsize=(7.0, 3.6))
    try:
        with assert_no_plt_figure_calls():
            assert_no_stray_figures(
                call_with_supported_kwargs,
                make_pca_plot,
                (ax_pca, ax_scree),
                pca_x,
                groups=o12["pca_groups_6"],
                alias_kwargs=pca_aliases,
            )
        assert sum(len(c.get_offsets()) for c in ax_pca.collections if hasattr(c, "get_offsets")) == 6
        assert len(ax_scree.patches) >= 2 or len(ax_scree.lines) >= 1
    finally:
        plt.close(fig_pca_a)

    fig_pca_b, ax_pca_single = plt.subplots(figsize=(7.0, 3.6))
    try:
        with assert_no_plt_figure_calls():
            assert_no_stray_figures(
                call_with_supported_kwargs,
                make_pca_plot,
                ax_pca_single,
                pca_x,
                groups=o12["pca_groups_6"],
                alias_kwargs=pca_aliases,
            )
        assert len(fig_pca_b.axes) >= 2, "Single-ax make_pca_plot(show_scree=True) must subdivide into >=2 axes"
    finally:
        plt.close(fig_pca_b)


# ---------------------------------------------------------------------------
# EC-14: Forest plot log_scale non-positive bounds & inverted CI guard
# ---------------------------------------------------------------------------


def test_ec14_forest_log_scale_nonpositive_bounds() -> None:
    """EC-14: make_forest_plot(..., log_scale=True) rejects lower<=0, estimate<=0, lower>estimate, upper<estimate."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_forest_plot

    invalid_cases = [
        ("lower_zero", ["Arm A"], [1.2], [0.0], [2.0]),
        ("lower_negative", ["Arm A"], [1.2], [-0.2], [2.0]),
        ("estimate_zero", ["Arm A"], [0.0], [0.1], [2.0]),
        ("estimate_negative", ["Arm A"], [-0.5], [0.1], [2.0]),
        ("lower_gt_estimate", ["Arm A"], [1.2], [1.5], [2.0]),
        ("upper_lt_estimate", ["Arm A"], [1.2], [0.8], [1.0]),
    ]
    for _case_name, labels, est, lo, hi in invalid_cases:
        fig, ax = plt.subplots()
        try:
            with pytest.raises(ValueError, match=r".+"):
                call_with_supported_kwargs(
                    make_forest_plot,
                    ax,
                    labels,
                    est,
                    lo,
                    hi,
                    alias_kwargs={("null_value", "null"): 1.0},
                    log_scale=True,
                )
        finally:
            plt.close(fig)


# ---------------------------------------------------------------------------
# EC-15: Volcano & MA explicit NA exclusion, padj==0.0 capping & invalid padj
# ---------------------------------------------------------------------------


def test_ec15_volcano_ma_na_and_zero_padj() -> None:
    """EC-15: Volcano & MA exclude 3 NA rows (evaluable=17), cap 2 padj==0 finitely w/ distinct marker, reject bad padj."""
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.collections import PathCollection

    from scifig.plots import make_ma_plot, make_volcano_plot

    rows: list[dict[str, Any]] = [
        # 3 NA rows
        {"gene": "NA_1", "log2FoldChange": 0.4, "padj": None, "baseMean": 12.0},
        {"gene": "NA_2", "log2FoldChange": -0.6, "padj": None, "baseMean": 9.0},
        {"gene": "NA_3", "log2FoldChange": 1.1, "padj": float("nan"), "baseMean": 15.0},
        # 2 exact padj == 0.0 rows
        {"gene": "ZERO_UP", "log2FoldChange": 3.4, "padj": 0.0, "baseMean": 1800.0},
        {"gene": "ZERO_DN", "log2FoldChange": -3.1, "padj": 0.0, "baseMean": 1400.0},
    ]
    # 15 valid rows with padj in (0, 1]
    for i in range(1, 16):
        lfc = 2.0 if i <= 4 else (-2.0 if i <= 8 else (0.15 * (i - 12)))
        padj = 10.0 ** (-2 - (i % 5)) if i <= 8 else 0.25 + 0.08 * (i - 8)
        rows.append({"gene": f"GENE_{i:02d}", "log2FoldChange": round(lfc, 4), "padj": min(padj, 0.99), "baseMean": 100.0 * i})

    # (a) Volcano plot
    fig_v, ax_v = plt.subplots()
    try:
        meta_v = call_with_supported_kwargs(make_volcano_plot, ax_v, rows, preset="deseq2", top_n=4)
        assert isinstance(meta_v, dict), f"make_volcano_plot must return metadata dict, got {type(meta_v)}"
        assert meta_v["na_excluded_n"] == 3
        assert meta_v["zero_padj_capped_n"] == 2
        assert meta_v["evaluable_n"] == 17

        v_colls = [c for c in ax_v.collections if isinstance(c, PathCollection) and len(c.get_offsets()) > 0]
        assert v_colls, "Volcano plot rendered no scatter PathCollections"
        v_offs = np.vstack([c.get_offsets() for c in v_colls])
        assert len(v_offs) == 17, f"Expected 17 plotted points (excluding 3 NA), got {len(v_offs)}"
        assert np.all(np.isfinite(v_offs)), "Volcano plot produced non-finite y-coordinates for padj==0.0!"

        # Verify genuinely distinct marker geometry for capped padj==0.0 points (e.g., triangle '^')
        unique_path_shapes = {
            tuple(np.round(p.vertices.flatten(), 3).tolist())
            for c in v_colls
            for p in c.get_paths()
        }
        assert len(unique_path_shapes) >= 2, (
            "Capped padj==0.0 points must be rendered with a distinct marker shape "
            f"(found only {len(unique_path_shapes)} unique path shape(s))"
        )
    finally:
        plt.close(fig_v)

    # (b) MA plot — unconditionally verify metadata dict, 17 plotted points (3 NA excluded), and finite coordinates
    fig_m, ax_m = plt.subplots()
    try:
        meta_m = call_with_supported_kwargs(make_ma_plot, ax_m, rows, preset="deseq2")
        assert isinstance(meta_m, dict), (
            f"make_ma_plot must return metadata dict, got {type(meta_m).__name__}: {meta_m!r}"
        )
        assert meta_m["na_excluded_n"] == 3
        assert meta_m["evaluable_n"] == 17
        m_colls = [c for c in ax_m.collections if isinstance(c, PathCollection) and len(c.get_offsets()) > 0]
        assert m_colls, "MA plot rendered no scatter PathCollections"
        m_offs = np.vstack([c.get_offsets() for c in m_colls])
        assert len(m_offs) == 17, f"MA plot must exclude 3 NA rows (expected 17 points, got {len(m_offs)})"
        assert np.all(np.isfinite(m_offs)), "MA plot produced non-finite coordinates!"
    finally:
        plt.close(fig_m)

    # (c) Invalid padj = 1.5 and padj = -0.1 MUST raise ValueError in both Volcano and MA
    for bad_padj in (1.5, -0.1):
        bad_rows = [
            {"gene": "G1", "log2FoldChange": 1.2, "padj": bad_padj, "baseMean": 200.0},
            {"gene": "G2", "log2FoldChange": -0.5, "padj": 0.4, "baseMean": 150.0},
        ]
        for fn in (make_volcano_plot, make_ma_plot):
            fig_bad, ax_bad = plt.subplots()
            try:
                with pytest.raises(ValueError):
                    call_with_supported_kwargs(fn, ax_bad, bad_rows, preset="deseq2")
            finally:
                plt.close(fig_bad)


# ---------------------------------------------------------------------------
# EC-16: Manhattan & QQ dense rasterization (>5000 pts), p==0, NA & sparse vector
# ---------------------------------------------------------------------------


def test_ec16_manhattan_qq_dense_rasterization_and_p0(tmp_path: Path) -> None:
    """EC-16: N=12,000 SNPs (+10 NA, +2 p==0) rasterizes clouds while keeping vector axes & PDF < 2 MB; N=200 stays vector."""
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.collections import PathCollection

    from scifig.plots import make_manhattan_plot, make_qq_plot

    rng = np.random.default_rng(16)
    dense_rows: list[dict[str, Any]] = []
    for i in range(12000):
        chrom = (i % 22) + 1
        pos = (i // 22 + 1) * 50_000
        pval = float(rng.uniform(1e-4, 1.0))
        dense_rows.append({"snp": f"rs{i + 1}", "chr": f"chr{chrom}", "pos": pos, "p": pval})
    for j in range(10):
        dense_rows.append({"snp": f"rs_na_{j}", "chr": "chr1", "pos": 90_000_000 + j * 1000, "p": None})
    for j in range(2):
        dense_rows.append({"snp": f"rs_zero_{j}", "chr": "chr6", "pos": 31_000_000 + j * 1000, "p": 0.0})

    # (a) Dense Manhattan (> 5000 SNPs)
    fig_m, ax_m = plt.subplots(figsize=(8.0, 3.6))
    try:
        meta_m = call_with_supported_kwargs(make_manhattan_plot, ax_m, dense_rows)
        assert_dense_scatter_rasterized_vector_axes(ax_m, min_points=5000)
        man_colls = [c for c in ax_m.collections if isinstance(c, PathCollection) and len(c.get_offsets()) > 0]
        assert man_colls, "Manhattan plot rendered no scatter PathCollections"
        man_offs = np.vstack([c.get_offsets() for c in man_colls])
        assert len(man_offs) == 12002
        assert np.all(np.isfinite(man_offs))
        assert isinstance(meta_m, dict)
        assert meta_m["na_excluded_n"] == 10
        assert meta_m["zero_p_capped_n"] == 2

        man_pdf = tmp_path / "ec16_manhattan_dense.pdf"
        fig_m.savefig(man_pdf, dpi=200)
        assert_valid_pdf(man_pdf)
        assert man_pdf.stat().st_size < 2 * 1024 * 1024, (
            f"Dense Manhattan PDF too large ({man_pdf.stat().st_size} bytes >= 2 MB — check rasterization)"
        )
    finally:
        plt.close(fig_m)

    # (b) Dense QQ (> 5000 SNPs + 10 NA + 2 p==0)
    dense_ps = [r["p"] for r in dense_rows]
    fig_q, ax_q = plt.subplots(figsize=(4.5, 4.5))
    try:
        meta_q = call_with_supported_kwargs(make_qq_plot, ax_q, dense_ps)
        assert_dense_scatter_rasterized_vector_axes(ax_q, min_points=5000)
        qq_colls = [c for c in ax_q.collections if isinstance(c, PathCollection) and len(c.get_offsets()) > 0]
        assert qq_colls, "QQ plot rendered no scatter PathCollections"
        qq_offs = np.vstack([c.get_offsets() for c in qq_colls])
        assert len(qq_offs) == 12002
        assert np.all(np.isfinite(qq_offs))
        assert isinstance(meta_q, dict)
        assert meta_q["na_excluded_n"] == 10
        assert meta_q["zero_p_capped_n"] == 2
        assert math.isfinite(float(meta_q["lambda_gc"]))

        qq_pdf = tmp_path / "ec16_qq_dense.pdf"
        fig_q.savefig(qq_pdf, dpi=200)
        assert_valid_pdf(qq_pdf)
        assert qq_pdf.stat().st_size < 2 * 1024 * 1024
    finally:
        plt.close(fig_q)

    # (c) Sparse dataset (N = 200 < 5000) keeps scatter purely vector (rasterized=False)
    sparse_rows = dense_rows[:200]
    fig_ms, ax_ms = plt.subplots(figsize=(6.5, 3.2))
    try:
        call_with_supported_kwargs(make_manhattan_plot, ax_ms, sparse_rows)
        sparse_colls = [c for c in ax_ms.collections if isinstance(c, PathCollection) and len(c.get_offsets()) > 0]
        assert sparse_colls
        assert all(c.get_rasterized() is False for c in sparse_colls), (
            "Sparse Manhattan (N=200 < 5000) must keep scatter vector (rasterized=False)"
        )
    finally:
        plt.close(fig_ms)

    fig_qs, ax_qs = plt.subplots(figsize=(4.2, 4.2))
    try:
        call_with_supported_kwargs(make_qq_plot, ax_qs, [r["p"] for r in sparse_rows])
        sparse_q_colls = [c for c in ax_qs.collections if isinstance(c, PathCollection) and len(c.get_offsets()) > 0]
        assert sparse_q_colls
        assert all(c.get_rasterized() is False for c in sparse_q_colls), (
            "Sparse QQ (N=200 < 5000) must keep scatter vector (rasterized=False)"
        )
    finally:
        plt.close(fig_qs)


# ---------------------------------------------------------------------------
# EC-18: SuperPlot pseudoreplication guard (n_bio=3 vs n_tech=150)
# ---------------------------------------------------------------------------


def test_ec18_superplot_pseudoreplication_guard(tmp_path: Path) -> None:
    """EC-18: SuperPlot error bars match bio-replicate n_bio=3 (rejecting n_tech=150 SEM) & require replicate column."""
    import matplotlib.pyplot as plt
    import numpy as np

    from scifig.plots import make_superplot
    from scifig.template_plots import render_template

    # 2 groups x 3 bio reps x 50 tech obs = 150 per group
    # Ctrl bio means = [10, 12, 14] -> mean=12.0, bio SD=2.0 (2*SD=4.0), bio SEM=1.1547 (2*SEM=2.3094)
    # Technical n=150 pooled SD ≈ 1.7457, tech SEM ≈ 0.1425 (2*tech SEM ≈ 0.285)
    tech_offsets = np.linspace(-1.0, 1.0, 50)
    rows: list[dict[str, Any]] = []
    for grp, bio_means in (("Ctrl", [10.0, 12.0, 14.0]), ("Treat", [11.0, 13.0, 15.0])):
        for rep_idx, mean_val in enumerate(bio_means, start=1):
            for off in tech_offsets:
                rows.append({"group": grp, "replicate": f"BioRep{rep_idx}", "value": round(float(mean_val + off), 6)})

    bio_sd_span = 2.0 * 2.0
    bio_sem_span = 2.0 * (2.0 / math.sqrt(3.0))
    tech_sem_span = 2.0 * 0.1425

    # Verify biological-level error bar on SD mode
    fig_sd, ax_sd = plt.subplots()
    try:
        call_with_supported_kwargs(
            make_superplot,
            ax_sd,
            rows,
            required_alias_kwargs={("error", "error_bar", "uncertainty", "error_type"): "sd"},
            seed=42,
        )
        ctrl_x = _resolve_group_x(ax_sd, "Ctrl", fallback_index=0)
        segs = [s for s in _extract_vertical_errorbar_segments(ax_sd) if abs(s["x"] - ctrl_x) < 0.35]
        assert segs, f"Missing Ctrl grand summary vertical errorbar near x={ctrl_x}"
        seg = max(segs, key=lambda s: s["span"])
        assert seg["center"] == pytest.approx(12.0, abs=0.05)
        assert seg["span"] == pytest.approx(bio_sd_span, abs=0.1), (
            f"SuperPlot SD errorbar span {seg['span']:.4f} != bio 2*SD={bio_sd_span:.4f} "
            f"(tech 2*SEM would be ~{tech_sem_span:.4f})"
        )
    finally:
        plt.close(fig_sd)

    # Verify biological-level error bar on SEM mode (strictly rejects technical n=150 SEM ~ 0.1425)
    fig_sem, ax_sem = plt.subplots()
    try:
        call_with_supported_kwargs(
            make_superplot,
            ax_sem,
            rows,
            required_alias_kwargs={("error", "error_bar", "uncertainty", "error_type"): "sem"},
            seed=42,
        )
        ctrl_x_sem = _resolve_group_x(ax_sem, "Ctrl", fallback_index=0)
        segs_sem = [s for s in _extract_vertical_errorbar_segments(ax_sem) if abs(s["x"] - ctrl_x_sem) < 0.35]
        assert segs_sem, f"Missing Ctrl SEM errorbar near x={ctrl_x_sem}"
        seg_sem = max(segs_sem, key=lambda s: s["span"])
        assert seg_sem["center"] == pytest.approx(12.0, abs=0.05)
        assert seg_sem["span"] == pytest.approx(bio_sem_span, abs=0.1), (
            f"SuperPlot SEM errorbar span {seg_sem['span']:.4f} != bio 2*SEM={bio_sem_span:.4f} "
            f"(tech 2*SEM would be ~{tech_sem_span:.4f})"
        )
        assert seg_sem["span"] > 5.0 * tech_sem_span, (
            f"SuperPlot errorbar span {seg_sem['span']:.4f} appears pseudoreplicated at n_tech=150!"
        )
    finally:
        plt.close(fig_sem)

    # Missing `replicate` column MUST raise ValueError in both primitive and template
    no_rep_rows = [{"group": "Ctrl", "value": 10.0}, {"group": "Ctrl", "value": 12.0}, {"group": "Treat", "value": 14.0}]
    fig_bad, ax_bad = plt.subplots()
    try:
        with pytest.raises(ValueError):
            make_superplot(ax_bad, no_rep_rows)
    finally:
        plt.close(fig_bad)

    no_rep_tsv = write_tsv(tmp_path / "ec18_no_rep.tsv", ["group", "value"], [(r["group"], r["value"]) for r in no_rep_rows])
    with pytest.raises(ValueError):
        render_template("superplot", no_rep_tsv, tmp_path / "ec18_no_rep.pdf")


# ---------------------------------------------------------------------------
# EC-19: domain_profile="biomedical" never overrides explicit journal settings
# ---------------------------------------------------------------------------


def test_ec19_domain_profile_never_overrides_journal() -> None:
    """EC-19: domain_profile='biomedical' preserves explicit figsize/font/palette & rejects unknown profile."""
    import matplotlib as mpl

    from scifig.resource_loader import load_domain_profile
    from scifig.style import FigureStyle, apply_publication_style

    custom_palette = ("#112233", "#445566", "#778899")

    # Pre-set opposite non-locking defaults + explicit journal geometry and color cycle overrides
    mpl.rcParams["xtick.direction"] = "in"
    mpl.rcParams["ytick.direction"] = "in"
    mpl.rcParams["axes.spines.top"] = True
    mpl.rcParams["axes.spines.right"] = True
    mpl.rcParams["figure.figsize"] = [3.5, 2.4]
    mpl.rcParams["axes.prop_cycle"] = mpl.cycler(color=list(custom_palette))

    custom_style = FigureStyle(font_size=7.0)
    apply_publication_style(custom_style, domain_profile="biomedical")

    # Explicit overrides preserved untouched
    assert mpl.rcParams["font.size"] == pytest.approx(7.0, abs=1e-6)
    assert list(mpl.rcParams["figure.figsize"]) == pytest.approx([3.5, 2.4], abs=1e-3)
    cycle_colors = mpl.rcParams["axes.prop_cycle"].by_key()["color"]
    assert cycle_colors[:3] == list(custom_palette), (
        f"domain_profile='biomedical' overwrote explicit palette: got {cycle_colors[:3]!r}"
    )

    # Non-destructive biomedical defaults actively applied
    assert mpl.rcParams["xtick.direction"] == "out"
    assert mpl.rcParams["ytick.direction"] == "out"
    assert mpl.rcParams["axes.spines.top"] is False
    assert mpl.rcParams["axes.spines.right"] is False

    # Unknown domain_profile MUST raise KeyError or ValueError
    with pytest.raises((KeyError, ValueError)):
        load_domain_profile("nonexistent_profile")
    with pytest.raises((KeyError, ValueError)):
        apply_publication_style(custom_style, domain_profile="nonexistent_profile")


# ---------------------------------------------------------------------------
# EC-20: distribution-violin singleton group (n=1) raises ValueError
# ---------------------------------------------------------------------------


def test_ec20_distribution_violin_singleton_group(tmp_path: Path) -> None:
    """EC-20: Group with n=1 raises ValueError referencing >=2 observations in template & primitive."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_violin_plot
    from scifig.template_plots import render_template

    rows = [("A", 10.0), ("B", 12.0), ("B", 14.0), ("B", 16.0), ("B", 18.0), ("B", 20.0)]
    tsv = write_tsv(tmp_path / "ec20_violin_singleton.tsv", ["group", "value"], rows)

    with pytest.raises(ValueError) as exc_tpl:
        render_template("distribution-violin", tsv, tmp_path / "ec20_violin.pdf")
    assert re.search(r"2|two|at least", str(exc_tpl.value), re.IGNORECASE), (
        f"Expected ValueError mentioning at least 2 observations, got: {exc_tpl.value!r}"
    )

    fig, ax = plt.subplots()
    try:
        with pytest.raises(ValueError) as exc_prim:
            make_violin_plot(ax, {"A": [10.0], "B": [12.0, 14.0, 16.0, 18.0, 20.0]})
        assert re.search(r"2|two|at least", str(exc_prim.value), re.IGNORECASE), (
            f"Expected ValueError mentioning at least 2 observations, got: {exc_prim.value!r}"
        )
    finally:
        plt.close(fig)
