"""Tier 1 E2E Feature Coverage — Autonomous `scifig stats` CLI & `add_stat_brackets()` (Features #21–#22)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from e2e_tests.fixtures_data import ORACLE_O2_INDEPENDENT, write_tsv
from e2e_tests.helpers import (
    assert_no_bracket_overlap,
    assert_y_headroom_contains_brackets,
    extract_axes_texts,
    resolve_cli_flag,
    resolve_stats_method,
    run_scifig_cli,
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier1]


# ---------------------------------------------------------------------------
# Feature #21: Autonomous CLI `scifig stats ...`
# ---------------------------------------------------------------------------


def test_f21_autonomous_stats_cli_surface(repo_root: Path, tmp_path: Path) -> None:
    """Feature #21: All 10 `scifig stats` subcommands exist, emit JSON stdout, support --out, and exit 2 on error."""
    # Verify all 10 required subcommands appear in `scifig stats --help`
    help_res = run_scifig_cli(["stats", "--help"], cwd=tmp_path)
    assert help_res.returncode == 0
    help_text = help_res.stdout + help_res.stderr
    expected_subcmds = (
        "describe",
        "compare",
        "categorical",
        "correlate",
        "regress",
        "dose-response",
        "survival",
        "agreement",
        "validate",
        "list-methods",
    )
    for subcmd in expected_subcmds:
        assert subcmd in help_text, f"Missing `scifig stats {subcmd}` subcommand in help:\n{help_text}"

    # Verify `scifig stats list-methods` returns machine-readable JSON for autonomous agents
    lm = run_scifig_cli(["stats", "list-methods"], cwd=tmp_path).assert_ok()
    lm_text = json.dumps(lm).lower()
    for required_topic in ("welch", "dunn", "kaplan", "icc", "lmm", "stats.json", "survival"):
        assert required_topic in lm_text, (
            f"`scifig stats list-methods` JSON should document {required_topic!r} for autonomous agents"
        )

    # Verify `--out` writes schema-validated stats.json matching stdout
    o2 = ORACLE_O2_INDEPENDENT
    tsv = write_tsv(
        tmp_path / "cli_o2.tsv",
        ["group", "value"],
        [("A", v) for v in o2["group_a"]] + [("B", v) for v in o2["group_b"]],
    )
    out_stats = tmp_path / "cli_out.json"
    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    m_welch = resolve_stats_method("compare", ["welch", "welch_t"], cwd=tmp_path)

    stdout_payload = run_scifig_cli(
        [
            "stats", "compare", str(tsv),
            grp_flag, "group", val_flag, "value", meth_flag, m_welch,
            "--out", str(out_stats),
        ],
        cwd=tmp_path,
    ).assert_ok()
    assert out_stats.exists()
    file_payload = json.loads(out_stats.read_text(encoding="utf-8"))
    validate_stats_json_payload(stdout_payload, repo_root=repo_root)
    validate_stats_json_payload(file_payload, repo_root=repo_root)
    assert file_payload["analysis_id"] == stdout_payload["analysis_id"]

    # Verify invalid input exits with code 2 and JSON {"ok": false, "error": "..."} on stderr
    bad_res = run_scifig_cli(
        ["stats", "compare", str(tmp_path / "missing_file.tsv"), grp_flag, "group", val_flag, "value"],
        cwd=tmp_path,
    )
    bad_res.assert_error(expected_code=2)
    err_json = bad_res.json_stderr()
    assert err_json["ok"] is False


# ---------------------------------------------------------------------------
# Feature #22: add_stat_brackets() & Nature/NEJM p-value formatting
# ---------------------------------------------------------------------------


def test_f22_add_stat_brackets_nature_nejm_and_stars() -> None:
    """Feature #22: Nature/NEJM explicit-p default, experimental stars opt-in, and anti-collision tiering."""
    import matplotlib.pyplot as plt

    from scifig.plots import add_stat_brackets, format_pvalue

    # Verify Nature/NEJM p-value formatting
    assert format_pvalue(0.0123, style="explicit_p") in ("p = 0.012", "P = 0.012")
    assert format_pvalue(0.0002, style="explicit_p") in ("p < 0.001", "P < 0.001")
    assert format_pvalue(0.04, style="stars") == "*"
    assert format_pvalue(0.005, style="stars") == "**"
    assert format_pvalue(0.0005, style="stars") == "***"
    assert format_pvalue(0.00005, style="stars") == "****"
    assert format_pvalue(0.25, style="stars").lower() in ("ns", "n.s.")

    stats_payload = {
        "schema_version": 1,
        "analysis_id": "brackets_t1_001",
        "method": "tukey_hsd",
        "engine": {"name": "scipy", "version": "1.14.0"},
        "comparisons": [
            {
                "group1": "Ctrl",
                "group2": "Low",
                "method": "tukey",
                "statistic": 2.9,
                "p_raw": 0.008,
                "p_adjusted": 0.012,
                "adjustment_method": "tukey",
                "significant": True,
                "alpha": 0.05,
                "n1": 8,
                "n2": 8,
            },
            {
                "group1": "Ctrl",
                "group2": "High",
                "method": "tukey",
                "statistic": 6.1,
                "p_raw": 0.00004,
                "p_adjusted": 0.00012,
                "adjustment_method": "tukey",
                "significant": True,
                "alpha": 0.05,
                "n1": 8,
                "n2": 8,
            },
            {
                "group1": "Low",
                "group2": "High",
                "method": "tukey",
                "statistic": 1.1,
                "p_raw": 0.041,
                "p_adjusted": 0.14,
                "adjustment_method": "tukey",
                "significant": False,
                "alpha": 0.05,
                "n1": 8,
                "n2": 8,
            },
        ],
    }

    # (a) Default style="explicit_p" -> Nature/NEJM text, never stars
    fig1, ax1 = plt.subplots(figsize=(5.5, 4.2))
    ax1.bar([0, 1, 2], [4.0, 6.5, 9.5])
    ax1.set_xticks([0, 1, 2], ["Ctrl", "Low", "High"])
    ymax_before = ax1.get_ylim()[1]

    add_stat_brackets(ax1, stats_payload)
    assert ax1.get_ylim()[1] > ymax_before, "add_stat_brackets must expand y-axis headroom"
    assert_no_bracket_overlap(ax1, min_brackets=3)
    assert_y_headroom_contains_brackets(ax1)
    joined1 = " | ".join(extract_axes_texts(ax1))
    assert "0.012" in joined1 and "< 0.001" in joined1
    assert "*" not in joined1, f"Default explicit_p mode must not render star notation: {joined1!r}"

    # (b) Experimental biology star mode using p_adjusted (Low vs High has p_raw=0.041, p_adj=0.14 -> ns)
    fig2, ax2 = plt.subplots(figsize=(5.5, 4.2))
    ax2.bar([0, 1, 2], [4.0, 6.5, 9.5])
    ax2.set_xticks([0, 1, 2], ["Ctrl", "Low", "High"])

    add_stat_brackets(
        ax2,
        stats_payload,
        style="stars",
        domain_context="experimental",
        use_adjusted=True,
        show_ns=True,
    )
    assert_no_bracket_overlap(ax2, min_brackets=3)
    assert_y_headroom_contains_brackets(ax2)
    texts2 = [t.get_text().strip() for t in ax2.texts]
    assert "*" in texts2, f"Expected '*' for p_adj=0.012 in {texts2!r}"
    assert "***" in texts2, f"Expected '***' for p_adj=0.00012 in {texts2!r}"
    assert any(t.lower() in ("ns", "n.s.") for t in texts2), (
        f"Expected 'ns' for p_adj=0.14 (p_raw=0.041) when use_adjusted=True: {texts2!r}"
    )

    # (c) Mandatory explicit-p policy in survival & oncology (User Decision #3):
    # star-only notation MUST raise ValueError
    for forbidden_ctx in ("survival", "oncology"):
        fig_forb, ax_forb = plt.subplots(figsize=(5.5, 4.2))
        ax_forb.bar([0, 1, 2], [4.0, 6.5, 9.5])
        ax_forb.set_xticks([0, 1, 2], ["Ctrl", "Low", "High"])
        with pytest.raises(ValueError):
            add_stat_brackets(
                ax_forb,
                stats_payload,
                style="stars",
                domain_context=forbidden_ctx,
            )
        plt.close(fig_forb)

    # (d) Statistical integrity guards: missing/non-finite p-value & unmapped group MUST raise ValueError
    for bad_p_val in (None, float("nan"), float("inf")):
        fig_badp, ax_badp = plt.subplots(figsize=(5.5, 4.2))
        ax_badp.bar([0, 1], [4.0, 6.5])
        ax_badp.set_xticks([0, 1], ["Ctrl", "Low"])
        bad_p_payload = {
            "schema_version": 1,
            "analysis_id": "brackets_bad_p",
            "method": "welch_t",
            "engine": {"name": "scipy", "version": "1.14.0"},
            "comparisons": [
                {
                    "group1": "Ctrl",
                    "group2": "Low",
                    "method": "welch_t",
                    "statistic": 2.5,
                    "p_raw": bad_p_val,
                    "p_adjusted": bad_p_val,
                }
            ],
        }
        with pytest.raises(ValueError):
            add_stat_brackets(ax_badp, bad_p_payload)
        plt.close(fig_badp)

    fig_unmap, ax_unmap = plt.subplots(figsize=(5.5, 4.2))
    ax_unmap.bar([0, 1], [4.0, 6.5])
    ax_unmap.set_xticks([0, 1], ["Ctrl", "Low"])
    unmapped_payload = {
        "schema_version": 1,
        "analysis_id": "brackets_unmapped_group",
        "method": "welch_t",
        "engine": {"name": "scipy", "version": "1.14.0"},
        "comparisons": [
            {
                "group1": "Ctrl",
                "group2": "NonExistentGroup",
                "method": "welch_t",
                "statistic": 3.1,
                "p_raw": 0.012,
                "p_adjusted": 0.012,
            }
        ],
    }
    with pytest.raises(ValueError):
        add_stat_brackets(ax_unmap, unmapped_payload)
    plt.close(fig_unmap)
