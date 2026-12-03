"""Tier 3 E2E Pairwise Matrix — Backward Compatibility, Legacy Hooks, Specialized Routing & Clean-Room Gate."""

from __future__ import annotations

from pathlib import Path

import pytest

from e2e_tests.fixtures_data import write_tsv
from e2e_tests.helpers import (
    assert_clean_room_source,
    assert_qc_clean,
    assert_valid_pdf,
    extract_pdf_text,
    resolve_cli_flag,
    resolve_stats_method,
    run_python_with_blocked_modules,
    run_scifig_cli,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier3]


def test_empty_statistics_contract_and_text_artifacts_exact_fallback(tmp_path: Path) -> None:
    """Empty `statistics: {}` contracts validate cleanly and preserve exact legacy text_artifacts fallback."""
    from scifig.contract import new_contract, save_contract
    from scifig.text_artifacts import build_text_artifacts

    contract = new_contract(
        "fig_legacy_empty_stats",
        purpose="manuscript",
        claim="Legacy contract without statistical metadata remains fully valid.",
    )
    assert contract["statistics"] == {}
    contract_path = save_contract(contract, tmp_path / "legacy_contract.yaml")

    val = run_scifig_cli(["validate", str(contract_path)], cwd=tmp_path).assert_ok()
    assert val["valid"] is True

    cli_text = run_scifig_cli(["text", str(contract_path)], cwd=tmp_path).assert_ok()
    api_text = build_text_artifacts(contract_path)

    checked = 0
    for artifact in (cli_text, api_text):
        assert artifact["needs_scientific_completion"] is True
        assert "must be added from the verified analysis" in artifact["caption_draft"]
        assert "p =" not in artifact["caption_draft"]
        assert "Visual appearance is not used to infer values" in artifact["alt_text_draft"]
        checked += 1
    assert checked == 2


def test_kaplan_meier_without_lifelines_and_without_pvalue(tmp_path: Path) -> None:
    """Legacy `kaplan-meier` renders cleanly with lifelines/scipy/statsmodels blocked and fabricates zero p-values."""
    km_tsv = write_tsv(
        tmp_path / "legacy_km.tsv",
        ["group", "duration", "event"],
        [
            ("Control", 2.0, 1),
            ("Control", 4.0, 0),
            ("Control", 6.0, 1),
            ("Control", 9.0, 1),
            ("Treated", 5.0, 1),
            ("Treated", 8.0, 0),
            ("Treated", 12.0, 1),
            ("Treated", 15.0, 0),
        ],
    )
    out_pdf = tmp_path / "legacy_km_no_lifelines.pdf"

    proc = run_python_with_blocked_modules(
        "from scifig.template_plots import render_template\n"
        f"written = render_template('kaplan-meier', {str(km_tsv)!r}, {str(out_pdf)!r})\n"
        "assert written, 'render_template returned empty list'\n"
        "print('KM_LEGACY_OK')\n",
        blocked=("lifelines", "scipy", "statsmodels"),
        cwd=tmp_path,
    )
    assert proc.returncode == 0, (
        f"Legacy kaplan-meier failed with lifelines blocked:\nstdout={proc.stdout}\nstderr={proc.stderr}"
    )
    assert "KM_LEGACY_OK" in proc.stdout

    assert_valid_pdf(out_pdf)
    assert_qc_clean(out_pdf, allow_warnings=True)

    pdf_txt = extract_pdf_text(out_pdf).lower()
    for forbidden in ("p =", "p <", "p=", "p<", "log-rank", "logrank"):
        assert forbidden not in pdf_txt, (
            f"Legacy kaplan-meier without stats/lifelines must not fabricate {forbidden!r}: {pdf_txt!r}"
        )


def test_legacy_templates_canvas_validation_and_monkeypatch_hooks(tmp_path: Path) -> None:
    """Verify ROC 5.2x4.6 in, violin n>=2 error, patient-timeline, make_grouped_bar fix, 5 helpers, 14 _RENDERERS & hooks."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    import scifig
    import scifig.plots as plots_pkg
    import scifig.plots.core as plots_core
    import scifig.template_plots as tp
    from scifig.qc import audit_pdf

    # 1. All 5 original helpers importable & identical across scifig, scifig.plots, and scifig.plots.core
    legacy_helpers = (
        "make_grouped_bar",
        "make_trend",
        "make_heatmap",
        "make_scatter",
        "make_forest_plot",
    )
    checked_helpers = 0
    for name in legacy_helpers:
        fn_root = getattr(scifig, name)
        fn_pkg = getattr(plots_pkg, name)
        fn_core = getattr(plots_core, name)
        assert callable(fn_root)
        assert fn_root is fn_pkg is fn_core, (
            f"Helper {name!r} identity diverged across scifig / scifig.plots / scifig.plots.core"
        )
        checked_helpers += 1
    assert checked_helpers == 5

    # 2. make_grouped_bar bugfix (3 categories x 2 series): x-ticks == categories, legend == labels, Rectangle heights
    fig_bar, ax_bar = plt.subplots()
    categories = ["CatA", "CatB", "CatC"]
    series = [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]
    labels = ["S1", "S2"]
    scifig.make_grouped_bar(ax_bar, categories=categories, series=series, labels=labels)
    fig_bar.canvas.draw()

    assert [t.get_text() for t in ax_bar.get_xticklabels()] == categories
    _, leg_labels = ax_bar.get_legend_handles_labels()
    assert leg_labels == labels
    bar_rects = [p for p in ax_bar.patches if isinstance(p, Rectangle)]
    assert len(bar_rects) == 6
    assert sorted(float(p.get_height()) for p in bar_rects) == pytest.approx([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])

    # 3. All 14 legacy template IDs present in template_plots._RENDERERS
    legacy_renderers = (
        "roc",
        "pr",
        "calibration",
        "confusion-matrix",
        "distribution-box",
        "distribution-violin",
        "distribution-histogram",
        "paired-change",
        "patient-timeline",
        "kaplan-meier",
        "forest-simple",
        "cnv-profile",
        "variant-lollipop",
        "signature-exposure",
    )
    checked_renderers = 0
    for tid in legacy_renderers:
        assert tid in tp._RENDERERS, f"Missing legacy renderer {tid!r} in template_plots._RENDERERS"
        checked_renderers += 1
    assert checked_renderers == 14

    # 4. ROC default canvas 5.2 x 4.6 in (132.08 x 116.84 mm) & monkey-patch hooks
    roc_tsv = write_tsv(
        tmp_path / "roc.tsv",
        ["y_true", "score"],
        [(1, 0.94), (1, 0.85), (1, 0.72), (0, 0.34), (0, 0.21), (0, 0.09)],
    )
    roc_pdf = tmp_path / "roc_default.pdf"
    tp.render_template("roc", roc_tsv, roc_pdf)
    assert_valid_pdf(roc_pdf)
    assert_qc_clean(roc_pdf, allow_warnings=True)
    roc_report = audit_pdf(roc_pdf)
    assert float(roc_report["width_mm"]) == pytest.approx(5.2 * 25.4, abs=2.5)
    assert float(roc_report["height_mm"]) == pytest.approx(4.6 * 25.4, abs=2.5)

    # Monkey-patching template_plots.apply_publication_style and template_plots._save
    hook_hits = {"style": 0, "save": 0}
    orig_style = tp.apply_publication_style
    orig_save = tp._save

    def _spy_style(*args, **kwargs):
        hook_hits["style"] += 1
        return orig_style(*args, **kwargs)

    def _spy_save(*args, **kwargs):
        hook_hits["save"] += 1
        return orig_save(*args, **kwargs)

    roc_hook_pdf = tmp_path / "roc_hook.pdf"
    tp.apply_publication_style = _spy_style
    tp._save = _spy_save
    try:
        tp.render_template("roc", roc_tsv, roc_hook_pdf)
    finally:
        tp.apply_publication_style = orig_style
        tp._save = orig_save

    assert hook_hits["style"] >= 1, "Monkey-patched template_plots.apply_publication_style was bypassed"
    assert hook_hits["save"] >= 1, "Monkey-patched template_plots._save was bypassed"
    assert_valid_pdf(roc_hook_pdf)

    # 5. distribution-violin singleton group (n=1) MUST raise ValueError
    singleton_tsv = write_tsv(
        tmp_path / "violin_singleton.tsv",
        ["group", "value"],
        [("G1", 1.0), ("G1", 2.0), ("G1", 3.0), ("G2_single", 5.0)],
    )
    with pytest.raises(ValueError):
        tp.render_template("distribution-violin", singleton_tsv, tmp_path / "violin_fail.pdf")

    # 6. patient-timeline renders cleanly with legacy ["row", "start", "end", "label"] schema
    timeline_tsv = write_tsv(
        tmp_path / "timeline.tsv",
        ["row", "start", "end", "label"],
        [
            ("Patient 1", 0.0, 4.0, "Chemo"),
            ("Patient 1", 4.0, 10.0, "PR"),
            ("Patient 2", 0.0, 6.0, "IO"),
            ("Patient 2", 6.0, 14.0, "CR"),
        ],
    )
    timeline_pdf = tmp_path / "patient_timeline.pdf"
    tp.render_template("patient-timeline", timeline_tsv, timeline_pdf)
    assert_valid_pdf(timeline_pdf)
    assert_qc_clean(timeline_pdf, allow_warnings=True)


def test_specialized_external_renderers_routing_preserved(tmp_path: Path) -> None:
    """`scifig route` preserves all 11 registered renderer routes unchanged."""
    expected_routes = [
        ("roc", "matplotlib"),
        ("oncoprint", "complexheatmap"),
        ("maf-summary", "maftools"),
        ("upset", "complexupset"),
        ("forest-advanced", "forestplot-r"),
        ("genomic-tracks", "pygenometracks"),
        ("chord", "pycirclize"),
        ("workflow", "drawio-vector"),
        ("molecular-3d", "blender-biomedical"),
        ("animated-scientific-presentation", "manimble"),
        ("multipanel", "fignimble"),
    ]
    verified = 0
    for figure_type, expected_renderer in expected_routes:
        routed = run_scifig_cli(["route", figure_type], cwd=tmp_path).assert_ok()
        selected = routed["selected"]
        selected_id = selected["id"] if isinstance(selected, dict) else selected
        assert selected_id == expected_renderer, (
            f"Route for {figure_type!r} drifted: expected {expected_renderer!r}, got {routed['selected']!r}"
        )
        verified += 1
    assert verified == len(expected_routes)


def test_clean_room_and_no_silent_install_gate(repo_root: Path, tmp_path: Path) -> None:
    """Clean-room AST scan passes and blocked optional deps fail explicitly citing .[stats] / .[survival]."""
    assert_clean_room_source(repo_root)

    cmp_tsv = write_tsv(
        tmp_path / "gate_cmp.tsv",
        ["group", "value"],
        [("A", 1.0), ("A", 2.0), ("A", 3.0), ("B", 6.0), ("B", 7.0), ("B", 8.0)],
    )
    surv_tsv = write_tsv(
        tmp_path / "gate_surv.tsv",
        ["group", "duration", "event"],
        [("A", 2.0, 1), ("A", 4.0, 1), ("A", 6.0, 0), ("B", 5.0, 1), ("B", 9.0, 0), ("B", 12.0, 1)],
    )

    grp_cmp = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_cmp = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_cmp = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    m_welch = resolve_stats_method("compare", ["welch", "welch_t", "welch-t"], cwd=tmp_path)

    dur_surv = resolve_cli_flag(["stats", "survival"], ["--duration", "--time", "--duration-col"], cwd=tmp_path)
    evt_surv = resolve_cli_flag(["stats", "survival"], ["--event", "--status", "--event-col"], cwd=tmp_path)
    grp_surv = resolve_cli_flag(["stats", "survival"], ["--group", "--group-col"], cwd=tmp_path)
    meth_surv = resolve_cli_flag(["stats", "survival"], ["--method", "--test"], cwd=tmp_path)
    m_km = resolve_stats_method("survival", ["km-logrank", "km_logrank", "km", "kaplan-meier"], cwd=tmp_path)

    cmp_argv = [
        "stats",
        "compare",
        str(cmp_tsv),
        grp_cmp,
        "group",
        val_cmp,
        "value",
        meth_cmp,
        m_welch,
    ]
    surv_argv = [
        "stats",
        "survival",
        str(surv_tsv),
        dur_surv,
        "duration",
        evt_surv,
        "event",
        grp_surv,
        "group",
        meth_surv,
        m_km,
    ]

    probe_code = f"""
import contextlib
import io
import sys
import scifig
from scifig.main_cli import main

for mod in ("scipy", "statsmodels", "lifelines"):
    assert mod not in sys.modules, f"{{mod}} was eagerly imported by import scifig"

def _expect_missing_extra(argv, extra_hint):
    err_buf = io.StringIO()
    try:
        with contextlib.redirect_stderr(err_buf):
            rc = main(argv)
    except ImportError as exc:
        msg = str(exc)
        assert extra_hint in msg, f"Expected {{extra_hint!r}} in ImportError message, got: {{msg!r}}"
        return
    assert rc == 2, f"Expected ImportError or exit code 2 for {{argv!r}}, got rc={{rc}}"
    err_text = err_buf.getvalue()
    assert extra_hint in err_text, f"Expected {{extra_hint!r}} in stderr error, got: {{err_text!r}}"

_expect_missing_extra({cmp_argv!r}, "[stats]")
_expect_missing_extra({surv_argv!r}, "[survival]")
print("LAZY_IMPORT_GATE_OK")
"""
    proc = run_python_with_blocked_modules(
        probe_code,
        blocked=("scipy", "statsmodels", "lifelines"),
        cwd=tmp_path,
    )
    assert proc.returncode == 0, (
        f"Lazy-import / no-silent-install gate failed:\nstdout={proc.stdout}\nstderr={proc.stderr}"
    )
    assert "LAZY_IMPORT_GATE_OK" in proc.stdout
