"""Tier 2 E2E Boundary, Corner & Negative Tests — Statistical Engine & CLI Hygiene.

Covers Edge Cases EC-02..EC-09, EC-17 and 7 negative CLI/input hygiene checks from
`PROJECT.md § Interface Contracts` and `explorer_t1_t2/handoff.md § 4`.
"""

from __future__ import annotations

import json
import math
import re
import warnings
from pathlib import Path
from typing import Any

import pytest

from e2e_tests.fixtures_data import (
    ORACLE_O2_INDEPENDENT,
    ORACLE_O3_PAIRED,
    ORACLE_O4_OMNIBUS_POSTHOC,
    ORACLE_O5_MULTITEST,
    ORACLE_O9_PHARMACOLOGY,
    ORACLE_O10_SURVIVAL,
    ORACLE_O11_AGREEMENT,
    build_external_r_lmm_stats,
    write_json,
    write_tsv,
)
from e2e_tests.helpers import (
    assert_no_bracket_overlap,
    assert_y_headroom_contains_brackets,
    call_with_supported_kwargs,
    find_comparison,
    find_descriptive,
    first_not_none,
    resolve_cli_flag,
    resolve_optional_cli_flag,
    resolve_stats_method,
    run_python_with_blocked_modules,
    run_scifig_cli,
    sha256_file,
    validate_stats_json_payload,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier2]


def _unwrap_p_adjusted(res: Any) -> list[Any]:
    if isinstance(res, dict):
        for key in ("p_adjusted", "adjusted", "pvals_corrected", "values"):
            if key in res and res[key] is not None:
                return list(res[key])
        raise AssertionError(f"Could not unwrap adjusted p-values from dict {res!r}")
    return list(res)


def _assert_cli_choice_or_json_error(res: Any, *, error_match: str) -> None:
    """Validate exit-2 CLI error: strict JSON when handler emits JSON, or explicit argparse choice rejection."""
    err_payload = res.assert_error(expected_code=2, error_match=error_match)
    assert err_payload.get("ok") is False and err_payload.get("error")
    stderr_text = res.stderr.strip()
    if stderr_text.startswith("{"):
        err_json = res.json_stderr()
        assert err_json["ok"] is False
    else:
        assert re.search(r"invalid choice|usage:", stderr_text, re.IGNORECASE), (
            f"Expected JSON error or argparse invalid-choice stderr, got: {res.stderr!r}"
        )


# ---------------------------------------------------------------------------
# EC-02: Lazy imports & explicit ImportError install hints (no silent pip)
# ---------------------------------------------------------------------------


def test_ec02_lazy_imports_missing_optional_deps(tmp_path: Path) -> None:
    """EC-02: Core `import scifig` succeeds without optional deps; stats/survival raise clear hints & never run pip."""
    # 1. Core import succeeds with scipy, statsmodels, lifelines blocked
    proc_core = run_python_with_blocked_modules(
        "import sys, scifig\n"
        "for mod in ('scipy', 'statsmodels', 'lifelines'):\n"
        "    assert mod not in sys.modules, f'Optional dependency {mod} eagerly imported!'\n"
        "print('CORE_IMPORT_OK')\n",
        blocked=("scipy", "statsmodels", "lifelines"),
        cwd=tmp_path,
    )
    assert proc_core.returncode == 0, (
        f"Core `import scifig` failed with optional deps blocked:\n"
        f"stdout={proc_core.stdout!r}\nstderr={proc_core.stderr!r}"
    )
    assert "CORE_IMPORT_OK" in proc_core.stdout

    # Prepare minimal TSVs and resolve CLI flags outside the blocked environment
    desc_tsv = write_tsv(
        tmp_path / "ec02_desc.tsv",
        ["group", "value"],
        [("A", 10.0), ("A", 12.0), ("A", 14.0), ("A", 16.0), ("A", 18.0)],
    )
    val_flag = resolve_cli_flag(["stats", "describe"], ["--value", "--value-col", "--column", "--col"], cwd=tmp_path)

    surv_tsv = write_tsv(
        tmp_path / "ec02_surv.tsv",
        ["group", "duration", "event"],
        [("A", t, e) for t, e in ORACLE_O10_SURVIVAL["group_a"]]
        + [("B", t, e) for t, e in ORACLE_O10_SURVIVAL["group_b"]],
    )
    dur_flag = resolve_cli_flag(["stats", "survival"], ["--duration", "--time", "--duration-col"], cwd=tmp_path)
    evt_flag = resolve_cli_flag(["stats", "survival"], ["--event", "--status", "--event-col"], cwd=tmp_path)
    s_grp_flag = resolve_cli_flag(["stats", "survival"], ["--group", "--group-col"], cwd=tmp_path)
    s_meth_flag = resolve_cli_flag(["stats", "survival"], ["--method", "--test"], cwd=tmp_path)
    m_km = resolve_stats_method("survival", ["km-logrank", "km_logrank", "km", "kaplan-meier"], cwd=tmp_path)

    # Guard snippet forbidding any pip/uv subprocess invocation during ImportError handling
    no_pip_guard = (
        "import os, subprocess\n"
        "def _forbid_exec(*args, **kwargs):\n"
        "    raise AssertionError(f'Forbidden silent subprocess/pip invocation: {args!r} {kwargs!r}')\n"
        "subprocess.run = _forbid_exec\n"
        "subprocess.Popen = _forbid_exec\n"
        "subprocess.check_call = _forbid_exec\n"
        "subprocess.check_output = _forbid_exec\n"
        "subprocess.call = _forbid_exec\n"
        "os.system = _forbid_exec\n"
    )

    # 2. Python API `scifig.stats` raises ImportError naming `.[stats]` when scipy/statsmodels blocked
    proc_api_stats = run_python_with_blocked_modules(
        no_pip_guard
        + "from scifig.stats import descriptive as stats_desc\n"
        + "prop_fn = getattr(stats_desc, 'proportion_ci', None) or getattr(stats_desc, 'describe_proportion', None)\n"
        + "assert callable(prop_fn), 'Missing proportion_ci/describe_proportion'\n"
        + "try:\n"
        + "    prop_fn(15, 20, method='clopper_pearson')\n"
        + "except ImportError as exc:\n"
        + "    msg = str(exc)\n"
        + "    assert '.[stats]' in msg or '[stats]' in msg, f'ImportError missing .[stats] hint: {msg!r}'\n"
        + "    print('API_STATS_IMPORTERROR_OK')\n"
        + "else:\n"
        + "    raise AssertionError('Expected ImportError when scipy/statsmodels are blocked')\n",
        blocked=("scipy", "statsmodels", "lifelines"),
        cwd=tmp_path,
    )
    assert proc_api_stats.returncode == 0, (
        f"Stats API ImportError check failed:\nstdout={proc_api_stats.stdout!r}\nstderr={proc_api_stats.stderr!r}"
    )
    assert "API_STATS_IMPORTERROR_OK" in proc_api_stats.stdout

    # 3. CLI `scifig stats describe` exits 2 naming `.[stats]` when scipy/statsmodels blocked
    cli_desc_args = ["stats", "describe", str(desc_tsv), val_flag, "value"]
    proc_cli_stats = run_python_with_blocked_modules(
        no_pip_guard
        + "import json, io, contextlib\n"
        + "from scifig.main_cli import main\n"
        + "err_buf = io.StringIO()\n"
        + "with contextlib.redirect_stderr(err_buf):\n"
        + f"    rc = main({cli_desc_args!r})\n"
        + "err_text = err_buf.getvalue().strip()\n"
        + "assert rc == 2, f'Expected exit 2, got {rc}; stderr={err_text!r}'\n"
        + "assert '.[stats]' in err_text or '[stats]' in err_text, f'CLI stderr missing .[stats] hint: {err_text!r}'\n"
        + "payload = json.loads(err_text)\n"
        + "assert payload.get('ok') is False and payload.get('error')\n"
        + "print('CLI_STATS_EXIT2_OK')\n",
        blocked=("scipy", "statsmodels", "lifelines"),
        cwd=tmp_path,
    )
    assert proc_cli_stats.returncode == 0, (
        f"CLI `scifig stats describe` blocked-deps check failed:\n"
        f"stdout={proc_cli_stats.stdout!r}\nstderr={proc_cli_stats.stderr!r}"
    )
    assert "CLI_STATS_EXIT2_OK" in proc_cli_stats.stdout

    # 4. Survival (`scifig stats survival` CLI) exits 2 naming `.[survival]` when lifelines blocked
    cli_surv_args = [
        "stats", "survival", str(surv_tsv),
        dur_flag, "duration", evt_flag, "event", s_grp_flag, "group", s_meth_flag, m_km,
    ]
    proc_cli_surv = run_python_with_blocked_modules(
        no_pip_guard
        + "import json, io, contextlib\n"
        + "from scifig.main_cli import main\n"
        + "err_buf = io.StringIO()\n"
        + "with contextlib.redirect_stderr(err_buf):\n"
        + f"    rc = main({cli_surv_args!r})\n"
        + "err_text = err_buf.getvalue().strip()\n"
        + "assert rc == 2, f'Expected exit 2 for survival without lifelines, got {rc}; stderr={err_text!r}'\n"
        + "assert '.[survival]' in err_text or '[survival]' in err_text, (\n"
        + "    f'Survival error missing .[survival] hint: {err_text!r}'\n"
        + ")\n"
        + "payload = json.loads(err_text)\n"
        + "assert payload.get('ok') is False and payload.get('error')\n"
        + "print('CLI_SURVIVAL_EXIT2_OK')\n",
        blocked=("lifelines",),
        cwd=tmp_path,
    )
    assert proc_cli_surv.returncode == 0, (
        f"CLI `scifig stats survival` blocked-lifelines check failed:\n"
        f"stdout={proc_cli_surv.stdout!r}\nstderr={proc_cli_surv.stderr!r}"
    )
    assert "CLI_SURVIVAL_EXIT2_OK" in proc_cli_surv.stdout


# ---------------------------------------------------------------------------
# EC-03: Descriptive singleton (n=1), all-NaN, and empty datasets
# ---------------------------------------------------------------------------


def test_ec03_descriptive_singleton_and_all_na(repo_root: Path, tmp_path: Path) -> None:
    """EC-03: n=1 returns mean/median with None SD/SEM/CI + warning; all-NA & empty exit 2."""
    val_flag = resolve_cli_flag(["stats", "describe"], ["--value", "--value-col", "--column", "--col"], cwd=tmp_path)
    grp_flag = resolve_optional_cli_flag(["stats", "describe"], ["--group", "--group-col"], cwd=tmp_path)

    # (a) Singleton n=1
    single_tsv = write_tsv(tmp_path / "ec03_single.tsv", ["group", "value"], [("Solo", 5.0)])
    cmd_single = ["stats", "describe", str(single_tsv), val_flag, "value"]
    if grp_flag is not None:
        cmd_single.extend([grp_flag, "group"])
    payload = run_scifig_cli(cmd_single, cwd=tmp_path).assert_ok()
    validate_stats_json_payload(payload, repo_root=repo_root)

    desc = find_descriptive(payload, "Solo" if grp_flag is not None else None)
    assert desc["n"] == 1
    assert desc["mean"] == pytest.approx(5.0, abs=1e-9)
    assert desc["median"] == pytest.approx(5.0, abs=1e-9)
    assert desc.get("sd") is None, f"Singleton n=1 must have sd=None, got {desc.get('sd')!r}"
    assert desc.get("sem") is None, f"Singleton n=1 must have sem=None, got {desc.get('sem')!r}"
    assert desc.get("ci_lower") is None, f"Singleton n=1 must have ci_lower=None, got {desc.get('ci_lower')!r}"
    assert desc.get("ci_upper") is None, f"Singleton n=1 must have ci_upper=None, got {desc.get('ci_upper')!r}"
    warns = payload.get("warnings")
    assert isinstance(warns, list) and len(warns) >= 1, (
        f"Singleton n=1 must emit explicit warning in payload.warnings: {payload!r}"
    )

    # (b) All-NaN dataset -> CLI exit 2
    all_na_tsv = write_tsv(tmp_path / "ec03_all_na.tsv", ["group", "value"], [("Solo", None), ("Solo", None)])
    cmd_na = ["stats", "describe", str(all_na_tsv), val_flag, "value"]
    if grp_flag is not None:
        cmd_na.extend([grp_flag, "group"])
    res_na = run_scifig_cli(cmd_na, cwd=tmp_path)
    res_na.assert_error(expected_code=2)
    res_na.json_stderr()

    # (c) Empty dataset (header only, 0 rows) -> CLI exit 2
    empty_tsv = write_tsv(tmp_path / "ec03_empty.tsv", ["group", "value"], [])
    cmd_empty = ["stats", "describe", str(empty_tsv), val_flag, "value"]
    if grp_flag is not None:
        cmd_empty.extend([grp_flag, "group"])
    res_empty = run_scifig_cli(cmd_empty, cwd=tmp_path)
    res_empty.assert_error(expected_code=2)
    res_empty.json_stderr()


# ---------------------------------------------------------------------------
# EC-04: Paired incomplete subjects & duplicate (subject, condition) rejection
# ---------------------------------------------------------------------------


def test_ec04_paired_incomplete_and_duplicate_subjects(repo_root: Path, tmp_path: Path) -> None:
    """EC-04: Drops incomplete subject S1 explicitly (n_pairs=5, excluded=1); rejects duplicate (S3, pre)."""
    o3 = ORACLE_O3_PAIRED
    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    subj_flag = resolve_cli_flag(
        ["stats", "compare"], ["--subject", "--subject-col", "--pair-col", "--id-col"], cwd=tmp_path
    )
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    paired_flag = resolve_optional_cli_flag(["stats", "compare"], ["--paired"], cwd=tmp_path)
    m_pt = resolve_stats_method("compare", ["paired-t", "paired_t", "ttest_rel", "paired_ttest"], cwd=tmp_path)

    # (a) S1 has `pre` only; S2..S6 have both `pre` and `post`
    incomp_rows: list[tuple[str, str, float]] = [("S1", "pre", o3["pre"][0])]
    for subj, v_pre, v_post in zip(o3["subjects"][1:], o3["pre"][1:], o3["post"][1:]):
        incomp_rows.append((subj, "pre", v_pre))
        incomp_rows.append((subj, "post", v_post))
    incomp_tsv = write_tsv(tmp_path / "ec04_incomplete.tsv", ["subject", "state", "value"], incomp_rows)

    cmd_inc = [
        "stats", "compare", str(incomp_tsv),
        grp_flag, "state", val_flag, "value", subj_flag, "subject", meth_flag, m_pt,
    ]
    if paired_flag is not None:
        cmd_inc.append(paired_flag)
    res_inc = run_scifig_cli(cmd_inc, cwd=tmp_path).assert_ok()
    validate_stats_json_payload(res_inc, repo_root=repo_root)

    assert (res_inc.get("design") or {}).get("paired") is True
    ss = res_inc.get("sample_sizes") or {}
    assert ss.get("n_pairs") == 5, f"Expected n_pairs=5 after dropping S1, got {ss!r}"
    assert ss.get("excluded_incomplete_pairs") == 1, (
        f"Expected excluded_incomplete_pairs=1, got {ss!r}"
    )
    warns = res_inc.get("warnings")
    assert isinstance(warns, list) and len(warns) >= 1, (
        f"Dropping incomplete pair S1 must record a warning: {res_inc!r}"
    )

    # Closed-form verification on S2..S6 diffs = [4, 3, 5, 4, 6]: mean=4.4, sd=sqrt(5.2/4)=1.1401754251
    diffs_s2_s6 = [p - r for r, p in zip(o3["pre"][1:], o3["post"][1:])]
    mean_d = sum(diffs_s2_s6) / len(diffs_s2_s6)
    sd_d = math.sqrt(sum((d - mean_d) ** 2 for d in diffs_s2_s6) / (len(diffs_s2_s6) - 1))
    expected_t_abs = abs(mean_d / (sd_d / math.sqrt(len(diffs_s2_s6))))
    comp = find_comparison(res_inc, "pre", "post")
    assert abs(float(comp["statistic"])) == pytest.approx(expected_t_abs, abs=1e-4)

    # (b) Duplicate (S3, pre) row -> MUST fail with exit 2 (refuse silent averaging)
    dup_rows = []
    for subj, v_pre, v_post in zip(o3["subjects"], o3["pre"], o3["post"]):
        dup_rows.append((subj, "pre", v_pre))
        dup_rows.append((subj, "post", v_post))
    dup_rows.append(("S3", "pre", 99.0))
    dup_tsv = write_tsv(tmp_path / "ec04_duplicate.tsv", ["subject", "state", "value"], dup_rows)

    cmd_dup = [
        "stats", "compare", str(dup_tsv),
        grp_flag, "state", val_flag, "value", subj_flag, "subject", meth_flag, m_pt,
    ]
    if paired_flag is not None:
        cmd_dup.append(paired_flag)
    res_dup = run_scifig_cli(cmd_dup, cwd=tmp_path)
    res_dup.assert_error(expected_code=2, error_match=r"duplicat|multiple|unique|subject")
    res_dup.json_stderr()


# ---------------------------------------------------------------------------
# EC-05: Wilcoxon all-zero differences (x == y)
# ---------------------------------------------------------------------------


def test_ec05_wilcoxon_all_zero_differences(repo_root: Path, tmp_path: Path) -> None:
    """EC-05: Wilcoxon with x == y exits cleanly (2 with message OR 0 with p_raw==1.0 & zero-diff warning)."""
    vals = [1.0, 2.0, 3.0, 4.0, 5.0]
    rows = []
    for idx, v in enumerate(vals, start=1):
        rows.append((f"S{idx}", "pre", v))
        rows.append((f"S{idx}", "post", v))
    tsv = write_tsv(tmp_path / "ec05_zero_diff.tsv", ["subject", "state", "value"], rows)

    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    subj_flag = resolve_cli_flag(
        ["stats", "compare"], ["--subject", "--subject-col", "--pair-col", "--id-col"], cwd=tmp_path
    )
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    paired_flag = resolve_optional_cli_flag(["stats", "compare"], ["--paired"], cwd=tmp_path)
    m_wx = resolve_stats_method("compare", ["wilcoxon", "wilcoxon_signed_rank"], cwd=tmp_path)

    cmd = [
        "stats", "compare", str(tsv),
        grp_flag, "state", val_flag, "value", subj_flag, "subject", meth_flag, m_wx,
    ]
    if paired_flag is not None:
        cmd.append(paired_flag)
    res = run_scifig_cli(cmd, cwd=tmp_path)
    assert res.returncode in (0, 2), (
        f"Wilcoxon on all-zero differences crashed with rc={res.returncode}:\n"
        f"stdout={res.stdout!r}\nstderr={res.stderr!r}"
    )
    if res.returncode == 2:
        res.assert_error(expected_code=2, error_match=r"zero|identical|difference|constant")
        res.json_stderr()
    else:
        payload = res.assert_ok()
        validate_stats_json_payload(payload, repo_root=repo_root)
        comp = find_comparison(payload, "pre", "post")
        assert float(comp["p_raw"]) == pytest.approx(1.0, abs=1e-9)
        warns = payload.get("warnings")
        assert isinstance(warns, list) and len(warns) >= 1
        assert re.search(r"zero|identical|difference|no change", " ".join(warns), re.IGNORECASE), (
            f"Expected warning mentioning zero differences, got {warns!r}"
        )


# ---------------------------------------------------------------------------
# EC-06: Dunn tie correction vs uncorrected formula & all-constant groups
# ---------------------------------------------------------------------------


def test_ec06_dunn_ties_and_all_constant_groups(repo_root: Path, tmp_path: Path) -> None:
    """EC-06: Dunn matches exact tie-corrected z (distinct from uncorrected) & rejects all-constant groups."""
    o4 = ORACLE_O4_OMNIBUS_POSTHOC
    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)
    ph_flag = resolve_cli_flag(["stats", "compare"], ["--posthoc", "--post-hoc"], cwd=tmp_path)
    corr_flag = resolve_cli_flag(["stats", "compare"], ["--correction", "--adjust", "--p-adjust"], cwd=tmp_path)

    m_kw = resolve_stats_method("compare", ["kruskal", "kruskal-wallis", "kruskal_wallis"], cwd=tmp_path)
    m_dunn = resolve_stats_method("compare", ["dunn", "dunn_test"], cwd=tmp_path)

    # (a) Tied Oracle O4 dataset (t = [3, 2, 2], sum(t^3 - t) = 36)
    dunn_rows = [(g, v) for g, vals in o4["dunn_tied"]["groups"].items() for v in vals]
    dunn_tsv = write_tsv(tmp_path / "ec06_dunn_tied.tsv", ["group", "value"], dunn_rows)
    res_dunn = run_scifig_cli(
        [
            "stats", "compare", str(dunn_tsv),
            grp_flag, "group", val_flag, "value",
            meth_flag, m_kw, ph_flag, m_dunn, corr_flag, "holm",
        ],
        cwd=tmp_path,
    ).assert_ok()
    validate_stats_json_payload(res_dunn, repo_root=repo_root)
    assert len(res_dunn["comparisons"]) == 3

    for (g1, g2), expected in o4["dunn_tied"]["pairs"].items():
        comp = find_comparison(res_dunn, g1, g2)
        assert abs(float(comp["statistic"])) == pytest.approx(expected["z_abs"], abs=1e-4)
        assert float(comp["p_raw"]) == pytest.approx(expected["p_raw"], abs=1e-4)
        assert float(comp["p_adjusted"]) == pytest.approx(expected["p_holm"], abs=1e-4)

    # Falsify uncorrected formula (without sum(t^3 - t): sigma^2 = 13.0 -> |z(G1,G3)| = 7.5 / sqrt(6.5) = 2.941742)
    z_uncorrected_g1_g3 = 7.5 / math.sqrt(13.0 * (0.25 + 0.25))
    c_13 = find_comparison(res_dunn, "G1", "G3")
    assert abs(abs(float(c_13["statistic"])) - z_uncorrected_g1_g3) > 0.02, (
        f"Dunn z={c_13['statistic']} matches UNCORRECTED formula ({z_uncorrected_g1_g3:.5f}) "
        "instead of tie-corrected 2.97309!"
    )

    # (b) All-constant groups G1=G2=G3=[5,5,5,5] -> CLI exit 2 (never ZeroDivisionError / NaN)
    const_rows = [(g, 5.0) for g in ("G1", "G2", "G3") for _ in range(4)]
    const_tsv = write_tsv(tmp_path / "ec06_constant.tsv", ["group", "value"], const_rows)
    res_const = run_scifig_cli(
        [
            "stats", "compare", str(const_tsv),
            grp_flag, "group", val_flag, "value",
            meth_flag, m_kw, ph_flag, m_dunn, corr_flag, "holm",
        ],
        cwd=tmp_path,
    )
    res_const.assert_error(expected_code=2)
    res_const.json_stderr()


# ---------------------------------------------------------------------------
# EC-07: Multiple-testing NaN preservation with evaluable denominator m=2
# ---------------------------------------------------------------------------


def test_ec07_multipletests_nan_pvalues_denominator() -> None:
    """EC-07: NaN stays NaN/None with evaluable denominator m=2 (not 3); p<0 or p>1 raise ValueError."""
    from scifig.stats import compare as stats_compare

    adjust_fn = (
        getattr(stats_compare, "adjust_pvalues", None)
        or getattr(stats_compare, "correct_pvalues", None)
        or getattr(stats_compare, "multipletests", None)
    )
    assert callable(adjust_fn), "scifig.stats.compare must expose adjust_pvalues (or equivalent)"

    o5 = ORACLE_O5_MULTITEST
    for method, expected in (
        ("bonferroni", o5["bonferroni_nan"]),
        ("holm", o5["holm_nan"]),
        ("fdr_bh", o5["fdr_bh_nan"]),
    ):
        adj = _unwrap_p_adjusted(adjust_fn(o5["p_raw_nan"], method=method))
        assert len(adj) == 3
        assert float(adj[0]) == pytest.approx(expected[0], abs=1e-6)
        assert adj[1] is None or math.isnan(float(adj[1])), (
            f"Method {method}: NaN position [1] was coerced to {adj[1]!r}"
        )
        assert float(adj[2]) == pytest.approx(expected[2], abs=1e-6)

    # Explicitly falsify wrong denominator m=3 on Bonferroni ([0.03, NaN, 0.12] vs [0.02, NaN, 0.08])
    bonf = _unwrap_p_adjusted(adjust_fn(o5["p_raw_nan"], method="bonferroni"))
    assert abs(float(bonf[0]) - 0.03) > 0.005
    assert abs(float(bonf[2]) - 0.12) > 0.01

    # Out-of-range p-values (< 0 or > 1) MUST raise ValueError
    for method in ("bonferroni", "holm", "fdr_bh"):
        with pytest.raises(ValueError):
            adjust_fn([-0.05, 0.02], method=method)
        with pytest.raises(ValueError):
            adjust_fn([0.02, 1.2], method=method)


# ---------------------------------------------------------------------------
# EC-08: Mixed model LMM/GLMM direct run guidance vs external R stats.json import
# ---------------------------------------------------------------------------


def test_ec08_mixed_model_lmm_direct_vs_import(repo_root: Path, tmp_path: Path) -> None:
    """EC-08: Direct `stats regress --method lmm/glmm` exits 2 with R guidance; R stats.json passes downstream."""
    import matplotlib.pyplot as plt

    from scifig.contract import new_contract, save_contract
    from scifig.plots import add_stat_brackets
    from scifig.qc import audit_statistics_contract

    # (a) Direct LMM & GLMM CLI invocations must fail with exit 2 and explicit R / stats.json guidance
    reg_tsv = write_tsv(
        tmp_path / "ec08_reg.tsv",
        ["x", "y", "subject"],
        [(1.0, 2.0, "S1"), (2.0, 4.1, "S1"), (1.0, 2.5, "S2"), (2.0, 4.4, "S2")],
    )
    x_flag = resolve_cli_flag(["stats", "regress"], ["--x", "--x-col", "--predictors", "--features"], cwd=tmp_path)
    y_flag = resolve_cli_flag(["stats", "regress"], ["--y", "--y-col", "--outcome", "--response"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "regress"], ["--method", "--model", "--kind"], cwd=tmp_path)

    for mixed_method in ("lmm", "glmm"):
        res_mix = run_scifig_cli(
            ["stats", "regress", str(reg_tsv), x_flag, "x", y_flag, "y", meth_flag, mixed_method],
            cwd=tmp_path,
        )
        res_mix.assert_error(expected_code=2, error_match=r"lme4|glmmtmb|stats\.json|mixed|\br\b")
        res_mix.json_stderr()

    # (b) Valid external R lme4 stats.json passes validate, add_stat_brackets, manifest, and audit
    r_lmm = build_external_r_lmm_stats(tmp_path)
    stats_path = r_lmm["path"]
    stats_payload = r_lmm["payload"]
    stats_hash = sha256_file(stats_path)

    # 1. Schema validation + `scifig stats validate`
    validate_stats_json_payload(stats_payload, repo_root=repo_root)
    val_res = run_scifig_cli(["stats", "validate", str(stats_path)], cwd=tmp_path).assert_ok()
    assert val_res.get("valid") is True or val_res.get("ok") is True

    # 2. `add_stat_brackets`
    fig, ax = plt.subplots(figsize=(5.8, 4.4))
    try:
        ax.bar([0, 1, 2], [5.0, 6.85, 8.92])
        ax.set_xticks([0, 1, 2], ["Placebo", "LowDose", "HighDose"])
        add_stat_brackets(ax, stats_payload, style="explicit_p", domain_context="clinical")
        assert_no_bracket_overlap(ax, min_brackets=3)
        assert_y_headroom_contains_brackets(ax)
    finally:
        plt.close(fig)

    # 3. `scifig manifest --stats` & `audit_statistics_contract`
    out_pdf = tmp_path / "lmm_fig.pdf"
    out_pdf.write_bytes(b"%PDF-1.4\n%stub\n%%EOF\n")
    contract = new_contract(
        "fig_ec08_lmm",
        purpose="manuscript",
        claim="Longitudinal biomarker rises significantly in LowDose and HighDose relative to Placebo.",
    )
    contract["statistics"] = {
        "stats_file": stats_path.name,
        "stats_sha256": stats_hash,
        "experimental_unit": "patient",
        "paired": True,
        "replicate_structure": "clustered",
        "error_bar_type": "CI95",
        "tests_declared": ["linear_mixed_model"],
        "multiple_testing_correction": "holm",
        "annotation_style": "explicit_p",
        "domain_context": "clinical",
        "normality_gate_used": False,
    }
    contract_path = save_contract(contract, tmp_path / "lmm_contract.yaml")
    manifest_path = tmp_path / "lmm_manifest.json"
    run_scifig_cli(
        [
            "manifest", str(contract_path),
            "--renderer", "matplotlib",
            "--input", str(reg_tsv),
            "--stats", str(stats_path),
            "--output", str(out_pdf),
            "--project-root", str(tmp_path),
            "--write", str(manifest_path),
        ],
        cwd=tmp_path,
    ).assert_ok()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert stats_hash in {entry["sha256"] for entry in manifest["files"]["inputs"]}

    audit_rep = audit_statistics_contract(contract, project_root=tmp_path)
    assert not [f for f in audit_rep["findings"] if f["severity"] in ("error", "warning")], (
        f"Valid external R LMM contract produced unexpected audit findings: {audit_rep!r}"
    )


# ---------------------------------------------------------------------------
# EC-09: ICC missing or invalid Shrout & Fleiss model / insufficient dimensions
# ---------------------------------------------------------------------------


def test_ec09_icc_missing_or_invalid_model(tmp_path: Path) -> None:
    """EC-09: ICC rejects omitted/None/invalid model (listing Shrout & Fleiss models) and <2 subjects/raters."""
    from scifig.stats import agreement as stats_agreement

    matrix = ORACLE_O11_AGREEMENT["icc_shrout_fleiss_1979"]["matrix"]
    icc_fn = getattr(stats_agreement, "icc", None) or getattr(stats_agreement, "compute_icc", None)
    assert callable(icc_fn), "scifig.stats.agreement must expose icc() or compute_icc()"

    # (a) Python API: omitted model must fail (never silently default)
    with pytest.raises((TypeError, ValueError)):
        icc_fn(matrix)

    with pytest.raises((TypeError, ValueError)):
        call_with_supported_kwargs(
            icc_fn,
            matrix,
            required_alias_kwargs={("model", "icc_model"): None},
        )

    # Invalid model must raise ValueError listing valid Shrout & Fleiss models
    with pytest.raises(ValueError) as exc_inv:
        call_with_supported_kwargs(
            icc_fn,
            matrix,
            required_alias_kwargs={("model", "icc_model"): "invalid_icc"},
        )
    err_msg = str(exc_inv.value)
    for model_tok in ("ICC(1,1)", "ICC(2,1)", "ICC(3,1)", "ICC(1,k)", "ICC(2,k)", "ICC(3,k)"):
        assert model_tok in err_msg, (
            f"Invalid ICC model ValueError must list valid Shrout & Fleiss models (missing {model_tok}): {err_msg!r}"
        )

    # < 2 subjects or < 2 raters must raise ValueError
    with pytest.raises(ValueError):
        call_with_supported_kwargs(
            icc_fn,
            [[9.0, 2.0, 5.0, 8.0]],
            required_alias_kwargs={("model", "icc_model"): "ICC(2,1)"},
        )
    with pytest.raises(ValueError):
        call_with_supported_kwargs(
            icc_fn,
            [[9.0], [6.0], [8.0]],
            required_alias_kwargs={("model", "icc_model"): "ICC(2,1)"},
        )

    # (b) CLI: omitting --icc-model/--model OR passing invalid_icc exits 2 with valid model list
    meth_flag = resolve_cli_flag(["stats", "agreement"], ["--method", "--test"], cwd=tmp_path)
    icc_model_flag = resolve_cli_flag(["stats", "agreement"], ["--icc-model", "--model"], cwd=tmp_path)
    m_icc = resolve_stats_method("agreement", ["icc"], cwd=tmp_path)

    target_flag = resolve_optional_cli_flag(
        ["stats", "agreement"], ["--target", "--subject", "--target-col", "--subject-col"], cwd=tmp_path
    )
    rater_flag = resolve_optional_cli_flag(
        ["stats", "agreement"], ["--rater", "--rater-col"], cwd=tmp_path
    )
    val_flag = resolve_optional_cli_flag(
        ["stats", "agreement"], ["--value", "--score", "--value-col", "--score-col"], cwd=tmp_path
    )
    cols_flag = resolve_optional_cli_flag(
        ["stats", "agreement"], ["--cols", "--raters", "--columns", "--rater-cols"], cwd=tmp_path
    )

    if target_flag is not None and rater_flag is not None and val_flag is not None:
        long_rows = [
            (f"T{i + 1}", f"R{j + 1}", v)
            for i, row in enumerate(matrix)
            for j, v in enumerate(row)
        ]
        icc_tsv = write_tsv(tmp_path / "ec09_icc_long.tsv", ["target", "rater", "score"], long_rows)
        base_cmd = [
            "stats", "agreement", str(icc_tsv),
            meth_flag, m_icc,
            target_flag, "target", rater_flag, "rater", val_flag, "score",
        ]
    else:
        wide_rows = [(f"T{i + 1}", *row) for i, row in enumerate(matrix)]
        icc_tsv = write_tsv(tmp_path / "ec09_icc_wide.tsv", ["target", "R1", "R2", "R3", "R4"], wide_rows)
        base_cmd = ["stats", "agreement", str(icc_tsv), meth_flag, m_icc]
        if cols_flag is not None:
            base_cmd.extend([cols_flag, "R1,R2,R3,R4"])

    res_omit = run_scifig_cli(base_cmd, cwd=tmp_path)
    res_omit.assert_error(expected_code=2, error_match=r"ICC\(1,1\)|ICC\(2,1\)|model")
    res_omit.json_stderr()

    res_bad = run_scifig_cli([*base_cmd, icc_model_flag, "invalid_icc"], cwd=tmp_path)
    _assert_cli_choice_or_json_error(res_bad, error_match=r"ICC\(1,1\)|ICC\(2,1\)|ICC\(3,1\)")


# ---------------------------------------------------------------------------
# EC-17: Dose-response vehicle dose==0.0, negative dose, and <4 distinct doses
# ---------------------------------------------------------------------------


def test_ec17_dose_response_vehicle_zero_dose(repo_root: Path, tmp_path: Path) -> None:
    """EC-17: dose==0.0 handled cleanly with zero RuntimeWarning; negative dose & <4 doses exit 2."""
    o9 = ORACLE_O9_PHARMACOLOGY
    dose_flag = resolve_cli_flag(["stats", "dose-response"], ["--dose", "--dose-col", "--x"], cwd=tmp_path)
    resp_flag = resolve_cli_flag(["stats", "dose-response"], ["--response", "--response-col", "--y"], cwd=tmp_path)
    model_flag = resolve_optional_cli_flag(
        ["stats", "dose-response"], ["--model", "--method", "--curve", "--model-type", "--kind"], cwd=tmp_path
    )

    # (a) Vehicle dose == 0.0 augmented onto Oracle O9
    veh_rows = [(0.0, 100.2), (0.0, 99.8)] + list(zip(o9["doses"], o9["responses"]))
    veh_tsv = write_tsv(tmp_path / "ec17_vehicle.tsv", ["dose", "response"], veh_rows)
    cmd_veh = ["stats", "dose-response", str(veh_tsv), dose_flag, "dose", resp_flag, "response"]
    if model_flag is not None:
        m_4pl = resolve_stats_method("dose-response", ["4pl", "4PL", "hill_4pl"], cwd=tmp_path)
        cmd_veh.extend([model_flag, m_4pl])

    res_veh = run_scifig_cli(cmd_veh, cwd=tmp_path)
    assert "RuntimeWarning" not in res_veh.stderr, (
        f"Dose-response with dose==0.0 leaked unhandled RuntimeWarning: {res_veh.stderr!r}"
    )
    assert res_veh.returncode in (0, 2), f"Unexpected rc={res_veh.returncode}: {res_veh.stderr!r}"
    if res_veh.returncode == 0:
        payload = res_veh.assert_ok()
        validate_stats_json_payload(payload, repo_root=repo_root)
        model = payload["model"]
        assert model["converged"] is True
        ic50_raw = first_not_none(model.get("ic50"), model.get("ec50"))
        assert ic50_raw is not None
        ic50 = float(ic50_raw)
        assert math.isfinite(ic50) and ic50 == pytest.approx(o9["true_ic50"], rel=0.05)
        assert all(math.isfinite(pt["x"]) and math.isfinite(pt["y"]) for pt in model["fitted_curve"])
        meta_txt = json.dumps(
            {
                "warnings": payload.get("warnings"),
                "parameters": payload.get("parameters"),
                "diagnostics": model.get("diagnostics"),
                "sample_sizes": payload.get("sample_sizes"),
            }
        ).lower()
        assert any(
            tok in meta_txt for tok in ("vehicle", "zero", "dose_0", "dose==0", "excluded", "pseudo", "offset")
        ), f"Vehicle dose==0 handling not explicitly recorded: {meta_txt}"
    else:
        res_veh.assert_error(expected_code=2, error_match=r"zero|vehicle|positive")
        res_veh.json_stderr()

    # Also verify zero Python RuntimeWarning in-process when pharmacology API is invoked directly
    from scifig.stats import pharmacology as stats_pharm

    fit_fn = getattr(stats_pharm, "fit_dose_response", None) or getattr(stats_pharm, "fit_4pl", None)
    assert callable(fit_fn), "scifig.stats.pharmacology must expose fit_dose_response or fit_4pl"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        try:
            inproc_res = fit_fn([r[0] for r in veh_rows], [r[1] for r in veh_rows])
        except ValueError as exc:
            assert re.search(r"zero|vehicle|positive", str(exc), re.IGNORECASE), (
                f"Unexpected ValueError for vehicle dose==0.0: {exc!r}"
            )
        else:
            assert isinstance(inproc_res, dict), (
                f"fit_dose_response/fit_4pl must return a dict, got {type(inproc_res).__name__}: {inproc_res!r}"
            )
            model_ip = inproc_res["model"] if isinstance(inproc_res.get("model"), dict) else inproc_res
            ic50_ip = first_not_none(model_ip.get("ic50"), model_ip.get("ec50"))
            assert ic50_ip is not None and math.isfinite(float(ic50_ip)), (
                f"In-process vehicle dose==0.0 fit must return finite ic50/ec50, got {inproc_res!r}"
            )
            assert float(ic50_ip) == pytest.approx(o9["true_ic50"], rel=0.05), (
                f"In-process vehicle dose==0.0 ic50={ic50_ip} not within 5% of {o9['true_ic50']}"
            )
    runtime_warns = [w for w in caught if issubclass(w.category, RuntimeWarning)]
    assert not runtime_warns, f"In-process dose==0.0 emitted RuntimeWarning(s): {[str(w.message) for w in runtime_warns]}"

    # (b) Negative dose (-1.0) MUST exit 2
    neg_rows = [(-1.0, 95.0)] + list(zip(o9["doses"], o9["responses"]))
    neg_tsv = write_tsv(tmp_path / "ec17_neg.tsv", ["dose", "response"], neg_rows)
    res_neg = run_scifig_cli(
        ["stats", "dose-response", str(neg_tsv), dose_flag, "dose", resp_flag, "response"],
        cwd=tmp_path,
    )
    res_neg.assert_error(expected_code=2)
    res_neg.json_stderr()

    # (c) < 4 distinct positive doses for 4PL MUST exit 2
    short_rows = [(0.1, 95.0), (0.1, 94.0), (1.0, 50.0), (1.0, 51.0), (10.0, 10.0), (10.0, 9.0)]
    short_tsv = write_tsv(tmp_path / "ec17_short.tsv", ["dose", "response"], short_rows)
    cmd_short = ["stats", "dose-response", str(short_tsv), dose_flag, "dose", resp_flag, "response"]
    if model_flag is not None:
        cmd_short.extend([model_flag, resolve_stats_method("dose-response", ["4pl", "4PL", "hill_4pl"], cwd=tmp_path)])
    res_short = run_scifig_cli(cmd_short, cwd=tmp_path)
    res_short.assert_error(expected_code=2)
    res_short.json_stderr()


# ---------------------------------------------------------------------------
# Negative CLI & Input Hygiene Tests (7 tests)
# ---------------------------------------------------------------------------


def test_neg_cli_unknown_stats_method(tmp_path: Path) -> None:
    """Negative CLI: unknown --method bogus_test exits 2 with JSON error on stderr."""
    o2 = ORACLE_O2_INDEPENDENT
    tsv = write_tsv(
        tmp_path / "neg_method.tsv",
        ["group", "value"],
        [("A", v) for v in o2["group_a"]] + [("B", v) for v in o2["group_b"]],
    )
    grp_flag = resolve_cli_flag(["stats", "compare"], ["--group", "--group-col"], cwd=tmp_path)
    val_flag = resolve_cli_flag(["stats", "compare"], ["--value", "--value-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "compare"], ["--method", "--test"], cwd=tmp_path)

    res = run_scifig_cli(
        ["stats", "compare", str(tsv), grp_flag, "group", val_flag, "value", meth_flag, "bogus_test"],
        cwd=tmp_path,
    )
    _assert_cli_choice_or_json_error(
        res,
        error_match=r"bogus_test|unknown|unsupported|invalid|choice",
    )


def test_neg_cli_malformed_stats_json(tmp_path: Path) -> None:
    """Negative CLI: `scifig stats validate` rejects corrupt JSON & missing required schema fields (exit 2)."""
    # (a) Syntactically corrupt JSON
    corrupt_path = tmp_path / "corrupt.json"
    corrupt_path.write_text("{invalid json: [1, 2", encoding="utf-8")
    res_corrupt = run_scifig_cli(["stats", "validate", str(corrupt_path)], cwd=tmp_path)
    res_corrupt.assert_error(expected_code=2)
    res_corrupt.json_stderr()

    # (b) Syntactically valid JSON violating stats-result.schema.json (missing analysis_id & bad schema_version)
    bad_schema_path = write_json(
        tmp_path / "bad_schema.json",
        {
            "schema_version": 99,
            "method": "welch_t",
            "engine": {"name": "scipy", "version": "1.14.0"},
        },
    )
    res_schema = run_scifig_cli(["stats", "validate", str(bad_schema_path)], cwd=tmp_path)
    res_schema.assert_error(expected_code=2)
    res_schema.json_stderr()


def test_neg_categorical_invalid_counts(tmp_path: Path) -> None:
    """Negative categorical: negative cell count, zero marginal (Fisher/Chi2), all-zero (McNemar), and non-2x2 fail."""
    from scifig.stats import categorical as stats_cat

    # (a) Python API: negative cell count raises ValueError for all three tests
    fisher_fn = getattr(stats_cat, "fisher_exact", None) or getattr(stats_cat, "fisher_test", None)
    chi2_fn = getattr(stats_cat, "chi_square", None) or getattr(stats_cat, "chi2_test", None)
    mcnemar_fn = getattr(stats_cat, "mcnemar", None) or getattr(stats_cat, "mcnemar_test", None)
    assert callable(fisher_fn), "scifig.stats.categorical must expose fisher_exact or fisher_test"
    assert callable(chi2_fn), "scifig.stats.categorical must expose chi_square or chi2_test"
    assert callable(mcnemar_fn), "scifig.stats.categorical must expose mcnemar or mcnemar_test"

    for fn in (fisher_fn, chi2_fn, mcnemar_fn):
        with pytest.raises(ValueError):
            fn([[-1, 5], [4, 6]])

    # Zero row/column marginal is invalid for independent tests (Fisher & Chi2),
    # whereas [[0, 0], [4, 6]] is a valid paired 2x2 table for McNemar (b+c=4 > 0).
    for fn in (fisher_fn, chi2_fn):
        with pytest.raises(ValueError):
            fn([[0, 0], [4, 6]])

    # All-zero 2x2 table (zero total / zero discordant pairs) is invalid for McNemar
    with pytest.raises(ValueError):
        mcnemar_fn([[0, 0], [0, 0]])

    # Non-2x2 (3x2) table for Fisher and McNemar raises ValueError in Python API
    for fn in (fisher_fn, mcnemar_fn):
        with pytest.raises(ValueError):
            fn([[5, 2], [3, 4], [1, 6]])

    # (b) CLI: 3x2 table for Fisher & McNemar exits 2 with JSON stderr
    row_flag = resolve_cli_flag(["stats", "categorical"], ["--row", "--row-col", "--col1", "--x", "--group"], cwd=tmp_path)
    col_flag = resolve_cli_flag(["stats", "categorical"], ["--col", "--col-col", "--col2", "--y", "--outcome"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "categorical"], ["--method", "--test"], cwd=tmp_path)

    rows_3x2 = (
        [("A", "Yes")] * 5 + [("A", "No")] * 2
        + [("B", "Yes")] * 3 + [("B", "No")] * 4
        + [("C", "Yes")] * 1 + [("C", "No")] * 6
    )
    tsv_3x2 = write_tsv(tmp_path / "neg_cat_3x2.tsv", ["exposure", "outcome"], rows_3x2)

    m_fisher = resolve_stats_method("categorical", ["fisher", "fisher_exact", "fisher-exact"], cwd=tmp_path)
    m_mc = resolve_stats_method("categorical", ["mcnemar", "mcnemar_exact"], cwd=tmp_path)
    for m_tok in (m_fisher, m_mc):
        res = run_scifig_cli(
            ["stats", "categorical", str(tsv_3x2), row_flag, "exposure", col_flag, "outcome", meth_flag, m_tok],
            cwd=tmp_path,
        )
        res.assert_error(expected_code=2)
        res.json_stderr()


def test_neg_correlation_constant_or_short(tmp_path: Path) -> None:
    """Negative correlation: n<3 (n=2) and constant vector fail with exit 2 for both Pearson and Spearman."""
    x_flag = resolve_cli_flag(["stats", "correlate"], ["--x", "--x-col", "--col1"], cwd=tmp_path)
    y_flag = resolve_cli_flag(["stats", "correlate"], ["--y", "--y-col", "--col2"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "correlate"], ["--method", "--test"], cwd=tmp_path)

    short_tsv = write_tsv(tmp_path / "neg_corr_short.tsv", ["x", "y"], [(1.0, 2.0), (2.0, 4.0)])
    const_tsv = write_tsv(
        tmp_path / "neg_corr_const.tsv",
        ["x", "y"],
        [(1.0, 5.0), (2.0, 5.0), (3.0, 5.0), (4.0, 5.0)],
    )

    for method in ("pearson", "spearman"):
        for tsv in (short_tsv, const_tsv):
            res = run_scifig_cli(
                ["stats", "correlate", str(tsv), x_flag, "x", y_flag, "y", meth_flag, method],
                cwd=tmp_path,
            )
            res.assert_error(expected_code=2)
            res.json_stderr()


def test_neg_survival_invalid_duration_or_event(tmp_path: Path) -> None:
    """Negative survival: negative duration, non-binary event, and zero total events exit 2."""
    dur_flag = resolve_cli_flag(["stats", "survival"], ["--duration", "--time", "--duration-col"], cwd=tmp_path)
    evt_flag = resolve_cli_flag(["stats", "survival"], ["--event", "--status", "--event-col"], cwd=tmp_path)
    grp_flag = resolve_cli_flag(["stats", "survival"], ["--group", "--group-col"], cwd=tmp_path)
    meth_flag = resolve_cli_flag(["stats", "survival"], ["--method", "--test"], cwd=tmp_path)
    m_km = resolve_stats_method("survival", ["km-logrank", "km_logrank", "km", "kaplan-meier"], cwd=tmp_path)

    cases = {
        "neg_duration": [("A", -2.0, 1), ("A", 5.0, 1), ("B", 4.0, 1), ("B", 8.0, 0)],
        "non_binary_event": [("A", 2.0, 2), ("A", 5.0, 1), ("B", 4.0, 1), ("B", 8.0, 0)],
        "all_censored": [("A", 2.0, 0), ("A", 5.0, 0), ("B", 4.0, 0), ("B", 8.0, 0)],
    }
    for name, rows in cases.items():
        tsv = write_tsv(tmp_path / f"neg_surv_{name}.tsv", ["group", "duration", "event"], rows)
        res = run_scifig_cli(
            [
                "stats", "survival", str(tsv),
                dur_flag, "duration", evt_flag, "event", grp_flag, "group", meth_flag, m_km,
            ],
            cwd=tmp_path,
        )
        res.assert_error(expected_code=2)
        res.json_stderr()


def test_neg_proportions_events_exceed_total() -> None:
    """Negative proportions: events > total, events < 0, and total == 0 raise ValueError."""
    from scifig.stats import descriptive as stats_desc

    prop_fn = getattr(stats_desc, "proportion_ci", None) or getattr(stats_desc, "describe_proportion", None)
    assert callable(prop_fn), "scifig.stats.descriptive must expose proportion_ci or describe_proportion"

    for method in ("wilson", "clopper_pearson"):
        with pytest.raises(ValueError):
            prop_fn(25, 20, method=method)
        with pytest.raises(ValueError):
            prop_fn(-1, 20, method=method)
        with pytest.raises(ValueError):
            prop_fn(0, 0, method=method)


def test_neg_sbs96_invalid_or_duplicate_channels(sbs96_spectrum_data: dict[str, Any], tmp_path: Path) -> None:
    """Negative SBS96: invalid/duplicate channels raise ValueError; partial 90-channel input explicitly flags 6 missing."""
    import matplotlib.pyplot as plt

    from scifig.plots import make_mutational_spectrum
    from scifig.template_plots import render_template

    channels = sbs96_spectrum_data["channels"]
    counts = sbs96_spectrum_data["counts"]
    full_map = dict(zip(channels, counts))

    # (a) Unrecognized trinucleotide channel "Z[C>A]A" -> ValueError
    bad_map = dict(full_map)
    bad_map["Z[C>A]A"] = 5
    fig_bad, ax_bad = plt.subplots()
    try:
        with pytest.raises(ValueError):
            make_mutational_spectrum(ax_bad, bad_map)
    finally:
        plt.close(fig_bad)

    bad_tsv = write_tsv(
        tmp_path / "sbs96_bad_channel.tsv",
        ["channel", "count"],
        list(full_map.items()) + [("Z[C>A]A", 5)],
    )
    with pytest.raises(ValueError):
        render_template("mutational-spectrum", bad_tsv, tmp_path / "sbs_bad.pdf")

    # (b) Duplicate channel "A[C>A]A" -> ValueError
    dup_tsv = write_tsv(
        tmp_path / "sbs96_dup_channel.tsv",
        ["channel", "count"],
        list(full_map.items()) + [("A[C>A]A", 3)],
    )
    with pytest.raises(ValueError):
        render_template("mutational-spectrum", dup_tsv, tmp_path / "sbs_dup.pdf")

    # (c) Partial 90-channel input (6 missing canonical channels): MUST explicitly flag missing channels
    missing_channel_re = re.compile(
        r"\b(?:missing|incomplete|absent|omitted|unobserved)\b",
        re.IGNORECASE,
    )
    partial_90_map = dict(list(full_map.items())[:90])
    fig_part, ax_part = plt.subplots(figsize=(10.0, 3.2))
    try:
        with warnings.catch_warnings(record=True) as caught_warns:
            warnings.simplefilter("always")
            try:
                ret = make_mutational_spectrum(ax_part, partial_90_map)
            except ValueError as exc:
                # Strict rejection of incomplete 96-channel spectrum is valid if it mentions missing/incomplete channels
                assert missing_channel_re.search(str(exc)) or re.search(r"\b96\b|channel", str(exc), re.IGNORECASE)
                ret = None
                raised_val_err = True
            else:
                raised_val_err = False

        if not raised_val_err:
            flagged_in_meta = False
            if isinstance(ret, dict):
                missing_n = first_not_none(ret.get("missing_n"), ret.get("missing_channel_count"))
                missing_list = ret.get("missing_channels")
                if missing_n is not None:
                    assert int(missing_n) == 6, (
                        f"Expected missing_n == 6 for 90-channel SBS96 input, got {missing_n!r}"
                    )
                    flagged_in_meta = True
                if isinstance(missing_list, (list, tuple, set)):
                    assert len(missing_list) == 6, (
                        f"Expected 6 missing_channels for 90-channel SBS96 input, got {len(missing_list)}"
                    )
                    flagged_in_meta = True
                if not flagged_in_meta and ret.get("warnings"):
                    flagged_in_meta = any(
                        missing_channel_re.search(str(w)) for w in ret["warnings"]
                    )
            flagged_in_warn = any(
                missing_channel_re.search(str(w.message)) for w in caught_warns
            )
            assert flagged_in_meta or flagged_in_warn, (
                "Partial 90-channel SBS96 input was silently zero-filled without raising ValueError, "
                f"emitting a missing-channel warning, or returning missing_channels/missing_n==6 metadata: ret={ret!r}"
            )
    finally:
        plt.close(fig_part)
